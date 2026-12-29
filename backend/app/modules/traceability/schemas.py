"""
Module: modules.traceability.schemas

Request and response models of the governance profile API (`router` for the organisation, `project_router` for a
project), including a profile's lifecycle policy and the approval, review and baseline policy of a profile or a project.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.modules.traceability.enums import (
    DEFAULT_HEALTH_INTERVAL_HOURS,
    ApprovalCheckMode,
    CrossProjectCounting,
    HealthMode,
    ProfileMode,
    ProfileOutcome,
    ProfileTargetKind,
)
from app.modules.traceability.models import (
    EXEMPTION_REASON_MAX_LENGTH,
    PROFILE_DESCRIPTION_MAX_LENGTH,
    REQUIRED_GROUP_NAME_MAX_LENGTH,
    GovernanceProfile,
)
from app.schemas.names import name_of
from app.schemas.principal import PrincipalOut, PrincipalRef
from app.schemas.stale_policy import StaleReasonOut, StaleRowOut, StaleTypeOut


class ProfileTargetIn(BaseModel):
    """A project a profile reaches.

    Attributes:
        project_id: The project.
        include_children: Whether its nested child projects are reached too.
    """

    project_id: UUID
    include_children: bool = False


class ProfileTargetOut(ProfileTargetIn):
    """A reached project with its name."""

    project_name: str


class ProfileCreate(BaseModel):
    """Creates a profile.

    Attributes:
        name: Unique within the organisation, ignoring case.
        description: A short summary.
        mode: `enforced`, `default` or `opt_in`.
        target_kind: `all_projects` or `selected_projects`.
        targets: The reached projects of a `selected_projects` profile.
    """

    name: Annotated[str, name_of(GovernanceProfile.name)]
    description: str = Field(default="", max_length=PROFILE_DESCRIPTION_MAX_LENGTH)
    mode: ProfileMode
    target_kind: ProfileTargetKind = ProfileTargetKind.ALL_PROJECTS
    targets: list[ProfileTargetIn] = Field(default_factory=list, max_length=1000)


class ProfileUpdate(BaseModel):
    """Changes a profile's name, description or mode; a field left out is unchanged."""

    name: Annotated[str, name_of(GovernanceProfile.name)] | None = None
    description: str | None = Field(default=None, max_length=PROFILE_DESCRIPTION_MAX_LENGTH)
    mode: ProfileMode | None = None


class ProfileTargetsSet(BaseModel):
    """Replaces the projects a profile reaches."""

    target_kind: ProfileTargetKind
    targets: list[ProfileTargetIn] = Field(default_factory=list, max_length=1000)


class ExemptionSet(BaseModel):
    """Exempts a project from an Enforced profile (or updates the exemption).

    Attributes:
        project_id: The exempt project.
        include_children: Whether its nested child projects are exempt too.
        reason: Why, kept for audit and review.
    """

    project_id: UUID
    include_children: bool = False
    reason: str = Field(default="", max_length=EXEMPTION_REASON_MAX_LENGTH)


class ProfileExemptionOut(BaseModel):
    """An exemption with the project's name and code."""

    project_id: UUID
    project_name: str
    project_code: str
    include_children: bool
    reason: str


class ProfileContributionOut(BaseModel):
    """How many policy rows of one kind a profile holds.

    Attributes:
        key: The kind, namespaced as `<module_key>:<key>`.
        name: Its formal name.
        count: The profile's rows of that kind.
    """

    key: str
    name: str
    count: int


class ProfileOut(BaseModel):
    """A profile with what it reaches, who is exempt and what policy it holds.

    Attributes:
        owner_project_id: The project that owns the profile, or `None` for an organisation profile.
        owner_project_name: The owning project's name.
    """

    id: UUID
    owner_project_id: UUID | None = None
    owner_project_name: str | None = None
    name: str
    description: str
    mode: ProfileMode
    target_kind: ProfileTargetKind
    targets: list[ProfileTargetOut]
    exemptions: list[ProfileExemptionOut]
    contributions: list[ProfileContributionOut]
    created_at: datetime
    updated_at: datetime


class ProfileProjectOut(BaseModel):
    """What a profile does for one project.

    Attributes:
        project_id: The project.
        project_name: Its name.
        project_code: Its code.
        outcome: The profile's `ProfileOutcome` for it.
        applies: Whether the profile's policy applies to the project.
        choice: The project's stored choice (`True` opted in, `False` opted out), or `None`.
        module_on: Whether the module is switched on for the project; `False` means an applying profile has no effect
            there.
        parts_off: The names of the parts the profile holds policy for that are not in effect in the project.
    """

    project_id: UUID
    project_name: str
    project_code: str
    outcome: ProfileOutcome
    applies: bool
    choice: bool | None
    module_on: bool = True
    parts_off: list[str] = []


class ProfileDetailOut(ProfileOut):
    """A profile with its effect on every project of the organisation (projects it does not reach are left out)."""

    projects: list[ProfileProjectOut]


class ChoiceSet(BaseModel):
    """A project's choice about a profile.

    Attributes:
        opted_in: `False` to opt out of a Default profile, `True` to opt in to an Opt-in profile, `null` to clear the
            project's choice.
    """

    opted_in: bool | None


class RequiredGroupSummaryOut(BaseModel):
    """A group a profile requires, as a project sees it.

    Attributes:
        name: The organisation group's name, or the name the profile gives the project group it defines.
        defined: Whether the profile defines a project group (its members are the project's to manage).
        roles: The display names of the roles it holds.
    """

    name: str
    defined: bool
    roles: list[str]


class ProjectProfileOut(BaseModel):
    """One profile as it concerns a project.

    Attributes:
        id: The profile.
        name: Its name.
        description: Its summary.
        mode: `enforced`, `default` or `opt_in`.
        outcome: What it does for the project.
        applies: Whether its policy applies to the project.
        choice: The project's stored choice, or `None`.
        can_choose: Whether the project may record a choice (a Default or Opt-in profile that reaches it).
        required_groups: The groups the profile requires of the projects it applies to (empty while that part is off).
        owner_project_id: The project that owns the profile, or `None` for an organisation profile.
        owner_project_name: The owning project's name.
    """

    id: UUID
    owner_project_id: UUID | None = None
    owner_project_name: str | None = None
    name: str
    description: str
    mode: ProfileMode
    outcome: ProfileOutcome
    applies: bool
    choice: bool | None
    can_choose: bool
    required_groups: list[RequiredGroupSummaryOut] = []


