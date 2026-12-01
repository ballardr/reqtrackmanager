"""
Module: modules.traceability.cross_project

Cross-project traceability: which links into parent and child projects a rule evaluation counts, and the organisation's
choice of whose access decides that on screen.

Responsibilities:
- Say whether a project's `cross_project_traceability` part is in effect (`part_in_effect`).
- Read and set the organisation's counting choice (`counting_mode`, `set_counting_mode`), and name the choice that
  applies to a project's status screens (`screen_counting`).
- Build the view an evaluation counts through (`view_for`): `CrossProjectView` says how a far project is related to the
  evaluated one and whether a link into it is counted.

Design decisions:
- With the part off there is no view and only a project's own links count. The part never affects whether a link exists
  or can be made: authoring between nested projects is core.
- A link counts only while its two projects are still in one nesting chain, so re-parenting a project ends its
  contribution without deleting anything.
- A check (a baseline or an approval, which names no viewer) counts every live link, so its answer does not depend on who
  takes it and an automatic approval is judged like any other.
- A person's screen counts, by default, only links into projects they can open along an unbroken chain, and records
  of a type they may view there; a scoped access token counts nothing beyond what it reaches. An organisation may choose
  to count every link on screens too, which tells a person that a qualifying link exists, never which record it reaches.
- An archived related project still counts: the link is a statement about the record, not about live work.
- Relations and rights are remembered per far project, so the cost grows with the related projects linked to and never
  with the records.

Dependencies: `models`, `services.link_nesting` (relation and access), `services.rbac`, `modules.registry`,
`services.audit`.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.modules import registry
from app.modules.traceability._shared import (
    CROSS_PROJECT_SETTING_ENTITY_TYPE,
    CROSS_PROJECT_TRACEABILITY,
    TRACEABILITY_MODULE_KEY,
)
from app.modules.traceability.enums import CrossProjectCounting
from app.modules.traceability.models import GovernanceCrossProjectSetting
from app.services.audit import change_detail, log_event
from app.services.link_nesting import ProjectRelation, can_open_along_chain, project_relation
from app.services.permissions import encode_permission
from app.services.rbac import get_effective_permissions, permission_satisfied

#: `rule_tree.LINK_PROJECTS` entries for how the far project relates to the evaluated one.
_WHERE = {ProjectRelation.ANCESTOR: "parent_project", ProjectRelation.DESCENDANT: "child_project"}


def part_in_effect(db: Session, project_id: uuid.UUID) -> bool:
    """Whether the project's `cross_project_traceability` part is in effect."""
    return registry.is_module_subcomponent_enabled(db, project_id, TRACEABILITY_MODULE_KEY, CROSS_PROJECT_TRACEABILITY)


def setting_row(db: Session, organization_id: uuid.UUID) -> GovernanceCrossProjectSetting | None:
    """The organisation's stored choice, or `None` when it has made none."""
    return db.scalar(
        select(GovernanceCrossProjectSetting).where(GovernanceCrossProjectSetting.organization_id == organization_id)
    )


def counting_mode(db: Session, organization_id: uuid.UUID) -> CrossProjectCounting:
    """Whose access decides which links status screens count; the viewer's when the organisation has made no choice."""
    row = setting_row(db, organization_id)
    return CrossProjectCounting.VIEWER if row is None else CrossProjectCounting(row.counting)


def set_counting_mode(
    db: Session, *, organization: Organization, counting: CrossProjectCounting, actor_id: uuid.UUID | None,
) -> None:
    """Sets the organisation's counting choice.

    Args:
        db: Active session (not committed).
        organization: The organisation.
        counting: The choice.
        actor_id: The acting user.
    """
    row = setting_row(db, organization.id)
    before = None if row is None else {"counting": row.counting}
    if row is None:
        db.add(GovernanceCrossProjectSetting(organization_id=organization.id, counting=counting.value))
    else:
        row.counting = counting.value
    log_event(
        db, entity_type=CROSS_PROJECT_SETTING_ENTITY_TYPE, entity_id=organization.id, action="updated", actor_id=actor_id,
        organization_id=organization.id, detail=change_detail(before, {"counting": counting.value}),
    )
    db.flush()


def screen_counting(db: Session, project: Project) -> CrossProjectCounting | None:
    """What a project's status screens count across projects, `None` when the part is off for the project."""
    return counting_mode(db, project.organization_id) if part_in_effect(db, project.id) else None


class CrossProjectView:
    """The links into related projects that one evaluation of a project's records counts."""

    def __init__(self, db: Session, project: Project, viewer_id: uuid.UUID | None) -> None:
        """
        Args:
            db: Active session (read only).
            project: The project whose records are evaluated.
            viewer_id: The person whose access limits the count, or `None` to count every live link.
        """
        self._db = db
        self._project = project
        self._viewer_id = viewer_id
        self._relations: dict[uuid.UUID, str | None] = {}
        self._open: dict[uuid.UUID, bool] = {}
        self._held: dict[uuid.UUID, set[str]] = {}

    def relation(self, far_project_id: uuid.UUID) -> str | None:
        """`parent_project` or `child_project`, or `None` when the two projects are no longer in one nesting chain."""
        if far_project_id not in self._relations:
            found = project_relation(self._db, self._project.id, far_project_id)
            self._relations[far_project_id] = None if found is None else _WHERE.get(found)
        return self._relations[far_project_id]

    def counts(self, far_project_id: uuid.UUID, artefact_type: str) -> bool:
        """Whether a link to a record of `artefact_type` in a related project is counted."""
        if self._viewer_id is None:
            return True
        if far_project_id not in self._open:
            self._open[far_project_id] = can_open_along_chain(self._db, self._viewer_id, self._project.id, far_project_id)
        if not self._open[far_project_id]:
            return False
        if far_project_id not in self._held:
            self._held[far_project_id] = get_effective_permissions(self._db, self._viewer_id, project_id=far_project_id)
        return permission_satisfied(self._held[far_project_id], encode_permission(artefact_type, "view"))


def view_for(db: Session, project: Project, viewer_id: uuid.UUID | None) -> CrossProjectView | None:
    """The view an evaluation of a project's records counts through.

    Args:
        db: Active session (read only).
        project: The project.
        viewer_id: The person the result is shown to, or `None` for a check, which counts every live link.

    Returns:
        `None` when the part is off for the project; otherwise a view limited to the viewer's access only when there is a
        viewer and the organisation counts by the viewer.
    """
    mode = screen_counting(db, project)
    if mode is None:
        return None
    return CrossProjectView(db, project, viewer_id if mode == CrossProjectCounting.VIEWER else None)
