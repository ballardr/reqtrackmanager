"""
Module: modules.traceability.approval_policy

The approval policy of governance: which roles and groups may approve a record type, set by a governance profile or by a
project, and whether they approve beside the type's own approvers or alone. Registered as the `approval_policies` part's
policy resolver, profile contributor and project bundle entry.

Responsibilities:
- Write a profile's or a project's policy for a record type, or for one sub-type of it (`set_profile_policy`,
  `set_project_policy`), validating the type, the sub-type, the roles and the groups and recording one audit event each
  with the policy before and after.
- Answer the core `GovernanceSeam.APPROVAL` for one type, and optionally one sub-type, in one project (`resolve_policy`).
- Describe a profile's policy and a project's effective policy with where each approver came from (`profile_policy`,
  `project_policy`), and the groups a policy may name (`group_options`), for the screens.
- Refuse a change made with a personal access token that would let more people approve a restricted type
  (`loosening_guard`).
- Block deleting a group a policy names (`org_group_block_message`, `project_group_block_message`) and renaming or removing
  a type a policy names (`subtype_in_use_message`).
- Count, export and import a profile's rows (`count_rows`, `export_rows`, `import_rows`) and a project's own rows
  (`export_project_rows`, `import_project_rows`).

Design decisions:
- Sources are the applicable profiles, then the project's own row or, when it has none, the nearest ancestor's. When any
  source says only its approvers may approve, the approvers are the union of those sources and every other source is
  ignored, so no source widens another's restriction. Otherwise the approvers of all sources are added together.
- Within one source the most specific row wins: a record of sub-type S is judged by that source's row for S, else its row
  for the whole type. A source with a row for S therefore decides S for itself, but never relaxes another source. An
  owner is searched for S then for the whole type before the next owner (an ancestor) is tried.
- A policy names its sub-type, so a type that is renamed or removed from the list a policy reads leaves the row naming
  something that no longer matches. The vocabularies refuse that change while a policy names the type
  (`subtype_in_use_message`), and a row that still names an unavailable name is shown as such and never matches.
- Which profiles apply is `profile_resolution`'s decision (Enforced, Default not opted out, opted-in); this file reads
  their rows. An exempt or opted-out project therefore does not get a profile's policy.
- A project row beats the nearest ancestor's for the same type, so a child project can follow its parent (no row) or set
  its own. A row with nothing named and no restriction is a deliberate "no extra approvers here".
- A restriction that names nobody stays a restriction: when its last role or group is removed, or an import cannot
  resolve any, nobody may approve rather than the type's usual approvers.
- A group a profile requires stands, in each project, for the group the requirement puts there; where it has put none,
  the reference admits nobody.
- A policy names roles and groups, never individual people.
- A role that is no longer offered (a module switched off for the organisation) is kept in the row and admits nobody
  while it is unavailable (`services.approval_policy.holds_role`).
- A custom role and a group travel in bundles by name, since their ids belong to one organisation or project.
- Import writes a project's rows without per-row audit events: the import itself is the recorded act.

Dependencies: `services.approval_policy` (role vocabulary and what a restriction means), `services.approval_separation`
(the types with an approval gate), `profile_resolution`, `services.project_hierarchy`, `models`, `services.audit`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Final, Literal

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models.custom_role import CustomRoleDefinition
from app.models.managed_grant import ManagedProjectGroup
from app.models.organization import OrgGroup
from app.models.project import Project, ProjectGroup
from app.models.stale_policy import ALL_TYPES
from app.modules import registry
from app.modules.seams import ApprovalPolicy, ApproverGroup, ApproverRole
from app.modules.traceability import rule_fields
from app.modules.traceability._shared import APPROVAL_DEFINITION_KIND, removal_actor_id
from app.modules.traceability.models import (
    GovernanceApprovalPolicy,
    GovernanceApprovalPolicyGroup,
    GovernanceApprovalPolicyRole,
    GovernanceProfile,
    GovernanceRequiredGroup,
)
from app.modules.traceability.profile_resolution import applicable_profiles
from app.services import approval_policy as core
from app.services import approval_separation, lifecycles, project_definitions, rbac
from app.services.audit import change_detail, log_event
from app.services.project_hierarchy import get_descendant_project_ids, get_project_chain_ids

PROFILE_AUDIT_ENTITY_TYPE = "governance_profile"
PROJECT_AUDIT_ENTITY_TYPE = "governance_approval_policy"
KIND_APPROVAL = "approval"
PROJECT_ROWS_KEY = "governance_approval_policies"

RoleKey = tuple[str, str]

GroupKind = Literal["org_group", "project_group", "required_group"]

GROUP_ORG: Final = "org_group"
GROUP_PROJECT: Final = "project_group"
GROUP_REQUIRED: Final = "required_group"

_GROUP_COLUMNS = {GROUP_ORG: "org_group_id", GROUP_PROJECT: "project_group_id", GROUP_REQUIRED: "required_group_id"}


@dataclass(frozen=True)
class GroupRef:
    """A group a policy names.

    Attributes:
        kind: `org_group`, `project_group` or `required_group` (a group the policy's profile requires of projects).
        id: The group, or the requirement.
    """

    kind: GroupKind
    id: uuid.UUID


@dataclass(frozen=True)
class PolicySpec:
    """One owner's policy for one record type, or for one sub-type of it.

    Attributes:
        roles: The roles.
        groups: The groups.
        only: Only these may approve.
        change_requests: With `only`, approving a change request that changes records of the type needs one of them.
    """

    roles: tuple[ApproverRole, ...] = ()
    groups: tuple[GroupRef, ...] = ()
    only: bool = False
    change_requests: bool = True

    @property
    def names_nobody(self) -> bool:
        """Whether no role and no group is named."""
        return not self.roles and not self.groups


@dataclass(frozen=True)
class ApproverSource:
    """One approver of an effective policy with where it came from. Exactly one of `role` and `group` is set.

    Attributes:
        role: The role.
        group: The group as it stands in the project.
        sources: Names of the profiles that give it, in precedence order, then `"project"` when the project's own row does
            or `"parent_project"` when the nearest ancestor's row does.
        applies: `False` when another source restricts the type and this one only added approvers.
    """

    role: ApproverRole | None
    group: ApproverGroup | None
    sources: tuple[str, ...]
    applies: bool = True


@dataclass(frozen=True)
class EffectivePolicy:
    """What applies to a project for one record type.

    Attributes:
        approvers: Every approver named by a source, applying or not.
        only: Only the applying approvers may approve.
        restricted_by: The sources that say so.
        change_requests: With `only`, whether change requests need one of them too.
    """

    approvers: tuple[ApproverSource, ...] = ()
    only: bool = False
    restricted_by: tuple[str, ...] = ()
    change_requests: bool = False

    def policy(self) -> ApprovalPolicy | None:
        """The seam's answer, or `None` when the type's own approvers stand alone."""
        applying = [a for a in self.approvers if a.applies]
        if not applying and not self.only:
            return None
        return ApprovalPolicy(
            roles=tuple(a.role for a in applying if a.role is not None),
            groups=tuple(a.group for a in applying if a.group is not None),
            only=self.only, change_requests=self.change_requests,
        )


@dataclass(frozen=True)
class ProjectSubtypePolicy:
    """A project's approval policy for one sub-type of a record type.

    Attributes:
        subtype: The sub-type name.
        own: The project's own policy for the sub-type, `None` when it has no row for it.
        inherited_from: Name of the ancestor project whose row for the sub-type applies, `None` when the project has its
            own row or no ancestor has one.
        effective: What applies to a record of the sub-type.
        no_approver: Only named approvers may approve and nobody in the project is one.
        available: Whether the project's list of sub-types still has the name; a row naming one that is gone matches no
            record.
    """

    subtype: str
    own: PolicySpec | None
    inherited_from: str | None
    effective: EffectivePolicy
    no_approver: bool
    available: bool


@dataclass(frozen=True)
class ProjectTypePolicy:
    """A project's approval policy for one record type.

    Attributes:
        gate: The type.
        own: The project's own policy, `None` when it has no row (it follows the nearest ancestor's).
        inherited_from: Name of the ancestor project whose row applies, `None` when the project has its own row or no
            ancestor has one.
        effective: What applies.
        no_approver: Only named approvers may approve and nobody in the project is one.
        subtypes: The policies limited to one sub-type that a profile, the project or an ancestor sets, by name.
        subtype_options: The sub-type names a policy of the project may name (empty for a type with no sub-types).
        specific: Whether an applicable profile or project of the chain gives the type a row of its own.
    """

    gate: approval_separation.ApprovalGate
    own: PolicySpec | None
    inherited_from: str | None
    effective: EffectivePolicy = field(default_factory=EffectivePolicy)
    no_approver: bool = False
    subtypes: tuple[ProjectSubtypePolicy, ...] = ()
    subtype_options: tuple[str, ...] = ()
    specific: bool = False


@dataclass(frozen=True)
class ProfileTypePolicy:
    """A profile's approval policy for one record type.

    Attributes:
        gate: The type.
        policy: The profile's policy for the whole type, `None` when it sets none.
        subtypes: Its policies limited to one sub-type, by name.
        subtype_options: The sub-type names the organisation offers for the type (empty for a type with no sub-types).
    """

    gate: approval_separation.ApprovalGate
    policy: PolicySpec | None
    subtypes: tuple[tuple[str, PolicySpec], ...] = ()
    subtype_options: tuple[str, ...] = ()


def _key(role: ApproverRole) -> RoleKey:
    return (role.kind, role.key)


def make_role(kind: str, key: str) -> ApproverRole | None:
    """The role of a stored or bundled kind and key, or `None` when the kind is not one of the three."""
    if kind == core.KIND_PROJECT:
        return ApproverRole("project", key)
    if kind == core.KIND_MODULE:
        return ApproverRole("module", key)
    if kind == core.KIND_CUSTOM:
        return ApproverRole("custom", key)
    return None


def _group_ref(row: GovernanceApprovalPolicyGroup) -> GroupRef:
    if row.org_group_id is not None:
        return GroupRef(GROUP_ORG, row.org_group_id)
    if row.project_group_id is not None:
        return GroupRef(GROUP_PROJECT, row.project_group_id)
    assert row.required_group_id is not None
    return GroupRef(GROUP_REQUIRED, row.required_group_id)


def _specs(db: Session, policies: Sequence[GovernanceApprovalPolicy]) -> dict[uuid.UUID, PolicySpec]:
    """Each policy row with its roles and groups, in two reads."""
    if not policies:
        return {}
    ids = [p.id for p in policies]
    roles: dict[uuid.UUID, list[ApproverRole]] = defaultdict(list)
    for row in db.scalars(
        select(GovernanceApprovalPolicyRole)
        .where(GovernanceApprovalPolicyRole.policy_id.in_(ids))
        .order_by(GovernanceApprovalPolicyRole.role_kind, GovernanceApprovalPolicyRole.role_key)
    ):
        if (role := make_role(row.role_kind, row.role_key)) is not None:
            roles[row.policy_id].append(role)
    groups: dict[uuid.UUID, list[GroupRef]] = defaultdict(list)
    for group in db.scalars(  # query-order-ok: each policy's groups are sorted below
        select(GovernanceApprovalPolicyGroup).where(GovernanceApprovalPolicyGroup.policy_id.in_(ids))
    ):
        groups[group.policy_id].append(_group_ref(group))
    return {
        p.id: PolicySpec(
            roles=tuple(roles.get(p.id, ())),
            groups=tuple(sorted(groups.get(p.id, ()), key=lambda g: (g.kind, str(g.id)))),
            only=p.only_approvers, change_requests=p.covers_change_requests,
        )
        for p in policies
    }


def approval_types(db: Session, organization_id: uuid.UUID) -> list[approval_separation.ApprovalGate]:
    """The record types with an approval gate whose module is in effect for the organisation, in type-name order."""
    return [
        gate for _, gate in sorted(approval_separation.approval_gates().items())
        if lifecycles.enabled_for_organization(db, organization_id, gate.artefact_type, gate.module_key)
    ]


def _general_gate() -> approval_separation.ApprovalGate:
    """The entry of the general row, which every type without a row of its own takes."""
    return approval_separation.ApprovalGate(ALL_TYPES, registry.get_artefact_type_label(ALL_TYPES), "")


def _known_types() -> set[str]:
    """The record types a policy row may name."""
    return {ALL_TYPES, *approval_separation.approval_gates()}


def _gate(artefact_type: str) -> approval_separation.ApprovalGate:
    """The gate of `artefact_type`.

    Raises:
        HTTPException: 404 for a type without an approval gate.
    """
    if artefact_type == ALL_TYPES:
        return _general_gate()
    gate = approval_separation.approval_gates().get(artefact_type)
    if gate is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That record type has no approval gate.")
    return gate


def _owner_filter(profile_id: uuid.UUID | None, project_id: uuid.UUID | None, subtype: str | None = None) -> Any:
    """The rows of one owner for one sub-type (`None`: the whole-type row)."""
    owner = (
        GovernanceApprovalPolicy.profile_id == profile_id if profile_id is not None
        else GovernanceApprovalPolicy.project_id == project_id
    )
    return and_(owner, GovernanceApprovalPolicy.subtype.is_(None) if subtype is None else GovernanceApprovalPolicy.subtype == subtype)


def _stored(
    db: Session, *, profile_id: uuid.UUID | None, project_id: uuid.UUID | None, artefact_type: str,
    subtype: str | None = None,
) -> PolicySpec | None:
    """The owner's policy for a type (and sub-type), or `None` when it has no row."""
    row = db.scalar(select(GovernanceApprovalPolicy).where(
        GovernanceApprovalPolicy.artefact_type == artefact_type, _owner_filter(profile_id, project_id, subtype),
    ))
    return None if row is None else _specs(db, [row])[row.id]


