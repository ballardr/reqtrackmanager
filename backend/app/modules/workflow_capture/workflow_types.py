"""
Module: modules.workflow_capture.workflow_types

The workflow type: a classification a project (and the organisation) keeps as a list, which a Traceability rule, an
approval right and the workflows list select by.

Responsibilities:
- `WORKFLOW_TYPES`: the list, a `TypeVocabulary` (organisation list, a project's rename, reorder, disable, add and hide),
  seeded with three defaults for each new organisation.
- Turn a type chosen in a form into the workflow's columns (`columns_for`) and read a workflow's type name in bulk
  (`names_of`).
- Carry a workflow's type in a kept version and put it back (`content_entry`, `resolve_content`): resolved by id, then
  by name in the target's list, else cleared.
- The seams a type offers other modules: the record sub-type, the sub-type names a rule or approval right may name, the
  step rule condition.

Design decisions:
- A project with no configuration of its own shows its nearest ancestor's list, else the organisation's.
- A project workflow references a project row (which may stand for an organisation type); an organisation workflow
  references an organisation type. A type in use cannot be deleted.
- A type carries no behaviour of its own: a rule or approval right that names it does. Selection is by name.
- A type chosen for a workflow must be enabled in the project; a workflow already holding one keeps it when the
  type is later disabled, hidden or renamed.

Dependencies: core `services.type_vocabulary`; this module's models.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.modules.registry import lookup_memo
from app.modules.workflow_capture import settings
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import WORKFLOW_ARTEFACT_TYPE
from app.modules.workflow_capture.enums import TypeRule
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import (
    ProjectWorkflowType,
    Workflow,
    WorkflowStep,
    WorkflowTypeDefinition,
    WorkflowVersion,
)
from app.services.type_vocabulary import EffectiveType, TypeVocabulary

#: Longest definition a type carries.
DEFINITION_MAX = 2000
#: The audit entity types of a change to the organisation's list and to a project's.
ORG_ENTITY_TYPE = "workflow_type_definition"
PROJECT_ENTITY_TYPE = "workflow_type"

#: The types every new organisation starts with, and what each means.
DEFAULT_TYPES: tuple[tuple[str, str], ...] = (
    ("Data flow", "How data moves between systems, stores and processes, from input to output."),
    ("User interaction", "How a person and a system exchange steps, such as screens, requests and responses."),
    ("People and systems", "How work passes between people and systems across roles and handoffs."),
)


def clean_definition(value: str | None) -> str | None:
    """A definition without surrounding blanks; a blank one is `None` (no definition)."""
    return (value or "").strip() or None


def _clean_extra(column: str, value: Any) -> Any:
    """`TypeVocabulary.clean_extra`: the only extra column is the definition.

    Raises:
        ValueError: The definition is too long.
    """
    cleaned = clean_definition(value)
    if cleaned is not None and len(cleaned) > DEFINITION_MAX:
        raise ValueError(f"A definition is at most {DEFINITION_MAX} characters.")
    return cleaned


def _org_type_in_use(db: Session, type_id: uuid.UUID) -> bool:
    """Whether an organisation's workflow or a kept version names the organisation type."""
    if db.scalar(select(Workflow.id).where(Workflow.org_type_id == type_id).limit(1)) is not None:
        return True
    return db.scalar(
        select(WorkflowVersion.id).where(WorkflowVersion.content["org_type_id"].astext == str(type_id)).limit(1)
    ) is not None


def _project_type_in_use(db: Session, type_id: uuid.UUID) -> bool:
    """Whether a workflow or a kept version names the project's type row."""
    if db.scalar(select(Workflow.id).where(Workflow.project_type_id == type_id).limit(1)) is not None:
        return True
    return db.scalar(
        select(WorkflowVersion.id).where(WorkflowVersion.content["project_type_id"].astext == str(type_id)).limit(1)
    ) is not None


WORKFLOW_TYPES = TypeVocabulary(
    kind="workflow_type", label="Workflow type", org_model=WorkflowTypeDefinition, project_model=ProjectWorkflowType,
    default_names=tuple(name for name, _ in DEFAULT_TYPES), org_type_in_use=_org_type_in_use,
    project_type_in_use=_project_type_in_use, inherit_from_ancestors=True, extra_columns=("definition",),
    clean_extra=_clean_extra, subtype_of=WORKFLOW_ARTEFACT_TYPE,
)