class OwnProfilesOut(BaseModel):
    """The profiles a project owns.

    Attributes:
        organization_id: The project's organisation, whose profile routes manage each profile.
        can_define: Whether the organisation lets the project define profiles (they take no effect, and cannot be added or
            changed, when it does not).
        decided_by: What does not allow it, when it does not.
        profiles: The project's profiles with their targets, exemptions and policy-row counts.
    """

    organization_id: UUID
    can_define: bool
    decided_by: str | None = None
    profiles: list[ProfileOut]


class ProjectProfilesOut(BaseModel):
    """The profiles that reach a project.

    Attributes:
        can_manage: Whether the caller may record the project's choices.
        profiles: Every profile reaching the project, Enforced first, then by name.
    """

    can_manage: bool
    profiles: list[ProjectProfileOut]


class LifecycleStateOut(BaseModel):
    """One optional state of a lifecycle that a profile may require."""

    key: str
    label: str


class LifecycleTypePolicyOut(BaseModel):
    """A profile's requirement for one record type.

    Attributes:
        artefact_type: The registered record type.
        label: The type's singular name.
        module_key: The module that owns the type, empty for a core type.
        states: The optional states of the type, in path order.
        required: The states the profile requires.
    """

    artefact_type: str
    label: str
    module_key: str
    states: list[LifecycleStateOut]
    required: list[str]


class ProfileLifecycleOut(BaseModel):
    """A profile's lifecycle policy.

    Attributes:
        types: Every record type with optional states that the organisation can use.
        skip_forbidden: Whether the profile forbids skipping steps.
        stale: The stale thresholds the profile sets, by record type (`*` for every type).
        stale_types: The record types a stale threshold may be set for.
        stale_reasons: The organisation reasons an automatic abandon may name.
    """

    types: list[LifecycleTypePolicyOut]
    skip_forbidden: bool
    stale: list[StaleRowOut] = Field(default_factory=list)
    stale_types: list[StaleTypeOut] = Field(default_factory=list)
    stale_reasons: list[StaleReasonOut] = Field(default_factory=list)


class LifecycleRequiredSet(BaseModel):
    """The states a profile requires of one record type; an empty list removes the requirement."""

    required: list[str] = Field(default_factory=list, max_length=50)


class LifecycleSkipSet(BaseModel):
    """Whether a profile forbids skipping steps."""

    forbidden: bool


class StageWorkflowOptionOut(BaseModel):
    """An organisation workflow a profile may require."""

    id: UUID
    name: str


class ProfileStageWorkflowOut(BaseModel):
    """A profile's stage workflow policy.

    Attributes:
        workflow_id: The organisation workflow the profile requires, `null` for none.
        workflow_name: Its name.
        mode: `default` (new stages start in it; other workflows stay usable) or `restrict` (the project may use only the
            workflows its profiles name).
        options: The organisation's workflows, to choose from.
    """

    workflow_id: UUID | None
    workflow_name: str | None
    mode: Literal["default", "restrict"]
    options: list[StageWorkflowOptionOut]


class StageWorkflowRequirementSet(BaseModel):
    """The workflow a profile requires and how it binds."""

    workflow_id: UUID
    mode: Literal["default", "restrict"] = "default"


class ApproverRoleIn(BaseModel):
    """A role an approval policy names.

    Attributes:
        kind: `project` (a fixed project role), `module` (a role a module contributes) or `custom` (an organisation's
            custom role).
        key: The role within its kind: the project role value, `<module key>:<role key>`, or the custom role's id.
    """

    kind: Literal["project", "module", "custom"]
    key: str = Field(min_length=1, max_length=200)


class ApproverRoleOut(ApproverRoleIn):
    """A role with its display name (`label` is the key when the role is no longer offered)."""

    label: str


class ApproverRoleOptionOut(ApproverRoleOut):
    """A role a policy may name.

    Attributes:
        scope: `project` when the role is granted within a project, `org` when it is granted for the organisation.
    """

    scope: Literal["org", "project"]


class ApproverGroupRef(BaseModel):
    """A group an approval policy names.

    Attributes:
        kind: `org_group` (an organisation group), `project_group` (a project's group, for a project's own policy) or
            `required_group` (a group the same profile requires of its projects, for a profile's policy).
        id: The group, or the required group.
    """

    kind: Literal["org_group", "project_group", "required_group"]
    id: UUID


class ApproverGroupOut(ApproverGroupRef):
    """A group with its name.

    Attributes:
        name: The group's name.
        member_count: Its effective members, `null` where members differ by project or were not counted.
    """

    name: str
    member_count: int | None = None


class ApprovalPolicyIn(BaseModel):
    """The approvers of one record type.

    Attributes:
        roles: The roles.
        groups: The groups.
        only_these_may_approve: Nobody else may approve; at least one role or group is then needed. Otherwise the roles
            and groups approve beside the type's usual approvers.
        covers_change_requests: With `only_these_may_approve` on requirements, approving a change request also needs one of
            these approvers.
    """

    roles: list[ApproverRoleIn] = Field(default_factory=list, max_length=100)
    groups: list[ApproverGroupRef] = Field(default_factory=list, max_length=100)
    only_these_may_approve: bool = False
    covers_change_requests: bool = True


class ApprovalRolesSet(ApprovalPolicyIn):
    """A profile's approval policy for one record type, or for one sub-type of it; naming nobody, without a restriction,
    removes it.

    Attributes:
        subtype: The kind of record (a name from the type's list, such as a workflow type) the policy is limited to; `null`
            is every record of the type.
    """

    subtype: str | None = Field(default=None, max_length=200)


class ProjectApprovalRolesSet(BaseModel):
    """A project's approval policy for one record type, or for one sub-type of it (the fields of `ApprovalPolicyIn`).

    Attributes:
        roles: The roles; with no group either and no restriction, a choice of no extra approvers (the nearest ancestor
            project's policy stops applying); `null` removes the project's row so it follows the nearest ancestor's.
        subtype: The kind of record (a name from the type's list) the policy is limited to; `null` is every record of the
            type.
    """

    subtype: str | None = Field(default=None, max_length=200)
    roles: list[ApproverRoleIn] | None = Field(default=None, max_length=100)
    groups: list[ApproverGroupRef] = Field(default_factory=list, max_length=100)
    only_these_may_approve: bool = False
    covers_change_requests: bool = True