def _write(
    db: Session, *, profile_id: uuid.UUID | None, project_id: uuid.UUID | None, artefact_type: str,
    spec: PolicySpec | None, subtype: str | None = None,
) -> None:
    """Makes the owner's policy row for a type (and sub-type) hold exactly `spec` (`None` removes the row; flushed, not
    audited)."""
    policy = db.scalar(select(GovernanceApprovalPolicy).where(
        GovernanceApprovalPolicy.artefact_type == artefact_type, _owner_filter(profile_id, project_id, subtype),
    ))
    if spec is None:
        if policy is not None:
            db.delete(policy)
            db.flush()
        return
    if policy is None:
        policy = GovernanceApprovalPolicy(
            profile_id=profile_id, project_id=project_id, artefact_type=artefact_type, subtype=subtype,
        )
        db.add(policy)
    policy.only_approvers = spec.only
    policy.covers_change_requests = spec.change_requests
    db.flush()
    existing_roles = {
        (r.role_kind, r.role_key): r
        for r in db.scalars(select(GovernanceApprovalPolicyRole).where(GovernanceApprovalPolicyRole.policy_id == policy.id))
    }
    wanted_roles = {_key(r): r for r in spec.roles}
    for key, row in existing_roles.items():
        if key not in wanted_roles:
            db.delete(row)
    for key, role in wanted_roles.items():
        if key not in existing_roles:
            db.add(GovernanceApprovalPolicyRole(
                policy_id=policy.id, role_kind=role.kind, role_key=role.key,
                custom_role_id=uuid.UUID(role.key) if role.kind == core.KIND_CUSTOM else None,
            ))
    existing_groups = {
        _group_ref(g): g
        for g in db.scalars(select(GovernanceApprovalPolicyGroup).where(GovernanceApprovalPolicyGroup.policy_id == policy.id))
    }
    for ref, group in existing_groups.items():
        if ref not in spec.groups:
            db.delete(group)
    for ref in spec.groups:
        if ref not in existing_groups:
            db.add(GovernanceApprovalPolicyGroup(policy_id=policy.id, **{_GROUP_COLUMNS[ref.kind]: ref.id}))
    db.flush()