def seed_org_defaults(db: Session, organization_id: uuid.UUID) -> None:
    """`ModuleDefinition.on_org_created`: gives a new organisation the three default types with their definitions."""
    for order, (name, definition) in enumerate(DEFAULT_TYPES):
        db.add(WorkflowTypeDefinition(
            organization_id=organization_id, name=name, sort_order=order, is_active=True, definition=definition,
        ))


# --- Choosing a type -------------------------------------------------------


def effective_names(db: Session, owner: RecordOwner) -> list[str]:
    """The names of the types the owner offers a new workflow, in order: a project's enabled effective list, or the
    organisation's active types."""
    if owner.project is not None:
        return [e.name for e in WORKFLOW_TYPES.resolve_effective(db, owner.project.id, owner.organization_id) if e.is_enabled]
    return [t.name for t in WORKFLOW_TYPES.active_org_types(db, owner.organization_id)]


def columns_for(db: Session, owner: RecordOwner, type_id: uuid.UUID | None) -> dict[str, uuid.UUID | None]:
    """The workflow columns that hold the type chosen in a form.

    Args:
        db: Active session.
        owner: Who owns the workflow.
        type_id: An entry of the owner's list (an effective entry's id for a project; an organisation type's id for an
            organisation), or `None` for no type.

    Returns:
        `{"project_type_id": ..., "org_type_id": ...}`, one of them set at most.

    Raises:
        RuleError: 400 when the id is not an enabled type of the owner's list.
    """
    if type_id is None:
        return {"project_type_id": None, "org_type_id": None}
    if owner.project is not None:
        try:
            row = WORKFLOW_TYPES.usable_row_id(db, owner.project.id, owner.organization_id, type_id)
        except ValueError as exc:
            raise RuleError(str(exc), 400) from exc
        return {"project_type_id": row, "org_type_id": None}
    found = db.get(WorkflowTypeDefinition, type_id)
    if found is None or found.organization_id != owner.organization_id or not found.is_active:
        raise RuleError("This is not a valid Workflow type for this organisation.", 400)
    return {"project_type_id": None, "org_type_id": found.id}


def columns_for_name(db: Session, owner: RecordOwner, name: Any) -> dict[str, uuid.UUID | None] | None:
    """The workflow columns for the enabled type of the owner's list called `name` (case-insensitive), or `None` when
    the list has none like it. Nothing is added to the list."""
    wanted = str(name or "").strip().casefold()
    if not wanted:
        return None
    if owner.project is not None:
        found = next((
            e for e in WORKFLOW_TYPES.resolve_effective(db, owner.project.id, owner.organization_id)
            if e.is_enabled and e.name.casefold() == wanted
        ), None)
        if found is None:
            return None
        row = WORKFLOW_TYPES.usable_row_id(db, owner.project.id, owner.organization_id, found.id)
        return {"project_type_id": row, "org_type_id": None}
    org = next((t for t in WORKFLOW_TYPES.active_org_types(db, owner.organization_id) if t.name.casefold() == wanted), None)
    return None if org is None else {"project_type_id": None, "org_type_id": org.id}


def owner_of(db: Session, workflow: Workflow) -> RecordOwner:
    """The `RecordOwner` of a stored workflow."""
    if workflow.project_id is not None:
        project = db.get(Project, workflow.project_id)
        assert project is not None
        return RecordOwner.of_project(project)
    organization = db.get(Organization, workflow.organization_id)
    assert organization is not None
    return RecordOwner.of_organization(organization)


@dataclass(frozen=True)
class TypeValue:
    """A workflow's type as a reader is shown it.

    Attributes:
        id: The id of the entry a form selects (the project row, or the organisation type); `None` for no type.
        name: Its effective name.
    """

    id: uuid.UUID | None
    name: str | None


@lookup_memo
def _held(db: Session, org_type_id: uuid.UUID | None, project_type_id: uuid.UUID | None) -> tuple[str | None, str | None]:
    """The name and the definition in effect for one reference, from one read of the two lookup tables.

    Args:
        db: Active session.
        org_type_id: The organisation type a workflow of the organisation holds.
        project_type_id: The project's entry a workflow of the project holds.

    Returns:
        `(name, definition)`; both `None` for no reference or one that no longer exists.
    """
    if project_type_id is not None:
        row = db.get(ProjectWorkflowType, project_type_id)
        if row is None:
            return None, None
        org = db.get(WorkflowTypeDefinition, row.org_type_id) if row.org_type_id else None
        name = row.name_override if row.name_override is not None else (org.name if org is not None else None)
        definition = row.definition if row.definition is not None else (org.definition if org is not None else None)
        return name, definition
    if org_type_id is not None:
        org = db.get(WorkflowTypeDefinition, org_type_id)
        return (org.name, org.definition) if org is not None else (None, None)
    return None, None