class ApprovalTypeOut(BaseModel):
    """A record type with an approval gate.

    Attributes:
        artefact_type: The registered record type.
        label: The type's singular name.
        module_key: The module that owns the type, empty for a core type.
    """

    artefact_type: str
    label: str
    module_key: str


class ApprovalPolicyOut(BaseModel):
    """One owner's approvers of a record type (as `ApprovalPolicyIn`, with names)."""

    roles: list[ApproverRoleOut]
    groups: list[ApproverGroupOut]
    only_these_may_approve: bool
    covers_change_requests: bool


class ProfileSubtypePolicyOut(BaseModel):
    """A profile's policy limited to one sub-type of a record type."""

    subtype: str
    policy: ApprovalPolicyOut


class ProfileApprovalTypeOut(ApprovalTypeOut):
    """A profile's policy for one record type.

    Attributes:
        policy: The policy for the whole type, `null` when the profile sets none.
        subtypes: The policies limited to one sub-type, by name.
        subtype_options: The kinds of record the organisation offers for the type; empty when it has none.
    """

    policy: ApprovalPolicyOut | None
    subtypes: list[ProfileSubtypePolicyOut] = Field(default_factory=list)
    subtype_options: list[str] = Field(default_factory=list)


class ProfileApprovalOut(BaseModel):
    """A profile's approval policy.

    Attributes:
        types: Every record type with an approval gate that the organisation can use.
        role_options: The roles the policy may name.
        group_options: The groups the policy may name: the organisation's, then those the profile requires.
    """

    types: list[ProfileApprovalTypeOut]
    role_options: list[ApproverRoleOptionOut]
    group_options: list[ApproverGroupOut]


class ApproverSourceOut(BaseModel):
    """An effective approver with where it comes from. Exactly one of `role` and `group` is set.

    Attributes:
        role: The role.
        group: The group as it stands in the project.
        sources: Names of the profiles that give it, then `project` and `parent_project` when the project's own or the
            nearest ancestor's row does.
        applies: `false` when another source allows only its own approvers, so this one is ignored.
    """

    role: ApproverRoleOut | None
    group: ApproverGroupOut | None
    sources: list[str]
    applies: bool


class ProjectSubtypeApprovalOut(BaseModel):
    """A project's approval policy for one sub-type (kind of record) of a record type.

    Attributes:
        subtype: The kind of record.
        own: The project's own policy for it, `null` when it has no row for it.
        inherited_from: Name of the ancestor project whose row for it applies, `null` when none does.
        effective: Every approver named, with its sources.
        only_these_may_approve: Nobody but the applying approvers may approve records of it here.
        restricted_by: The sources that say so.
        covers_change_requests: With a restriction, change requests need one of the approvers too.
        no_approver: Nobody in the project may approve records of it.
        available: Whether the project's list still has the name; a row naming one that is gone matches no record.
    """

    subtype: str
    own: ApprovalPolicyOut | None
    inherited_from: str | None
    effective: list[ApproverSourceOut]
    only_these_may_approve: bool
    restricted_by: list[str]
    covers_change_requests: bool
    no_approver: bool
    available: bool


class ProjectApprovalTypeOut(ApprovalTypeOut):
    """A project's approval policy for one record type.

    Attributes:
        subtypes: The policies limited to one kind of record that apply in the project.
        subtype_options: The kinds of record the project's list offers for the type; empty when it has none.
        own: The project's own policy, `null` when it has no row.
        inherited_from: Name of the ancestor project whose row applies, `null` when none does.
        effective: Every approver named, with its sources.
        only_these_may_approve: Nobody but the applying approvers may approve the type here.
        restricted_by: The sources that say so.
        covers_change_requests: With a restriction, change requests need one of the approvers too.
        no_approver: Nobody in the project may approve the type.
        specific: Whether an applicable profile or project gives the type a row of its own, rather than the general one.
    """

    specific: bool
    own: ApprovalPolicyOut | None
    inherited_from: str | None
    effective: list[ApproverSourceOut]
    only_these_may_approve: bool
    restricted_by: list[str]
    covers_change_requests: bool
    no_approver: bool
    subtypes: list[ProjectSubtypeApprovalOut] = Field(default_factory=list)
    subtype_options: list[str] = Field(default_factory=list)


class ProjectApprovalOut(BaseModel):
    """A project's approval policy.

    Attributes:
        can_manage: Whether the caller may change the project's own policy.
        types: Every record type with an approval gate that the project's organisation can use.
        role_options: The roles the policy may name.
        group_options: The groups the policy may name: the organisation's, then the project's own.
    """

    can_manage: bool
    types: list[ProjectApprovalTypeOut]
    role_options: list[ApproverRoleOptionOut]
    group_options: list[ApproverGroupOut]


class ReviewSettingsIn(BaseModel):
    """The review settings of one record type; each is optional and an unset one changes nothing.

    Attributes:
        interval_days: The longest gap between reviews in days.
        lead_days: Days before the due date that the reminder is sent.
        default_owner: A user or a group reminded when a record has no reviewer (a project group only in a project's own
            policy).
    """

    interval_days: int | None = Field(default=None, ge=1, le=3650)
    lead_days: int | None = Field(default=None, ge=0, le=365)
    default_owner: PrincipalRef | None = None


class ReviewSettingsOut(BaseModel):
    """The review settings one owner gives a record type, with the default owner resolved for display."""

    interval_days: int | None
    lead_days: int | None
    default_owner: PrincipalOut | None


class ProjectReviewSettingsSet(BaseModel):
    """A project's review settings for one record type.

    Attributes:
        settings: The settings; one with nothing set is a choice of no review policy (the nearest ancestor project's
            stops applying); `null` removes the project's row so it follows the nearest ancestor's.
    """

    settings: ReviewSettingsIn | None = None


class ReviewTypeOut(BaseModel):
    """A record type with a review schedule.

    Attributes:
        artefact_type: The registered record type.
        label: The type's singular name.
        module_key: The module that owns the type, empty for a core type.
    """

    artefact_type: str
    label: str
    module_key: str


class ProfileReviewTypeOut(ReviewTypeOut):
    """A profile's review settings for one record type."""

    settings: ReviewSettingsOut


class ProfileReviewOut(BaseModel):
    """A profile's review policy.

    Attributes:
        types: Every record type with a review schedule that the organisation can use.
    """

    types: list[ProfileReviewTypeOut]