def _group_names(db: Session, refs: Sequence[GroupRef]) -> dict[GroupRef, str]:
    """The display name of each referenced group (a required group: the group or the name it defines)."""
    by_kind: dict[str, list[uuid.UUID]] = defaultdict(list)
    for ref in refs:
        by_kind[ref.kind].append(ref.id)
    names: dict[GroupRef, str] = {}
    if ids := by_kind.get(GROUP_ORG):
        for group_id, name in db.execute(  # query-order-ok: fills a dict keyed by group
            select(OrgGroup.id, OrgGroup.name).where(OrgGroup.id.in_(ids))
        ).tuples():
            names[GroupRef(GROUP_ORG, group_id)] = name
    if ids := by_kind.get(GROUP_PROJECT):
        for group_id, name in db.execute(  # query-order-ok: fills a dict keyed by group
            select(ProjectGroup.id, ProjectGroup.name).where(ProjectGroup.id.in_(ids))
        ).tuples():
            names[GroupRef(GROUP_PROJECT, group_id)] = name
    if ids := by_kind.get(GROUP_REQUIRED):
        for requirement_id, defined, existing in db.execute(  # query-order-ok: fills a dict keyed by group
            select(GovernanceRequiredGroup.id, GovernanceRequiredGroup.group_name, OrgGroup.name)
            .outerjoin(OrgGroup, OrgGroup.id == GovernanceRequiredGroup.org_group_id)
            .where(GovernanceRequiredGroup.id.in_(ids))
        ).tuples():
            names[GroupRef(GROUP_REQUIRED, requirement_id)] = str(defined or existing)
    return names


def group_name_map(db: Session, specs: Sequence[PolicySpec]) -> dict[GroupRef, str]:
    """The display names of every group the given policies name."""
    return _group_names(db, list({ref for spec in specs for ref in spec.groups}))


def _group_in_project(db: Session, project_id: uuid.UUID, ref: GroupRef) -> ApproverGroup | None:
    """The group a reference stands for in a project, or `None` when there is none there."""
    if ref.kind == GROUP_REQUIRED:
        required = db.get(GovernanceRequiredGroup, ref.id)
        if required is None:
            return None
        if required.org_group_id is not None:
            return _group_in_project(db, project_id, GroupRef(GROUP_ORG, required.org_group_id))
        mapped = db.scalar(select(ManagedProjectGroup.project_group_id).where(
            ManagedProjectGroup.project_id == project_id, ManagedProjectGroup.requirement_id == ref.id,
        ))
        return None if mapped is None else _group_in_project(db, project_id, GroupRef(GROUP_PROJECT, mapped))
    if ref.kind == GROUP_ORG:
        org_group = db.get(OrgGroup, ref.id)
        return None if org_group is None else ApproverGroup("org_group", org_group.id, org_group.name)
    group = db.get(ProjectGroup, ref.id)
    return None if group is None else ApproverGroup("project_group", group.id, group.name)


def _label_roles(db: Session, organization_id: uuid.UUID) -> dict[RoleKey, str]:
    return {_key(o.role): o.label for o in core.role_options(db, organization_id)}


def _values(db: Session, organization_id: uuid.UUID, spec: PolicySpec | None) -> dict[str, Any] | None:
    """A policy as the audit trail records it, by key and display name; `None` for no policy row."""
    if spec is None:
        return None
    labels = _label_roles(db, organization_id)
    names = _group_names(db, spec.groups)
    return {
        "roles": sorted(
            ({"role": f"{r.kind}:{r.key}", "name": labels.get(_key(r), r.key)} for r in spec.roles),
            key=lambda value: value["role"],
        ),
        "groups": sorted(
            ({"group": f"{g.kind}:{g.id}", "name": names.get(g, str(g.id))} for g in spec.groups),
            key=lambda value: value["group"],
        ),
        "only_these_may_approve": spec.only,
        "covers_change_requests": spec.change_requests,
    }


def _validated(
    db: Session, organization_id: uuid.UUID, spec: PolicySpec, *, profile_id: uuid.UUID | None,
    project_id: uuid.UUID | None,
) -> PolicySpec:
    """The policy to store: roles and groups without duplicates, each one the owner may name.

    Raises:
        HTTPException: 422 for a role the organisation cannot use, a group the owner cannot name, or a restriction that
            names nobody.
    """
    roles = tuple(core.validate_roles(db, organization_id, spec.roles))
    groups: list[GroupRef] = []
    for ref in spec.groups:
        allowed = False
        if ref.kind == GROUP_ORG:
            org_group = db.get(OrgGroup, ref.id)
            allowed = org_group is not None and org_group.organization_id == organization_id
        elif ref.kind == GROUP_PROJECT and project_id is not None:
            group = db.get(ProjectGroup, ref.id)
            allowed = group is not None and group.project_id == project_id
        elif ref.kind == GROUP_REQUIRED and profile_id is not None:
            required = db.get(GovernanceRequiredGroup, ref.id)
            allowed = required is not None and required.profile_id == profile_id
        if not allowed:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A group in the policy cannot be named here.")
        if ref not in groups:
            groups.append(ref)
    if spec.only and not roles and not groups:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Name at least one role or group, or nobody could approve this record type.",
        )
    ordered = tuple(sorted(groups, key=lambda g: (g.kind, str(g.id))))
    return PolicySpec(roles=roles, groups=ordered, only=spec.only, change_requests=spec.change_requests)


def _checked_subtype(
    db: Session, organization_id: uuid.UUID, artefact_type: str, subtype: str | None, *, project_id: uuid.UUID | None,
    keep: bool = False,
) -> str | None:
    """The sub-type to store: `None` for the whole type, else a name the owner's list offers.

    Args:
        db: Active session (read only).
        organization_id: The organisation.
        artefact_type: The record type.
        subtype: The requested sub-type name.
        project_id: The project whose own list applies, `None` for a profile (the organisation's list).
        keep: Whether to accept a name that is no longer offered (removing a row that names one).

    Raises:
        HTTPException: 422 for a blank name or one the type's list does not offer.
    """
    if subtype is None:
        return None
    if artefact_type == ALL_TYPES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The policy for every record type cannot be limited to a kind.")
    name = subtype.strip()
    if not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Name the kind of record the policy is limited to.")
    if not keep and name not in rule_fields.subtype_options(db, organization_id, artefact_type, project_id):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "That is not a kind of this record type that the policy can be limited to.",
        )
    return name


def set_profile_policy(
    db: Session, *, profile: GovernanceProfile, artefact_type: str, spec: PolicySpec, actor_id: uuid.UUID,
    subtype: str | None = None,
) -> None:
    """Sets a profile's approval policy for one record type, or for one sub-type of it.

    Args:
        db: Active session (not committed).
        profile: The profile.
        artefact_type: A registered type with an approval gate.
        spec: The policy; one that names nobody and restricts nothing removes the profile's policy for the type.
        actor_id: The acting user.
        subtype: The sub-type (a name in the organisation's list for the type) the policy is limited to, `None` for the
            whole type.

    Raises:
        HTTPException: 404 for a type without an approval gate; 422 as `_validated` and for a sub-type not offered.
    """
    _gate(artefact_type)
    valid = _validated(db, profile.organization_id, spec, profile_id=profile.id, project_id=None)
    after = None if valid.names_nobody and not valid.only else valid
    stored = _checked_subtype(
        db, profile.organization_id, artefact_type, subtype, project_id=None, keep=after is None,
    )
    before = _stored(db, profile_id=profile.id, project_id=None, artefact_type=artefact_type, subtype=stored)
    before_values = _values(db, profile.organization_id, before)
    _write(db, profile_id=profile.id, project_id=None, artefact_type=artefact_type, spec=after, subtype=stored)
    log_event(
        db, entity_type=PROFILE_AUDIT_ENTITY_TYPE, entity_id=profile.id, action="approval_updated", actor_id=actor_id,
        organization_id=profile.organization_id,
        detail=change_detail(
            before_values, _values(db, profile.organization_id, after), name=profile.name, artefact_type=artefact_type,
            **({} if stored is None else {"subtype": stored}),
        ),
    )