def values_of(db: Session, workflows: Sequence[Workflow]) -> dict[uuid.UUID, TypeValue]:
    """Each workflow's type, for many workflows in two statements (the names, then the organisation types behind them).

    Returns:
        `{workflow id: type}` for every workflow given; a workflow with none maps to `TypeValue(None, None)`.
    """
    refs = {(w.org_type_id, w.project_type_id) for w in workflows if w.org_type_id or w.project_type_id}
    if len(refs) == 1:
        (org_type_id, project_type_id), = refs
        names = {(org_type_id, project_type_id): _held(db, org_type_id, project_type_id)[0]}
    else:
        names = WORKFLOW_TYPES.display_names(db, refs) if refs else {}
    return {
        w.id: TypeValue(w.project_type_id or w.org_type_id, names.get((w.org_type_id, w.project_type_id)))
        for w in workflows
    }


def keep_types(db: Session, workflows: list[Workflow], names: Sequence[str]) -> list[Workflow]:
    """The workflows whose type is one of `names` (case-insensitive); all of them when `names` is empty. A type is found by
    name so the filter serves a list across nested projects and the organisation's workflows."""
    wanted = {name.casefold() for name in names if name.strip()}
    if not wanted:
        return workflows
    held = values_of(db, workflows)
    return [w for w in workflows if (held[w.id].name or "").casefold() in wanted]


def name_of(db: Session, workflow: Workflow) -> str | None:
    """The workflow's type name, or `None`."""
    return _held(db, workflow.org_type_id, workflow.project_type_id)[0]


def definition_of(db: Session, workflow: Workflow) -> str | None:
    """The definition in effect for the workflow's type, or `None`."""
    return _held(db, workflow.org_type_id, workflow.project_type_id)[1]


# --- A type in a kept version ----------------------------------------------


def content_entry(db: Session, workflow: Workflow) -> dict[str, str | None]:
    """The type as a kept version holds it: the name and the ids."""
    return {
        "type_name": name_of(db, workflow),
        "project_type_id": str(workflow.project_type_id) if workflow.project_type_id else None,
        "org_type_id": str(workflow.org_type_id) if workflow.org_type_id else None,
    }


def required_on_create(db: Session, owner: RecordOwner) -> bool:
    """Whether the owner's type rule refuses a new workflow with no type."""
    return settings.resolve(db, owner, settings.TYPE_RULE).value == TypeRule.REQUIRED_ON_CREATE.value


def value_of_content(db: Session, content: Mapping[str, Any]) -> tuple[TypeValue, str | None]:
    """The type a kept version holds, and its definition now: the id the version names (the project row, else the
    organisation type), the name it was kept with, and the definition of that type if it still exists."""
    row_id = _uuid(content.get("project_type_id")) or _uuid(content.get("org_type_id"))
    name = content.get("type_name")
    definition: str | None = None
    if row_id is not None:
        stand_in = Workflow(
            project_type_id=_uuid(content.get("project_type_id")), org_type_id=_uuid(content.get("org_type_id")),
        )
        definition = definition_of(db, stand_in)
    return TypeValue(row_id, name), definition


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None


def _project_candidates(db: Session, content: Mapping[str, Any]) -> tuple[list[uuid.UUID], bool]:
    """The ids a copy's type may be found by, in order, and whether a project-only type is named (which has no id that
    another project or the organisation can use)."""
    ids: list[uuid.UUID] = []
    local = False
    row_id = _uuid(content.get("project_type_id"))
    if row_id is not None:
        ids.append(row_id)
        row = db.get(ProjectWorkflowType, row_id)
        if row is not None and row.org_type_id is not None:
            ids.append(row.org_type_id)
        elif row is not None:
            local = True
    org_id = _uuid(content.get("org_type_id"))
    if org_id is not None:
        ids.append(org_id)
    return ids, local


