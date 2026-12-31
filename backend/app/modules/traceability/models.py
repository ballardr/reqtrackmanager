"""
Module: modules.traceability.models

Tables of the Traceability & Governance module: governance profiles (organisation-owned named policy sets), the projects
a profile targets, the projects exempt from an Enforced profile, each project's opt-in or opt-out and the lifecycle policy
rows a profile owns (the states it requires and whether it forbids skipping steps), the approval policy rows a
profile or a project owns (the roles that may also approve a record type) and the review policy rows a profile or a
project owns (the review interval, reminder lead and default owner of a record type) and the baseline policy rows a
profile or a project owns (which checks run before a baseline, and which fields a record must have filled), and the
traceability exceptions a project records against a rule, with their evidence files, and the groups a
profile requires projects to hold, with their roles.

Design decisions:
- A profile is owned by the organisation (`project_id` is null) or by a project, whose profile reaches only that project
  and its nested children. Names are unique among the organisation's profiles and, separately, among one project's.
- A profile holds no policy itself. Each policy table carries a `profile_id` (a `modules.seams.ProfileContributor`),
  so the profile mechanism needs no per-table code.
- A profile's required lifecycle state is one row per `(profile, type, state)`, as an organisation's requirement is
  (`models.lifecycle`); its ban on skipping steps is one row per profile. Both go with the profile when it is deleted.
- `mode` and `target_kind` are plain strings validated against `modules.traceability.enums`, not database enums.
- Targets, exemptions and choices are one row per `(profile, project)`; a project's deletion removes its rows. A target
  or exemption may cover the project's nested children (`include_children`).
- A choice records `opted_in` explicitly. Only an opt-out of a Default profile and an opt-in to an Opt-in profile have
  an effect; a row left from before the profile's mode changed is ignored when policy is resolved and is kept so
  that changing the mode back restores it.
- An approval policy is one row per `(owner, record type, sub-type)` (a null sub-type is the whole type) with child rows
  for its roles. The owner is a profile or a
  project (a check constraint admits exactly one), so the organisation tier and a project's own choice share a table and
  a type's resolution reads one shape. A project's row with no roles is a choice: it stops the nearest ancestor's roles
  applying. A role that is a custom role also carries a foreign key, so deleting the custom role removes it from every
  policy with no code in the custom-role module.
- A review policy is one row per `(owner, record type)` with the same owner rule as an approval policy. Its three settings
  are each optional; a row with none set is a choice that stops the nearest ancestor's row applying. The default owner is a
  principal (`models.principal`), declared as a `PrincipalReference` so deleting the group clears it.
- A baseline policy is one row per owner (a profile or a project) with child rows for its enabled checks and its required
  fields, because a baseline is a whole-project act and not one per record type. The two `applies_to` flags choose whether
  the owner's checks run before a stage baseline, a manual baseline or both; they stay with the owner's checks, so a profile
  that asks for a stage check never makes a project's manual check run before stage baselines. A project's row with no
  checks is a choice that stops the nearest ancestor's applying.
- A traceability rule is one row per rule, owned by a profile or a project (a check constraint admits exactly one), with its
  scope and requirement trees as validated JSON documents (`rule_tree`) because a tree has no fixed shape to normalise. Types
  and link types are named by key and id inside the document; a record type, a sub-type name, a link type id are not foreign
  keys, so a rename or removal is found when the rule is read and reported as a problem, never as a failed query.
- A stage workflow policy is one row per profile (a profile requires at most one workflow) naming an organisation workflow
  and a mode; a project does not own one, because it already chooses its own workflows.
- Governance health keeps three small tables: the organisation's default mode (`governance_health_defaults`), a project's
  own mode, interval and check runner (`governance_health_settings`, a null mode or interval meaning "follow the
  organisation") and the project's latest snapshot (`governance_health_snapshots`, one row, derived data). A snapshot holds
  counts only, never a record's code or content, so one row can serve every viewer once their own rights are applied. The
  check runner and the person who ran the stored check results are users whose deletion clears the reference.
- A traceability exception names one record (a type and an id, with no foreign key, as a link does) and one rule. The
  rule reference clears when the rule is deleted and `rule_name` keeps what was excepted readable; such an exception
  covers nothing. `approved_fingerprint` is the rule's logic as approved, so a later edit is reported, and
  `org_approved` says whether the person who approved held the organisation-level right a rule of an Enforced profile
  needs. `expires_on` and `review_date` are calendar dates: the first ends the cover, the second only schedules a
  reminder.
- The cross-project counting choice is one row per organisation (`governance_cross_project_settings`): whose access
  decides which links into parent and child projects a status screen counts. No row is the viewer's access.
- A required group is one row per profile and group, naming an existing organisation group or the name of a project
  group the profile defines (exactly one), with child rows for its roles as an approval policy has. It is what is
  required, not what a project holds: `services.managed_grants` grants it and records what it owns.
- Choices do not fall back to an ancestor project: reach down the project tree is the organisation's decision
  (`include_children` on a target), and a manager of a parent project must not decide for children they may not manage.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.lookup_cache import RequestCached
from app.models.base import TimestampMixin, UUIDPKMixin, str_enum
from app.models.principal import principal_check_constraint, principal_id_column, principal_type_column
from app.modules.traceability.enums import ExceptionStatus

PROFILE_NAME_MAX_LENGTH = 200
PROFILE_DESCRIPTION_MAX_LENGTH = 500
EXEMPTION_REASON_MAX_LENGTH = 500
RULE_NAME_MAX_LENGTH = 200
RULE_DESCRIPTION_MAX_LENGTH = 500
MATRIX_NAME_MAX_LENGTH = 200
MATRIX_DESCRIPTION_MAX_LENGTH = 500
REQUIRED_GROUP_NAME_MAX_LENGTH = 200
EXCEPTION_TITLE_MAX_LENGTH = 300


class GovernanceProfile(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """A named set of governance policy an organisation applies to projects.

    Attributes:
        organization_id: The owning organisation.
        project_id: The owning project, or `None` for an organisation profile. A project's profile reaches only that
            project and its nested children, whatever its targets say.
        name: Unique among the organisation's profiles, or among the owning project's, ignoring case.
        description: A short summary of what the profile is for.
        mode: A `ProfileMode` value.
        target_kind: A `ProfileTargetKind` value; `selected_projects` uses `GovernanceProfileTarget` rows, and
            `all_projects` of a project's profile means that project and every project nested in it.
    """

    __tablename__ = "governance_profiles"
    __table_args__ = (
        Index(
            "uq_governance_profiles_org_name", "organization_id", "name", unique=True,
            postgresql_where=text("project_id IS NULL"),
        ),
        Index(
            "uq_governance_profiles_project_name", "project_id", "name", unique=True,
            postgresql_where=text("project_id IS NOT NULL"),
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=True
    )
    name: Mapped[str] = mapped_column(String(PROFILE_NAME_MAX_LENGTH))
    description: Mapped[str] = mapped_column(String(PROFILE_DESCRIPTION_MAX_LENGTH), default="")
    mode: Mapped[str] = mapped_column(String(16))
    target_kind: Mapped[str] = mapped_column(String(24))


class GovernanceProfileTarget(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """A project a `selected_projects` profile reaches.

    Attributes:
        profile_id: The profile.
        project_id: The targeted project.
        include_children: Whether the project's nested child projects are reached too.
    """

    __tablename__ = "governance_profile_targets"
    __table_args__ = (UniqueConstraint("profile_id", "project_id", name="uq_governance_profile_targets"),)

    profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    include_children: Mapped[bool] = mapped_column(Boolean, default=False)


class GovernanceProfileExemption(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """A project an Enforced profile does not bind.

    Attributes:
        profile_id: The profile.
        project_id: The exempt project.
        include_children: Whether the project's nested child projects are exempt too.
        reason: Why the project is exempt, kept for audit and review.
    """

    __tablename__ = "governance_profile_exemptions"
    __table_args__ = (UniqueConstraint("profile_id", "project_id", name="uq_governance_profile_exemptions"),)

    profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    include_children: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str] = mapped_column(String(EXEMPTION_REASON_MAX_LENGTH), default="")


class GovernanceProfileChoice(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """A project's own choice about a profile: an opt-out of a Default profile or an opt-in to an Opt-in profile.

    Attributes:
        profile_id: The profile.
        project_id: The choosing project.
        opted_in: `True` to apply an Opt-in profile, `False` to leave a Default profile.
    """

    __tablename__ = "governance_profile_choices"
    __table_args__ = (UniqueConstraint("profile_id", "project_id", name="uq_governance_profile_choices"),)

    profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    opted_in: Mapped[bool] = mapped_column(Boolean)


class GovernanceLifecycleRequirement(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """A lifecycle state a profile requires every project it applies to to keep on.

    Attributes:
        profile_id: The profile.
        artefact_type: The registered record type.
        state: The required state key (an optional state of the type).
    """

    __tablename__ = "governance_lifecycle_requirements"
    __table_args__ = (UniqueConstraint("profile_id", "artefact_type", "state", name="uq_governance_lifecycle_requirements"),)

    profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True
    )
    artefact_type: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(64))


class GovernanceStalePolicy(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """The days without activity after which a profile asks for a reminder and an automatic abandon of a record in a working
    state, in every project the profile applies to (`services.stale_policy`).

    Attributes:
        profile_id: The profile.
        artefact_type: The registered record type, or `*` for every type with no row of its own.
        remind_after_days: Whole days before the reminder.
        abandon_after_days: Whole days before the automatic abandon (later than the reminder), or `None`.
        post_comment: Whether the reminder is also posted as a comment on the record.
        abandon_reason_id: The organisation end reason the abandon names, or `None` for the Inactive reason.
    """

    __tablename__ = "governance_stale_policies"
    __table_args__ = (
        UniqueConstraint("profile_id", "artefact_type", name="uq_governance_stale_policies_profile_type"),
        CheckConstraint("remind_after_days >= 1", name="ck_governance_stale_policies_remind"),
        CheckConstraint(
            "abandon_after_days IS NULL OR (abandon_after_days >= 2 AND abandon_after_days > remind_after_days)",
            name="ck_governance_stale_policies_abandon",
        ),
    )

    profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True
    )
    artefact_type: Mapped[str] = mapped_column(String(64))
    remind_after_days: Mapped[int] = mapped_column(Integer)
    abandon_after_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    post_comment: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    abandon_reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("end_reason_definitions.id", ondelete="SET NULL"), nullable=True
    )


class GovernanceLifecycleSkipPolicy(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """Whether a profile forbids skipping steps of a record's lifecycle in the projects it applies to.

    Attributes:
        profile_id: The profile (one row at most).
        forbidden: Whether skipping is forbidden.
    """

    __tablename__ = "governance_lifecycle_skip_policies"
    __table_args__ = (UniqueConstraint("profile_id", name="uq_governance_lifecycle_skip_policies"),)

    profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True
    )
    forbidden: Mapped[bool] = mapped_column(Boolean, default=False)


class GovernanceApprovalPolicy(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """The roles and groups that may approve one record type, set by a profile or by a project.

    Attributes:
        profile_id: The owning profile, or `None` for a project's own policy.
        project_id: The owning project, or `None` for a profile's policy.
        artefact_type: The registered record type (one with an approval gate).
        subtype: The sub-type name (a requirement type, a decision type, a workflow type) the policy is limited to, or
            `None` for every record of the type. Named, not referenced, as a rule names one.
        only_approvers: Only the named roles and groups may approve; otherwise they approve beside the type's own
            approvers.
        covers_change_requests: With `only_approvers`, approving a change request that changes records of the type also
            needs one of them.
    """

    __tablename__ = "governance_approval_policies"
    __table_args__ = (
        CheckConstraint("(profile_id IS NULL) <> (project_id IS NULL)", name="ck_governance_approval_policies_one_owner"),
        Index(
            "uq_governance_approval_policies_profile", "profile_id", "artefact_type", unique=True,
            postgresql_where=text("profile_id IS NOT NULL AND subtype IS NULL"),
        ),
        Index(
            "uq_governance_approval_policies_profile_subtype", "profile_id", "artefact_type", "subtype", unique=True,
            postgresql_where=text("profile_id IS NOT NULL AND subtype IS NOT NULL"),
        ),
        Index(
            "uq_governance_approval_policies_project", "project_id", "artefact_type", unique=True,
            postgresql_where=text("project_id IS NOT NULL AND subtype IS NULL"),
        ),
        Index(
            "uq_governance_approval_policies_project_subtype", "project_id", "artefact_type", "subtype", unique=True,
            postgresql_where=text("project_id IS NOT NULL AND subtype IS NOT NULL"),
        ),
    )

    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True, nullable=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=True
    )
    artefact_type: Mapped[str] = mapped_column(String(64))
    subtype: Mapped[str | None] = mapped_column(String(200), nullable=True)
    only_approvers: Mapped[bool] = mapped_column(Boolean, default=False)
    covers_change_requests: Mapped[bool] = mapped_column(Boolean, default=True)


class GovernanceApprovalPolicyGroup(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """One group an approval policy names. Exactly one of the three references is set.

    Attributes:
        policy_id: The policy.
        org_group_id: An organisation group.
        project_group_id: A project group (a project's own policy).
        required_group_id: A group the same profile requires of its projects (a profile's policy); in each project it
            stands for the group that requirement puts there.
    """

    __tablename__ = "governance_approval_policy_groups"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(org_group_id, project_group_id, required_group_id) = 1",
            name="ck_governance_approval_policy_groups_one_kind",
        ),
        UniqueConstraint("policy_id", "org_group_id", name="uq_governance_approval_policy_groups_org_group"),
        UniqueConstraint("policy_id", "project_group_id", name="uq_governance_approval_policy_groups_project_group"),
        UniqueConstraint("policy_id", "required_group_id", name="uq_governance_approval_policy_groups_required_group"),
    )

    policy_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_approval_policies.id", ondelete="CASCADE"), index=True
    )
    org_group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("org_groups.id", ondelete="CASCADE"), index=True, nullable=True
    )
    project_group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_groups.id", ondelete="CASCADE"), index=True, nullable=True
    )
    required_group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_required_groups.id", ondelete="CASCADE"), index=True, nullable=True
    )


class GovernanceApprovalPolicyRole(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """One role an approval policy names.

    Attributes:
        policy_id: The policy.
        role_kind: `project`, `module` or `custom` (`modules.seams.ApproverRole.kind`).
        role_key: The role within its kind: a project role value, `<module key>:<role key>`, or the custom role's id.
        custom_role_id: Set for a `custom` role: a foreign key that removes the row with the custom role.
    """

    __tablename__ = "governance_approval_policy_roles"
    __table_args__ = (UniqueConstraint("policy_id", "role_kind", "role_key", name="uq_governance_approval_policy_roles"),)

    policy_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_approval_policies.id", ondelete="CASCADE"), index=True
    )
    role_kind: Mapped[str] = mapped_column(String(16))
    role_key: Mapped[str] = mapped_column(String(200))
    custom_role_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("custom_role_definitions.id", ondelete="CASCADE"), index=True, nullable=True
    )


class GovernanceReviewPolicy(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """How often one record type is reviewed and who is reminded, set by a profile or by a project.

    Attributes:
        profile_id: The owning profile, or `None` for a project's own policy.
        project_id: The owning project, or `None` for a profile's policy.
        artefact_type: The registered record type (one with a review adapter).
        interval_days: The longest gap between reviews in days, or `None` for no interval.
        lead_days: Days before the due date that the reminder is sent, or `None` to keep the project's default.
        default_owner_type, default_owner_id: Who is reminded when a record has no reviewer (`models.principal`), both
            `None` for the project managers.
    """

    __tablename__ = "governance_review_policies"
    __table_args__ = (
        CheckConstraint("(profile_id IS NULL) <> (project_id IS NULL)", name="ck_governance_review_policies_one_owner"),
        CheckConstraint("interval_days IS NULL OR interval_days BETWEEN 1 AND 3650", name="ck_governance_review_policies_interval"),
        CheckConstraint("lead_days IS NULL OR lead_days BETWEEN 0 AND 365", name="ck_governance_review_policies_lead"),
        principal_check_constraint("default_owner", nullable=True),
        UniqueConstraint("profile_id", "artefact_type", name="uq_governance_review_policies_profile"),
        UniqueConstraint("project_id", "artefact_type", name="uq_governance_review_policies_project"),
    )

    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True, nullable=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=True
    )
    artefact_type: Mapped[str] = mapped_column(String(64))
    interval_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    lead_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    default_owner_type: Mapped[str | None] = principal_type_column(nullable=True)
    default_owner_id: Mapped[uuid.UUID | None] = principal_id_column(nullable=True)


class GovernanceLinkReviewPolicy(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """What happens to a record's links when the record at their other end leaves force, set by a profile or a project.

    One row per `(owner, dependant record type, link type)`; a null type or link type means every one. A policy only
    tightens (`modules.seams.LinkReviewPolicy.effect` combines the rows of every source).

    Attributes:
        profile_id: The owning profile, or `None` for a project's own policy.
        project_id: The owning project, or `None` for a profile's policy.
        artefact_type: The dependant's registered record type (the record that holds the link), `None` for every type.
        link_type_id: The link type the row covers, `None` for every link type. Deleting the link type removes the row.
        review_required: A marked link refuses the dependant's approval and baselines until a person handles it.
        not_valid: A marked link is not counted by traceability rules.
        notify: Whether the dependant's owner and the project managers are told; `None` states nothing (they are told).
    """

    __tablename__ = "governance_link_review_policies"
    __table_args__ = (
        CheckConstraint("(profile_id IS NULL) <> (project_id IS NULL)", name="ck_governance_link_review_policies_one_owner"),
        Index(
            "uq_governance_link_review_policies_profile", "profile_id", "artefact_type", "link_type_id", unique=True,
            postgresql_where=text("profile_id IS NOT NULL"), postgresql_nulls_not_distinct=True,
        ),
        Index(
            "uq_governance_link_review_policies_project", "project_id", "artefact_type", "link_type_id", unique=True,
            postgresql_where=text("project_id IS NOT NULL"), postgresql_nulls_not_distinct=True,
        ),
    )

    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True, nullable=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=True
    )
    artefact_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    link_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requirement_link_type_definitions.id", ondelete="CASCADE"), nullable=True
    )
    review_required: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    not_valid: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    notify: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class GovernanceConfigurationRequirement(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """One thing a profile or a project requires of a project's configuration: a module (or a part of one) switched on, a
    registered configuration check passing, a registered project setting holding a value, or a sub-type offered.

    One row per `(owner, kind, key, part)`. A policy only tightens: the rows of every applicable profile and of the
    project's own policy are all kept (`modules.traceability.configuration_requirements`).

    Attributes:
        profile_id: The owning profile, or `None` for a project's own policy.
        project_id: The owning project, or `None` for a profile's policy.
        kind: `module`, `check`, `setting` or `type`.
        key: The module's registry key, the namespaced configuration check or setting key (`<module key>:<key>`), or for a
            `type` row the record type.
        sub_component: For a `module` row, the part of the module that must be on, `None` for the module as a whole; for a
            `type` row, the name of the sub-type; `None` for the other kinds.
        level: `informational`, `warning` or `required` (the words of a traceability rule's level). `required` refuses
            stage and manual baselines.
        value: For a `setting` row, the required value (a string, a list or a mapping), `None` for the other kinds.
        enforcement: `check` (report a mismatch), `apply` (write the value once) or `lock` (keep it and refuse the
            project's own change). A `module` row set to `lock` keeps the module on, as an Enforced profile's does; a
            `type` row set to `lock` keeps the sub-type in the project's list.
    """

    __tablename__ = "governance_configuration_requirements"
    __table_args__ = (
        CheckConstraint("(profile_id IS NULL) <> (project_id IS NULL)", name="ck_governance_configuration_requirements_one_owner"),
        Index(
            "uq_governance_configuration_requirements_profile", "profile_id", "kind", "key", "sub_component", unique=True,
            postgresql_where=text("profile_id IS NOT NULL"), postgresql_nulls_not_distinct=True,
        ),
        Index(
            "uq_governance_configuration_requirements_project", "project_id", "kind", "key", "sub_component", unique=True,
            postgresql_where=text("project_id IS NOT NULL"), postgresql_nulls_not_distinct=True,
        ),
    )

    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True, nullable=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=True
    )
    kind: Mapped[str] = mapped_column(String(16))
    key: Mapped[str] = mapped_column(String(128))
    sub_component: Mapped[str | None] = mapped_column(String(128), nullable=True)
    level: Mapped[str] = mapped_column(String(16), default="required", server_default="required")
    value: Mapped[Any] = mapped_column(JSONB, nullable=True)
    enforcement: Mapped[str] = mapped_column(String(8), default="check", server_default="check")


class GovernanceStageWorkflowPolicy(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """The organisation stage workflow a profile requires of the projects it applies to.

    Attributes:
        profile_id: The profile (one row at most).
        workflow_id: The organisation workflow; deleting it is refused while a profile requires it, and the row goes with
            it as a safety net.
        mode: `default` (new stages start in it, other workflows stay usable) or `restrict` (the project may use only the
            workflows its profiles name), validated against `enums.StageWorkflowMode`.
    """

    __tablename__ = "governance_stage_workflow_policies"
    __table_args__ = (
        UniqueConstraint("profile_id", name="uq_governance_stage_workflow_policies"),
        CheckConstraint("mode IN ('default', 'restrict')", name="ck_governance_stage_workflow_policies_mode"),
    )

    profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True
    )
    workflow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stage_workflows.id", ondelete="CASCADE"), index=True
    )
    mode: Mapped[str] = mapped_column(String(16))


class GovernanceBaselinePolicy(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """Which checks run before a project's baselines, set by a profile or by a project.

    Attributes:
        profile_id: The owning profile, or `None` for a project's own policy.
        project_id: The owning project, or `None` for a profile's policy.
        applies_to_stage: Whether the checks run before a stage baseline (a stage entering a locked phase).
        applies_to_manual: Whether the checks run before a manual baseline.
        approval_checks: An `ApprovalCheckMode` value: which approvals the checks also run before.
        applies_to_moves: Whether the checks that support it run when a record moves forward on its state path.
        notify_managers: Whether the project's managers are told when the automatic approval of a stage is refused by a check.
    """

    __tablename__ = "governance_baseline_policies"
    __table_args__ = (
        CheckConstraint("(profile_id IS NULL) <> (project_id IS NULL)", name="ck_governance_baseline_policies_one_owner"),
        CheckConstraint(
            "applies_to_stage OR applies_to_manual OR applies_to_moves OR approval_checks <> 'off'",
            name="ck_governance_baseline_policies_applies",
        ),
        UniqueConstraint("profile_id", name="uq_governance_baseline_policies_profile"),
        UniqueConstraint("project_id", name="uq_governance_baseline_policies_project"),
    )

    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True, nullable=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=True
    )
    applies_to_stage: Mapped[bool] = mapped_column(Boolean, default=True)
    applies_to_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    approval_checks: Mapped[str] = mapped_column(String(24), default="off")
    applies_to_moves: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    notify_managers: Mapped[bool] = mapped_column(Boolean, default=True)


class GovernanceBaselineCheck(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """One check a baseline policy enables.

    Attributes:
        policy_id: The policy.
        check_key: The namespaced check key (`<module key>:<check key>`, `modules.seams.BaselineCheckProvider`). A key whose
            provider is no longer registered is kept and runs nothing.
    """

    __tablename__ = "governance_baseline_checks"
    __table_args__ = (UniqueConstraint("policy_id", "check_key", name="uq_governance_baseline_checks"),)

    policy_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_baseline_policies.id", ondelete="CASCADE"), index=True
    )
    check_key: Mapped[str] = mapped_column(String(200))


class GovernanceBaselineRequiredField(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """A field a record of one type must have filled for the required-fields check to pass.

    Attributes:
        policy_id: The policy.
        artefact_type: The registered record type.
        subtype: A sub-type of that type (`record_subtypes`) the field is required for, or `None` for every record of it.
        field_key: The key of one of the type's list columns (`RecordColumn.key`), including a project's custom fields
            (`cf_<name>`); a key the project's type has no column for is skipped when the check runs.
    """

    __tablename__ = "governance_baseline_required_fields"
    __table_args__ = (
        Index(
            "uq_governance_baseline_required_fields", "policy_id", "artefact_type", "field_key", unique=True,
            postgresql_where=text("subtype IS NULL"),
        ),
        Index(
            "uq_governance_baseline_required_fields_subtype", "policy_id", "artefact_type", "subtype", "field_key",
            unique=True, postgresql_where=text("subtype IS NOT NULL"),
        ),
    )

    policy_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_baseline_policies.id", ondelete="CASCADE"), index=True
    )
    artefact_type: Mapped[str] = mapped_column(String(64))
    subtype: Mapped[str | None] = mapped_column(String(200), nullable=True)
    field_key: Mapped[str] = mapped_column(String(100))


class GovernanceTraceabilityRule(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """One traceability rule: which links a record of one type is expected to carry, set by a profile or by a project.

    Attributes:
        profile_id: The owning profile, or `None` for a project's own rule.
        project_id: The owning project, or `None` for a profile's rule.
        name: Unique among the owner's rules, ignoring case.
        description: A short summary of what the rule is for.
        source_type: The registered record type the rule applies to.
        source_subtype: A sub-type of that type (`record_subtypes`) the rule is limited to, or `None` for every record.
        level: A `RuleLevel` value.
        enabled: Whether the rule is evaluated; a disabled rule is kept.
        sort_order: Position among the owner's rules (display order).
        applies_when: The scope tree (`rule_tree`), or `None` for every record of the source type.
        requires: The requirement tree (`rule_tree`).
        schema_version: The version of the tree document format (`rule_tree.SCHEMA_VERSION`).
        enforce_at: The `EnforcementPoint` values at which an unmet Blocking rule refuses something, or `None` for every
            point the project's baseline policy enables.
        refuse_link: Whether a link that would exceed a maximum of the rule is refused when it is made (a Blocking rule
            only, `link_guard`). A rule created through the API takes `True` unless it says otherwise.
        refuse_move: Whether a record's move forward on its state path is refused while the record does not meet the rule (a
            Blocking rule only), whatever the baseline policy runs.
        refuse_move_states: The states whose entry `refuse_move` checks, or `None` for every forward move.
    """

    __tablename__ = "governance_traceability_rules"
    __table_args__ = (
        CheckConstraint("(profile_id IS NULL) <> (project_id IS NULL)", name="ck_governance_traceability_rules_one_owner"),
        CheckConstraint(
            "level IN ('informational', 'warning', 'required')", name="ck_governance_traceability_rules_level",
        ),
        UniqueConstraint("profile_id", "name", name="uq_governance_traceability_rules_profile"),
        UniqueConstraint("project_id", "name", name="uq_governance_traceability_rules_project"),
    )

    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True, nullable=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=True
    )
    name: Mapped[str] = mapped_column(String(RULE_NAME_MAX_LENGTH))
    description: Mapped[str] = mapped_column(String(RULE_DESCRIPTION_MAX_LENGTH), default="")
    source_type: Mapped[str] = mapped_column(String(64))
    source_subtype: Mapped[str | None] = mapped_column(String(200), nullable=True)
    level: Mapped[str] = mapped_column(String(16))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    applies_when: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    requires: Mapped[dict[str, Any]] = mapped_column(JSONB)
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    enforce_at: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    refuse_link: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    refuse_move: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    refuse_move_states: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)


class GovernanceTraceabilityMatrix(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """A saved traceability matrix definition, set by a profile or by a project.

    Attributes:
        profile_id: The owning profile, or `None` for a project's own matrix.
        project_id: The owning project, or `None` for a profile's matrix.
        name: Unique among the owner's matrices, ignoring case.
        description: A short summary of what the matrix shows.
        definition: The columns and the links between them (`matrix_definition`).
        sort_order: Position among the owner's matrices (display order).
        schema_version: The version of the definition document format (`matrix_definition.SCHEMA_VERSION`).
    """

    __tablename__ = "governance_traceability_matrices"
    __table_args__ = (
        CheckConstraint("(profile_id IS NULL) <> (project_id IS NULL)", name="ck_governance_traceability_matrices_one_owner"),
        UniqueConstraint("profile_id", "name", name="uq_governance_traceability_matrices_profile"),
        UniqueConstraint("project_id", "name", name="uq_governance_traceability_matrices_project"),
    )

    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True, nullable=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=True
    )
    name: Mapped[str] = mapped_column(String(MATRIX_NAME_MAX_LENGTH))
    description: Mapped[str] = mapped_column(String(MATRIX_DESCRIPTION_MAX_LENGTH), default="")
    definition: Mapped[dict[str, Any]] = mapped_column(JSONB)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    schema_version: Mapped[int] = mapped_column(Integer, default=1)


class GovernanceHealthDefault(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """The organisation's default way of keeping governance health, followed by every project that sets none of its own.

    Attributes:
        organization_id: The organisation (one row at most).
        mode: A `HealthMode` value.
        interval_hours: The refresh interval of `snapshot_interval`, one of `HEALTH_INTERVAL_HOURS`.
    """

    __tablename__ = "governance_health_defaults"
    __table_args__ = (UniqueConstraint("organization_id", name="uq_governance_health_defaults_org"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    mode: Mapped[str] = mapped_column(String(24))
    interval_hours: Mapped[int] = mapped_column(Integer, default=24)


class GovernanceCrossProjectSetting(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """The organisation's choice of whose access decides which links into related projects status screens count.

    Attributes:
        organization_id: The organisation (one row at most).
        counting: A `CrossProjectCounting` value.
    """

    __tablename__ = "governance_cross_project_settings"
    __table_args__ = (
        UniqueConstraint("organization_id", name="uq_governance_cross_project_settings_org"),
        CheckConstraint("counting IN ('viewer', 'everyone')", name="ck_governance_cross_project_settings_counting"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    counting: Mapped[str] = mapped_column(String(16))


class GovernanceGrantAuthoritySetting(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """The organisation's choice of whether widening a required group needs the right to grant its roles.

    Attributes:
        organization_id: The organisation (one row at most; none means the check is off).
        required: Whether the check is made.
    """

    __tablename__ = "governance_grant_authority_settings"
    __table_args__ = (UniqueConstraint("organization_id", name="uq_governance_grant_authority_settings_org"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    required: Mapped[bool] = mapped_column(Boolean, default=False)


class GovernanceDefinitionRestriction(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """Whether the organisation lets its projects define a kind of policy, unless a project is excepted. The row of kind
    `*` is the general rule for every kind without a row; with no general row such a kind is allowed.

    Attributes:
        organization_id: The organisation.
        kind: The registered definition kind (`services.project_definitions`), or `*` for the general rule.
        allowed: Whether projects may define their own.
        inherit: When not allowed, whether such a project still takes the rows of a parent project that may define them and shares them.
    """

    __tablename__ = "governance_definition_restrictions"
    __table_args__ = (UniqueConstraint("organization_id", "kind", name="uq_governance_definition_restrictions"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(40))
    allowed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    inherit: Mapped[bool] = mapped_column(Boolean, default=False)


class GovernanceDefinitionExemption(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """A project the organisation's setting does not decide: allowed, or not allowed, to define some kinds.

    Attributes:
        organization_id: The organisation.
        project_id: The project.
        allows: Whether the exception allows (rather than disallows) the kinds, so changing the organisation's setting
            never reverses its meaning.
        include_children: Whether it covers the project's nested child projects too.
        inherit: For a disallowing exception, whether the project still takes a parent project's rows.
        kinds: The registered definition kinds it covers.
        reason: Why, kept for audit and review.
    """

    __tablename__ = "governance_definition_exemptions"
    __table_args__ = (
        UniqueConstraint("organization_id", "project_id", "allows", name="uq_governance_definition_exemptions"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    allows: Mapped[bool] = mapped_column(Boolean)
    include_children: Mapped[bool] = mapped_column(Boolean, default=False)
    inherit: Mapped[bool] = mapped_column(Boolean, default=False)
    kinds: Mapped[list[str]] = mapped_column(JSONB, default=list)
    reason: Mapped[str] = mapped_column(String(EXEMPTION_REASON_MAX_LENGTH), default="")


class GovernanceHealthSettings(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """A project's own choices about its governance health; an unset value follows the organisation's default.

    Attributes:
        project_id: The project (one row at most).
        mode: A `HealthMode` value, or `None` to follow the organisation's default.
        interval_hours: The interval of `snapshot_interval`, or `None` to follow the organisation's default.
        checks_runner_id: The person whose view the baseline checks of a snapshot are run as, or `None` when only a person who
            presses Refresh now runs them. Cleared when the user is deleted.
    """

    __tablename__ = "governance_health_settings"
    __table_args__ = (
        UniqueConstraint("project_id", name="uq_governance_health_settings_project"),
        CheckConstraint("interval_hours IS NULL OR interval_hours >= 1", name="ck_governance_health_settings_interval"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    mode: Mapped[str | None] = mapped_column(String(24), nullable=True)
    interval_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    checks_runner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class GovernanceHealthSnapshot(UUIDPKMixin, TimestampMixin, Base):
    """The project's latest stored governance health.

    Attributes:
        project_id: The project (one row at most).
        computed_at: The UTC instant the figures were read; taken before reading, so a change made while it ran leaves the
            snapshot stale.
        payload: The figures (`health.HealthSnapshotData`) as counts only.
        refreshed_by_id: The person who pressed Refresh now, or `None` for a refresh the system made.
        checks_run_by_id: The person the baseline check results were run as, or `None` when none were run or the person was deleted.
        checks_run_at: The UTC instant those results were computed; older than `computed_at` when they were carried forward.
    """

    __tablename__ = "governance_health_snapshots"
    __table_args__ = (UniqueConstraint("project_id", name="uq_governance_health_snapshots_project"),)

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    refreshed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    checks_run_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    checks_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TraceabilityException(UUIDPKMixin, TimestampMixin, Base):
    """An accepted departure of one record from one traceability rule, with its own approval.

    Attributes:
        project_id: The project, which holds both the record and the rule's evaluation.
        unique_code: Project-scoped code (`TEX-001`).
        creator_id: Who raised the record.
        title: Short name shown in lists and links.
        artefact_type / artefact_id: The record excepted.
        rule_id: The rule excepted, `None` once the rule is deleted.
        rule_name: The rule's name when the exception was last saved or approved.
        reason: Why the departure is legitimate (Markdown).
        requester_type / requester_id: The user or group asking for the exception.
        approver_type / approver_id: A nominated approver, told of the request; the nomination grants no right.
        status: Lifecycle state.
        expires_on: The last day the approved exception covers, or `None` for no expiry.
        review_date: When the exception is next to be reviewed, or `None`.
        decided_by_id / decided_at / decision_comment: The latest approval, rejection or revocation.
        approved_fingerprint: The digest of the rule's logic when approved.
        org_approved: The approver held the organisation-level exception right.
        review_due_notified_for / review_overdue_notified_for: The `review_date` each reminder was last sent for.
    """

    __tablename__ = "traceability_exceptions"
    __table_args__ = (
        UniqueConstraint("project_id", "unique_code", name="uq_traceability_exceptions_project_code"),
        principal_check_constraint("requester"),
        principal_check_constraint("approver", nullable=True),
        Index("ix_traceability_exceptions_record", "project_id", "artefact_type", "artefact_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    unique_code: Mapped[str] = mapped_column(String(64))
    creator_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(EXCEPTION_TITLE_MAX_LENGTH))
    artefact_type: Mapped[str] = mapped_column(String(64))
    artefact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    rule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_traceability_rules.id", ondelete="SET NULL"), index=True, nullable=True
    )
    rule_name: Mapped[str] = mapped_column(String(RULE_NAME_MAX_LENGTH))
    reason: Mapped[str] = mapped_column(Text, default="")
    requester_type: Mapped[str] = principal_type_column()
    requester_id: Mapped[uuid.UUID] = principal_id_column()
    approver_type: Mapped[str | None] = principal_type_column(nullable=True)
    approver_id: Mapped[uuid.UUID | None] = principal_id_column(nullable=True)
    status: Mapped[ExceptionStatus] = mapped_column(str_enum(ExceptionStatus, 16), default=ExceptionStatus.UNDER_REVIEW)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    review_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_comment: Mapped[str] = mapped_column(Text, default="")
    approved_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    org_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    review_due_notified_for: Mapped[date | None] = mapped_column(Date, nullable=True)
    review_overdue_notified_for: Mapped[date | None] = mapped_column(Date, nullable=True)


class TraceabilityExceptionFile(UUIDPKMixin, Base):
    """Links a directly uploaded evidence file to a `TraceabilityException`."""

    __tablename__ = "traceability_exception_files"
    __table_args__ = (UniqueConstraint("exception_id", "file_id", name="uq_traceability_exception_files"),)

    exception_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("traceability_exceptions.id", ondelete="CASCADE"), index=True
    )
    file_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("file_assets.id", ondelete="CASCADE"))
    linked_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class GovernanceRequiredGroup(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """A group a profile requires the projects it applies to hold.

    Attributes:
        profile_id: The profile.
        org_group_id: An existing organisation group of the profile's organisation, or `None`.
        group_name: The name of the project group the profile defines, or `None`; project managers add its members.
    """

    __tablename__ = "governance_required_groups"
    __table_args__ = (
        CheckConstraint("(org_group_id IS NULL) <> (group_name IS NULL)", name="ck_governance_required_groups_one_kind"),
        UniqueConstraint("profile_id", "org_group_id", name="uq_governance_required_groups_org_group"),
        UniqueConstraint("profile_id", "group_name", name="uq_governance_required_groups_name"),
    )

    profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_profiles.id", ondelete="CASCADE"), index=True
    )
    org_group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("org_groups.id", ondelete="CASCADE"), index=True, nullable=True
    )
    group_name: Mapped[str | None] = mapped_column(String(REQUIRED_GROUP_NAME_MAX_LENGTH), nullable=True)


class GovernanceRequiredGroupRole(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """One role a required group holds in each project.

    Attributes:
        required_group_id: The required group.
        role_kind: `project`, `module` or `custom` (`modules.seams.ApproverRole.kind`).
        role_key: The role within its kind: a project role value, `<module key>:<role key>`, or the custom role's id.
        custom_role_id: Set for a `custom` role: a foreign key that removes the row with the custom role.
    """

    __tablename__ = "governance_required_group_roles"
    __table_args__ = (
        UniqueConstraint("required_group_id", "role_kind", "role_key", name="uq_governance_required_group_roles"),
    )

    required_group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_required_groups.id", ondelete="CASCADE"), index=True
    )
    role_kind: Mapped[str] = mapped_column(String(16))
    role_key: Mapped[str] = mapped_column(String(200))
    custom_role_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("custom_role_definitions.id", ondelete="CASCADE"), index=True, nullable=True
    )