def set_project_policy(
    db: Session, *, project: Project, artefact_type: str, spec: PolicySpec | None, actor_id: uuid.UUID,
    subtype: str | None = None,
) -> None:
    """Sets a project's own approval policy for one record type, or for one sub-type of it.

    Args:
        db: Active session (not committed).
        project: The project.
        artefact_type: A registered type with an approval gate.
        spec: The policy; one that names nobody is a choice of no extra approvers that stops the nearest ancestor's
            policy applying; `None` removes the row so the project follows the nearest ancestor's.
        actor_id: The acting user.
        subtype: The sub-type (a name in the project's list for the type) the policy is limited to, `None` for the whole
            type.

    Raises:
        HTTPException: 404 for a type without an approval gate; 422 as `_validated` and for a sub-type not offered.
    """
    _gate(artefact_type)
    if spec is not None:
        project_definitions.require_may_define(db, project, APPROVAL_DEFINITION_KIND)
    valid = None if spec is None else _validated(db, project.organization_id, spec, profile_id=None, project_id=project.id)
    stored = _checked_subtype(
        db, project.organization_id, artefact_type, subtype, project_id=project.id, keep=valid is None,
    )
    before = _stored(db, profile_id=None, project_id=project.id, artefact_type=artefact_type, subtype=stored)
    before_values = _values(db, project.organization_id, before)
    _write(db, profile_id=None, project_id=project.id, artefact_type=artefact_type, spec=valid, subtype=stored)
    log_event(
        db, entity_type=PROJECT_AUDIT_ENTITY_TYPE, entity_id=project.id, action="updated", actor_id=actor_id,
        organization_id=project.organization_id, project_id=project.id,
        detail=change_detail(
            before_values, _values(db, project.organization_id, valid), artefact_type=artefact_type,
            **({} if stored is None else {"subtype": stored}),
        ),
    )


# --- reading -------------------------------------------------------------------------------------


#: One owner's rows of one record type by sub-type (`None`: the whole type), keyed by `(owner id, type)`.
_Rows = dict[tuple[uuid.UUID, str], dict[str | None, PolicySpec]]


def _pick(rows: _Rows, owner: uuid.UUID, artefact_type: str, subtype: str | None) -> PolicySpec | None:
    """The most specific row of one owner for a record of the type and `subtype`: its row for the sub-type, else its
    whole-type row, else its general row."""
    own = rows.get((owner, artefact_type)) or {}
    if subtype is not None and subtype in own:
        return own[subtype]
    if None in own:
        return own[None]
    return (rows.get((owner, ALL_TYPES)) or {}).get(None)


def profile_policy(db: Session, profile: GovernanceProfile) -> list[ProfileTypePolicy]:
    """The profile's general policy and its policy for every type with an approval gate that is in effect for its
    organisation.

    Returns:
        The general entry (`ALL_TYPES`) first, then one entry per type in type-name order: the whole-type
        policy (`None` when the profile sets none), the policies limited to one sub-type by name, and the sub-type names the organisation offers.
    """
    rows = list(db.scalars(  # query-order-ok: indexed by type; the result follows `approval_types`
        select(GovernanceApprovalPolicy).where(GovernanceApprovalPolicy.profile_id == profile.id)
    ))
    specs = _specs(db, rows)
    whole = {row.artefact_type: specs[row.id] for row in rows if row.subtype is None}
    limited: dict[str, list[tuple[str, PolicySpec]]] = defaultdict(list)
    for row in rows:
        if row.subtype is not None:
            limited[row.artefact_type].append((row.subtype, specs[row.id]))
    return [
        ProfileTypePolicy(
            gate=gate, policy=whole.get(gate.artefact_type),
            subtypes=tuple(sorted(limited.get(gate.artefact_type, ()), key=lambda entry: entry[0].casefold())),
            subtype_options=tuple(rule_fields.subtype_options(db, profile.organization_id, gate.artefact_type)),
        )
        for gate in [_general_gate(), *approval_types(db, profile.organization_id)]
    ]


def _project_rows(
    db: Session, profile_ids: Sequence[uuid.UUID], chain: Sequence[uuid.UUID], artefact_type: str | None,
) -> tuple[_Rows, _Rows]:
    """The policy rows of the applicable profiles and of the project chain, as `(owner id, type) -> {sub-type: policy}`
    (profiles first, projects second), read in a fixed number of statements."""
    owner_filters = []
    if profile_ids:
        owner_filters.append(GovernanceApprovalPolicy.profile_id.in_(profile_ids))
    if chain:
        owner_filters.append(GovernanceApprovalPolicy.project_id.in_(chain))
    if not owner_filters:
        return {}, {}
    query = select(GovernanceApprovalPolicy).where(or_(*owner_filters))
    if artefact_type is not None:
        query = query.where(GovernanceApprovalPolicy.artefact_type.in_([artefact_type, ALL_TYPES]))
    policies = list(db.scalars(query))  # query-order-ok: indexed into dicts by owner, type and sub-type
    specs = _specs(db, policies)
    by_profile: _Rows = defaultdict(dict)
    by_project: _Rows = defaultdict(dict)
    for p in policies:
        if p.profile_id is not None:
            by_profile[(p.profile_id, p.artefact_type)][p.subtype] = specs[p.id]
        if p.project_id is not None:
            by_project[(p.project_id, p.artefact_type)][p.subtype] = specs[p.id]
    return dict(by_profile), dict(by_project)


@dataclass(frozen=True)
class _Merged:
    """The policy rows that can apply to a project, read once, resolved per record type and sub-type.

    Attributes:
        project_id: The project.
        applied: The profiles that apply to it, in precedence order.
        by_profile: The applied profiles' rows.
        by_project: The rows of the project and its ancestors.
        owners: The projects whose rows may apply, the project first, then each ancestor to the nearest that sets a
            policy (`project_definitions.effective_chain`).
    """

    project_id: uuid.UUID
    applied: Sequence[Any]
    by_profile: _Rows
    by_project: _Rows
    owners: Sequence[uuid.UUID]

    def types(self) -> set[str]:
        """The record types some applicable row applies to; every type with a gate when a general row applies."""
        named = {t for _, t in self.by_profile} | {t for owner, t in self.by_project if owner in self.owners}
        return _known_types() if ALL_TYPES in named else named

    def specific(self, artefact_type: str) -> bool:
        """Whether an applicable profile or project of the chain gives the type a row of its own."""
        return any(t == artefact_type for _, t in self.by_profile) or any(
            t == artefact_type and owner in self.owners for owner, t in self.by_project
        )

    def subtypes(self, artefact_type: str) -> list[str]:
        """The sub-type names some applicable row of the type is limited to, in name order."""
        names = {s for (_, t), rows in self.by_profile.items() if t == artefact_type for s in rows if s is not None}
        names |= {
            s for (owner, t), rows in self.by_project.items()
            if t == artefact_type and owner in self.owners for s in rows if s is not None
        }
        return sorted(names, key=str.casefold)

    def sources(self, artefact_type: str, subtype: str | None) -> list[tuple[str, PolicySpec]]:
        """The policies that apply to a record of the type and sub-type: each applied profile's most specific row, then the
        project's own, else the nearest ancestor's (named `project` and `parent_project`)."""
        found: list[tuple[str, PolicySpec]] = []
        for profile in self.applied:
            spec = _pick(self.by_profile, profile.profile_id, artefact_type, subtype)
            if spec is not None:
                found.append((profile.name, spec))
        for owner in self.owners:
            spec = _pick(self.by_project, owner, artefact_type, subtype)
            if spec is not None:
                found.append(("project" if owner == self.project_id else "parent_project", spec))
                break
        return found

    def own(self, artefact_type: str, subtype: str | None) -> PolicySpec | None:
        """The project's own row for the type and exactly this sub-type (no fallback)."""
        return (self.by_project.get((self.project_id, artefact_type)) or {}).get(subtype)

    def ancestor(self, artefact_type: str, subtype: str | None) -> uuid.UUID | None:
        """The ancestor whose row applies to the type and sub-type, `None` when the project's own row or none does."""
        for owner in self.owners:
            if _pick(self.by_project, owner, artefact_type, subtype) is not None:
                return None if owner == self.project_id else owner
        return None


