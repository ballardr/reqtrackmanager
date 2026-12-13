"""
Module: modules.workflow_capture.reports_support

What the module's reports share: which workflows a report covers, the content each is read from and how a record, step or
workflow is named.

Responsibilities:
- `held_workflows`: the project workflows a report covers, each with the content a reader is shown, in the report's order.
- `hold_version`: a held workflow read from one kept version, for a report that compares versions.
- `lane_words`: the words on a workflow's lanes.
- `reader`: the person a report runs for.
- `counted_steps`: the steps a coverage report judges (activities).
- `record_text` / `workflow_text` / `step_text`: names written through the report's code rule.

Design decisions:
- **Project workflows only.** Links belong to projects, so a coverage figure for an organisation workflow would always be
  empty; a report covers the workflows of the projects it runs for and says so.
- **The served content.** A report reads the steps a reader of the workflow is shown while a revision is pending (the
  version still served), as the flow check and the screens do for someone who only reads.
- **A reader is required.** Linked records are named by what the person the report runs for may view, so a run with no
  known person reports nothing and says why.
- A workflow of an archived state is left out unless the report is asked to include it.

Dependencies: `records`, `views`, `_shared`; core `report_framework`, `link_graph`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.code_rules import leading_code
from app.models.project import Project
from app.models.user import User
from app.modules.registry import ArtefactSummary
from app.modules.workflow_capture import actors, records, versions, views
from app.modules.workflow_capture._shared import RecordOwner, project_owner
from app.modules.workflow_capture.bpmn_notation import ACTIVITIES
from app.modules.workflow_capture.constants import WORKFLOW_SUBCOMPONENT_KEY
from app.modules.workflow_capture.enums import WorkflowStatus
from app.modules.workflow_capture.models import Workflow, WorkflowVersion
from app.modules.workflow_capture.schemas import ContentOut, StepOut
from app.services.link_graph import ArtefactResolver
from app.services.report_framework import ReportContext

NO_READER_NOTE = "This report is read for a signed-in person, so it lists nothing when run without one."
SCOPE_NOTE = "Covers the workflows owned by the projects reported on; a workflow owned by the organisation is not listed."
#: The steps a coverage report judges: work that is done (activities).
JUDGED_STEP_TYPES = frozenset(ACTIVITIES)
WHOLE_WORKFLOW = "Whole workflow"


@dataclass
class Held:
    """A workflow a report covers.

    Attributes:
        project: The project that owns it, or `None` for a workflow of the organisation .
        owner: The owner as the module's services take it.
        workflow: The workflow row.
        content: Its steps, lanes, areas, stages and connections as a reader is shown them.
        fields: The content a reader is shown: `title`, `purpose`, `description`,
            `default_failure_description` and `default_failure_step_id`; the version still served while a revision is
            pending, else the row.
        version: The kept version the content was read from, or `None` for the content a reader is shown.
    """

    project: Project | None
    owner: RecordOwner
    workflow: Workflow
    content: ContentOut
    fields: dict[str, Any] = field(default_factory=dict)
    version: WorkflowVersion | None = None

    def code(self, req: ReportContext, unique_code: str) -> str:
        """A code of this workflow or one of its steps by the report's rule (organisation records are qualified)."""
        if self.project is None:
            return req.org_code(unique_code)
        return req.code(unique_code, self.project.id, self.project.code)


def _fields_of(db: Session, workflow: Workflow) -> dict[str, Any]:
    """The text and failure default of the content a reader is shown."""
    served = db.get(WorkflowVersion, workflow.approved_version_id) if workflow.approved_version_id else None
    if served is not None:
        content = served.content
        step_id = content["default_failure_step_id"]
        return {
            "title": content["title"], "purpose": content["purpose"], "description": content["description"],
            "default_failure_description": content["default_failure_description"],
            "default_failure_step_id": uuid.UUID(step_id) if step_id else None,
        }
    return {
        "title": workflow.title, "purpose": workflow.purpose, "description": workflow.description,
        "default_failure_description": workflow.default_failure_description,
        "default_failure_step_id": workflow.default_failure_step_id,
    }


