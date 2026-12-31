"""
Module: services.member_role_visibility

Who may see the effective project and module roles of a project's members.

Responsibilities:
- `resolve`: the setting that applies to a project (its own, else the nearest ancestor project's, else the organisation's,
  with an organisation's enforced "managers" overriding all of them).
- `caller_may_see`: whether one caller may read the member list with roles (project managers, administrators and
  organisation administrators always; everyone else only when the setting is "members").
- `set_project_value`, `set_organization_value`: validated, audited writes.
- `member_roles`, `member_role`: the read-only member list, or one person's row of it (name, handle, effective roles), with no
  email address and no grant history.
- `export_project` / `import_project_value`, `export_organization` / `import_organization_values`: the bundle form.

Design decisions:
- The default is "managers", so an upgrade widens nothing. A project with no value follows its nearest ancestor, then the
  organisation (the nested-project rule for a sparse override).
- The setting governs members with individually held roles only. Group roles and members stay visible to every viewer
  through `GET /projects/{id}/groups`.
- An organisation that enforces "managers" ignores every project and ancestor value without deleting them, so lifting the
  enforcement restores what projects chose. A project may not newly choose "members" while it is enforced (409).
- The list reuses `rbac.get_effective_project_members_with_provenance`, so it names exactly the people the manager view
  names; it carries none of the provenance, which stays with managers.

Dependencies: `models.project`, `models.organization`, `services.rbac`, `services.handles`, `services.project_hierarchy`,
`services.audit`, `modules.registry` (enabled module roles).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import ProjectRole
from app.models.module_role import UserModuleRole
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.registry import list_enabled_module_roles, memoize_module_state
from app.schemas.org import ModuleRoleGrantOut
from app.services import handles, role_links
from app.services.audit import log_event
from app.services.project_hierarchy import get_project_chain_ids
from app.services.rbac import (
    can_manage_project_settings,
    get_effective_project_members_with_provenance,
    get_effective_project_roles,
    memoize_user_lookups,
)

Visibility = Literal["managers", "members"]
VISIBILITY_MANAGERS: Visibility = "managers"
VISIBILITY_MEMBERS: Visibility = "members"
VISIBILITIES: tuple[Visibility, ...] = (VISIBILITY_MANAGERS, VISIBILITY_MEMBERS)

VisibilitySource = Literal["project", "parent_project", "organization"]

#: Highest first: the role a member is listed under.
_ROLE_ORDER = (
    ProjectRole.PROJECT_MANAGER, ProjectRole.PROJECT_ADMINISTRATOR, ProjectRole.STAKEHOLDER, ProjectRole.MEMBER,
)

#: Bundle key of a project's own value, and of an organisation's two settings.
PROJECT_BUNDLE_KEY = "member_role_visibility"
ORG_BUNDLE_KEYS = ("member_role_visibility", "member_role_visibility_enforced")


@dataclass(frozen=True)
class Resolution:
    """The effective setting of a project.

    Attributes:
        visibility: `managers` or `members`.
        source: The tier that set it: the project, an ancestor project or the organisation.
        enforced: Whether the organisation limits every project to `managers`, so a project value is ignored.
    """

    visibility: Visibility
    source: VisibilitySource
    enforced: bool


@dataclass(frozen=True)
class MemberRole:
    """One member as the read-only list shows them.

    Attributes:
        user_id: The member.
        display_name: Their display name.
        handle: Their handle in the project's organisation, or `None` while handles are off.
        is_service_account: Whether the member is a service user.
        roles: Every effective project role, highest first.
        module_roles: Their direct grants of the project's enabled modules' roles, and the roles those carry.
    """

    user_id: uuid.UUID
    display_name: str
    handle: str | None
    is_service_account: bool
    roles: list[ProjectRole]
    module_roles: list[ModuleRoleGrantOut]

    @property
    def effective_role(self) -> ProjectRole:
        """The highest role the member holds."""
        return self.roles[0]


def known(value: str | None) -> Visibility | None:
    """`value` as a setting, or `None` when it is empty or unknown (a project with no value of its own)."""
    if value == VISIBILITY_MANAGERS:
        return VISIBILITY_MANAGERS
    if value == VISIBILITY_MEMBERS:
        return VISIBILITY_MEMBERS
    return None


def validate(value: str) -> Visibility:
    """Returns `value` when it is a known setting.

    Raises:
        HTTPException: 422 for anything else.
    """
    setting = known(value)
    if setting is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The setting must be Project managers only or All project members.")
    return setting


def ranked_roles(roles: set[ProjectRole]) -> list[ProjectRole]:
    """`roles` ordered highest first (manager, administrator, stakeholder, member)."""
    return [role for role in _ROLE_ORDER if role in roles]


def resolve(db: Session, project: Project) -> Resolution:
    """The setting that applies to `project` (see the module docstring for the order)."""
    organisation = db.get(Organization, project.organization_id)
    if organisation is not None and organisation.member_role_visibility_enforced:
        return Resolution(VISIBILITY_MANAGERS, "organization", True)
    for index, project_id in enumerate(get_project_chain_ids(db, project.id)):
        own = known(db.scalar(select(Project.member_role_visibility).where(Project.id == project_id)))
        if own is not None:
            return Resolution(own, "project" if index == 0 else "parent_project", False)
    return Resolution(organisation_value(organisation), "organization", False)


def organisation_value(organisation: Organization | None) -> Visibility:
    """The organisation's default setting (managers when it has none)."""
    return (known(organisation.member_role_visibility) if organisation else None) or VISIBILITY_MANAGERS