def _merge(db: Session, project_id: uuid.UUID, chain: Sequence[uuid.UUID], artefact_type: str | None) -> _Merged:
    """What can apply to the project: the applicable profiles' rows and the rows of the project chain. `chain` is the
    project's chain, nearest first, starting with the project itself."""
    applied = applicable_profiles(db, project_id)
    by_profile, by_project = _project_rows(db, [a.profile_id for a in applied], chain, artefact_type)
    return _Merged(
        project_id=project_id, applied=applied, by_profile=by_profile, by_project=by_project,
        owners=project_definitions.effective_chain(db, project_id, APPROVAL_DEFINITION_KIND),
    )


def _effective(db: Session, project_id: uuid.UUID, sources: Sequence[tuple[str, PolicySpec]]) -> EffectivePolicy:
    """The sources merged: a restriction's approvers alone when any source restricts, else everyone's together."""
    restricting = [(name, spec) for name, spec in sources if spec.only]
    only = bool(restricting)
    merged: dict[object, tuple[ApproverRole | None, ApproverGroup | None, list[str], list[bool]]] = {}
    for name, spec in sources:
        applies = spec.only or not only
        for role in spec.roles:
            entry = merged.setdefault(_key(role), (role, None, [], []))
            entry[2].append(name)
            entry[3].append(applies)
        for ref in spec.groups:
            group = _group_in_project(db, project_id, ref)
            if group is None:
                continue
            entry = merged.setdefault((group.kind, group.group_id), (None, group, [], []))
            entry[2].append(name)
            entry[3].append(applies)
    return EffectivePolicy(
        approvers=tuple(
            ApproverSource(role=role, group=group, sources=tuple(names), applies=any(flags))
            for role, group, names, flags in merged.values()
        ),
        only=only, restricted_by=tuple(name for name, _ in restricting),
        change_requests=any(spec.change_requests for _, spec in restricting),
    )


def resolve_policy(
    db: Session, project_id: uuid.UUID, artefact_type: str, subtype: str | None = None,
) -> ApprovalPolicy | None:
    """`PolicyResolver.resolve` for `GovernanceSeam.APPROVAL`: the project's approval policy for a type, or for one
    sub-type of it.

    Args:
        db: Active session (read only).
        project_id: The project.
        artefact_type: The registered record type.
        subtype: The record's sub-type name; each source's row for it applies, else its row for the whole type. `None`
            reads the whole-type rows only.

    Returns:
        The merged policy of the profiles that apply and of the project's own row (else the nearest ancestor's); `None`
        when it names nobody and restricts nothing, so the type's own approvers stand alone.
    """
    merged = _merge(db, project_id, get_project_chain_ids(db, project_id), artefact_type)
    return _effective(db, project_id, merged.sources(artefact_type, subtype)).policy()


def project_policy(db: Session, project: Project) -> list[ProjectTypePolicy]:
    """A project's general approval policy and its policy for every type with an approval gate that is in effect for its
    organisation.

    Args:
        db: Active session (read only).
        project: The project.

    Returns:
        The general entry (`ALL_TYPES`) first, then one entry per type in type-name order, with the project's own
        policy, the ancestor whose row applies, every approver with its sources and whether a restriction leaves
        nobody able to approve, and one entry per sub-type some applicable policy is limited to.
    """
    merged = _merge(db, project.id, get_project_chain_ids(db, project.id), None)
    names = project_names(db, [o for o in merged.owners if o != project.id])
    out = []
    for gate in [_general_gate(), *approval_types(db, project.organization_id)]:
        artefact_type = gate.artefact_type
        options = rule_fields.subtype_options(db, project.organization_id, artefact_type, project.id)
        effective = _effective(db, project.id, merged.sources(artefact_type, None))
        policy = effective.policy()
        owner = merged.ancestor(artefact_type, None)
        limited = []
        for subtype in merged.subtypes(artefact_type):
            sub_effective = _effective(db, project.id, merged.sources(artefact_type, subtype))
            sub_policy = sub_effective.policy()
            sub_owner = merged.ancestor(artefact_type, subtype)
            limited.append(ProjectSubtypePolicy(
                subtype=subtype, own=merged.own(artefact_type, subtype),
                inherited_from=None if sub_owner is None else names.get(sub_owner), effective=sub_effective,
                no_approver=sub_effective.only and sub_policy is not None and not core.has_any_approver(db, project, sub_policy),
                available=subtype in options,
            ))
        out.append(ProjectTypePolicy(
            gate=gate, own=merged.own(artefact_type, None),
            inherited_from=None if owner is None else names.get(owner),
            effective=effective,
            no_approver=effective.only and policy is not None and not core.has_any_approver(db, project, policy),
            subtypes=tuple(limited), subtype_options=tuple(options), specific=merged.specific(artefact_type),
        ))
    return out


def restrictions_without_approver(
    db: Session, project: Project,
) -> list[tuple[approval_separation.ApprovalGate, str | None, list[str]]]:
    """The restricted record types, or sub-types of one, nobody in the project may approve, each with the names its
    restriction gives.

    Args:
        db: Active session (read only).
        project: The project.

    Returns:
        `(gate, sub-type or None, approver names)` in type order, the whole type before its sub-types.
    """
    merged = _merge(db, project.id, get_project_chain_ids(db, project.id), None)
    restricted = merged.types()
    if not restricted:
        return []
    out: list[tuple[approval_separation.ApprovalGate, str | None, list[str]]] = []
    for gate in approval_types(db, project.organization_id):
        if gate.artefact_type not in restricted:
            continue
        for subtype in [None, *merged.subtypes(gate.artefact_type)]:
            effective = _effective(db, project.id, merged.sources(gate.artefact_type, subtype))
            policy = effective.policy()
            if effective.only and policy is not None and not core.has_any_approver(db, project, policy):
                out.append((gate, subtype, core.approver_names(db, project.organization_id, policy)))
    return out


def project_names(db: Session, project_ids: Sequence[uuid.UUID]) -> Mapping[uuid.UUID, str]:
    """The names of the given projects in one read."""
    if not project_ids:
        return {}
    return dict(db.execute(select(Project.id, Project.name).where(Project.id.in_(project_ids))).tuples().all())


@dataclass(frozen=True)
class GroupOption:
    """A group a policy may name.

    Attributes:
        ref: The reference to store.
        name: The group's name.
        member_count: Its effective members, `None` for a group a profile defines (its members differ by project).
    """

    ref: GroupRef
    name: str
    member_count: int | None