class EffectiveReviewOut(BaseModel):
    """What review policy applies to a record type in a project, with where each setting comes from.

    Attributes:
        interval_days: The shortest interval any source gives, `null` for none.
        interval_source: The source of the interval: a profile name, `project` or `parent_project`.
        lead_days: The longest reminder lead any source gives, `null` for none.
        lead_source: The source of the lead.
        default_owner: The first default owner in precedence order, `null` for none.
        owner_source: The source of the default owner.
    """

    interval_days: int | None
    interval_source: str | None
    lead_days: int | None
    lead_source: str | None
    default_owner: PrincipalOut | None
    owner_source: str | None


class ProjectReviewTypeOut(ReviewTypeOut):
    """A project's review policy for one record type.

    Attributes:
        own: The project's own settings, `null` when it has no row.
        inherited_from: Name of the ancestor project whose row applies, `null` when none does.
        effective: What applies, with its sources.
        specific: Whether an applicable profile or project gives the type a row of its own, rather than the general one.
    """

    specific: bool
    own: ReviewSettingsOut | None
    inherited_from: str | None
    effective: EffectiveReviewOut


class ProjectReviewOut(BaseModel):
    """A project's review policy.

    Attributes:
        can_manage: Whether the caller may change the project's own settings.
        types: Every record type with a review schedule that the project's organisation can use.
    """

    can_manage: bool
    types: list[ProjectReviewTypeOut]


class RequiredFieldIn(BaseModel):
    """A field a record of a type must have filled.

    Attributes:
        artefact_type: The registered record type a field can be required of.
        field_key: The key of one of the type's list columns (as the export names it).
        subtype: The kind of record (a name in the owner's list for the type) the field is required of; `null` for every
            record of the type.
    """

    artefact_type: str = Field(min_length=1, max_length=64)
    field_key: str = Field(min_length=1, max_length=100)
    subtype: str | None = Field(default=None, min_length=1, max_length=200)


class BaselineSettingsIn(BaseModel):
    """The baseline policy of a profile or a project.

    Attributes:
        applies_to_stage: Whether the checks run before a stage baseline (a stage entering a locked phase).
        applies_to_manual: Whether the checks run before a manual baseline.
        approval_checks: Which approvals the checks also run before: `off`, `manual` (a person approving one record),
            `automated` (a stage approved because its review deadline passed) or `manual_and_automated`. At least one
            baseline kind or approval must be chosen.
        applies_to_moves: Whether the checks that support it (the required-fields check) run when a record moves forward on
            its state path.
        notify_managers: Whether the project's managers are told when a check refuses the automatic approval of a stage.
        checks: The namespaced keys (`<module key>:<check key>`) of the checks to run.
        required_fields: The fields the required-fields check demands.
    """

    applies_to_stage: bool = True
    applies_to_manual: bool = False
    approval_checks: ApprovalCheckMode = ApprovalCheckMode.OFF
    applies_to_moves: bool = False
    notify_managers: bool = True
    checks: list[str] = Field(default_factory=list, max_length=100)
    required_fields: list[RequiredFieldIn] = Field(default_factory=list, max_length=500)


class BaselineSettingsOut(BaseModel):
    """The baseline policy one owner gives."""

    applies_to_stage: bool
    applies_to_manual: bool
    approval_checks: ApprovalCheckMode
    applies_to_moves: bool
    notify_managers: bool
    checks: list[str]
    required_fields: list[RequiredFieldIn]


class BaselineCheckOptionOut(BaseModel):
    """A baseline check the organisation can enable.

    Attributes:
        key: The namespaced check key.
        name: Display name.
        module_key: The module that registered it.
        artefact_types: The types it inspects; empty for every type the baseline holds.
    """

    key: str
    name: str
    module_key: str
    artefact_types: list[str]


class BaselineTypeOut(BaseModel):
    """A record type a field can be required of: one a baseline can hold, or any other with a state path and a list.

    Attributes:
        artefact_type: The registered record type.
        label: Its singular name.
        module_key: The module that owns it, empty for a core type.
    """

    artefact_type: str
    label: str
    module_key: str


class BaselineFieldOptionOut(BaseModel):
    """A field of a record type that can be required: a list column's key and name."""

    key: str
    label: str


class BaselineFieldsOut(BaseModel):
    """The fields each baseline type offers in one project.

    Attributes:
        types: `{record type: its fillable list columns}`; a type with none is absent.
    """

    types: dict[str, list[BaselineFieldOptionOut]]


class ProfileBaselineOut(BaseModel):
    """A profile's baseline policy.

    Attributes:
        settings: What the profile gives.
        check_options: The checks the organisation can enable.
        types: The record types a field can be required of that the organisation can use.
        subtype_options: `{record type: the kinds of record the organisation offers}`; a type with none is absent.
    """

    settings: BaselineSettingsOut
    check_options: list[BaselineCheckOptionOut]
    types: list[BaselineTypeOut]
    subtype_options: dict[str, list[str]]


class ProjectBaselineSet(BaseModel):
    """A project's baseline policy.

    Attributes:
        settings: The policy; one that enables no check is a choice of no baseline checks (the nearest ancestor project's
            stops applying); `null` removes the project's row so it follows the nearest ancestor's.
    """

    settings: BaselineSettingsIn | None = None


class EffectiveBaselineCheckOut(BaseModel):
    """One check that applies to a project.

    Attributes:
        key: The namespaced check key.
        name: Display name, `null` when no provider is registered under the key.
        available: Whether the check is registered and in effect for the project, so it runs.
        stage: Whether it runs before a stage baseline.
        manual: Whether it runs before a manual baseline.
        manual_approval: Whether it runs when a person approves a record.
        automated_approval: Whether it runs when the review deadline approves a stage.
        move: Whether it runs when a record moves forward on its state path.
        sources: Profile names, then `project` or `parent_project`, that enable it.
    """

    key: str
    name: str | None
    available: bool
    stage: bool
    manual: bool
    manual_approval: bool
    automated_approval: bool
    move: bool
    sources: list[str]