def resolve_content(
    db: Session, owner: RecordOwner, content: Mapping[str, Any], *, current: Workflow | None = None,
) -> tuple[dict[str, uuid.UUID | None], str | None]:
    """The type columns a copy's content gives a workflow of `owner`.

    The type the workflow already holds is kept when the copy names it (a version may be put back whatever happened to
    the list since). Otherwise the copy's ids are tried in the owner's list, then its name; a project-only type of
    another project is never carried to the organisation. A type that cannot be found is cleared.

    Args:
        db: Active session.
        owner: Who owns the workflow.
        content: A kept version's content (`content_entry`'s keys are optional: an older copy has none).
        current: The workflow the content is put into, when it exists already.

    Returns:
        `(columns, cleared)`: the columns to set, and the name of the type that could not be carried (else `None`).
    """
    name = content.get("type_name")
    ids, local = _project_candidates(db, content)
    if not ids and not name:
        return {"project_type_id": None, "org_type_id": None}, None
    if current is not None and (current.project_type_id or current.org_type_id) in ids:
        return {"project_type_id": current.project_type_id, "org_type_id": current.org_type_id}, None
    cleared = str(name) if name else None
    if owner.project is not None:
        for candidate in ids:
            try:
                row = WORKFLOW_TYPES.usable_row_id(db, owner.project.id, owner.organization_id, candidate)
            except ValueError:
                continue
            return {"project_type_id": row, "org_type_id": None}, None
        found = columns_for_name(db, owner, name)
        return (found, None) if found is not None else ({"project_type_id": None, "org_type_id": None}, cleared)
    for candidate in ids:
        org = db.get(WorkflowTypeDefinition, candidate)
        if org is not None and org.organization_id == owner.organization_id and org.is_active:
            return {"project_type_id": None, "org_type_id": org.id}, None
    found = None if local else columns_for_name(db, owner, name)
    return (found, None) if found is not None else ({"project_type_id": None, "org_type_id": None}, cleared)


# --- Seams other modules read ----------------------------------------------


def record_subtypes(db: Session, project_id: uuid.UUID, record_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, str]:
    """`ModuleDefinition.record_subtypes["workflow"]`: each of the project's workflows' type name, in bulk; a workflow
    with no type is absent."""
    rows = list(db.scalars(
        select(Workflow).where(Workflow.id.in_(record_ids), Workflow.project_id == project_id).order_by(Workflow.id)
    ))
    return {
        workflow_id: value.name for workflow_id, value in values_of(db, rows).items() if value.name is not None
    }


def subtype_names(db: Session, organization_id: uuid.UUID) -> list[str]:
    """`ModuleDefinition.subtype_providers["workflow"]`: the organisation's active type names. A project-only type
    cannot scope a permission, because permission atoms are organisation-wide."""
    return [t.name for t in WORKFLOW_TYPES.active_org_types(db, organization_id)]


def subtype_options(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> list[str]:
    """`ModuleDefinition.record_subtype_options["workflow"]`: the names a rule may name: the project's enabled effective
    list, or for a profile's rule (no project) the organisation's active types."""
    if project_id is None:
        return [t.name for t in WORKFLOW_TYPES.active_org_types(db, organization_id)]
    return [e.name for e in WORKFLOW_TYPES.resolve_effective(db, project_id, organization_id) if e.is_enabled]


def step_workflow_types(
    db: Session, project_id: uuid.UUID, artefact_type: str, record_ids: Sequence[uuid.UUID],
) -> dict[uuid.UUID, list[str | int]]:
    """`RuleConditionField.values` for a step: its workflow's type name, for many steps in two statements."""
    owner = db.execute(
        select(WorkflowStep.id, WorkflowStep.workflow_id).where(
            WorkflowStep.id.in_(record_ids), WorkflowStep.project_id == project_id, WorkflowStep.removed_at.is_(None),
        ).order_by(WorkflowStep.id)
    ).all()
    workflow_ids = {workflow_id for _step, workflow_id in owner}
    if not workflow_ids:
        return {}
    named = record_subtypes(db, project_id, list(workflow_ids))
    return {step_id: [named[workflow_id]] for step_id, workflow_id in owner if workflow_id in named}


def step_type_options(db: Session, project_id: uuid.UUID | None, artefact_type: str) -> list[str]:
    """`RuleConditionField.options` for the step's workflow type (none for an organisation's rule: it is read from the
    project's own vocabulary)."""
    project = None if project_id is None else db.get(Project, project_id)
    return [] if project is None or project_id is None else subtype_options(db, project.organization_id, project_id)


def effective_entries(db: Session, owner: RecordOwner) -> list[EffectiveType]:
    """The project's effective list (every entry, disabled ones included), for a project owner; empty for an
    organisation."""
    if owner.project is None:
        return []
    return WORKFLOW_TYPES.resolve_effective(db, owner.project.id, owner.organization_id)