def group_options(
    db: Session, organization_id: uuid.UUID, *, profile_id: uuid.UUID | None = None, project_id: uuid.UUID | None = None,
) -> list[GroupOption]:
    """The groups a policy of the owner may name: the organisation's groups, then a profile's required groups or a
    project's own groups.

    Args:
        db: Active session (read only).
        organization_id: The organisation.
        profile_id: The owning profile.
        project_id: The owning project.
    """
    options = [
        GroupOption(GroupRef(GROUP_ORG, group.id), group.name, len(rbac.effective_org_group_member_ids(db, group.id)))
        for group in db.scalars(
            select(OrgGroup).where(OrgGroup.organization_id == organization_id).order_by(func.lower(OrgGroup.name))
        )
    ]
    if profile_id is not None:
        rows = list(db.scalars(  # query-order-ok: sorted by name below
            select(GovernanceRequiredGroup).where(GovernanceRequiredGroup.profile_id == profile_id)
        ))
        names = _group_names(db, [GroupRef(GROUP_REQUIRED, row.id) for row in rows])
        for row in sorted(rows, key=lambda r: (names.get(GroupRef(GROUP_REQUIRED, r.id), "").casefold(), str(r.id))):
            ref = GroupRef(GROUP_REQUIRED, row.id)
            count = None if row.org_group_id is None else len(rbac.effective_org_group_member_ids(db, row.org_group_id))
            options.append(GroupOption(ref, names.get(ref, ""), count))
    if project_id is not None:
        options.extend(
            GroupOption(
                GroupRef(GROUP_PROJECT, group.id), group.name, len(rbac.effective_project_group_member_ids(db, group.id)),
            )
            for group in db.scalars(
                select(ProjectGroup).where(ProjectGroup.project_id == project_id).order_by(func.lower(ProjectGroup.name))
            )
        )
    return options


# --- who a restriction admits, for changes made with a token --------------------------------------


#: `(owner kind, owner id, type, sub-type or None)`.
_RestrictionKey = tuple[str, uuid.UUID, str, str | None]

#: `key -> (approvers named, change requests covered)` of every restriction in force.
_Restrictions = dict[_RestrictionKey, tuple[frozenset[str], bool]]


def _named(roles: Sequence[ApproverRole], groups: Sequence[Any]) -> frozenset[str]:
    return frozenset({f"{r.kind}:{r.key}" for r in roles} | {f"{g.kind}:{g.group_id if hasattr(g, 'group_id') else g.id}" for g in groups})


def _restriction_of(
    db: Session, key: _RestrictionKey, merges: dict[uuid.UUID, _Merged],
) -> tuple[frozenset[str], bool] | None:
    """What `key` restricts now: the approvers its owner's most specific row names and whether change requests are covered,
    `None` when the owner does not restrict the type (or sub-type) at all. A project's answer is its merged policy."""
    kind, owner, artefact_type, subtype = key
    if kind == "profile":
        rows, _ = _project_rows(db, [owner], [], artefact_type)
        spec = _pick(rows, owner, artefact_type, subtype)
        if spec is None or not spec.only:
            return None
        return _named(spec.roles, spec.groups), spec.change_requests
    if owner not in merges:
        merges[owner] = _merge(db, owner, get_project_chain_ids(db, owner), None)
    effective = _effective(db, owner, merges[owner].sources(artefact_type, subtype))
    if not effective.only:
        return None
    applying = [a for a in effective.approvers if a.applies]
    return (
        _named([a.role for a in applying if a.role is not None], [a.group for a in applying if a.group is not None]),
        effective.change_requests,
    )


def _restrictions(db: Session, organization_id: uuid.UUID) -> _Restrictions:
    """Every restriction of the organisation: each profile's own, and what each project's merged policy restricts, for
    the whole type and for each sub-type some row names."""
    keys: set[_RestrictionKey] = set()
    for profile_id, artefact_type, subtype in db.execute(
        select(GovernanceApprovalPolicy.profile_id, GovernanceApprovalPolicy.artefact_type, GovernanceApprovalPolicy.subtype)
        .join(GovernanceProfile, GovernanceProfile.id == GovernanceApprovalPolicy.profile_id)
        .where(GovernanceApprovalPolicy.only_approvers.is_(True), GovernanceProfile.organization_id == organization_id)
        .order_by(GovernanceApprovalPolicy.id)
    ).tuples():
        if profile_id is not None:
            # A general restriction binds every type, so a type row that replaces it is judged as a change to that type.
            covered = _known_types() if artefact_type == ALL_TYPES else {artefact_type}
            keys.update(("profile", profile_id, t, subtype) for t in covered)
    merges: dict[uuid.UUID, _Merged] = {}
    for project_id in db.scalars(
        select(Project.id).where(Project.organization_id == organization_id).order_by(Project.id)
    ):
        merges[project_id] = merged = _merge(db, project_id, get_project_chain_ids(db, project_id), None)
        for artefact_type in merged.types():
            keys.update(("project", project_id, artefact_type, subtype) for subtype in [None, *merged.subtypes(artefact_type)])
    found: _Restrictions = {}
    for key in keys:
        current = _restriction_of(db, key, merges)
        if current is not None:
            found[key] = current
    return found


def _loosened(db: Session, before: _Restrictions) -> bool:
    """Whether a restriction is gone, names someone it did not, or stops covering change requests (a sub-type's restriction
    is judged as it now resolves, so removing its row while the whole type restricts as much is not a loosening)."""
    merges: dict[uuid.UUID, _Merged] = {}
    for key, (named, covered) in before.items():
        now = _restriction_of(db, key, merges)
        if now is None or now[0] - named or (covered and not now[1]):
            return True
    return False


@contextmanager
def loosening_guard(db: Session, organization_id: uuid.UUID, *, by_token: bool) -> Iterator[None]:
    """Runs a governance change and refuses it, when made with a personal access token, if it loosens a restriction on
    who may approve. Tightening is not refused. Does nothing for a signed-in person.

    Args:
        db: Active session (flushed, not committed; a refusal leaves the caller's transaction to be abandoned).
        organization_id: The organisation.
        by_token: Whether the request used a personal access token (the MCP server does).

    Raises:
        HTTPException: 403 on leaving the block.
    """
    if not by_token:
        yield
        return
    db.flush()
    before = _restrictions(db, organization_id)
    yield
    db.flush()
    if before and _loosened(db, before):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This change would let more people approve a record type that only named approvers may approve, which a "
            "personal access token cannot do. Sign in to make it.",
        )


# --- groups a policy names -----------------------------------------------------------------------


def _owner_names(db: Session, column: Any, group_id: uuid.UUID) -> list[str]:
    """The profiles and projects whose approval policy names the group, as phrases."""
    rows = db.execute(
        select(GovernanceProfile.name, Project.name)
        .select_from(GovernanceApprovalPolicyGroup)
        .join(GovernanceApprovalPolicy, GovernanceApprovalPolicy.id == GovernanceApprovalPolicyGroup.policy_id)
        .outerjoin(GovernanceProfile, GovernanceProfile.id == GovernanceApprovalPolicy.profile_id)
        .outerjoin(Project, Project.id == GovernanceApprovalPolicy.project_id)
        .where(column == group_id)
    ).tuples()
    return sorted({f"the {profile} profile" if profile else f"the project {project}" for profile, project in rows})


def _block(owners: Sequence[str]) -> str | None:
    if not owners:
        return None
    return f"This group is named as an approver by {', '.join(owners)}. Remove it from the approval policy first."


def org_group_block_message(db: Session, org_group_id: uuid.UUID) -> str | None:
    """`ModuleDefinition.validate_org_group_deletion`: why a group named by an approval policy cannot be deleted."""
    return _block(_owner_names(db, GovernanceApprovalPolicyGroup.org_group_id, org_group_id))


def project_group_block_message(db: Session, project_group_id: uuid.UUID) -> str | None:
    """`ModuleDefinition.validate_project_group_deletion`: why a group named by an approval policy cannot be deleted."""
    return _block(_owner_names(db, GovernanceApprovalPolicyGroup.project_group_id, project_group_id))


