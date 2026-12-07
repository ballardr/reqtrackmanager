"""
Module: services.group_audit

The one writer of audit events about a group (an organisation group or a project group) and the vocabulary those
events share, so every change to a group's membership, managers, roles and settings is recorded the same way whichever
path made it.

Responsibilities:
- `GroupSource`: how a change came about (manual, single sign-on, directory provisioning, import, template,
  organisation membership change or system).
- `GroupRef`: a group with the organisation and project an event records.
- `record`: writes one event with the group name, the source and the values before and after.
- `member_ref`: reads the member a membership event names from either the current or an earlier detail shape.
- Constants naming the audit entity types and actions that make up a group's history.

Design decisions:
- Events hold identifiers, never a person's name or address: names are resolved when an entry is read, so an erased
  person is not named by a new entry. The group's own name is recorded (a deleted group stays identifiable).
- Every event records the organisation, and a project group's event also its project, so the project's change log and
  the organisation-wide group history read the same rows.
- No flush or commit: the caller's transaction decides, so a rolled-back change leaves no entry.

Dependencies: `models.organization`, `models.project`, `services.audit`.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.audit import AuditEvent
from app.models.enums import PrincipalType
from app.models.group_manager import GroupManager
from app.models.organization import OrgGroup
from app.models.project import Project, ProjectGroup
from app.schemas.principal import PrincipalRef
from app.services.audit import change_detail, log_event

GroupKind = Literal["org_group", "project_group"]

#: The entity type of the role a requirement gives a group (`services.managed_grants`), recorded against the group's id.
MANAGED_ACCESS_ENTITY_TYPE = "managed_group_access"
#: The entity types an organisation group's history is read from. Each is recorded against the group's id.
ORG_GROUP_ENTITY_TYPES: tuple[str, ...] = (
    "org_group", "org_group_project_role", "group_module_role", "group_custom_role_grant", MANAGED_ACCESS_ENTITY_TYPE,
)
#: The entity types a project group's history is read from.
PROJECT_GROUP_ENTITY_TYPES: tuple[str, ...] = ("project_group", MANAGED_ACCESS_ENTITY_TYPE)
#: Every entity type a group history reads.
GROUP_ENTITY_TYPES: tuple[str, ...] = (*ORG_GROUP_ENTITY_TYPES, *PROJECT_GROUP_ENTITY_TYPES)

#: Events kept in the audit trail that carry no change of their own (a summary of changes recorded one by one).
SUMMARY_ACTIONS: frozenset[str] = frozenset({"scim_replaced", "scim_patched"})


class GroupSource(StrEnum):
    """How a change to a group came about."""

    MANUAL = "manual"
    SSO = "sso"
    DIRECTORY = "directory"
    IMPORT = "import"
    TEMPLATE = "template"
    ORGANISATION_MEMBERSHIP = "organisation_membership"
    SYSTEM = "system"


@dataclass(frozen=True)
class GroupRef:
    """A group with the context an event records.

    Attributes:
        kind: `org_group` or `project_group`.
        id: The group's id.
        name: The group's name.
        organization_id: The organisation the group belongs to.
        project_id: The project of a project group, else `None`.
    """

    kind: GroupKind
    id: UUID
    name: str
    organization_id: UUID
    project_id: UUID | None = None

    @staticmethod
    def of(db: Session, group: OrgGroup | ProjectGroup) -> GroupRef:
        """The reference of a loaded group.

        Args:
            db: Active session; a project group's project is read to find its organisation.
            group: The group row.

        Returns:
            The reference.
        """
        if isinstance(group, OrgGroup):
            return GroupRef("org_group", group.id, group.name, group.organization_id)
        project = db.get_one(Project, group.project_id)
        return GroupRef("project_group", group.id, group.name, project.organization_id, project.id)


def record(
    db: Session, group: GroupRef, action: str, *, actor_id: UUID | None, source: GroupSource,
    before: Any = None, after: Any = None, **context: Any,
) -> AuditEvent:
    """Adds the audit event of one change to a group.

    Args:
        db: Active session; the caller commits.
        group: The group changed.
        action: What happened (`created`, `renamed`, `deleted`, `member_added`, `manager_added`, `role_granted` ...).
        actor_id: The person who made the change; `None` for a provisioning channel or the system.
        source: How the change came about.
        before: The values before the change, or `None`.
        after: The values after it, or `None`.
        context: Identifiers describing the change (`member_type`, `member_id`, `role` ...); never names or addresses.

    Returns:
        The event added to the session.
    """
    detail = change_detail(before, after, group_name=group.name, source=source.value, **context)
    return log_event(
        db, entity_type=group.kind, entity_id=group.id, action=action, actor_id=actor_id,
        organization_id=group.organization_id, project_id=group.project_id, detail=detail,
    )


def entry_principal(entry: GroupManager) -> PrincipalRef:
    """The user or group a manager entry names."""
    if entry.manager_user_id is not None:
        return PrincipalRef(type=PrincipalType.USER, id=entry.manager_user_id)
    if entry.manager_org_group_id is not None:
        return PrincipalRef(type=PrincipalType.ORG_GROUP, id=entry.manager_org_group_id)
    assert entry.manager_project_group_id is not None
    return PrincipalRef(type=PrincipalType.PROJECT_GROUP, id=entry.manager_project_group_id)


def record_manager(
    db: Session, group: GroupRef, action: str, manager: PrincipalRef, *, may_appoint: bool, actor_id: UUID | None,
    source: GroupSource, before_may_appoint: object = None,
) -> AuditEvent:
    """Adds the audit event of one change to a group's manager entries.

    Args:
        db: Active session; the caller commits.
        group: The group managed.
        action: `manager_added`, `manager_changed` or `manager_removed`.
        manager: The user or group the entry names.
        may_appoint: The entry's right to appoint managers after the change (before it, for a removal).
        actor_id: The person making the change, or `None`.
        source: How the change came about.
        before_may_appoint: The previous right, for a change.

    Returns:
        The event added to the session.
    """
    entry = {"manager_type": manager.type.value, "manager_id": str(manager.id)}
    before = {**entry, "may_appoint": before_may_appoint if action == "manager_changed" else may_appoint}
    after = {**entry, "may_appoint": may_appoint}
    return record(
        db, group, action, actor_id=actor_id, source=source,
        before=None if action == "manager_added" else before, after=None if action == "manager_removed" else after,
        **entry, may_appoint=may_appoint,
    )


def record_role(
    db: Session, group: GroupRef, kind: Literal["project", "module", "custom"], *, granted: bool, actor_id: UUID | None,
    source: GroupSource, **ids: str,
) -> AuditEvent:
    """Adds the audit event of a role granted to or revoked from a project group.

    Args:
        db: Active session; the caller commits.
        group: The project group.
        kind: `project` (`role`), `module` (`module_key`, `role_key`) or `custom` (`custom_role_id`, `custom_role_name`).
        granted: `True` for a grant, `False` for a revocation.
        actor_id: The person making the change, or `None`.
        source: How the change came about.
        ids: The identifiers of the role, named as the kind says.

    Returns:
        The event added to the session.
    """
    prefix = {"project": "role", "module": "module_role", "custom": "custom_role"}[kind]
    values = {key: value for key, value in ids.items() if not key.endswith("_name")}
    return record(
        db, group, f"{prefix}_{'granted' if granted else 'revoked'}", actor_id=actor_id, source=source,
        before=None if granted else values, after=values if granted else None, **ids,
    )


def member_ref(detail: dict[str, Any] | None) -> tuple[str, UUID] | None:
    """The member a membership or manager event names.

    Args:
        detail: An event's `detail`, in the current shape (`member_type`/`member_id`, `manager_type`/`manager_id`) or
            an earlier one (`user_id`, `member_org_group_id`, `org_group_id`, `source_project_id`, `member_id`).

    Returns:
        `(type, id)` with type `user`, `org_group`, `project_group` or `source_project`; `("unknown", id)` for an earlier
        removal that named only an id; `None` when the event names no member.
    """
    if not detail:
        return None
    for type_key, id_key in (("member_type", "member_id"), ("manager_type", "manager_id")):
        found = _uuid(detail.get(id_key))
        if found is not None and isinstance(detail.get(type_key), str):
            return str(detail[type_key]), found
    for key, kind in (
        ("user_id", "user"), ("member_org_group_id", "org_group"), ("org_group_id", "org_group"),
        ("source_project_id", "source_project"),
    ):
        found = _uuid(detail.get(key))
        if found is not None:
            return kind, found
    found = _uuid(detail.get("member_id"))
    return ("unknown", found) if found is not None else None


def _uuid(value: Any) -> UUID | None:
    """`value` as a UUID, or `None` when it is not one."""
    if isinstance(value, UUID):
        return value
    if isinstance(value, str):
        try:
            return UUID(value)
        except ValueError:
            return None
    return None


#: The category each action belongs to in a group's history, for its Kind filter.
CATEGORY_OF_ACTION: dict[str, str] = {
    **dict.fromkeys(("member_added", "member_removed", "nested_group_added"), "membership"),
    **dict.fromkeys(("manager_added", "manager_changed", "manager_removed"), "managers"),
    **dict.fromkeys((
        "role_granted", "role_revoked", "module_role_granted", "module_role_revoked", "custom_role_granted",
        "custom_role_revoked", "granted", "revoked", "withdrawn", "inherited_access_materialized",
    ), "roles"),
    **dict.fromkeys((
        "created", "scim_created", "renamed", "deleted", "scim_deleted", "idp_sync_updated",
    ), "settings"),
}
CATEGORIES: tuple[str, ...] = ("membership", "managers", "roles", "settings")


def category_of(action: str) -> str:
    """The category of an action in a group's history; `settings` for an action not listed."""
    return CATEGORY_OF_ACTION.get(action, "settings")


def actions_of(categories: set[str]) -> set[str]:
    """The actions that belong to any of the categories."""
    return {action for action, category in CATEGORY_OF_ACTION.items() if category in categories}