class EffectiveBaselineFieldOut(BaseModel):
    """One required field that applies to a project.

    Attributes:
        artefact_type: The record type.
        field_key: The list column's key.
        field_label: The column's name in this project, `null` when the type has no such column here (the field is skipped).
        stage: Whether it is demanded before a stage baseline.
        manual: Whether it is demanded before a manual baseline.
        manual_approval: Whether it is demanded when a person approves a record.
        automated_approval: Whether it is demanded when the review deadline approves a stage.
        move: Whether it is demanded when a record moves forward on its state path.
        subtype: The kind of record it is limited to, `null` for every record of the type.
        subtype_available: Whether the owner's list still offers that kind (`false` shows the field as no longer applying).
        sources: Profile names, then `project` or `parent_project`, that name it.
    """

    artefact_type: str
    field_key: str
    field_label: str | None
    stage: bool
    manual: bool
    manual_approval: bool
    automated_approval: bool
    move: bool
    subtype: str | None
    subtype_available: bool
    sources: list[str]


class ProjectBaselineOut(BaseModel):
    """A project's baseline policy.

    Attributes:
        can_manage: Whether the caller may change the project's own policy.
        own: The project's own policy, `null` when it has no row.
        inherited_from: Name of the ancestor project whose row applies, `null` when none does.
        checks: Every check that applies, with its sources.
        required_fields: Every required field that applies, with its sources.
        notify_managers: Whether the managers are told when a check refuses the automatic approval of a stage.
        check_options: The checks the organisation can enable.
        types: The record types a field can be required of.
        field_options: `{record type: fields it offers in this project}`.
        subtype_options: `{record type: the kinds of record the project offers}`; a type with none is absent.
    """

    can_manage: bool
    own: BaselineSettingsOut | None
    inherited_from: str | None
    checks: list[EffectiveBaselineCheckOut]
    required_fields: list[EffectiveBaselineFieldOut]
    notify_managers: bool
    check_options: list[BaselineCheckOptionOut]
    types: list[BaselineTypeOut]
    field_options: dict[str, list[BaselineFieldOptionOut]]
    subtype_options: dict[str, list[str]]


class BaselineFailureOut(BaseModel):
    """One reason a baseline would be refused.

    Attributes:
        check_key: The namespaced check key.
        check_name: The check's display name.
        artefact_type: The failing record's type.
        artefact_id: The failing record's id.
        code: The record's own code, empty when it has none.
        message: What is missing.
    """

    check_key: str
    check_name: str
    artefact_type: str
    artefact_id: UUID
    code: str
    message: str


class BaselinePreviewOut(BaseModel):
    """What the enabled checks say about a baseline taken now, with nothing written.

    Attributes:
        kind: `stage` or `manual`.
        checks: The checks that would run, as `{key, name}`.
        failures: Every failure of every check; empty when the baseline would be written.
    """

    kind: Literal["stage", "manual"]
    checks: list[dict[str, str]]
    failures: list[BaselineFailureOut]


class HealthSettingsIn(BaseModel):
    """A project's own health settings (every field replaced; `null` follows the organisation's default, and no runner).

    Attributes:
        mode: `on_demand`, `snapshot_interval` or `snapshot_on_change`, or `null` to follow the organisation's default.
        interval_hours: The snapshot interval in hours (1, 6, 12, 24 or 2, 3, 5, 7, 10, 14 days), or `null` to follow the default.
        checks_runner_id: The person the baseline checks of a snapshot run as, or `null` for only when a person presses Refresh now.
    """

    mode: HealthMode | None = None
    interval_hours: int | None = None
    checks_runner_id: UUID | None = None


class CrossProjectSettingsIn(BaseModel):
    """Whose access decides which links into parent and child projects status screens count.

    Attributes:
        counting: `viewer` (only projects the person looking can open) or `everyone` (every linked project).
    """

    counting: CrossProjectCounting


class CrossProjectSettingsOut(CrossProjectSettingsIn):
    """The organisation's cross-project counting choice."""


class HealthDefaultIn(BaseModel):
    """The organisation's default way of keeping governance health.

    Attributes:
        mode: `on_demand`, `snapshot_interval` or `snapshot_on_change`.
        interval_hours: The snapshot interval in hours for `snapshot_interval`.
    """

    mode: HealthMode
    interval_hours: int = DEFAULT_HEALTH_INTERVAL_HOURS


class HealthDefaultOut(HealthDefaultIn):
    """The organisation's default, with the intervals on offer."""

    interval_options: list[int]


class HealthRunnerOut(BaseModel):
    """The person a snapshot's baseline checks run as."""

    id: UUID
    name: str


class HealthSettingsOut(BaseModel):
    """A project's health settings and what is in force.

    Attributes:
        can_manage: Whether the caller may change the settings and refresh.
        mode: The mode in force; `mode_source` is `project`, `organization` or `default`.
        interval_hours: The interval in force; `interval_source` likewise.
        own_mode, own_interval_hours: The project's own choices, `null` where it follows the default.
        organization_mode, organization_interval_hours: The organisation's default.
        checks_runner: The configured runner, `null` when only a person who presses Refresh now runs the checks.
        runner_problem: Why the configured runner cannot run the checks now, `null` when they can.
        interval_options: The intervals on offer, in hours.
        on_demand_record_limit: The number of records above which a snapshot mode is advised while baseline checks are enabled
            (without checks, on demand stays fast at any size measured).
        checks_enabled: Whether the project's baseline policy enables any check, so the limit applies.
    """

    can_manage: bool
    mode: HealthMode
    mode_source: Literal["project", "organization", "default"]
    interval_hours: int
    interval_source: Literal["project", "organization", "default"]
    own_mode: HealthMode | None
    own_interval_hours: int | None
    organization_mode: HealthMode
    organization_interval_hours: int
    checks_runner: HealthRunnerOut | None
    runner_problem: str | None
    interval_options: list[int]
    on_demand_record_limit: int
    checks_enabled: bool


class HealthCategoryOut(BaseModel):
    """One record category's progress: `percent` (rounded down) for `completion`, `outstanding` for `outstanding`."""

    key: str
    label: str
    artefact_type: str
    kind: Literal["completion", "outstanding"]
    total: int
    done: int
    outstanding: int
    percent: int | None


class HealthReviewOut(BaseModel):
    """Reviews due on or before the day compared, for one record type."""

    artefact_type: str
    label: str
    due: int


class HealthStaleOut(BaseModel):
    """Records without activity for one record type: those past the reminder threshold and those past the abandon one."""

    artefact_type: str
    label: str
    stale: int
    due_to_abandon: int