def hold(db: Session, user: User, project: Project | None, owner: RecordOwner, workflow: Workflow) -> Held:
    """`workflow` with the content a reader is shown, ready for a report to read."""
    return Held(
        project, owner, workflow, views.content_in_view(db, user, owner, workflow, "approved")[0], _fields_of(db, workflow),
    )


def hold_version(db: Session, held: Held, version: WorkflowVersion) -> Held:
    """`held`'s workflow as it stood in `version`: its content and text fields read from the kept copy."""
    content = version.content
    step_id = content["default_failure_step_id"]
    return Held(
        held.project, held.owner, held.workflow, versions.shape(held.workflow, version),
        {
            "title": content["title"], "purpose": content["purpose"], "description": content["description"],
            "default_failure_description": content["default_failure_description"],
            "default_failure_step_id": uuid.UUID(step_id) if step_id else None,
        },
        version,
    )


def lane_words(db: Session, user: User, held: Held, override: str | None) -> dict[uuid.UUID, str]:
    """What each lane of the workflow is called in a report: its name, with or without its actor as the workflow's *Lane
    labels* setting or `override` says, and a person's name only where the personal-data policy allows it."""
    views.for_reader(db, user, held.owner, held.content)
    if override is not None:
        held.content.lane_label = override
    return dict(actors.drawing_labels(db, user, held.owner, held.content).by_lane)


def reader(db: Session, req: ReportContext) -> User | None:
    """The person the report runs for, or `None` when it is not known."""
    return db.get(User, req.viewer_id) if req.viewer_id is not None else None


def matches(wanted: str, code: str, title: str) -> bool:
    """Whether a code or a title equals `wanted`, ignoring case."""
    return wanted.strip().casefold() in (code.casefold(), title.casefold())


def held_workflows(
    db: Session, req: ReportContext, user: User, *, wanted: str = "", include_archived: bool = False,
) -> list[Held]:
    """The project workflows the report covers.

    Args:
        db: Database session.
        req: The report request; only projects with the module's workflow sub-component on are read.
        user: The person the report runs for.
        wanted: A workflow's code or title; empty keeps every workflow.
        include_archived: Whether archived workflows are covered.

    Returns:
        The workflows by project, then in the report's record order.
    """
    found: list[tuple[Project, RecordOwner, Workflow]] = []
    for project in req.eligible(db, WORKFLOW_SUBCOMPONENT_KEY):
        owner = project_owner(db, project.id)
        for workflow in records.list_workflows(db, owner):
            if wanted and not matches(wanted, workflow.unique_code, workflow.title):
                continue
            if workflow.status == WorkflowStatus.ARCHIVED.value and not include_archived and not wanted:
                continue
            found.append((project, owner, workflow))
    ordered = req.order_records(
        found, code=lambda f: f[2].unique_code, title=lambda f: f[2].title, group=lambda f: f[0].name,
    )
    return [hold(db, user, project, owner, workflow) for project, owner, workflow in ordered]


def counted_steps(held: Held) -> list[StepOut]:
    """The steps of the workflow that a coverage report judges, in outline order."""
    return [s for s in held.content.steps if s.step_type in JUDGED_STEP_TYPES]


def workflow_text(req: ReportContext, held: Held) -> str:
    """The workflow as a report names it: its code by the report's rule, then its title."""
    return f"{held.code(req, held.workflow.unique_code)} {held.fields['title']}".strip()


def step_text(req: ReportContext, held: Held, step: StepOut) -> str:
    """The step as a report names it: its code by the report's rule, then its name."""
    return f"{held.code(req, step.unique_code)} {step.name}".strip()


def record_text(
    req: ReportContext, resolver: ArtefactResolver, summary: ArtefactSummary,
) -> tuple[str, str]:
    """`(code, title)` of a linked record the reader may view, the code written by the report's rule: bare in the project
    reported, qualified for a record of another project or of the organisation."""
    code = leading_code(summary.label) or ""
    title = summary.label[len(code):].strip() if code else summary.label
    if summary.project_id is None:
        return req.org_code(code), title
    return req.code(code, summary.project_id, resolver.project_code(summary.project_id)), title
