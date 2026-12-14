"""
Module: services.approval_policy

The one check every approval path calls to decide whether a person may approve a record of a governed type, and the
vocabulary of roles an approval policy can name.

Responsibilities:
- Answer "may this person approve this record type here" (`may_approve`, `require_approver`): under a policy that says
  only its approvers may, whether the person is one of them; otherwise the type's own default check (computed by the
  caller), then the `approve_baseline` permission atom of the type, then the roles and groups a policy adds.
- Decide whether a person holds a role a policy names (`holds_role`) or belongs to a group it names (`holds_group`),
  each by effective membership.
- Answer what a restriction means for a project: its approvers' names (`approver_names`), whether anybody can approve
  (`has_any_approver`), and the second check a change request needs (`require_change_request_approver`).
- Describe and validate the roles a policy may name (`role_options`, `validate_roles`).

Design decisions:
- The seam lives in core and the type's current behaviour is its default: with no policy and no atom the answer is the
  default the caller passed, so a project with Governance off, or with nothing configured, keeps it. The policy arrives
  through the registered `GovernanceSeam.APPROVAL` resolver, so no core file imports a module.
- A restricted type (`ApprovalPolicy.only`) ignores the default, the permission atom and every other route to approval.
  The approval separation rule, the AI-approval gate for the MCP channel and the record lock stay at their call sites and
  apply either way.
- The server administrator role never admits anyone: it gives no access to data within an organisation (I-M-05).
- A role is held, not composed: naming a module role admits the people who were given it, not every organisation or
  project administrator that composes with it elsewhere (`rbac.user_holds_module_role`).
- The `approve_baseline` atom of a type is consulted for every governed type; of the fixed roles only project managers
  hold it.
- A record's sub-type (`subtype`) selects the policy row for that kind of record (the governance resolver falls back to the
  whole-type row), and also scopes the permission atom. A check with no record in hand (a stage move, a project screen)
  passes none and reads the whole-type row.
- A role of a module that is off for the project, or no longer registered, admits nobody; the policy row is kept.
- A record owned by an organisation (no project) has no project policy; only the default and the atom apply.
- A policy names no individual people: it holds roles and groups, so approval does not rest on one account.

Dependencies: `services.governance_seams` (the registered resolver), `services.rbac` (roles, groups and permissions),
`services.permissions` (atom encoding), `modules.registry` (module roles and availability).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final, Literal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.custom_role import CustomRoleDefinition
from app.models.enums import PermissionLevel, ProjectRole
from app.models.organization import OrgGroup
from app.models.project import Project, ProjectGroup
from app.models.user import User
from app.modules import registry
from app.modules.seams import ApprovalPolicy, ApproverGroup, ApproverRole, GovernanceSeam
from app.services import governance_seams, rbac
from app.services.permissions import encode_permission

KIND_PROJECT: Final = "project"
KIND_MODULE: Final = "module"
KIND_CUSTOM: Final = "custom"

PROJECT_ROLE_LABELS: dict[ProjectRole, str] = {
    ProjectRole.PROJECT_MANAGER: "Project Manager",
    ProjectRole.PROJECT_ADMINISTRATOR: "Project Administrator",
    ProjectRole.STAKEHOLDER: "Stakeholder",
    ProjectRole.MEMBER: "Member",
}

_ROLE_SCOPES = ("org", "project")

GROUP_ORG: Final = "org_group"
GROUP_PROJECT: Final = "project_group"

#: Record types whose approved records a change request can change, by the type of the request.
CHANGE_REQUEST_TARGETS: Final = {"change_request": "requirement"}


@dataclass(frozen=True)
class RoleOption:
    """A role a policy may name, for a role picker.

    Attributes:
        role: The role reference to store.
        label: Formal display name (a module role is prefixed with its module's name).
        scope: `project` when the role is granted within a project, `org` when it is granted for the organisation.
    """

    role: ApproverRole
    label: str
    scope: Literal["org", "project"]


def scope_of(value: str) -> Literal["org", "project"] | None:
    """`value` as a role scope a policy can use (`org` or `project`), or `None` for a module-owned entity scope."""
    if value == "org":
        return "org"
    if value == "project":
        return "project"
    return None


def module_role_key(module_key: str, role_key: str) -> str:
    """The `key` of an `ApproverRole` of kind `module`: `<module key>:<role key>`."""
    return f"{module_key}:{role_key}"


def holds_role(
    db: Session, user: User, role: ApproverRole, *, organization_id: uuid.UUID, project_id: uuid.UUID,
) -> bool:
    """Whether `user` holds `role` in the project, directly or through a group.

    Args:
        db: Active session (read only).
        user: The person.
        role: The role a policy names.
        organization_id: The project's organisation.
        project_id: The project.

    Returns:
        `True` when the person holds the role; `False` for a role that is unknown, belongs to a module that is off for
        the project, or belongs to another organisation.
    """
    if role.kind == KIND_PROJECT:
        try:
            wanted = ProjectRole(role.key)
        except ValueError:
            return False
        return wanted in rbac.get_effective_project_roles(db, user.id, project_id)
    if role.kind == KIND_MODULE:
        module_key, _, role_key = role.key.partition(":")
        return registry.is_module_enabled_for_project(db, project_id, module_key) and rbac.user_holds_module_role(
            db, user.id, module_key, role_key, organization_id=organization_id, project_id=project_id,
        )
    if role.kind == KIND_CUSTOM:
        try:
            role_id = uuid.UUID(role.key)
        except ValueError:
            return False
        return role_id in rbac.held_custom_role_ids(db, user.id, organization_id=organization_id, project_id=project_id)
    return False


def holds_group(db: Session, user: User, group: ApproverGroup, *, organization_id: uuid.UUID) -> bool:
    """Whether `user` is an effective member of a group a policy names (nested groups count).

    Args:
        db: Active session (read only).
        user: The person.
        group: The group.
        organization_id: The project's organisation; a group of another organisation admits nobody.

    Returns:
        `True` when the person belongs to the group.
    """
    if group.kind == GROUP_ORG:
        found = db.get(OrgGroup, group.group_id)
        if found is None or found.organization_id != organization_id:
            return False
        return user.id in rbac.effective_org_group_member_ids(db, group.group_id)
    project_organization = db.scalar(
        select(Project.organization_id).join(ProjectGroup, ProjectGroup.project_id == Project.id)
        .where(ProjectGroup.id == group.group_id)
    )
    if project_organization != organization_id:
        return False
    return user.id in rbac.effective_project_group_member_ids(db, group.group_id)


def project_policy(
    db: Session, project_id: uuid.UUID, artefact_type: str, subtype: str | None = None,
) -> ApprovalPolicy | None:
    """The project's approval policy for a record type, or for one sub-type of it (`None` when Governance is off or
    nothing is set)."""
    policy = governance_seams.resolve_policy(db, project_id, GovernanceSeam.APPROVAL, artefact_type, subtype)
    return policy if isinstance(policy, ApprovalPolicy) else None


def restriction(
    db: Session, project_id: uuid.UUID, artefact_type: str, subtype: str | None = None,
) -> ApprovalPolicy | None:
    """The project's policy for a record type (or one sub-type) when only its approvers may approve it, else `None`."""
    policy = project_policy(db, project_id, artefact_type, subtype)
    return policy if policy is not None and policy.only else None