class HealthCheckTypeOut(BaseModel):
    """One baseline check's result for one record type: records covered, failing and the share passing (rounded down)."""

    artefact_type: str
    checked: int
    failing: int
    percent_passing: int | None


class HealthCheckOut(BaseModel):
    """One enabled baseline check with its per-type results."""

    key: str
    name: str
    types: list[HealthCheckTypeOut]


class HealthChecksOut(BaseModel):
    """The baseline check section; `status` says whether the results are current, carried forward or absent."""

    status: Literal["not_enabled", "current", "carried_forward", "not_run", "runner_unavailable"]
    run_by: HealthRunnerOut | None
    run_at: datetime | None
    checks: list[HealthCheckOut]


class HealthApprovalWarningOut(BaseModel):
    """A record type, or one sub-type of it, that only named approvers may approve and that nobody in the project can
    approve.

    Attributes:
        artefact_type: The record type.
        label: Its name.
        subtype: The sub-type the restriction is limited to, `null` for the whole type.
        approvers: The groups and roles the policy names.
    """

    artefact_type: str
    label: str
    subtype: str | None = None
    approvers: list[str]


class HealthOut(BaseModel):
    """A project's governance health as one viewer may see it.

    Attributes:
        mode: The mode in force.
        source: `live` (computed for this request) or `snapshot`.
        computed_at: When the figures were read.
        stale: A change is not yet reflected because another refresh is running.
        can_refresh: Whether the caller may press Refresh now (a snapshot mode and `manage_project_governance`).
        categories, reviews, stale_records, checks: Only the types the viewer may read.
        approval_warnings: Record types nobody can approve, as the approval policy stands now (never from a snapshot).
    """

    mode: HealthMode
    source: Literal["live", "snapshot"]
    computed_at: datetime
    stale: bool
    can_refresh: bool
    categories: list[HealthCategoryOut]
    reviews: list[HealthReviewOut]
    stale_records: list[HealthStaleOut] = Field(default_factory=list)
    checks: HealthChecksOut
    approval_warnings: list[HealthApprovalWarningOut] = Field(default_factory=list)


class RequiredGroupIn(BaseModel):
    """A group a profile requires: an existing organisation group or a project group it defines, with its roles.

    Attributes:
        org_group_id: The organisation group, or `null` to define a project group.
        group_name: The name of the project group to define, or `null` for an organisation group.
        roles: The project, module and custom roles it holds in each project.
    """

    org_group_id: UUID | None = None
    group_name: str | None = Field(default=None, max_length=REQUIRED_GROUP_NAME_MAX_LENGTH)
    roles: list[ApproverRoleIn] = Field(default_factory=list, max_length=100)


class RequiredGroupOut(BaseModel):
    """One group a profile requires."""

    id: UUID
    org_group_id: UUID | None
    org_group_name: str | None
    group_name: str | None
    roles: list[ApproverRoleOut]


class ProfileRequiredGroupsOut(BaseModel):
    """The groups a profile requires, with the roles and organisation groups it may name."""

    groups: list[RequiredGroupOut]
    role_options: list[ApproverRoleOptionOut]


class GrantAuthorityGroupOut(BaseModel):
    """One required group in place.

    Attributes:
        required_group_id: The requirement.
        profile_id: The profile requiring it.
        profile_name: Its name.
        mode: The profile's mode.
        group_name: The organisation group's name, or the name the profile gives the project group it defines.
        defined: Whether the profile defines a project group.
        roles: The display names of the roles it holds.
    """

    required_group_id: UUID
    profile_id: UUID
    profile_name: str
    mode: ProfileMode
    group_name: str
    defined: bool
    roles: list[str]


class GrantAuthorityOut(BaseModel):
    """Whether widening a required group needs the right to grant its roles.

    Attributes:
        required: Whether the check is made.
        can_change: Whether the caller may switch it (an organisation administrator).
        groups: The required groups in place; switching the check on withdraws none of them.
    """

    required: bool
    can_change: bool
    groups: list[GrantAuthorityGroupOut]


class GrantAuthoritySet(BaseModel):
    """Switches the check of a person's right to grant a required group's roles."""

    required: bool


class RequiredGroupChange(BaseModel):
    """A required group to add (`required_group_id` left out) or change."""

    required_group_id: UUID | None = None
    group: RequiredGroupIn


class AccessPreviewIn(BaseModel):
    """One change to a profile whose effect on project access is asked for. Exactly one field is given.

    Attributes:
        required_group: A required group added or changed.
        remove_required_group_id: A required group removed.
        mode: A new mode.
        targets: New targets.
        exemption: An exemption added.
        remove_exemption_project_id: An exemption removed.
        delete: The profile deleted.
    """

    required_group: RequiredGroupChange | None = None
    remove_required_group_id: UUID | None = None
    mode: ProfileMode | None = None
    targets: ProfileTargetsSet | None = None
    exemption: ExemptionSet | None = None
    remove_exemption_project_id: UUID | None = None
    delete: bool = False

    @model_validator(mode="after")
    def _one_change(self) -> AccessPreviewIn:
        given = [
            self.required_group is not None, self.remove_required_group_id is not None, self.mode is not None,
            self.targets is not None, self.exemption is not None, self.remove_exemption_project_id is not None,
            self.delete,
        ]
        if sum(given) != 1:
            raise ValueError("Give exactly one change.")
        return self


class RoleChangeOut(BaseModel):
    """One role a group gains, loses or keeps."""

    group_name: str
    role_label: str
    source_name: str


class ProjectAccessChangeOut(BaseModel):
    """What a change does to one project's access."""

    project_id: UUID
    project_name: str
    created_groups: list[str]
    added: list[RoleChangeOut]
    removed: list[RoleChangeOut]
    kept: list[RoleChangeOut]


class AccessPreviewOut(BaseModel):
    """The projects whose access a change would alter, by project name."""

    projects: list[ProjectAccessChangeOut]


class DefinitionGeneralSetting(BaseModel):
    """The organisation's general rule: what a kind with no setting of its own takes.

    Attributes:
        allowed: Whether projects may define their own.
        inherit: When not allowed, whether a project still takes the rows of a parent project that may define them.
    """

    allowed: bool = True
    inherit: bool = False


class DefinitionGeneralSettingOut(DefinitionGeneralSetting):
    """The general rule with whether the caller may change it (needs the permission of every kind)."""

    can_change: bool


