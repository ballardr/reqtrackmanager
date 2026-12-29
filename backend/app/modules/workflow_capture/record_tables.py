"""
Module: modules.workflow_capture.record_tables

The `RecordTableProvider`s of workflows and steps: what their lists export as CSV, PDF and Word, and what the same file
imports, for a project and for the organisation.

Responsibilities:
- Declare each type's columns, read a page's related rows in bulk, apply the list's own filters and import a row through
  the rules the API uses (`records`).

Design decisions:
- A workflow's status is exported (the status readers see: Approved beside a pending revision) and never imported:
  moving a workflow is a lifecycle action, not a file's cell.
- A step is placed by its workflow's code and, in the outline, its parent step's code (blank for the top level); an
  import creates it there. Its lane and stage are named. A blank lane or stage continues the previous step's, as in the
  outline. An update never moves a step to another workflow; a changed parent or position moves it within its workflow.
- A step's number (`2.1`, its place in the outline) is exported and never imported: it is derived, so an import cannot
  set it and a moved step gets a new one; the code stays the step's stable name.
- A source workflow of another owner is written qualified by that owner's code.
- A call is written as the called workflow's code. Another project's is not named: its cell says only that there is
  one, and importing that text leaves the call as it is.

Dependencies: this module's `records`, `record_routes` filters and models; core `services.record_tables`,
`record_tables_core`, `tags`, `principals`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.registry import (
    OrganizationRecordTable,
    RecordCellError,
    RecordColumn,
    RecordFilters,
    RecordImportContext,
    RecordTableProvider,
    SortRequest,
)
from app.modules.workflow_capture import records, shapes, workflow_types
from app.modules.workflow_capture._shared import RecordOwner, may_author
from app.modules.workflow_capture.calls import CALL_REFUSED
from app.modules.workflow_capture.constants import (
    ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY,
    STEP_ARTEFACT_TYPE,
    STEP_MANAGE_PERMISSION,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CAPTURE_MODULE_KEY,
    WORKFLOW_MANAGE_PERMISSION,
    WORKFLOW_SUBCOMPONENT_KEY,
)
from app.modules.workflow_capture.enums import (
    BOUNDARY_POSITION_LABEL,
    BOUNDARY_SYMBOL_LABEL,
    CONNECTION_ROUTING_LABEL,
    EVENT_TRIGGER_LABEL,
    FLOW_ROLE_LABEL,
    LANE_LABEL_LABEL,
    LINE_NAMES_LABEL,
    STEP_TYPE_LABEL,
    WORKFLOW_STATUS_LABEL,
    BoundaryPosition,
    BoundarySymbol,
    ConnectionRouting,
    DrawnEvent,
    EventTrigger,
    FlowRole,
    LaneLabel,
    LineNames,
    StepType,
    WorkflowStatus,
)
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import Workflow, WorkflowLane, WorkflowStage, WorkflowStep
from app.modules.workflow_capture.record_routes import filter_steps, filter_workflows
from app.modules.workflow_capture.schemas import StepCreate, StepMove, StepUpdate, WorkflowCreate, WorkflowUpdate
from app.services import tags as tag_service
from app.services.lookups import project_or_404
from app.services.principals import principal_ref
from app.services.record_tables import PrincipalCells, find_many_by_code
from app.services.record_tables_core import (
    cached_lookup,
    enum_filter,
    enum_parser,
    int_parser,
    list_cell,
    person_parser,
    text_parser,
    uuid_filter,
)

WORKFLOW_FILTERS = frozenset({"include_archived", "status", "search", "type"})
STEP_FILTERS = frozenset({"include_archived", "workflow_id", "step_type", "search"})

_STATUS_TONES = {"Draft": "info", "Under review": "info", "Approved": "accent", "Archived": "muted"}
#: What a file shows for a call to another project's workflow: the file may be read by someone who cannot open it.
_ELSEWHERE = "A workflow in another project"
#: The answer for a workflow that does not exist and for one that may not be used, which must read the same.
WORKFLOW_REFUSED = "The workflow does not exist or cannot be used here."

Scope = Project | Organization


def _owner(scope: Scope) -> RecordOwner:
    """The record owner a table's scope stands for."""
    return RecordOwner.of_project(scope) if isinstance(scope, Project) else RecordOwner.of_organization(scope)


def _owner_of(ctx: RecordImportContext) -> RecordOwner:
    """The owner an import writes as: the project, or the organisation at the organisation tier."""
    return _owner(ctx.project if ctx.project is not None else ctx.organization)


def _payload(model: type[BaseModel], values: Mapping[str, Any]) -> Any:
    """Builds the endpoint's request payload from parsed cells.

    Raises:
        RecordCellError: The model refuses a value; the message names the field.
    """
    try:
        return model(**values)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise RecordCellError(f"{'.'.join(str(p) for p in first['loc']) or 'value'}: {first['msg']}") from None