def subtype_in_use_message(
    db: Session, artefact_type: str, organization_id: uuid.UUID, project_id: uuid.UUID | None, name: str,
) -> str | None:
    """`ModuleDefinition.validate_subtype_removal`: why a kind of record a policy names cannot be renamed or removed.

    Args:
        db: Active session (read only).
        artefact_type: The record type the kind belongs to.
        organization_id: The organisation.
        project_id: The project whose own list changes: its own policy and its nested projects' policies are checked.
            `None` for the organisation's list: every profile's and every project's policy of the organisation.
        name: The kind of record.

    Returns:
        The reason, naming the profiles and projects whose policy names the kind, or `None` when none does.
    """
    query = (
        select(GovernanceProfile.name, Project.name)
        .select_from(GovernanceApprovalPolicy)
        .outerjoin(GovernanceProfile, GovernanceProfile.id == GovernanceApprovalPolicy.profile_id)
        .outerjoin(Project, Project.id == GovernanceApprovalPolicy.project_id)
        .where(GovernanceApprovalPolicy.artefact_type == artefact_type, GovernanceApprovalPolicy.subtype == name)
    )
    if project_id is None:
        query = query.where(or_(GovernanceProfile.organization_id == organization_id, Project.organization_id == organization_id))
    else:
        query = query.where(GovernanceApprovalPolicy.project_id.in_({project_id, *get_descendant_project_ids(db, project_id)}))
    owners = sorted({f"the {profile} profile" if profile else f"the project {project}" for profile, project in db.execute(query).tuples()})
    if not owners:
        return None
    return (
        f"The approval policy of {', '.join(owners)} names this kind of record, so it cannot be renamed or removed. "
        "Remove that approval policy first."
    )


def types_naming_required_group(db: Session, required_group_id: uuid.UUID) -> list[str]:
    """The labels of the record types whose approval policy names a profile's required group."""
    types = db.scalars(
        select(GovernanceApprovalPolicy.artefact_type)
        .join(GovernanceApprovalPolicyGroup, GovernanceApprovalPolicyGroup.policy_id == GovernanceApprovalPolicy.id)
        .where(GovernanceApprovalPolicyGroup.required_group_id == required_group_id)
    )
    return sorted(registry.get_artefact_type_label(t) for t in types)


# --- the profile contributor ---------------------------------------------------------------------