def admits(
    db: Session, user: User, policy: ApprovalPolicy, *, organization_id: uuid.UUID, project_id: uuid.UUID,
) -> bool:
    """Whether the policy names a role `user` holds or a group they belong to."""
    return any(
        holds_role(db, user, role, organization_id=organization_id, project_id=project_id) for role in policy.roles
    ) or any(holds_group(db, user, group, organization_id=organization_id) for group in policy.groups)


def policy_allows(
    db: Session, user: User, *, artefact_type: str, organization_id: uuid.UUID, project_id: uuid.UUID | None,
    subtype: str | None = None,
) -> bool:
    """Whether the project's approval policy names `user` as an approver of the record type.

    Args:
        db: Active session (read only).
        user: The person.
        artefact_type: The registered record type.
        organization_id: The project's organisation.
        project_id: The project, `None` for a record the organisation owns (it has no project policy).
        subtype: The record's sub-type, `None` for the type as a whole.

    Returns:
        `True` when the user holds a role or belongs to a group the policy names.
    """
    if project_id is None:
        return False
    policy = project_policy(db, project_id, artefact_type, subtype)
    return policy is not None and admits(db, user, policy, organization_id=organization_id, project_id=project_id)


def may_approve(
    db: Session, user: User, *, artefact_type: str, organization_id: uuid.UUID, project_id: uuid.UUID | None,
    default: bool = False, subtype: str | None = None,
) -> bool:
    """Whether `user` may approve a record of `artefact_type`.

    Args:
        db: Active session (read only).
        user: The person.
        artefact_type: The registered record type.
        organization_id: The record's organisation.
        project_id: The record's project, `None` for a record the organisation owns.
        default: Whether the type's own check already admits the person (computed by the caller, so each type keeps its
            own rule).
        subtype: The record's sub-type name (a requirement, decision or workflow type): it selects the project's policy row
            for that kind of record and scopes the approval permission.

    Returns:
        Under a restriction, `True` only when the policy names the person. Otherwise `True` when the default admits them,
        they hold the type's `approve_baseline` permission atom (for the sub-type, or the sub-type wildcard) or the policy
        names them.
    """
    policy = None if project_id is None else project_policy(db, project_id, artefact_type, subtype)
    if policy is not None and policy.only:
        assert project_id is not None
        return admits(db, user, policy, organization_id=organization_id, project_id=project_id)
    if default:
        return True
    held = rbac.get_effective_permissions(db, user.id, organization_id=organization_id, project_id=project_id)
    if rbac.permission_satisfied(held, encode_permission(artefact_type, PermissionLevel.APPROVE_BASELINE.value, subtype)):
        return True
    return policy is not None and project_id is not None and admits(
        db, user, policy, organization_id=organization_id, project_id=project_id,
    )