def _rule(call: Callable[[], Any]) -> Any:
    """Runs a rule from `records`, turning a refusal into the row error the engine reports."""
    try:
        return call()
    except RuleError as exc:
        raise RecordCellError(str(exc)) from None


def _tags_column() -> RecordColumn:
    return RecordColumn("tags", "Tags", lambda t, r: list_cell(t.tags.get(r.id, [])), kind="list")


def _qualified_codes(db: Session, scope: Scope, workflow_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """`{workflow id: code}`, qualified by the owner's code for a workflow of another owner."""
    if not workflow_ids:
        return {}
    # query-order-ok: fills a dict keyed by workflow id
    rows = db.execute(
        select(Workflow.id, Workflow.unique_code, Workflow.project_id, Project.code, Organization.code)
        .outerjoin(Project, Project.id == Workflow.project_id)
        .outerjoin(Organization, Organization.id == Workflow.organization_id)
        .where(Workflow.id.in_(workflow_ids))
    ).all()
    out = {}
    for workflow_id, code, project_id, project_code, org_code in rows:
        own = project_id == scope.id if isinstance(scope, Project) else project_id is None
        out[workflow_id] = code if own else f"{project_code or org_code}-{code}"
    return out


def _workflow_by_code(ctx: RecordImportContext, text: str) -> Workflow:
    """The workflow a cell names: a code of the importing owner, or one qualified by a project's or the organisation's
    code. Whether it may be used is for the rule that receives it.

    Raises:
        RecordCellError: No such workflow. The message is the one the rules give for a workflow that may not be used, so
            an import cannot be used to learn which codes another project holds.
    """
    owner = _owner_of(ctx)
    parts = text.strip().rsplit("-", 2)
    condition = owner.holds(Workflow)
    code = text.strip()
    if len(parts) == 3:
        qualifier, code = parts[0].upper(), f"{parts[1]}-{parts[2]}"
        project_id = ctx.db.scalar(select(Project.id).where(
            Project.organization_id == owner.organization_id, func.upper(Project.code) == qualifier,
        ))
        if project_id is not None:
            condition = Workflow.project_id == project_id
        else:
            organization = ctx.db.get(Organization, owner.organization_id)
            if organization is None or (organization.code or "").upper() != qualifier:
                raise RecordCellError(WORKFLOW_REFUSED)
            condition = Workflow.organization_id == owner.organization_id
    found = ctx.db.scalar(select(Workflow).where(condition, Workflow.unique_code == code.upper()))
    if found is None:
        raise RecordCellError(WORKFLOW_REFUSED)
    return found


def _handler_parser(ctx: RecordImportContext, text: str) -> uuid.UUID | None:
    """The step a cell names by its code, among the owner's steps; whether it belongs to the row's workflow is for the
    rule that receives it."""
    if not text:
        return None
    found = ctx.db.scalar(select(WorkflowStep.id).where(
        _owner_of(ctx).holds(WorkflowStep), WorkflowStep.unique_code == text.strip().upper(),
        WorkflowStep.removed_at.is_(None),
    ))
    if found is None:
        raise RecordCellError("The step that handles failures must be a step of this workflow.")
    return found


# --- Workflows -------------------------------------------------------------


@dataclass
class _WorkflowPrepared:
    """Lookups handed to every workflow column's `get`."""

    tags: dict[uuid.UUID, list[str]]
    people: PrincipalCells
    handlers: dict[uuid.UUID, str]
    steps: dict[uuid.UUID, int]
    types: dict[uuid.UUID, workflow_types.TypeValue]


def _prepare_workflows(db: Session, scope: Scope, rows: list[Workflow]) -> _WorkflowPrepared:
    ids = [r.id for r in rows]
    steps = shapes.step_counts(db, ids)
    handler_ids = {r.default_failure_step_id for r in rows if r.default_failure_step_id}
    # query-order-ok: fills a dict keyed by step id
    handlers = {
        step_id: code for step_id, code in db.execute(
            select(WorkflowStep.id, WorkflowStep.unique_code).where(WorkflowStep.id.in_(handler_ids))
        ).all()
    } if handler_ids else {}
    return _WorkflowPrepared(
        handlers=handlers,
        tags=tag_service.tag_names_for_records(db, WORKFLOW_ARTEFACT_TYPE, ids) if ids else {},
        people=PrincipalCells.load(db, [principal_ref(r.owner_type, r.owner_id) for r in rows]),
        steps=steps, types=workflow_types.values_of(db, rows),
    )


def _filtered_workflows(db: Session, rows: list[Workflow], filters: RecordFilters) -> list[Workflow]:
    status = enum_filter(filters, "status", WorkflowStatus)
    found = filter_workflows(
        rows, status_=status.value if status else None,
        include_archived=bool(filters.flag("include_archived")), search=filters.one("search"),
    )
    return workflow_types.keep_types(db, found, filters.many("type"))


def _list_workflows(db: Session, user: User, project_id: uuid.UUID, filters: RecordFilters) -> list[Workflow]:
    owner = RecordOwner.of_project(project_or_404(db, project_id))
    return _filtered_workflows(db, records.list_workflows(db, owner), filters)


def _list_org_workflows(db: Session, user: User, organization: Organization, filters: RecordFilters) -> list[Workflow]:
    return _filtered_workflows(db, records.list_workflows(db, RecordOwner.of_organization(organization)), filters)


def _connection_routing_parser(ctx: RecordImportContext, text: str) -> ConnectionRouting | None:
    """A connection routing cell, by its label or stored value; blank leaves the default.

    Raises:
        RecordCellError: The text is neither.
    """
    if not text:
        return None
    for member in ConnectionRouting:
        if text.casefold() in (member.value, CONNECTION_ROUTING_LABEL[member.value].casefold()):
            return member
    raise RecordCellError(f"Connection routing '{text}' is not one of: {', '.join(CONNECTION_ROUTING_LABEL.values())}.")


def _boundary_symbol_parser(ctx: RecordImportContext, text: str) -> BoundarySymbol | None:
    """A boundary symbol cell, by its label or stored value; blank leaves the default.

    Raises:
        RecordCellError: The text is neither.
    """
    if not text:
        return None
    for member in BoundarySymbol:
        if text.casefold() in (member.value, BOUNDARY_SYMBOL_LABEL[member.value].casefold()):
            return member
    raise RecordCellError(f"Boundary symbol '{text}' is not one of: {', '.join(BOUNDARY_SYMBOL_LABEL.values())}.")


def _boundary_position_parser(ctx: RecordImportContext, text: str) -> BoundaryPosition | None:
    """A boundary position cell, by its label or stored value; blank leaves the default.

    Raises:
        RecordCellError: The text is neither.
    """
    if not text:
        return None
    for member in BoundaryPosition:
        if text.casefold() in (member.value, BOUNDARY_POSITION_LABEL[member.value].casefold()):
            return member
    raise RecordCellError(f"Boundary position '{text}' is not one of: {', '.join(BOUNDARY_POSITION_LABEL.values())}.")


def _line_names_parser(ctx: RecordImportContext, text: str) -> LineNames | None:
    """A line names cell, by its label or stored value; blank leaves the default.

    Raises:
        RecordCellError: The text is neither.
    """
    if not text:
        return None
    for member in LineNames:
        if text.casefold() in (member.value, LINE_NAMES_LABEL[member.value].casefold()):
            return member
    raise RecordCellError(f"Line names '{text}' is not one of: {', '.join(LINE_NAMES_LABEL.values())}.")


def _lane_label_parser(ctx: RecordImportContext, text: str) -> LaneLabel | None:
    """A lane label cell, by its label or stored value; blank leaves the default.

    Raises:
        RecordCellError: The text is neither.
    """
    if not text:
        return None
    for member in LaneLabel:
        if text.casefold() in (member.value, LANE_LABEL_LABEL[member.value].casefold()):
            return member
    raise RecordCellError(f"Lane labels '{text}' is not one of: {', '.join(LANE_LABEL_LABEL.values())}.")


def _type_parser(ctx: RecordImportContext, text: str) -> str | None:
    """A type cell: the type's name, or `None` for no type. Whether the owner's list has it is checked where the row is
    written, so an unchanged cell never fails for a type that was disabled after the workflow took it."""
    return text.strip() or None


def _type_id(ctx: RecordImportContext, name: str | None) -> uuid.UUID | None:
    """The entry of the owner's list a type name stands for.

    Raises:
        RecordCellError: The list has no such type.
    """
    if name is None:
        return None
    found = workflow_types.columns_for_name(ctx.db, _owner_of(ctx), name)
    if found is None:
        offered = ", ".join(workflow_types.effective_names(ctx.db, _owner_of(ctx))) or "none"
        raise RecordCellError(f"Type '{name}' is not one of: {offered}.")
    return found["project_type_id"] or found["org_type_id"]


def _workflow_columns(db: Session, scope: Scope) -> list[RecordColumn]:
    return [
        RecordColumn("title", "Title", lambda t, r: r.title, text_parser, required=True),
        RecordColumn("type", "Type", lambda t, r: t.types[r.id].name or "", _type_parser),
        RecordColumn("purpose", "Purpose", lambda t, r: r.purpose, text_parser, markdown=True),
        RecordColumn("description", "Description", lambda t, r: r.description, text_parser, markdown=True),
        RecordColumn(
            "default_failure", "Default failure mode", lambda t, r: r.default_failure_description, text_parser,
            markdown=True,
        ),
        RecordColumn(
            "default_failure_step", "Failure handled by",
            lambda t, r: t.handlers.get(r.default_failure_step_id, "") if r.default_failure_step_id else "",
            _handler_parser,
        ),
        RecordColumn(
            "lane_label", "Lane labels", lambda t, r: LANE_LABEL_LABEL[r.lane_label],
            _lane_label_parser, kind="enum", editable=True,
            choices=tuple(LANE_LABEL_LABEL.values()),
        ),
        RecordColumn(
            "line_names", "Line names", lambda t, r: LINE_NAMES_LABEL[r.line_names],
            _line_names_parser, kind="enum", editable=True,
            choices=tuple(LINE_NAMES_LABEL.values()),
        ),
        RecordColumn(
            "connection_routing", "Connection routing", lambda t, r: CONNECTION_ROUTING_LABEL[r.connection_routing],
            _connection_routing_parser, kind="enum", editable=True,
            choices=tuple(CONNECTION_ROUTING_LABEL.values()),
        ),
        RecordColumn(
            "boundary_symbol", "Boundary event symbol", lambda t, r: BOUNDARY_SYMBOL_LABEL[r.boundary_symbol],
            _boundary_symbol_parser, kind="enum", editable=True,
            choices=tuple(BOUNDARY_SYMBOL_LABEL.values()),
        ),
        RecordColumn(
            "boundary_position", "Boundary event position", lambda t, r: BOUNDARY_POSITION_LABEL[r.boundary_position],
            _boundary_position_parser, kind="enum", editable=True,
            choices=tuple(BOUNDARY_POSITION_LABEL.values()),
        ),
        RecordColumn(
            "owner", "Owner", lambda t, r: t.people.text(r.owner_type, r.owner_id), person_parser("owner"), kind="principal",
        ),
        RecordColumn(
            "status", "Status", lambda t, r: WORKFLOW_STATUS_LABEL[r.served_status], kind="enum", tones=_STATUS_TONES,
        ),
        RecordColumn("steps", "Steps", lambda t, r: str(t.steps.get(r.id, 0)), kind="number"),
        _tags_column(),
    ]


def _create_workflow(ctx: RecordImportContext, values: Mapping[str, Any]) -> Workflow:
    if values.get("default_failure_step"):
        raise RecordCellError("A new workflow has no steps, so none can handle failures yet.")
    payload = _payload(WorkflowCreate, {
        "title": values.get("title", ""), "purpose": values.get("purpose", ""),
        "description": values.get("description", ""),
        "lane_label": values.get("lane_label") or LaneLabel.NAME,
        "line_names": values.get("line_names") or LineNames.HEADER,
        "connection_routing": values.get("connection_routing") or ConnectionRouting.MERGE,
        "boundary_symbol": values.get("boundary_symbol") or BoundarySymbol.CROSS,
        "boundary_position": values.get("boundary_position") or BoundaryPosition.ON_EDGE,
        "default_failure_description": values.get("default_failure", ""),
        "owner": values.get("owner"),
        "workflow_type_id": _type_id(ctx, values.get("type")),
    })
    return _rule(lambda: records.create_workflow(ctx.db, _owner_of(ctx), ctx.user, payload))


def _update_workflow(ctx: RecordImportContext, workflow: Workflow, values: Mapping[str, Any]) -> None:
    fields: dict[str, Any] = {}
    for key, name in (
        ("title", "title"), ("purpose", "purpose"), ("description", "description"),
        ("lane_label", "lane_label"), ("line_names", "line_names"), ("connection_routing", "connection_routing"),
        ("boundary_symbol", "boundary_symbol"), ("boundary_position", "boundary_position"),
        ("owner", "owner"),
        ("default_failure", "default_failure_description"), ("default_failure_step", "default_failure_step_id"),
    ):
        if key in values:
            fields[name] = values[key]
    if "type" in values and (values["type"] or "").casefold() != (workflow_types.name_of(ctx.db, workflow) or "").casefold():
        fields["workflow_type_id"] = _type_id(ctx, values["type"])
    if not fields:
        return
    payload = _payload(WorkflowUpdate, {"row_version": workflow.row_version, **fields})
    _rule(lambda: records.update_workflow(ctx.db, _owner_of(ctx), ctx.user, workflow.id, payload))


def _finder(model: type[Workflow] | type[WorkflowStep], *, organization: bool) -> Callable[[Session, Any, str], Any | None]:
    """The provider's `find`: the record of the project (or organisation) with a code; a deleted step is not found."""

    def find(db: Session, scope: Any, code: str) -> Any | None:
        owner_column = model.organization_id if organization else model.project_id
        conditions = [owner_column == scope.id, model.unique_code == code.upper()]
        if model is WorkflowStep:
            conditions.append(WorkflowStep.removed_at.is_(None))
        return db.scalar(select(model).where(*conditions))

    return find


def _count_workflows(db: Session, user: User, project_id: uuid.UUID) -> int:
    return int(db.scalar(select(func.count()).select_from(Workflow).where(
        Workflow.project_id == project_id, Workflow.in_use,
    )) or 0)


def _may(permission: str) -> Callable[[Session, User, uuid.UUID], bool]:
    """Whether the person passes the endpoints' own authoring check in a project."""

    def check(db: Session, user: User, project_id: uuid.UUID) -> bool:
        return may_author(db, user, RecordOwner.of_project(project_or_404(db, project_id)), permission)

    return check


def _may_in_organization(permission: str) -> Callable[[Session, User, uuid.UUID], bool]:
    """Whether the person passes the endpoints' own authoring check in an organisation."""

    def check(db: Session, user: User, organization_id: uuid.UUID) -> bool:
        organization = db.get(Organization, organization_id)
        return organization is not None and may_author(db, user, RecordOwner.of_organization(organization), permission)

    return check


WORKFLOW_TABLE = RecordTableProvider(
    title_column="title",
    label="Workflows",
    columns=_workflow_columns,
    list_records=_list_workflows,
    find=_finder(Workflow, organization=False),
    find_many=find_many_by_code(Workflow, "project_id"),
    prepare=_prepare_workflows,
    create=_create_workflow,
    update=_update_workflow,
    filter_params=WORKFLOW_FILTERS,
    gate=(WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY),
    can_create=_may(WORKFLOW_MANAGE_PERMISSION),
    can_update=_may(WORKFLOW_MANAGE_PERMISSION),
    count=_count_workflows,
    organization=OrganizationRecordTable(
        subcomponent=ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY,
        columns=_workflow_columns,
        list_records=_list_org_workflows,
        find=_finder(Workflow, organization=True),
        find_many=find_many_by_code(Workflow, "organization_id"),
        prepare=_prepare_workflows,
        create=_create_workflow,
        update=_update_workflow,
        filter_params=WORKFLOW_FILTERS,
        can_create=_may_in_organization(WORKFLOW_MANAGE_PERMISSION),
        can_update=_may_in_organization(WORKFLOW_MANAGE_PERMISSION),
    ),
)


# --- Steps -----------------------------------------------------------------


@dataclass
class _StepPrepared:
    """Lookups handed to every step column's `get`."""

    tags: dict[uuid.UUID, list[str]]
    workflows: dict[uuid.UUID, str]
    parents: dict[uuid.UUID, str]
    lanes: dict[uuid.UUID, str]
    stages: dict[uuid.UUID, str]
    calls: dict[uuid.UUID, str]
    numbers: dict[str, str]


def _call_cells(db: Session, scope: Scope, workflow_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """`{called workflow id: cell}`: the workflow's code, or a note for another project's."""
    if not workflow_ids:
        return {}
    # query-order-ok: fills a dict keyed by workflow id
    rows = db.execute(select(Workflow.id, Workflow.project_id).where(Workflow.id.in_(workflow_ids))).all()
    own_project = scope.id if isinstance(scope, Project) else None
    codes = _qualified_codes(db, scope, {workflow_id for workflow_id, _ in rows})
    return {
        workflow_id: _ELSEWHERE if project_id not in (None, own_project) else codes[workflow_id]
        for workflow_id, project_id in rows
    }


class _Unchanged:
    """A cell that leaves the record's value as it is."""


def _call_parser(ctx: RecordImportContext, text: str) -> uuid.UUID | _Unchanged | None:
    """The workflow a cell names by its code; whether the step may call it is for the rule that receives it.

    Raises:
        RecordCellError: No such workflow, in the words the rules use for one that may not be called.
    """
    if not text:
        return None
    if text.strip() == _ELSEWHERE:
        return _Unchanged()
    try:
        return _workflow_by_code(ctx, text).id
    except RecordCellError:
        raise RecordCellError(CALL_REFUSED) from None


def _prepare_steps(db: Session, scope: Scope, rows: list[WorkflowStep]) -> _StepPrepared:
    ids = [r.id for r in rows]
    workflow_ids = {r.workflow_id for r in rows}
    lane_ids = {r.lane_id for r in rows if r.lane_id}
    parent_ids = {r.parent_step_id for r in rows if r.parent_step_id}
    held_workflows = list(
        db.scalars(select(Workflow).where(Workflow.id.in_(workflow_ids)).order_by(Workflow.id))
    ) if workflow_ids else []
    workflows = {workflow.id: workflow.unique_code for workflow in held_workflows}
    numbers = {
        step_id: number
        for held in shapes.load_many(db, held_workflows, with_flows=False).values()
        for step_id, number in held.resolved.numbers.items()
    } if held_workflows else {}
    # query-order-ok: fills a dict keyed by step id
    parents = {
        step_id: code for step_id, code in db.execute(
            select(WorkflowStep.id, WorkflowStep.unique_code).where(WorkflowStep.id.in_(parent_ids))
        ).all()
    } if parent_ids else {}
    lanes = {
        lane.id: lane.name for lane in db.scalars(select(WorkflowLane).where(WorkflowLane.id.in_(lane_ids)))
    } if lane_ids else {}
    stage_ids = {r.stage_id for r in rows if r.stage_id}
    stages = {
        stage.id: stage.name for stage in db.scalars(select(WorkflowStage).where(WorkflowStage.id.in_(stage_ids)))
    } if stage_ids else {}
    return _StepPrepared(
        tags=tag_service.tag_names_for_records(db, STEP_ARTEFACT_TYPE, ids) if ids else {}, workflows=workflows,
        parents=parents, lanes=lanes, stages=stages,
        calls=_call_cells(db, scope, {r.called_workflow_id for r in rows if r.called_workflow_id}),
        numbers=numbers,
    )


def _filtered_steps(db: Session, owner: RecordOwner, filters: RecordFilters) -> list[WorkflowStep]:
    step_type = enum_filter(filters, "step_type", StepType)
    found = records.list_steps(
        db, owner, workflow_id=uuid_filter(filters, "workflow_id"),
        include_archived=bool(filters.flag("include_archived")),
    )
    return filter_steps(found, step_type=step_type.value if step_type else None, search=filters.one("search"))


def _list_steps(db: Session, user: User, project_id: uuid.UUID, filters: RecordFilters) -> list[WorkflowStep]:
    return _filtered_steps(db, RecordOwner.of_project(project_or_404(db, project_id)), filters)


def _list_org_steps(db: Session, user: User, organization: Organization, filters: RecordFilters) -> list[WorkflowStep]:
    return _filtered_steps(db, RecordOwner.of_organization(organization), filters)


_FLOW_ROLE_BY_TEXT = {
    text.casefold(): FlowRole(value) for value, label in FLOW_ROLE_LABEL.items() for text in (label, value)
}


def _flow_role_parser(ctx: RecordImportContext, text: str) -> FlowRole | None:
    """A flow role cell written by its label (`Ends the flow here`); the raw value is accepted too.

    Raises:
        RecordCellError: The text names no flow role.
    """
    if not text:
        return None
    found = _FLOW_ROLE_BY_TEXT.get(text.casefold())
    if found is None:
        raise RecordCellError(f"Flow role '{text}' is not one of: {', '.join(FLOW_ROLE_LABEL.values())}.")
    return found


_TRIGGER_BY_TEXT = {
    text.casefold(): EventTrigger(value) for value, label in EVENT_TRIGGER_LABEL.items() for text in (label, value)
}


def _trigger_parser(ctx: RecordImportContext, text: str) -> EventTrigger | None:
    """A trigger cell written by its label (`Message or input`); the raw value is accepted too.

    Raises:
        RecordCellError: The text names no trigger.
    """
    if not text:
        return None
    found = _TRIGGER_BY_TEXT.get(text.casefold())
    if found is None:
        raise RecordCellError(f"Trigger '{text}' is not one of: {', '.join(EVENT_TRIGGER_LABEL.values())}.")
    return found


def _step_columns(db: Session, scope: Scope) -> list[RecordColumn]:
    return [
        RecordColumn("step_number", "Step number", lambda t, r: t.numbers.get(str(r.id), "")),
        RecordColumn("name", "Name", lambda t, r: r.name, text_parser, required=True),
        RecordColumn("description", "Description", lambda t, r: r.description, text_parser, markdown=True),
        RecordColumn(
            "step_type", "Type", lambda t, r: STEP_TYPE_LABEL[r.step_type], enum_parser(StepType, "Type"), kind="enum",
            editable=True, choices=tuple(STEP_TYPE_LABEL.values()),
        ),
        RecordColumn(
            "flow_role", "Flow role", lambda t, r: FLOW_ROLE_LABEL[r.flow_role], _flow_role_parser, kind="enum",
            editable=True, choices=tuple(FLOW_ROLE_LABEL.values()),
        ),
        RecordColumn(
            "trigger", "Trigger", lambda t, r: EVENT_TRIGGER_LABEL[r.trigger], _trigger_parser, kind="enum",
            editable=True, choices=tuple(EVENT_TRIGGER_LABEL.values()),
        ),
        RecordColumn("trigger_detail", "Waits for", lambda t, r: r.trigger_detail, text_parser, editable=True),
        RecordColumn("workflow", "Workflow", lambda t, r: t.workflows[r.workflow_id], text_parser, required=True),
        RecordColumn(
            "parent", "Parent step", lambda t, r: t.parents.get(r.parent_step_id, "") if r.parent_step_id else "",
            text_parser,
        ),
        RecordColumn("lane", "Lane", lambda t, r: t.lanes.get(r.lane_id, "") if r.lane_id else "", text_parser),
        RecordColumn("stage", "Stage", lambda t, r: t.stages.get(r.stage_id, "") if r.stage_id else "", text_parser),
        RecordColumn("position", "Position", lambda t, r: str(r.position + 1), int_parser("Position"), kind="number"),
        RecordColumn(
            "calls", "Calls", lambda t, r: t.calls.get(r.called_workflow_id, "") if r.called_workflow_id else "",
            _call_parser,
        ),
        _tags_column(),
    ]


def _lane_id(ctx: RecordImportContext, workflow_id: uuid.UUID, name: str) -> uuid.UUID | None:
    """The lane of the workflow with this name; blank means none.

    Raises:
        RecordCellError: The workflow has no such lane.
    """
    if not name:
        return None
    lanes = cached_lookup(ctx, f"lanes:{workflow_id}", lambda: {
        lane.name.casefold(): lane.id
        for lane in ctx.db.scalars(
            select(WorkflowLane).where(WorkflowLane.workflow_id == workflow_id).order_by(WorkflowLane.id)
        )
    })
    if name.casefold() not in lanes:
        raise RecordCellError(f"The workflow has no lane named '{name}'.")
    return lanes[name.casefold()]


def _stage_id(ctx: RecordImportContext, workflow_id: uuid.UUID, name: str) -> uuid.UUID | None:
    """The stage of the workflow with this name; blank means none.

    Raises:
        RecordCellError: The workflow has no such stage.
    """
    if not name:
        return None
    stages = cached_lookup(ctx, f"stages:{workflow_id}", lambda: {
        stage.name.casefold(): stage.id
        for stage in ctx.db.scalars(
            select(WorkflowStage).where(WorkflowStage.workflow_id == workflow_id).order_by(WorkflowStage.id)
        )
    })
    if name.casefold() not in stages:
        raise RecordCellError(f"The workflow has no stage named '{name}'.")
    return stages[name.casefold()]


def _parent_id(ctx: RecordImportContext, workflow_id: uuid.UUID, code: str) -> uuid.UUID | None:
    """The step of the workflow with this code; blank means the top level.

    Raises:
        RecordCellError: The workflow has no such step.
    """
    if not code:
        return None
    found = ctx.db.scalar(select(WorkflowStep.id).where(
        WorkflowStep.workflow_id == workflow_id, WorkflowStep.unique_code == code.strip().upper(),
        WorkflowStep.removed_at.is_(None),
    ))
    if found is None:
        raise RecordCellError(f"The workflow has no step with the code '{code}'.")
    return found


def _create_step(ctx: RecordImportContext, values: Mapping[str, Any]) -> WorkflowStep:
    if not values.get("workflow"):
        raise RecordCellError("A workflow code is required.")
    workflow = _workflow_by_code(ctx, values["workflow"])
    try:
        records.get_workflow(ctx.db, _owner_of(ctx), workflow.id)
    except RuleError:
        raise RecordCellError(WORKFLOW_REFUSED) from None
    position = values.get("position")
    payload = _payload(StepCreate, {
        "name": values.get("name", ""), "description": values.get("description", ""),
        "step_type": values.get("step_type") or StepType.TASK,
        "flow_role": values.get("flow_role") or FlowRole.AUTOMATIC,
        "trigger": values.get("trigger") or EventTrigger.NONE, "trigger_detail": values.get("trigger_detail", ""),
        "parent_step_id": _parent_id(ctx, workflow.id, values.get("parent", "")),
        "lane_id": _lane_id(ctx, workflow.id, values.get("lane", "")),
        "stage_id": _stage_id(ctx, workflow.id, values.get("stage", "")),
        "position": max(position - 1, 0) if position is not None else None,
        "called_workflow_id": None if isinstance(values.get("calls"), _Unchanged) else values.get("calls"),
    })
    return _rule(lambda: records.add_step(ctx.db, _owner_of(ctx), ctx.user, workflow.id, payload))


def _update_step(ctx: RecordImportContext, step: WorkflowStep, values: Mapping[str, Any]) -> None:
    code = _prepare_steps(ctx.db, ctx.project or ctx.organization, [step]).workflows[step.workflow_id]
    if values.get("workflow") and _workflow_by_code(ctx, values["workflow"]).unique_code != code:
        raise RecordCellError("A step cannot be moved to another workflow.")
    settable = ("name", "description", "step_type", "flow_role", "trigger", "trigger_detail")
    fields: dict[str, Any] = {key: values[key] for key in settable if key in values}
    if "lane" in values:
        fields["lane_id"] = _lane_id(ctx, step.workflow_id, values["lane"])
    if "stage" in values:
        fields["stage_id"] = _stage_id(ctx, step.workflow_id, values["stage"])
    if "calls" in values and not isinstance(values["calls"], _Unchanged):
        fields["called_workflow_id"] = values["calls"]
    if fields:
        payload = _payload(StepUpdate, {"row_version": step.row_version, **fields})
        step = _rule(lambda: records.update_step(ctx.db, _owner_of(ctx), ctx.user, step.id, payload))
    parent = _parent_id(ctx, step.workflow_id, values["parent"]) if "parent" in values else step.parent_step_id
    position = None if values.get("position") is None else max(values["position"] - 1, 0)
    if parent != step.parent_step_id or (position is not None and position != step.position):
        move = _payload(StepMove, {"parent_step_id": parent, "position": position})
        _rule(lambda: records.move_step(ctx.db, _owner_of(ctx), ctx.user, step.id, move))


def _count_steps(db: Session, user: User, project_id: uuid.UUID) -> int:
    return int(db.scalar(
        select(func.count()).select_from(WorkflowStep)
        .join(Workflow, Workflow.id == WorkflowStep.workflow_id)
        .where(
            WorkflowStep.project_id == project_id, WorkflowStep.removed_at.is_(None),
            Workflow.in_use,
        )
    ) or 0)


#: How the outline names an event's drawing (`outline.Resolved.event_looks`), where the table's Type says only "Event".
_EVENT_LOOK_LABEL = {
    DrawnEvent.START.value: "Start event", DrawnEvent.INTERMEDIATE.value: "Intermediate event", DrawnEvent.END.value: "End event",
}


def _step_place_values(key: str) -> Callable[[SortRequest], dict[uuid.UUID, str]]:
    """The outline's Type, Pool, Lane or Stage sort: the type by how the step is drawn, a place by the one the step sits
    in, its parent's when it has none of its own."""

    def values(request: SortRequest) -> dict[uuid.UUID, str]:
        db = request.db
        workflow_ids = {step.workflow_id for step in request.records}
        workflows = list(db.scalars(select(Workflow).where(Workflow.id.in_(workflow_ids)).order_by(Workflow.id))) if workflow_ids else []
        # How an event is drawn depends on the connections; a place does not.
        loaded = shapes.load_many(db, workflows, with_flows=key == "type")
        names = {workflow_id: shapes.names_of(held) for workflow_id, held in loaded.items()}
        found: dict[uuid.UUID, str] = {}
        for step in request.records:
            resolved, step_id = loaded[step.workflow_id].resolved, str(step.id)
            if key == "type":
                look = resolved.event_looks.get(step_id)
                found[step.id] = _EVENT_LOOK_LABEL[look] if look else STEP_TYPE_LABEL[step.step_type]
            elif step_id in resolved.effective:
                found[step.id] = names[step.workflow_id].get(getattr(resolved.effective[step_id], f"{key}_id") or "", "")
        return found

    return values


def _call_values(request: SortRequest) -> dict[uuid.UUID, str]:
    """The outline's Calls sort: the title of the workflow a step calls; none for one of another project, whose title the
    file does not disclose either."""
    prepared: _StepPrepared = request.prepared
    called = {s.id: s.called_workflow_id for s in request.records if s.called_workflow_id}
    open_ids = {workflow_id for workflow_id in called.values() if prepared.calls.get(workflow_id) != _ELSEWHERE}
    # query-order-ok: fills a dict keyed by workflow id
    titles = dict(request.db.execute(select(Workflow.id, Workflow.title).where(Workflow.id.in_(open_ids))).tuples().all())
    return {step_id: titles.get(workflow_id, "") for step_id, workflow_id in called.items()}


def _trigger_text(_prepared: _StepPrepared, step: WorkflowStep) -> str | None:
    """What an event waits for as the outline writes it (`Timer: 3 days`); `None` for a step with no trigger."""
    if step.trigger == EventTrigger.NONE.value:
        return None
    label = EVENT_TRIGGER_LABEL[step.trigger]
    return f"{label}: {step.trigger_detail}" if step.trigger_detail else label


STEP_TABLE = RecordTableProvider(
    title_column="name",
    sort_keys={"trigger": _trigger_text},
    sort_aliases={"number": "step_number"},
    sort_lookups={**{key: _step_place_values(key) for key in ("type", "pool", "lane", "stage")}, "calls": _call_values},
    label="Steps",
    columns=_step_columns,
    list_records=_list_steps,
    find=_finder(WorkflowStep, organization=False),
    find_many=find_many_by_code(WorkflowStep, "project_id", WorkflowStep.removed_at.is_(None)),
    prepare=_prepare_steps,
    create=_create_step,
    update=_update_step,
    filter_params=STEP_FILTERS,
    gate=(WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY),
    can_create=_may(STEP_MANAGE_PERMISSION),
    can_update=_may(STEP_MANAGE_PERMISSION),
    count=_count_steps,
    organization=OrganizationRecordTable(
        subcomponent=ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY,
        columns=_step_columns,
        list_records=_list_org_steps,
        find=_finder(WorkflowStep, organization=True),
        find_many=find_many_by_code(WorkflowStep, "organization_id", WorkflowStep.removed_at.is_(None)),
        prepare=_prepare_steps,
        create=_create_step,
        update=_update_step,
        filter_params=STEP_FILTERS,
        can_create=_may_in_organization(STEP_MANAGE_PERMISSION),
        can_update=_may_in_organization(STEP_MANAGE_PERMISSION),
    ),
)

RECORD_TABLES: dict[str, RecordTableProvider] = {WORKFLOW_ARTEFACT_TYPE: WORKFLOW_TABLE, STEP_ARTEFACT_TYPE: STEP_TABLE}

NOT_IMPORTABLE: dict[str, str] = {}
