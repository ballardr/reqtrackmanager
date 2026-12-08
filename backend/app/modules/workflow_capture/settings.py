"""
Module: modules.workflow_capture.settings

The module's settings that an organisation gives a default for and a project may choose for itself, stored one row per
setting.

Responsibilities:
- `resolve`: the value in effect for a project or for the organisation's own workflows, and where it comes from.
- Write the organisation's value and a project's choice, each with one audit event.
- Carry the choices in bundles.

Design decisions:
- A project follows its own choice, else its nearest ancestor project's, else the organisation's. An organisation's
  locked value binds every project; the projects' choices are kept and apply again when the lock is removed.
- An organisation-owned workflow follows the organisation's value alone.
- A row exists only where someone chose, so a setting added here needs no seeding and no new table.
- A value is one of `VALUES[key]`; what it means belongs to the module that reads it.
- `resolve` reads the owner's rows of every setting in one statement, so a write request that asks about several is
  answered from its lookup cache after the first.

Dependencies: core `services.project_hierarchy`, `audit`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import SETTING_ENTITY_TYPE
from app.modules.workflow_capture.enums import ContentRule
from app.modules.workflow_capture.models import WorkflowSetting
from app.services.audit import change_detail, log_event
from app.services.project_hierarchy import get_project_chain_ids

#: Whether a workflow needs approval before it becomes active.
APPROVAL_REQUIRED = "approval_required"
#: What diagrams a workflow needs before it may be submitted or activated.
CONTENT_RULE = "content_rule"
#: Whether a change made during a review is flagged and counts its editor as a submitter.
REVIEW_GUARD = "review_guard"
_FLAGS = (APPROVAL_REQUIRED, REVIEW_GUARD)

VALUES: dict[str, frozenset[str]] = {
    APPROVAL_REQUIRED: frozenset({"true", "false"}),
    CONTENT_RULE: frozenset(rule.value for rule in ContentRule),
    REVIEW_GUARD: frozenset({"true", "false"}),
}

Source = Literal["project", "parent_project", "organization", "default"]


@dataclass(frozen=True)
class ResolvedSetting:
    """One setting as it applies to one owner.

    Attributes:
        value: The value in effect, or `None` when nobody has chosen.
        source: Where it comes from.
        own: The project's own stored choice, or `None` (always `None` for the organisation).
        organization_value: The organisation's value, or `None` when it has not chosen.
        locked: Whether the organisation's value binds every project.
    """

    value: str | None
    source: Source
    own: str | None
    organization_value: str | None
    locked: bool


def _organization_row(db: Session, organization_id: uuid.UUID, key: str) -> WorkflowSetting | None:
    return db.scalar(select(WorkflowSetting).where(
        WorkflowSetting.organization_id == organization_id, WorkflowSetting.project_id.is_(None),
        WorkflowSetting.key == key,
    ))


def _project_row(db: Session, project_id: uuid.UUID, key: str) -> WorkflowSetting | None:
    return db.scalar(select(WorkflowSetting).where(
        WorkflowSetting.project_id == project_id, WorkflowSetting.key == key,
    ))


def resolve(db: Session, owner: RecordOwner, key: str) -> ResolvedSetting:
    """The value of `key` that applies to the owner's workflows."""
    chain = [] if owner.project is None else get_project_chain_ids(db, owner.project.id)
    rows = db.scalars(select(WorkflowSetting).where(
        WorkflowSetting.organization_id == owner.organization_id,
        or_(WorkflowSetting.project_id.is_(None), WorkflowSetting.project_id.in_(chain)),
    ).order_by(WorkflowSetting.id))
    found = {row.project_id: row for row in rows if row.key == key}
    organization = found.get(None)
    default = organization.value if organization else None
    locked = organization.locked if organization else False
    source: Source = "organization" if organization else "default"
    if owner.project is None:
        return ResolvedSetting(default, source, None, default, locked)
    own_row = found.get(owner.project.id)
    value = default
    if not locked:
        for project_id in chain:
            if project_id in found:
                value = found[project_id].value
                source = "project" if project_id == owner.project.id else "parent_project"
                break
    return ResolvedSetting(value, source, None if own_row is None else own_row.value, default, locked)