def caller_may_see(db: Session, user: User, project: Project) -> bool:
    """Whether `user` may read the member list with roles: those who manage the project's settings always, other viewers
    only while the setting is `members`. The caller has already passed the project view gate."""
    return can_manage_project_settings(db, user, project) or resolve(db, project).visibility == VISIBILITY_MEMBERS


def set_project_value(db: Session, project: Project, value: str | None, *, actor_id: uuid.UUID) -> None:
    """Sets the project's own value (`None` follows the nearest ancestor, then the organisation).

    Raises:
        HTTPException: 422 for an unknown value; 409 when the organisation enforces managers only and `value` is `members`.
    """
    if value is not None:
        validate(value)
        if value == VISIBILITY_MEMBERS and resolve(db, project).enforced:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "The organisation limits member roles to project managers, so this project cannot show them to all members.",
            )
    previous = project.member_role_visibility
    project.member_role_visibility = value
    log_event(
        db, entity_type="member_role_visibility_settings", entity_id=project.id, action="updated", actor_id=actor_id,
        organization_id=project.organization_id, project_id=project.id,
        detail={"member_role_visibility": {"before": previous, "after": value}},
    )
    db.flush()


def set_organization_value(
    db: Session, organization: Organization, value: str, enforced: bool, *, actor_id: uuid.UUID,
) -> None:
    """Sets the organisation's default and whether it is enforced.

    Raises:
        HTTPException: 422 for an unknown value, or an enforcement of `members` (only `managers` can be enforced).
    """
    value = validate(value)
    if enforced and value != VISIBILITY_MANAGERS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Only Project managers only can be enforced.")
    before = {"member_role_visibility": organization.member_role_visibility, "enforced": organization.member_role_visibility_enforced}
    organization.member_role_visibility = value
    organization.member_role_visibility_enforced = enforced
    log_event(
        db, entity_type="member_role_visibility_settings", entity_id=organization.id, action="updated", actor_id=actor_id,
        organization_id=organization.id,
        detail={"before": before, "after": {"member_role_visibility": value, "enforced": enforced}},
    )
    db.flush()


def module_roles_by_user(
    db: Session, project: Project, *, user_id: uuid.UUID | None = None,
) -> dict[uuid.UUID, list[ModuleRoleGrantOut]]:
    """The project's module role grants per user, for enabled modules only (a disabled module's grant is filtered, not
    deleted), in one read, each followed by the roles it also carries (`services.role_links`). The manager view of
    effective members uses the same read; `user_id` narrows it to one person."""
    enabled = {(module_key, role.role_key) for module_key, role in list_enabled_module_roles(db, project.organization_id, "project")}
    grouped: dict[uuid.UUID, list[ModuleRoleGrantOut]] = {}
    if not enabled:
        return grouped
    query = select(UserModuleRole.user_id, UserModuleRole.module_key, UserModuleRole.role_key).where(UserModuleRole.project_id == project.id)
    if user_id is not None:
        query = query.where(UserModuleRole.user_id == user_id)
    rows = db.execute(query.order_by(UserModuleRole.module_key, UserModuleRole.role_key, UserModuleRole.user_id)).all()
    for user_id, module_key, role_key in rows:
        if (module_key, role_key) in enabled:
            grouped.setdefault(user_id, []).append(ModuleRoleGrantOut(module_key=module_key, role_key=role_key))
    with memoize_module_state():
        for grants in grouped.values():
            grants += carried_grants(db, project, grants)
    return grouped


