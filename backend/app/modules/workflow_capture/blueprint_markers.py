"""
Module: modules.workflow_capture.blueprint_markers

What marks a step on a service blueprint: its linked Pain Points and its tags.

Responsibilities:
- `markers_of`: the markers of many steps for one reader, as records, for the screen to format.
- `marker_words`: the same as the words a download prints.

Design decisions:
- A linked record is named only when the reader may view it, decided by the same resolver the link graph uses; a link
  of any type counts. Pain Points belong to projects, so an organisation's own page shows tags only.
- A download shows codes by the rule every file uses: bare in the project asked, unless the organisation shows project
  codes everywhere, and qualified otherwise. The reader's own preference is not applied.
- A fixed number of statements for any number of steps.

Dependencies: core `services.report_traversal`, `link_graph`, `report_fields`, `tags`, `codes`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.code_rules import split_record_label
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import STEP_ARTEFACT_TYPE
from app.modules.workflow_capture.schemas import MarkerOut, MarkerRecordOut
from app.services.codes import display_code
from app.services.link_graph import ArtefactResolver
from app.services.report_fields import get_report_field_providers
from app.services.report_traversal import linked_records
from app.services.tags import tag_names_for_records

_PAIN_POINT = "pain_point"


def markers_of(db: Session, user: User, owner: RecordOwner, step_ids: Sequence[uuid.UUID]) -> list[MarkerOut]:
    """The markers of the steps that have any, in the order of `step_ids`.

    Args:
        owner: Whose page is being read: a project's links are resolved from that project.
    """
    ids = list(step_ids)
    if not ids:
        return []
    tags = tag_names_for_records(db, STEP_ARTEFACT_TYPE, ids)
    linked: dict[uuid.UUID, list[MarkerRecordOut]] = {}
    if owner.project is not None and _PAIN_POINT in get_report_field_providers():
        resolver = ArtefactResolver(db, owner.project, user.id, include_related=True)
        found = linked_records(db, resolver, [(STEP_ARTEFACT_TYPE, i) for i in ids], _PAIN_POINT)
        for (_, step_id), summaries in found.by_parent.items():
            records = [
                MarkerRecordOut(
                    id=summary.id, unique_code=code, project_id=summary.project_id,
                    organization_id=summary.organization_id,
                )
                for summary in summaries
                if (code := split_record_label(summary.label)[0]) is not None
            ]
            linked[step_id] = sorted(records, key=lambda record: (record.unique_code, str(record.id)))
        _name_other_projects(db, owner.project, linked)
    return [
        MarkerOut(step_id=i, pain_points=linked.get(i, []), tags=tags.get(i, []))
        for i in ids if linked.get(i) or tags.get(i)
    ]


def _name_other_projects(db: Session, project: Project, linked: dict[uuid.UUID, list[MarkerRecordOut]]) -> None:
    """Gives each record of another project that project's code."""
    others = [
        record for records in linked.values() for record in records
        if record.project_id is not None and record.project_id != project.id
    ]
    if not others:
        return
    rows = db.execute(
        select(Project.id, Project.code).where(Project.id.in_({record.project_id for record in others}))
        .order_by(Project.id)
    )
    codes = {project_id: code for project_id, code in rows}
    for record in others:
        record.from_project_code = codes.get(record.project_id) if record.project_id else None


def marker_words(db: Session, owner: RecordOwner, markers: Sequence[MarkerOut]) -> dict[str, list[str]]:
    """`{step id: words}` for a download: each linked Pain Point's code, then each tag."""
    projects: dict[uuid.UUID, str] = {}
    wanted = {p.project_id for marker in markers for p in marker.pain_points if p.project_id}
    for project_id in wanted:
        project = db.get(Project, project_id)
        if project is not None:
            projects[project_id] = project.code
    organization = db.get(Organization, owner.organization_id)
    assert organization is not None
    own = owner.project.code if owner.project is not None else None

    def code(record: MarkerRecordOut) -> str:
        return display_code(
            record.unique_code,
            projects.get(record.project_id) if record.project_id else organization.code,
            own_project_code=own, enforced=organization.enforce_code_everywhere,
            organization_owned=record.organization_id is not None,
        )

    return {
        str(marker.step_id): [*(code(record) for record in marker.pain_points), *marker.tags] for marker in markers
    }