def count_rows(db: Session, profile_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
    """`ProfileContributor.count_rows`: per profile, the record types it has an approval policy for."""
    return {
        profile_id: count
        for profile_id, count in db.execute(
            select(GovernanceApprovalPolicy.profile_id, func.count())
            .where(GovernanceApprovalPolicy.profile_id.in_(profile_ids))
            .group_by(GovernanceApprovalPolicy.profile_id)
        ).tuples()
        if profile_id is not None
    }


def _export_role(role: ApproverRole, custom_names: Mapping[str, str]) -> dict[str, str] | None:
    """A role as a bundle entry: a custom role by name, any other by key; `None` for a custom role that is gone."""
    if role.kind != core.KIND_CUSTOM:
        return {"kind": role.kind, "key": role.key}
    name = custom_names.get(role.key)
    return None if name is None else {"kind": role.kind, "name": name}


def _export_group(db: Session, ref: GroupRef) -> dict[str, str] | None:
    """A group as a bundle entry, by name. A required group is named by what it requires."""
    if ref.kind == GROUP_REQUIRED:
        required = db.get(GovernanceRequiredGroup, ref.id)
        if required is None:
            return None
        if required.group_name is not None:
            return {"kind": ref.kind, "group_name": required.group_name}
        org_group = db.get(OrgGroup, required.org_group_id)
        return None if org_group is None else {"kind": ref.kind, "org_group": org_group.name}
    names = _group_names(db, [ref])
    return None if ref not in names else {"kind": ref.kind, "name": names[ref]}


def _custom_names(db: Session, organization_id: uuid.UUID) -> dict[str, str]:
    return {
        str(role_id): name
        for role_id, name in db.execute(
            select(CustomRoleDefinition.id, CustomRoleDefinition.name).where(CustomRoleDefinition.organization_id == organization_id)
        ).tuples()
    }


def _export(
    db: Session, organization_id: uuid.UUID, policies: Sequence[GovernanceApprovalPolicy],
) -> list[dict[str, Any]]:
    specs = _specs(db, policies)
    names = _custom_names(db, organization_id)
    entries = []
    for policy in sorted(policies, key=lambda p: (p.artefact_type, p.subtype or "")):
        spec = specs[policy.id]
        entries.append({
            "artefact_type": policy.artefact_type,
            "subtype": policy.subtype,
            "roles": [e for r in spec.roles if (e := _export_role(r, names)) is not None],
            "groups": sorted(
                (e for g in spec.groups if (e := _export_group(db, g)) is not None), key=lambda e: sorted(e.items()),
            ),
            "only_these_may_approve": spec.only,
            "covers_change_requests": spec.change_requests,
        })
    return entries


def export_rows(db: Session, profile_id: uuid.UUID) -> list[dict[str, Any]]:
    """`ProfileContributor.export_rows`: one `approval` entry per type (and sub-type) the profile has a policy for,
    ordered by type then sub-type."""
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None:
        return []
    policies = list(db.scalars(  # query-order-ok: `_export` sorts by type and sub-type
        select(GovernanceApprovalPolicy).where(GovernanceApprovalPolicy.profile_id == profile_id)
    ))
    return [{"kind": KIND_APPROVAL, **entry} for entry in _export(db, profile.organization_id, policies)]


def _import_roles(
    db: Session, organization_id: uuid.UUID, entries: Sequence[Mapping[str, Any]], warn: Callable[[str], None], what: str,
) -> list[ApproverRole]:
    """The bundle's roles resolved in the organisation (a custom role by name). A role the organisation cannot use is
    reported through `warn` and left out."""
    by_name = {name: role_id for role_id, name in _custom_names(db, organization_id).items()}
    offered = {(o.role.kind, o.role.key) for o in core.role_options(db, organization_id)}
    roles: list[ApproverRole] = []
    for entry in entries:
        kind = str(entry.get("kind", ""))
        key = by_name.get(str(entry.get("name", ""))) if kind == core.KIND_CUSTOM else str(entry.get("key", ""))
        role = None if key is None else make_role(kind, key)
        if role is None or _key(role) not in offered:
            warn(f"A role named in the approval policy for {what} is not available in this organisation and was left out.")
        elif role not in roles:
            roles.append(role)
    return roles


def _import_group(
    db: Session, organization_id: uuid.UUID, entry: Mapping[str, Any], *, profile_id: uuid.UUID | None,
    project_id: uuid.UUID | None,
) -> GroupRef | None:
    """The group a bundle entry names, found by name where the policy's owner may name it."""
    kind = str(entry.get("kind", ""))
    ref_kind: GroupKind
    if kind == GROUP_ORG:
        ref_kind = GROUP_ORG
        found = db.scalar(select(OrgGroup.id).where(
            OrgGroup.organization_id == organization_id, OrgGroup.name == str(entry.get("name", "")),
        ))
    elif kind == GROUP_PROJECT and project_id is not None:
        ref_kind = GROUP_PROJECT
        found = db.scalar(select(ProjectGroup.id).where(
            ProjectGroup.project_id == project_id, ProjectGroup.name == str(entry.get("name", "")),
        ))
    elif kind == GROUP_REQUIRED and profile_id is not None:
        ref_kind = GROUP_REQUIRED
        query = select(GovernanceRequiredGroup.id).where(GovernanceRequiredGroup.profile_id == profile_id)
        if entry.get("group_name") is not None:
            query = query.where(GovernanceRequiredGroup.group_name == str(entry["group_name"]))
        else:
            query = query.join(OrgGroup, OrgGroup.id == GovernanceRequiredGroup.org_group_id).where(
                OrgGroup.name == str(entry.get("org_group", "")),
            )
        found = db.scalar(query)
    else:
        return None
    return None if found is None else GroupRef(ref_kind, found)


#: Marks an entry whose sub-type is not offered, which is reported and skipped.
_SKIP: Final = object()


def _what(label: str, entry: Mapping[str, Any]) -> str:
    """How a warning names an entry: the type, and the kind of record when the entry is limited to one."""
    subtype = entry.get("subtype")
    return label if not subtype else f"{label} ({subtype})"


def _import_subtype(
    db: Session, organization_id: uuid.UUID, artefact_type: str, entry: Mapping[str, Any], warn: Callable[[str], None],
    what: str, *, project_id: uuid.UUID | None, check: bool = True,
) -> str | None | object:
    """The sub-type a bundle entry is limited to: `None` for the whole type, the name when the owner's list offers it,
    else `_SKIP` after a warning (a name that is not offered would match no record). `check=False` accepts any name (a
    profile's entry, whose organisation list may be imported after it)."""
    subtype = entry.get("subtype")
    if subtype is None or subtype == "":
        return None
    name = str(subtype)
    if check and name not in rule_fields.subtype_options(db, organization_id, artefact_type, project_id):
        warn(f"The approval policy for {what} was not imported: that kind of record is not in this list.")
        return _SKIP
    return name


def _import_spec(
    db: Session, organization_id: uuid.UUID, entry: Mapping[str, Any], warn: Callable[[str], None], what: str, *,
    profile_id: uuid.UUID | None, project_id: uuid.UUID | None,
) -> PolicySpec | None:
    """The policy a bundle entry holds, or `None` when it named approvers, restricts nothing and none can be resolved.
    A restriction is kept even when nothing resolves, so an import never loosens it."""
    named_roles = entry.get("roles") or []
    named_groups = entry.get("groups") or []
    roles = _import_roles(db, organization_id, named_roles, warn, what)
    groups: list[GroupRef] = []
    for group in named_groups:
        ref = _import_group(db, organization_id, group, profile_id=profile_id, project_id=project_id)
        if ref is None:
            warn(f"A group named in the approval policy for {what} was not found and was left out.")
        elif ref not in groups:
            groups.append(ref)
    only = bool(entry.get("only_these_may_approve", False))
    if only and not roles and not groups:
        warn(f"The approval policy for {what} allows only its approvers and none was found: nobody can approve until one is named.")
    if not only and not roles and not groups and (named_roles or named_groups):
        return None
    return PolicySpec(
        roles=tuple(roles), groups=tuple(groups), only=only,
        change_requests=bool(entry.get("covers_change_requests", True)),
    )


def import_rows(db: Session, profile_id: uuid.UUID, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.import_rows`: writes the bundle's `approval` entries into the profile. A type that is not
    registered, a role the organisation cannot use and an unknown entry are reported through `warn` and skipped."""
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None:
        return
    gates = approval_separation.approval_gates()
    for entry in rows:
        if entry.get("kind") != KIND_APPROVAL:
            warn("An approval policy entry of an unknown kind was not imported.")
            continue
        artefact_type = str(entry.get("artefact_type", ""))
        if artefact_type not in gates and artefact_type != ALL_TYPES:
            warn(f"The approval policy for {artefact_type or 'an unnamed type'} was not imported: the type has no approval gate here.")
            continue
        what = _what(registry.get_artefact_type_label(artefact_type), entry)
        subtype = _import_subtype(
            db, profile.organization_id, artefact_type, entry, warn, what, project_id=None, check=False,
        )
        if subtype is _SKIP:
            continue
        spec = _import_spec(db, profile.organization_id, entry, warn, what, profile_id=profile_id, project_id=None)
        if spec is not None and (spec.only or not spec.names_nobody):
            _write(
                db, profile_id=profile_id, project_id=None, artefact_type=artefact_type, spec=spec,
                subtype=subtype if isinstance(subtype, str) else None,
            )


# --- a project's own rows in its bundle ----------------------------------------------------------


def export_project_rows(db: Session, project: Project) -> list[dict[str, Any]]:
    """The project's own policy rows as bundle entries, ordered by type then sub-type (an entry with no roles is a kept
    choice)."""
    policies = list(db.scalars(  # query-order-ok: `_export` sorts by type and sub-type
        select(GovernanceApprovalPolicy).where(GovernanceApprovalPolicy.project_id == project.id)
    ))
    return _export(db, project.organization_id, policies)


def import_project_rows(
    db: Session, project: Project, rows: Sequence[dict[str, Any]], warn: Callable[[str], None], *, limited: bool = False,
) -> None:
    """Writes the bundle's entries as the project's own rows. A type with no approval gate here, a kind of record the
    project's list lacks and a role the organisation cannot use are reported through `warn` and left out.

    Args:
        db: Active session (not committed).
        project: The project.
        rows: The bundle's entries.
        warn: Receives each warning.
        limited: `False` imports the whole-type entries; `True` imports the entries limited to one kind of record, which
            the caller runs after every module has imported the project's own lists of kinds.
    """
    gates = approval_separation.approval_gates()
    for entry in rows:
        if bool(entry.get("subtype")) != limited:
            continue
        artefact_type = str(entry.get("artefact_type", ""))
        if artefact_type not in gates and artefact_type != ALL_TYPES:
            warn(f"The approval policy for {artefact_type or 'an unnamed type'} was not imported: the type has no approval gate here.")
            continue
        what = _what(registry.get_artefact_type_label(artefact_type), entry)
        subtype = _import_subtype(db, project.organization_id, artefact_type, entry, warn, what, project_id=project.id)
        if subtype is _SKIP:
            continue
        spec = _import_spec(db, project.organization_id, entry, warn, what, profile_id=None, project_id=project.id)
        if spec is not None:
            _write(
                db, profile_id=None, project_id=project.id, artefact_type=artefact_type, spec=spec,
                subtype=subtype if isinstance(subtype, str) else None,
            )


def import_project(db: Session, project: Project, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.import_project`: writes the whole-type entries and then those limited to one kind of record, for
    a project whose lists of kinds already exist (a policy file import), where a bundle import runs the two passes apart."""
    import_project_rows(db, project, rows, warn)
    import_project_rows(db, project, rows, warn, limited=True)


def row_key(row: Mapping[str, Any]) -> str:
    """`ProfileContributor.row_key`: an approval policy row is identified by its record type and, when limited to one kind
    of record, that kind."""
    subtype = row.get("subtype")
    return str(row.get("artefact_type", "")) if not subtype else f"{row.get('artefact_type', '')}/{subtype}"


def export_project(db: Session, project: Project) -> list[dict[str, Any]]:
    """`ProfileContributor.export_project`: the project's own rows in the profile row shape."""
    return [{"kind": KIND_APPROVAL, **entry} for entry in export_project_rows(db, project)]


def remove_rows(db: Session, profile_id: uuid.UUID, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.remove_rows`: removes the profile's approval policy for each given type (and kind of record)
    through `set_profile_policy`, so each removal is audited as on the screen. A type that can no longer be set is
    reported through `warn` and kept."""
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None:
        return
    actor_id = removal_actor_id()
    for entry in rows:
        artefact_type = str(entry.get("artefact_type", ""))
        try:
            set_profile_policy(
                db, profile=profile, artefact_type=artefact_type, spec=PolicySpec(), actor_id=actor_id,
                subtype=entry.get("subtype") or None,
            )
        except HTTPException as error:
            warn(f"The approval policy for {row_key(entry) or 'an unnamed type'} was not removed: {error.detail}")


def remove_project(db: Session, project: Project, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.remove_project`: removes the project's own approval policy for each given type (and kind of
    record) through `set_project_policy`, so the project follows its nearest ancestor again for it; a type that cannot be
    removed is reported through `warn`."""
    actor_id = removal_actor_id()
    for entry in rows:
        artefact_type = str(entry.get("artefact_type", ""))
        try:
            set_project_policy(
                db, project=project, artefact_type=artefact_type, spec=None, actor_id=actor_id,
                subtype=entry.get("subtype") or None,
            )
        except HTTPException as error:
            warn(f"The approval policy for {row_key(entry) or 'an unnamed type'} was not removed: {error.detail}")