class DefinitionKindSetting(BaseModel):
    """The organisation's setting for one kind of project policy.

    Attributes:
        kind: The registered kind.
        allowed: Whether projects may define their own.
        inherit: When not allowed, whether a project still takes the rows of a parent project that may define them.
    """

    kind: str
    allowed: bool = True
    inherit: bool = False


class DefinitionExemptionIn(BaseModel):
    """A project the organisation's setting does not decide.

    Attributes:
        project_id: The project.
        allows: Whether it is allowed (rather than not allowed) to define the kinds.
        include_children: Whether nested child projects are covered too.
        inherit: For a disallowing exemption, whether the project still takes a parent project's rows.
        kinds: The kinds covered.
        reason: Why.
    """

    project_id: UUID
    allows: bool
    include_children: bool = False
    inherit: bool = False
    kinds: list[str] = Field(min_length=1, max_length=20)
    reason: str = Field(min_length=1, max_length=EXEMPTION_REASON_MAX_LENGTH)


class DefinitionControlIn(BaseModel):
    """The whole control, saved together. A kind left out follows `general`, which allows every kind when left out."""

    general: DefinitionGeneralSetting = Field(default_factory=DefinitionGeneralSetting)
    settings: list[DefinitionKindSetting] = Field(max_length=20)
    exemptions: list[DefinitionExemptionIn] = Field(default_factory=list, max_length=200)


class DefinitionKindSettingOut(DefinitionKindSetting):
    """What applies to one kind, with its name and whether the caller may change it.

    Attributes:
        own: Whether the kind has a setting of its own; otherwise the values are the general rule's.
    """

    own: bool
    label: str
    can_change: bool
    inheritable: bool = True


class DefinitionExemptionOut(DefinitionExemptionIn):
    """An exemption with its project's name and code."""

    project_name: str
    project_code: str


class DefinitionControlOut(BaseModel):
    """The organisation's control over what its projects define: the general rule and every kind."""

    general: DefinitionGeneralSettingOut
    settings: list[DefinitionKindSettingOut]
    exemptions: list[DefinitionExemptionOut]


class DefinitionEffectOut(BaseModel):
    """Policy of one kind that would start or stop taking effect in one project.

    Attributes:
        project_id: The project.
        project_name: Its name.
        kind: The kind.
        label: The kind's name.
        items: What changes within the kind; empty for a kind inherited as a whole.
        was_from: The project whose rows apply today, or `None` when no project's do.
        now_from: The project whose rows would apply, or `None` when none would.
    """

    project_id: UUID
    project_name: str
    kind: str
    label: str
    items: list[str]
    was_from: str | None
    now_from: str | None


class DefinitionSwitchedOnOut(BaseModel):
    """A part the control would switch on in a project."""

    project_id: UUID
    project_name: str
    part: str


class DefinitionPreviewOut(BaseModel):
    """What saving a control would change: policy rows taking or losing effect, parts switched on and the project access
    that follows through required groups."""

    changes: list[DefinitionEffectOut]
    switched_on: list[DefinitionSwitchedOnOut]
    access: list[ProjectAccessChangeOut]


class LinkReviewRuleIO(BaseModel):
    """One row of a link review policy.

    Attributes:
        artefact_type: The dependant's record type (the record that holds the link), `None` for every type.
        link_type_id: The link type, `None` for every link type.
        review_required: A marked link refuses the dependant's approval and baselines until a person handles it.
        not_valid: A marked link is not counted by traceability rules.
        notify: Whether the owner and project managers are told; `None` states nothing (they are told).
    """

    artefact_type: str | None = None
    link_type_id: UUID | None = None
    review_required: bool = False
    not_valid: bool = False
    notify: bool | None = None


class LinkReviewRulesSet(BaseModel):
    """The rows a profile or a project gives, replacing its present ones.

    Attributes:
        rules: The rows; a project sends `null` to follow its nearest ancestor project instead.
    """

    rules: list[LinkReviewRuleIO] | None = Field(default=None, max_length=100)


class LinkReviewRecordTypeOut(BaseModel):
    """A record type a link review row may name."""

    artefact_type: str
    label: str


class LinkReviewLinkTypeOut(BaseModel):
    """A link type a link review row may name."""

    id: UUID
    forward_name: str
    reverse_name: str


class LinkReviewSourcedRuleOut(BaseModel):
    """A row in effect and where it came from (a profile name, `project` or `parent_project`)."""

    rule: LinkReviewRuleIO
    source: str


class ProfileLinkReviewOut(BaseModel):
    """A profile's link review policy with the record types and link types a row may name."""

    rules: list[LinkReviewRuleIO]
    record_types: list[LinkReviewRecordTypeOut]
    link_types: list[LinkReviewLinkTypeOut]


class ProjectLinkReviewOut(BaseModel):
    """A project's link review policy.

    Attributes:
        can_manage: Whether the caller may change the project's own rows.
        own: The project's own rows, `None` when it follows its nearest ancestor project.
        inherited_from: The name of the ancestor project whose rows apply, `None` otherwise.
        effective: Every row in effect, with its source.
    """

    can_manage: bool
    own: list[LinkReviewRuleIO] | None
    inherited_from: str | None
    effective: list[LinkReviewSourcedRuleOut]
    record_types: list[LinkReviewRecordTypeOut]
    link_types: list[LinkReviewLinkTypeOut]


class ConfigurationRequirementIO(BaseModel):
    """One configuration requirement of a policy.

    Attributes:
        kind: `module` (a module, or a part of one, is on), `check` (a registered configuration check passes), `setting`
            (a registered project setting holds a value; a profile's rows only) or `type` (a record type offers a sub-type).
        key: The module's registry key, the namespaced check or setting key, or for a `type` the record type.
        sub_component: For a `module` requirement, the part that must be on, `None` for the whole module; for a `type`, the
            name of the sub-type; `None` for a check and a setting.
        level: `informational`, `warning` or `required` (`required` refuses stage and manual baselines).
        enforcement: `check` reports a mismatch, `apply` writes the value once (switches the module on, adds the
            sub-type), `lock` keeps it and refuses the project's own change; a check takes `check` only.
        value: For a `setting`, the value required: text, a list of text or a mapping of text, as the setting's type says.
    """

    kind: Literal["module", "check", "setting", "type"]
    key: str = Field(max_length=128)
    sub_component: str | None = Field(default=None, max_length=128)
    level: Literal["informational", "warning", "required"] = "required"
    enforcement: Literal["check", "apply", "lock"] = "check"
    value: str | list[str] | dict[str, str] | None = None