def carried_grants(db: Session, project: Project, grants: list[ModuleRoleGrantOut]) -> list[ModuleRoleGrantOut]:
    """The module roles that `grants` also carry in the project, each with `through` set."""
    carried = role_links.carried_by(
        db, {(grant.module_key, grant.role_key) for grant in grants}, organization_id=project.organization_id,
        project_id=project.id,
    )
    return [
        ModuleRoleGrantOut(module_key=module_key, role_key=role_key, through=label)
        for (module_key, role_key), label in carried.items()
    ]


def member_role(db: Session, project: Project, user_id: uuid.UUID) -> MemberRole | None:
    """One person's effective roles in `project` as the member list shows them, or `None` when they hold none.

    The caller has already decided that the viewer may see roles (`caller_may_see`).
    """
    user = db.get(User, user_id)
    roles = ranked_roles(get_effective_project_roles(db, user_id, project.id)) if user else []
    if user is None or not roles:
        return None
    return MemberRole(
        user_id=user_id, display_name=user.display_name, handle=handles.handle_for(db, project.organization_id, user_id),
        is_service_account=user.is_service_account, roles=roles,
        module_roles=module_roles_by_user(db, project, user_id=user_id).get(user_id, []),
    )


def member_roles(db: Session, project: Project, *, search: str | None = None) -> list[MemberRole]:
    """Every person with an effective role in `project`, by display name, optionally filtered by a name or handle fragment.

    Carries no email address and no source of access: only what the setting discloses.
    """
    with memoize_user_lookups():
        people = get_effective_project_members_with_provenance(db, project.id)
        roles_of = {user_id: get_effective_project_roles(db, user_id, project.id) for user_id in people}
    users = {user.id: user for user in db.scalars(select(User).where(User.id.in_(list(people))))}  # query-order-ok: a mapping by id
    handle_of = handles.visible_handles(db, project.organization_id, people.keys())
    module_roles = module_roles_by_user(db, project)
    needle = search.strip().lower().removeprefix("@") if search else ""
    rows: list[MemberRole] = []
    for user_id in people:
        user = users.get(user_id)
        if user is None:
            continue
        roles = ranked_roles(roles_of[user_id])
        if not roles:
            continue
        handle = handle_of.get(user_id)
        if needle and needle not in user.display_name.lower() and not (handle and needle in handle):
            continue
        rows.append(MemberRole(
            user_id=user_id, display_name=user.display_name, handle=handle, is_service_account=user.is_service_account,
            roles=roles, module_roles=module_roles.get(user_id, []),
        ))
    rows.sort(key=lambda row: (row.display_name.lower(), str(row.user_id)))
    return rows


def export_project(project: Project) -> dict[str, Any]:
    """The project's own value, for its bundle."""
    return {PROJECT_BUNDLE_KEY: project.member_role_visibility}


def import_project_value(data: dict[str, Any]) -> Visibility | None:
    """The project value a bundle carries, or `None` (follow the ancestors) for anything unknown."""
    value = data.get(PROJECT_BUNDLE_KEY)
    return known(value) if isinstance(value, str) else None


def export_organization(organization: Organization) -> dict[str, Any]:
    """The organisation's two settings, for its bundle."""
    return {
        "member_role_visibility": organization.member_role_visibility,
        "member_role_visibility_enforced": organization.member_role_visibility_enforced,
    }


def import_organization_values(data: dict[str, Any]) -> tuple[Visibility, bool]:
    """The organisation value and enforcement a bundle carries. An unknown value gives the default (managers, not enforced);
    enforcement is kept only alongside `managers`, the one value that can be enforced."""
    raw = data.get("member_role_visibility")
    value = known(raw) if isinstance(raw, str) else None
    if value is None:
        return VISIBILITY_MANAGERS, False
    return value, bool(data.get("member_role_visibility_enforced", False)) and value == VISIBILITY_MANAGERS