def approver_names(db: Session, organization_id: uuid.UUID, policy: ApprovalPolicy) -> list[str]:
    """The display names of a policy's groups, then of its roles."""
    labels = {(o.role.kind, o.role.key): o.label for o in role_options(db, organization_id)}
    return [group.name for group in policy.groups] + [labels.get((r.kind, r.key), r.key) for r in policy.roles]


def restriction_message(db: Session, organization_id: uuid.UUID, policy: ApprovalPolicy) -> str:
    """The sentence that tells a person who may approve under a restriction, naming the groups and roles."""
    names = approver_names(db, organization_id, policy)
    if not names:
        return "Nobody may approve this: the approval policy allows only its approvers and names none."
    return f"The approval policy allows only these to approve: {', '.join(names)}."


def has_any_approver(db: Session, project: Project, policy: ApprovalPolicy) -> bool:
    """Whether anybody with a role in the project may approve under a restriction.

    Args:
        db: Active session (read only).
        project: The project.
        policy: The restriction.

    Returns:
        `False` when every group is empty and nobody holds a named role, so no record of the type can be approved.
    """
    return any(
        (user := db.get(User, user_id)) is not None and user.is_active and admits(
            db, user, policy, organization_id=project.organization_id, project_id=project.id,
        )
        for user_id in sorted(rbac.get_project_member_user_ids(db, project.id))
    )


def require_approver(
    db: Session, user: User, *, artefact_type: str, organization_id: uuid.UUID, project_id: uuid.UUID | None,
    denied: str, default: bool = False, subtype: str | None = None,
) -> None:
    """`may_approve` that refuses.

    Args:
        denied: The 403 message of the type's own check; under a restriction the message names who may approve instead.
        (others as `may_approve`)

    Raises:
        HTTPException: 403 when the person may not approve.
    """
    if may_approve(
        db, user, artefact_type=artefact_type, organization_id=organization_id, project_id=project_id,
        default=default, subtype=subtype,
    ):
        return
    restricted = None if project_id is None else restriction(db, project_id, artefact_type, subtype)
    raise HTTPException(
        status.HTTP_403_FORBIDDEN, denied if restricted is None else restriction_message(db, organization_id, restricted),
    )