class ConfigurationRequirementsSet(BaseModel):
    """The requirements a profile or a project gives, replacing its present ones.

    Attributes:
        rows: The requirements; a project sends `null` to follow its nearest ancestor project instead.
    """

    rows: list[ConfigurationRequirementIO] | None = Field(default=None, max_length=100)


class ConfigurationPartOut(BaseModel):
    """A part of a module a requirement may name."""

    key: str
    name: str


class ConfigurationModuleOut(BaseModel):
    """A module a requirement may name, with its parts."""

    key: str
    name: str
    parts: list[ConfigurationPartOut]


class ConfigurationCheckOut(BaseModel):
    """A configuration check a requirement may name: what it looks at and which module provides it."""

    key: str
    name: str
    description: str
    module_name: str


class ConfigurationChoiceOut(BaseModel):
    """A value a setting accepts."""

    value: str
    label: str


class ConfigurationEntryOut(BaseModel):
    """An entry of a mapping setting; no choices means free text."""

    key: str
    label: str
    choices: list[ConfigurationChoiceOut]


class ConfigurationSettingOut(BaseModel):
    """A project setting a requirement may name.

    Attributes:
        key: The namespaced setting key.
        name: Display name.
        description: What the setting changes.
        module_name: The module that provides it, or `Core`.
        value_type: `choice`, `set` or `mapping`.
        ordered: Whether the stricter choice wins (and the choices run from the weakest).
        choices: The accepted values of a choice or set.
        entries: The entries of a mapping.
        check_only_reason: Why the setting can only be checked, `None` when it can be applied and locked.
    """

    key: str
    name: str
    description: str
    module_name: str
    value_type: Literal["choice", "set", "mapping"]
    ordered: bool
    choices: list[ConfigurationChoiceOut]
    entries: list[ConfigurationEntryOut]
    check_only_reason: str | None = None


class ConfigurationSourcedRowOut(BaseModel):
    """A requirement in effect and where it came from (a profile name, `project` or `parent_project`)."""

    requirement: ConfigurationRequirementIO
    source: str


class ConfigurationFindingOut(BaseModel):
    """One way a requirement is not met.

    Attributes:
        message: What is missing.
        artefact_type: The record that falls short, `None` for a fact about the project.
        artefact_id: That record's id.
        code: That record's code.
    """

    message: str
    artefact_type: str | None = None
    artefact_id: UUID | None = None
    code: str = ""


class ConfigurationResultOut(BaseModel):
    """How one requirement stands in a project.

    Attributes:
        kind / key / sub_component / level / enforcement: The requirement.
        name: What is required, as a person reads it.
        required: For a setting, the value required in words, else empty.
        current: For a setting, the value in the project in words, else empty.
        sources: What asks for it (profile names, the project's own rows), the strictest level applying.
        state: `met`, `not_met`, `module_off` (the module it needs is not enabled) or `unavailable` (no module provides
            the check).
        failures: What is missing.
    """

    kind: Literal["module", "check", "setting", "type"]
    key: str
    sub_component: str | None = None
    level: str
    enforcement: Literal["check", "apply", "lock"] = "check"
    name: str
    required: str = ""
    current: str = ""
    sources: list[str]
    state: Literal["met", "not_met", "module_off", "unavailable"]
    failures: list[ConfigurationFindingOut]


class ConfigurationTypeOut(BaseModel):
    """A record type whose sub-types a requirement may name.

    Attributes:
        key: The record type.
        name: Its display name.
        names: The sub-types there are now; a requirement may name another, which is then added where it applies.
    """

    key: str
    name: str
    names: list[str]


class RuleDemandOut(BaseModel):
    """A module, part or sub-type the traceability rules ask a project to have.

    Attributes:
        requirement: The row that would ask for the same.
        name: What it is, as a person reads it.
        level: `required` (a Blocking rule cannot be met without it, so it is in effect and locked) or `recommended`.
        rules: The rules that name it.
        available: Whether the organisation has the module it needs; one it does not have is not in effect.
        covered: Whether a configuration requirement in effect already names it.
    """

    requirement: ConfigurationRequirementIO
    name: str
    level: Literal["required", "recommended"]
    rules: list[str]
    available: bool
    covered: bool


class ProfileConfigurationOut(BaseModel):
    """A profile's configuration requirements with the modules, checks, settings and record types a row may name, and what
    its traceability rules ask for."""

    rows: list[ConfigurationRequirementIO]
    rule_demands: list[RuleDemandOut]
    modules: list[ConfigurationModuleOut]
    checks: list[ConfigurationCheckOut]
    settings: list[ConfigurationSettingOut]
    types: list[ConfigurationTypeOut]


class ProjectConfigurationOut(BaseModel):
    """A project's configuration requirements.

    Attributes:
        can_manage: Whether the caller may change the project's own rows and read what each requirement finds.
        own: The project's own rows, `None` when it follows its nearest ancestor project.
        inherited_from: The name of the ancestor project whose rows apply, `None` otherwise.
        effective: Every row in effect, with its source.
        results: How each requirement stands now; empty for a caller who may not manage the project's governance, since a
            failure names records.
        rule_demands: What the traceability rules in effect ask for.
    """

    can_manage: bool
    own: list[ConfigurationRequirementIO] | None
    inherited_from: str | None
    effective: list[ConfigurationSourcedRowOut]
    results: list[ConfigurationResultOut]
    rule_demands: list[RuleDemandOut]
    modules: list[ConfigurationModuleOut]
    checks: list[ConfigurationCheckOut]
    settings: list[ConfigurationSettingOut]
    types: list[ConfigurationTypeOut]


class ConfigurationApplyResultOut(BaseModel):
    """What re-applying requirements did to one project.

    Attributes:
        project_id: The project.
        key: The setting key, or the module key of a module requirement.
        outcome: `applied`, `unchanged`, `skipped` or `failed`.
        message: Why a requirement was skipped or failed, empty otherwise.
    """

    project_id: UUID
    key: str
    outcome: Literal["applied", "unchanged", "skipped", "failed"]
    message: str = ""


class ConfigurationApplyOut(BaseModel):
    """The outcome of "Apply now": one entry per requirement acted on."""

    results: list[ConfigurationApplyResultOut]