def _detail(key: str, value: str | None, locked: bool | None = None) -> dict[str, Any]:
    shown: Any = value == "true" if key in _FLAGS and value is not None else value
    return {key: shown} if locked is None else {key: shown, "locked": locked}


def set_organization(
    db: Session, organization: Organization, key: str, value: str, *, locked: bool, actor_id: uuid.UUID,
) -> None:
    """Sets the organisation's value and whether projects are bound by it. The caller commits."""
    row = _organization_row(db, organization.id, key)
    if row is not None and (row.value, row.locked) == (value, locked):
        return
    before = None if row is None else _detail(key, row.value, row.locked)
    if row is None:
        db.add(WorkflowSetting(
            organization_id=organization.id, project_id=None, key=key, value=value, locked=locked,
        ))
    else:
        row.value, row.locked = value, locked
    log_event(
        db, entity_type=SETTING_ENTITY_TYPE, entity_id=organization.id, action="updated", actor_id=actor_id,
        organization_id=organization.id, detail=change_detail(before, _detail(key, value, locked)),
    )
    db.flush()


def set_project(db: Session, project: Project, key: str, value: str | None, *, actor_id: uuid.UUID) -> None:
    """Sets the project's own choice, or removes it (`None`) so the project inherits. The caller commits.

    Raises:
        HTTPException: 409 when choosing while the organisation's value is locked; removing a choice is always accepted.
    """
    organization = _organization_row(db, project.organization_id, key)
    if value is not None and organization is not None and organization.locked:
        raise HTTPException(status.HTTP_409_CONFLICT, "The organisation does not let projects change this setting.")
    row = _project_row(db, project.id, key)
    before = None if row is None else row.value
    if before == value:
        return
    if value is None:
        assert row is not None
        db.delete(row)
    elif row is None:
        db.add(WorkflowSetting(
            organization_id=project.organization_id, project_id=project.id, key=key, value=value, locked=False,
        ))
    else:
        row.value = value
    log_event(
        db, entity_type=SETTING_ENTITY_TYPE, entity_id=project.id, action="updated", actor_id=actor_id,
        organization_id=project.organization_id, project_id=project.id,
        detail=change_detail(_detail(key, before), _detail(key, value)),
    )
    db.flush()


# --- Bundles ---------------------------------------------------------------


def export_project(db: Session, project: Project) -> dict[str, str]:
    """The project's own choices as `{setting: value}`; a setting it inherits is left out."""
    return {
        row.key: row.value for row in db.scalars(
            select(WorkflowSetting).where(WorkflowSetting.project_id == project.id).order_by(WorkflowSetting.key)
        )
    }


def import_project(db: Session, project: Project, entry: Any) -> None:
    """Stores a bundle's choices as written: an organisation's lock still beats them when a setting is resolved. A value
    that is not one of the setting's is ignored."""
    if not isinstance(entry, dict):
        return
    for key, allowed in VALUES.items():
        value = entry.get(key)
        if value in allowed and _project_row(db, project.id, key) is None:
            db.add(WorkflowSetting(
                organization_id=project.organization_id, project_id=project.id, key=key, value=value, locked=False,
            ))
    db.flush()


def export_organization(db: Session, organization: Organization) -> dict[str, dict[str, Any]]:
    """The organisation's values as `{setting: {"value": ..., "locked": ...}}`."""
    return {
        row.key: {"value": row.value, "locked": row.locked} for row in db.scalars(
            select(WorkflowSetting)
            .where(WorkflowSetting.organization_id == organization.id, WorkflowSetting.project_id.is_(None))
            .order_by(WorkflowSetting.key)
        )
    }


def import_organization(db: Session, organization: Organization, entry: Any) -> None:
    """Stores a bundle's values where the organisation has none of its own."""
    if not isinstance(entry, dict):
        return
    for key, allowed in VALUES.items():
        found = entry.get(key)
        if not isinstance(found, dict) or found.get("value") not in allowed:
            continue
        if _organization_row(db, organization.id, key) is None:
            db.add(WorkflowSetting(
                organization_id=organization.id, project_id=None, key=key, value=found["value"],
                locked=bool(found.get("locked")),
            ))
    db.flush()