def change_request_refusal(
    db: Session, user: User, project: Project, artefact_type: str, target_subtype: str | None = None,
) -> str | None:
    """Why `user` may not approve a change request of the project because of a restriction on the records it changes.

    Args:
        db: Active session (read only).
        user: The person deciding.
        project: The project.
        artefact_type: The type of the request (`change_request`).
        target_subtype: The sub-type of the record the request changes (its requirement type), `None` for a request with
            no such record (it creates one) or when the caller has none.

    Returns:
        The reason, or `None` when the restriction (if any) does not cover change requests or names the person.
    """
    target = CHANGE_REQUEST_TARGETS.get(artefact_type)
    if target is None:
        return None
    policy = restriction(db, project.id, target, target_subtype)
    if policy is None or not policy.change_requests:
        return None
    if admits(db, user, policy, organization_id=project.organization_id, project_id=project.id):
        return None
    return (
        f"Approving this change needs an approver of {target.replace('_', ' ')}s. "
        f"{restriction_message(db, project.organization_id, policy)}"
    )


def require_change_request_approver(
    db: Session, user: User, project: Project, target_subtype: str | None = None,
) -> None:
    """Refuses approving a change request when a restriction on the records it changes does not name the person.

    Args:
        db: Active session (read only).
        user: The person deciding.
        project: The project.
        target_subtype: The sub-type of the record the request changes, `None` when it has none.

    Raises:
        HTTPException: 403 naming who may approve.
    """
    reason = change_request_refusal(db, user, project, "change_request", target_subtype)
    if reason is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, reason)


# --- the role vocabulary -------------------------------------------------------------------------------------


def role_options(db: Session, organization_id: uuid.UUID) -> list[RoleOption]:
    """The roles a policy of the organisation may name: the fixed project roles, the organisation- and project-scoped
    roles of every module that is on for the organisation, and the organisation's custom roles of those scopes.

    Args:
        db: Active session (read only).
        organization_id: The organisation.

    Returns:
        The options, fixed project roles first, then module roles and custom roles by label.
    """
    options = [RoleOption(ApproverRole(KIND_PROJECT, r.value), PROJECT_ROLE_LABELS[r], "project") for r in ProjectRole]
    modules = sorted(registry.get_module_registry().values(), key=lambda m: m.name.casefold())
    module_options = [
        RoleOption(
            ApproverRole(KIND_MODULE, module_role_key(module.key, role.role_key)), f"{module.name}: {role.name}", scope,
        )
        for module in modules
        if registry.is_module_enabled(db, organization_id, module.key)
        for role in module.roles
        if (scope := scope_of(role.scope)) is not None
    ]
    custom_options = [
        RoleOption(ApproverRole(KIND_CUSTOM, str(role.id)), role.name, scope)
        for role in db.scalars(  # query-order-ok: sorted by label below
            select(CustomRoleDefinition).where(
                CustomRoleDefinition.organization_id == organization_id, CustomRoleDefinition.scope.in_(_ROLE_SCOPES),
            )
        )
        if (scope := scope_of(role.scope)) is not None
    ]
    return options + sorted(module_options, key=lambda o: o.label.casefold()) + sorted(custom_options, key=lambda o: o.label.casefold())


def validate_roles(db: Session, organization_id: uuid.UUID, roles: Iterable[ApproverRole]) -> list[ApproverRole]:
    """The distinct roles of `roles`, each checked against the organisation's role vocabulary.

    Args:
        db: Active session (read only).
        organization_id: The organisation the policy belongs to; a custom role of another organisation is refused.
        roles: The roles to store.

    Returns:
        The roles without duplicates, in the order given.

    Raises:
        HTTPException: 422 for a role that is not one of `role_options`.
    """
    allowed = {(o.role.kind, o.role.key) for o in role_options(db, organization_id)}
    out: list[ApproverRole] = []
    for role in roles:
        if (role.kind, role.key) not in allowed:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A role in the policy is not available to this organisation.")
        if role not in out:
            out.append(role)
    return out
