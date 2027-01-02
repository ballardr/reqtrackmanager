"""
Module: services.record_tables_core

The `RecordTableProvider`s for the core artefact types (requirements, actions, change requests) and the parser and
cell builders module providers use to declare a type in a few lines.

Responsibilities:
- Declare each core type's columns (export, import, grid) and how a row is created or updated, sharing the type's
  list query and create/update functions so a rule added there reaches the file too.
- Offer the `*_parser`, `list_cell`, `bool_cell`, `label_map`, `cached_lookup` and filter readers.

Design decisions:
- A requirement's `status` is export-only: an import creates drafts and edits content, never bypassing the approval gate.
- A change request is export-only (`CORE_NOT_IMPORTABLE`): its content depends on its kind and an approval flow.
- A person is one cell (an email, or `Name (Organisation group)`); custom fields are `cf_<name>` columns.

Dependencies: `modules.registry`, `services.record_tables`, `services.requirements`, `services.actions`,
`services.change_request_list`, `services.audit`.
"""

from __future__ import annotations

import enum
import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.metrics import requirements_created_total, requirements_updated_total
from app.models.action_type import ActionTypeDefinition
from app.models.change_request import ChangeRequest, ChangeRequestVersion
from app.models.custom_field import CustomFieldDefinition, CustomFieldEntityKind, CustomFieldType
from app.models.enums import (
    ChangeRequestKind,
    ChangeRequestStatus,
    ProjectRole,
    RequirementActionOutcome,
    RequirementLevel,
    RequirementStatus,
)
from app.models.project import Project, ProjectCategory, ProjectComponent, ProjectStage
from app.models.requirement import Requirement, RequirementVersion
from app.models.requirement_action import RequirementAction
from app.models.user import User
from app.modules.registry import (
    RecordCellError,
    RecordColumn,
    RecordFilters,
    RecordImportContext,
    RecordTableProvider,
    SortRequest,
)
from app.schemas.principal import PrincipalRef
from app.services import action_results
from app.services import actions as action_service
from app.services import change_request_list as change_request_service
from app.services import requirement_aliases as alias_service
from app.services import requirements as requirement_service
from app.services import tags as tag_service
from app.services.audit import log_event
from app.services.change_request_summary import CHANGE_REQUEST_STATUS_LABEL
from app.services.custom_fields import validate_custom_field_values
from app.services.ended_filter import live_flat, shows_ended
from app.services.external_reference_surfaces import REFERENCES_COLUMN_KEY
from app.services.labels import CHANGE_REQUEST_STATUS_TONE, REQUIREMENT_STATUS_TONE
from app.services.lifecycles_core import ACTION_TYPE
from app.services.placements import PlacementCells, PlacementPair
from app.services.principals import principal_ref, validate_principal
from app.services.project_hierarchy import resolve_effective_action_types
from app.services.rbac import get_effective_project_roles
from app.services.record_tables import PrincipalCells, find_many_by_code, parse_principal_cell
from app.services.requirement_aliases import aliases_for_requirements
from app.services.requirement_state import live_requirement
from app.services.requirement_types import REQUIREMENT_TYPES
from app.services.requirement_types import type_names as requirement_type_names
from app.services.search_core import humanise_labels

CAN_EDIT_ROLES = (ProjectRole.PROJECT_MANAGER, ProjectRole.PROJECT_ADMINISTRATOR, ProjectRole.STAKEHOLDER)
LIST_SEPARATOR = ";"
CUSTOM_FIELD_PREFIX = "cf_"


# --- building blocks -------------------------------------------------------------------------------


def label_map(enum_class: type[enum.Enum]) -> dict[str, str]:
    """`{value: label}` for an enum, the label being what the UI shows (`in_review` -> `In review`)."""
    return humanise_labels(enum_class)


def text_parser(ctx: RecordImportContext, text: str) -> str:
    """A text cell as it is (already trimmed)."""
    return text


def date_parser(field_name: str) -> Callable[[RecordImportContext, str], date | None]:
    """A parser for a calendar date cell (`YYYY-MM-DD`); an empty cell clears the date.

    A calendar date is a person's own day, so there is no time zone to apply.
    """

    def parse(ctx: RecordImportContext, text: str) -> date | None:
        if not text:
            return None
        try:
            return date.fromisoformat(text)
        except ValueError:
            raise RecordCellError(f"{field_name} '{text}' is not a date (expected YYYY-MM-DD).") from None

    return parse


def int_parser(field_name: str) -> Callable[[RecordImportContext, str], int | None]:
    """A parser for a whole-number cell; an empty cell clears the value."""

    def parse(ctx: RecordImportContext, text: str) -> int | None:
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            raise RecordCellError(f"{field_name} '{text}' is not a whole number.") from None

    return parse


def bool_cell(value: bool) -> str:
    """A yes/no value as a cell (`true` / `false`, as a custom checkbox writes it)."""
    return "true" if value else "false"


def bool_parser(field_name: str) -> Callable[[RecordImportContext, str], bool | None]:
    """A parser for a yes/no cell (`true`/`false`/`yes`/`no`/`1`/`0`); an empty cell means no."""

    def parse(ctx: RecordImportContext, text: str) -> bool:
        if not text:
            return False
        lowered = text.casefold()
        if lowered in {"true", "yes", "1", "y"}:
            return True
        if lowered in {"false", "no", "0", "n"}:
            return False
        raise RecordCellError(f"{field_name} '{text}' is not true or false.")

    return parse


def enum_parser(enum_class: type[enum.Enum], field_name: str, *, blank: Any = None) -> Callable[[RecordImportContext, str], Any]:
    """A parser for an enum cell written by its label (`In review`); the raw value is accepted too.

    Args:
        enum_class: The enum.
        field_name: The field's name, for the message.
        blank: What an empty cell means (default `None`, i.e. leave the type's own default).
    """
    labels = {label.casefold(): member for member in enum_class for label in (humanise_labels(enum_class)[str(member.value)], str(member.value))}

    def parse(ctx: RecordImportContext, text: str) -> Any:
        if not text:
            return blank
        found = labels.get(text.casefold())
        if found is None:
            options = ", ".join(humanise_labels(enum_class).values())
            raise RecordCellError(f"{field_name} '{text}' is not one of: {options}.")
        return found

    return parse


def list_cell(values: list[str] | tuple[str, ...]) -> str:
    """A list as one cell, `;`-separated."""
    return LIST_SEPARATOR.join(values)


def list_parser(ctx: RecordImportContext, text: str) -> list[str]:
    """A `;`-separated cell as a list (blank entries dropped)."""
    return [part.strip() for part in text.split(LIST_SEPARATOR) if part.strip()]


def person_parser(field_name: str) -> Callable[[RecordImportContext, str], PrincipalRef | None]:
    """A parser for a person cell: an email (user) or `Name (Organisation group)` (group); empty means nobody."""

    def parse(ctx: RecordImportContext, text: str) -> PrincipalRef | None:
        return parse_principal_cell(ctx, text, field_name=field_name)

    return parse


def cached_lookup(ctx: RecordImportContext, key: str, load: Callable[[], Any]) -> Any:
    """`load()` once per import, kept in the context's cache."""
    if key not in ctx.cache:
        ctx.cache[key] = load()
    return ctx.cache[key]


def uuid_filter(filters: RecordFilters, key: str) -> uuid.UUID | None:
    """A UUID filter, or a 422 naming the parameter."""
    raw = filters.one(key)
    if raw is None:
        return None
    try:
        return uuid.UUID(raw)
    except ValueError:
        raise HTTPException(422, f"{key} must be an id.") from None


def uuid_filters(filters: RecordFilters, key: str) -> tuple[uuid.UUID, ...]:
    """Every value of a repeatable UUID filter, or a 422 naming the parameter."""
    found = []
    for raw in filters.many(key):
        try:
            found.append(uuid.UUID(raw))
        except ValueError:
            raise HTTPException(422, f"{key} must be an id.") from None
    return tuple(found)


def enum_filter(filters: RecordFilters, key: str, enum_class: type[enum.Enum]) -> Any:
    """An enum filter by its stored value, or a 422 naming the parameter."""
    raw = filters.one(key)
    if raw is None:
        return None
    try:
        return enum_class(raw)
    except ValueError:
        raise HTTPException(422, f"{key} is not a valid value.") from None


def includes_ended(artefact_type: str, filters: RecordFilters) -> bool:
    """Whether a list's rows include ended records, by `ended_filter.shows_ended` over its `include_archived` and `status`."""
    return shows_ended(artefact_type, bool(filters.flag("include_archived")), filters.one("status"))


def _may_edit(db: Session, user: User, project_id: uuid.UUID) -> bool:
    """The check the core create/edit endpoints make: a stakeholder, administrator or manager of the project."""
    return bool(get_effective_project_roles(db, user.id, project_id) & set(CAN_EDIT_ROLES))


# --- requirements ----------------------------------------------------------------------------------


class _RequirementTable:
    """Lookups handed to every requirement column's `get`: the current versions, components, categories,
    stages and people of the rows being written."""

    def __init__(self, db: Session, project: Project, requirements: list[Requirement]) -> None:
        ids = [r.id for r in requirements]
        self.versions: dict[uuid.UUID, RequirementVersion] = {}
        if ids:
            self.versions = {
                v.requirement_id: v for v in db.scalars(
                    select(RequirementVersion).where(RequirementVersion.requirement_id.in_(ids), RequirementVersion.valid_to.is_(None))
                )
            }
        self.components = {
            c.id: c for c in db.scalars(select(ProjectComponent).where(ProjectComponent.id.in_({r.component_id for r in requirements})))
        } if requirements else {}
        self.categories = {
            c.id: c for c in db.scalars(select(ProjectCategory).where(ProjectCategory.id.in_({r.category_id for r in requirements})))
        } if requirements else {}
        stage_ids = {v.target_stage_id for v in self.versions.values() if v.target_stage_id}
        self.stages = {s.id: s for s in db.scalars(select(ProjectStage).where(ProjectStage.id.in_(stage_ids)))} if stage_ids else {}
        refs = [principal_ref(v.owner_type, v.owner_id) for v in self.versions.values()]
        refs += [principal_ref(v.reviewer_type, v.reviewer_id) for v in self.versions.values()]
        self.people = PrincipalCells.load(db, refs)
        self.type_names = requirement_type_names(db, [v.project_type_id for v in self.versions.values()])
        self.keywords = tag_service.keywords_for_requirements(db, ids) if ids else {}
        # Further places and their codes, read once for the whole page.
        self.aliases = aliases_for_requirements(db, ids)
        self.places = PlacementCells(db, project, "requirement")


def _prepare_requirements(db: Session, project: Project, records: list[Any]) -> _RequirementTable:
    return _RequirementTable(db, project, records)


def _list_requirements(db: Session, user: User, project_id: uuid.UUID, filters: RecordFilters) -> list[Requirement]:
    found = requirement_service.filter_requirements(
        db, project_id, user.id,
        requirement_service.RequirementFilters(
            open_only=bool(filters.flag("open_only")) or not includes_ended("requirement", filters), is_completed=filters.flag("is_completed"),
            component_ids=uuid_filters(filters, "component_id"), category_ids=uuid_filters(filters, "category_id"),
            keyword=filters.one("keyword"), search=filters.one("search"),
            status=enum_filter(filters, "status", RequirementStatus), target_stage_id=uuid_filter(filters, "target_stage_id"),
            target_stage_from_id=uuid_filter(filters, "target_stage_from_id"),
            target_stage_to_id=uuid_filter(filters, "target_stage_to_id"),
            has_comments=filters.flag("has_comments"), only_watched=filters.flag("only_watched"),
            phase=filters.one("phase"), type_names=tuple(filters.many("type")),
        ),
        prefetch=False,
    )
    return found.requirements


def _find_requirement(db: Session, project: Project, code: str) -> Requirement | None:
    """The requirement a code names, its own code or any alias code."""
    match = alias_service.find_by_code(db, project.id, code)
    return match.requirement if match is not None else None


def _find_many_requirements(db: Session, project: Project, codes: Sequence[str]) -> dict[str, Any]:
    """The requirements the codes name (`{UPPER code: requirement}`), alias codes included."""
    return alias_service.find_many_by_code(db, project.id, codes)


#: The key of the additional-places column (the requirement's further components and categories, by prefix).
ADDITIONAL_PLACES_KEY = "additional_places"


def _requirement_columns(db: Session, project: Project) -> list[RecordColumn]:
    levels, statuses = label_map(RequirementLevel), label_map(RequirementStatus)
    components = db.scalars(select(ProjectComponent).where(ProjectComponent.project_id == project.id)
        .order_by(ProjectComponent.sort_order, ProjectComponent.id)).all()
    category_prefixes = sorted({
        c.prefix for c in db.scalars(select(ProjectCategory).where(ProjectCategory.project_id == project.id))
    })
    stages = db.scalars(select(ProjectStage).where(ProjectStage.project_id == project.id).order_by(ProjectStage.sort_order, ProjectStage.id)).all()
    type_choices = tuple(e.name for e in REQUIREMENT_TYPES.resolve_effective(db, project.id, project.organization_id) if e.is_enabled)

    def version(t: _RequirementTable, r: Requirement) -> RequirementVersion:
        return t.versions[r.id]

    columns = [
        RecordColumn("name", "Name", lambda t, r: version(t, r).name, text_parser, editable=True, required=True),
        RecordColumn(
            "component", "Component", lambda t, r: t.components[r.component_id].prefix, text_parser, kind="enum", required=True,
            choices=tuple(c.prefix for c in components),
        ),
        RecordColumn(
            "category", "Category", lambda t, r: t.categories[r.category_id].prefix, text_parser, kind="enum", required=True,
            choices=tuple(category_prefixes),
        ),
        RecordColumn("reasoning", "Reasoning", lambda t, r: version(t, r).reasoning, text_parser, editable=True, markdown=True),
        RecordColumn("clarification", "Clarification", lambda t, r: version(t, r).clarification, text_parser, editable=True, markdown=True),
        RecordColumn("description", "Description", lambda t, r: version(t, r).description, text_parser, editable=True, markdown=True),
        RecordColumn(
            "level", "Level", lambda t, r: levels[version(t, r).level.value],
            enum_parser(RequirementLevel, "Level", blank=RequirementLevel.REQUIREMENT), kind="enum", editable=True,
            choices=tuple(levels.values()),
        ),
        RecordColumn(
            "type", "Type", lambda t, r: t.type_names.get(version(t, r).project_type_id, "") if version(t, r).project_type_id else "",
            text_parser, kind="enum", editable=True, choices=type_choices,
        ),
        RecordColumn(
            "target_version", "Target version",
            lambda t, r: t.stages[version(t, r).target_stage_id].name if version(t, r).target_stage_id in t.stages else "",
            text_parser, kind="enum", choices=tuple(s.name for s in stages),
        ),
        RecordColumn(
            "owner", "Owner", lambda t, r: t.people.text(version(t, r).owner_type, version(t, r).owner_id),
            person_parser("owner"), kind="principal",
        ),
        RecordColumn(
            "reviewer", "Reviewer", lambda t, r: t.people.text(version(t, r).reviewer_type, version(t, r).reviewer_id),
            person_parser("reviewer"), kind="principal",
        ),
        RecordColumn("keywords", "Tags", lambda t, r: list_cell(t.keywords.get(r.id, [])), list_parser, kind="list"),
        RecordColumn(
            ADDITIONAL_PLACES_KEY, "Additional components and categories",
            lambda t, r: t.places.format([
                PlacementPair(a.component_id, a.category_id) for a in t.aliases.get(r.id, []) if a.component_id and a.category_id
            ]),
            lambda ctx, text: PlacementCells(ctx.db, ctx.project, "requirement").parse(text), kind="list",
        ),
        RecordColumn(
            "alias_codes", "Alias codes", lambda t, r: list_cell([a.unique_code for a in t.aliases.get(r.id, [])]), kind="list",
        ),
        RecordColumn(
            "review_date", "Review date", lambda t, r: review_date.isoformat() if (review_date := version(t, r).review_date) else "",
            date_parser("Review date"), kind="date",
        ),
        RecordColumn(
            "review_lead_days", "Review lead days", lambda t, r: str(version(t, r).review_lead_days or "") ,
            int_parser("Review lead days"), kind="number",
        ),
    ]
    for definition in _custom_field_definitions(db, project.id):
        columns.append(_custom_field_column(definition))
    columns.append(RecordColumn(
        "status", "Status", lambda t, r: statuses[version(t, r).status.value], kind="enum",
        tones={statuses[value]: tone for value, tone in REQUIREMENT_STATUS_TONE.items() if value in statuses},
    ))
    return columns


def _custom_field_definitions(db: Session, project_id: uuid.UUID) -> list[CustomFieldDefinition]:
    return list(db.scalars(
        select(CustomFieldDefinition)
        .where(CustomFieldDefinition.project_id == project_id, CustomFieldDefinition.entity_kind == CustomFieldEntityKind.REQUIREMENT)
        .order_by(CustomFieldDefinition.sort_order, CustomFieldDefinition.id)
    ).all())


def _custom_field_column(definition: CustomFieldDefinition) -> RecordColumn:
    """The `cf_<name>` column of one custom field: text, a checkbox (`true`/`false`) or a list option."""
    field_id = str(definition.id)

    def get(t: _RequirementTable, r: Requirement) -> str:
        value = t.versions[r.id].custom_fields.get(field_id)
        if value is None:
            return ""
        return ("true" if value else "false") if definition.field_type == CustomFieldType.CHECKBOX else str(value)

    def parse(ctx: RecordImportContext, text: str) -> Any:
        if definition.field_type == CustomFieldType.CHECKBOX:
            return text.lower() in {"true", "1", "yes", "x"}
        return text if text else None

    return RecordColumn(
        f"{CUSTOM_FIELD_PREFIX}{definition.name}", definition.name, get, parse,
        kind="bool" if definition.field_type == CustomFieldType.CHECKBOX else "text",
        editable=True, required=definition.required,
    )


def _requirement_lookups(
    ctx: RecordImportContext,
) -> tuple[dict[str, ProjectComponent], dict[tuple[uuid.UUID, str], ProjectCategory], dict[str, ProjectStage]]:
    """The project's components by prefix, categories by (component, prefix) and stages by name, loaded once per import."""
    components = cached_lookup(ctx, "req:components", lambda: {
        c.prefix: c for c in ctx.db.scalars(select(ProjectComponent).where(ProjectComponent.project_id == ctx.project.id))
    })
    categories = cached_lookup(ctx, "req:categories", lambda: {
        (c.component_id, c.prefix): c for c in ctx.db.scalars(select(ProjectCategory).where(ProjectCategory.project_id == ctx.project.id))
    })
    stages = cached_lookup(ctx, "req:stages", lambda: {
        s.name: s for s in ctx.db.scalars(select(ProjectStage).where(ProjectStage.project_id == ctx.project.id))
    })
    return components, categories, stages


def _component_and_category(ctx: RecordImportContext, component_prefix: str, category_prefix: str) -> tuple[ProjectComponent, ProjectCategory]:
    components, categories, _ = _requirement_lookups(ctx)
    component = components.get(component_prefix)
    if component is None:
        raise RecordCellError(f"Unknown component '{component_prefix}'.")
    category = categories.get((component.id, category_prefix))
    if category is None:
        raise RecordCellError(f"Unknown category '{category_prefix}' for component '{component_prefix}'.")
    return component, category


def _stage(ctx: RecordImportContext, name: str) -> ProjectStage:
    stage = _requirement_lookups(ctx)[2].get(name)
    if stage is None:
        raise RecordCellError(f"Unknown target version '{name}'.")
    return stage


def _requirement_type_id(ctx: RecordImportContext, name: str) -> uuid.UUID | None:
    """The entry of the project's requirement type list a cell names (without regard to case), or `None` for a blank
    cell.

    Raises:
        RecordCellError: If the name is not an enabled type of the project's list.
    """
    if not name.strip():
        return None
    entries = cached_lookup(ctx, "req:types", lambda: {
        e.name.lower(): e.id for e in REQUIREMENT_TYPES.resolve_effective(ctx.db, ctx.project.id, ctx.project.organization_id) if e.is_enabled
    })
    found = entries.get(name.strip().lower())
    if found is None:
        raise RecordCellError(f"Unknown requirement type '{name.strip()}'.")
    return found


def _custom_values_in(ctx: RecordImportContext, values: Mapping[str, Any]) -> dict[str, Any]:
    """The custom field values in `values`, keyed by definition id (blank text and list cells are absent)."""
    definitions = {
        f"{CUSTOM_FIELD_PREFIX}{d.name}": d for d in cached_lookup(ctx, "req:cf", lambda: _custom_field_definitions(ctx.db, ctx.project.id))
    }
    return {str(definitions[key].id): value for key, value in values.items() if key in definitions and value is not None}


def _create_requirement(ctx: RecordImportContext, values: Mapping[str, Any]) -> Requirement:
    component, category = _component_and_category(ctx, values["component"], values["category"])
    _, _, stages = _requirement_lookups(ctx)
    if "target_version" in values and values["target_version"]:
        target_stage_id = _stage(ctx, values["target_version"]).id
    elif stages:
        target_stage_id = min(stages.values(), key=lambda s: s.sort_order).id
    else:
        raise RecordCellError("This project has no stages; a requirement needs a target version.")
    custom_fields = validate_custom_field_values(
        ctx.db, ctx.project.id, CustomFieldEntityKind.REQUIREMENT, _custom_values_in(ctx, values)
    )
    for person_field in ("owner", "reviewer"):
        ref = values.get(person_field)
        if ref is not None:
            validate_principal(ctx.db, ref, organization_id=ctx.project.organization_id, project_id=ctx.project.id, field=person_field)
    count = len(ctx.db.scalars(select(Requirement.id).where(Requirement.project_id == ctx.project.id)).all())
    requirement = requirement_service.create_requirement(
        ctx.db, ctx.project, component, category, ctx.user,
        name=values["name"], reasoning=values.get("reasoning", ""), clarification=values.get("clarification", ""),
        description=values.get("description", ""), owner=values.get("owner"), keywords=values.get("keywords", []),
        sort_order=count, target_stage_id=target_stage_id, level=values.get("level") or RequirementLevel.REQUIREMENT,
        custom_fields=custom_fields, review_date=values.get("review_date"), review_lead_days=values.get("review_lead_days"),
        reviewer=values.get("reviewer"), type_id=_requirement_type_id(ctx, values.get("type") or ""),
    )
    if values.get(ADDITIONAL_PLACES_KEY):
        alias_service.set_aliases(
            ctx.db, project=ctx.project, requirement=requirement, actor_id=ctx.user.id, pairs=values[ADDITIONAL_PLACES_KEY],
        )
    log_event(ctx.db, entity_type="requirement", entity_id=requirement.id, action="created", actor_id=ctx.user.id,
              project_id=ctx.project.id, detail={"via": "record_import"})
    requirements_created_total.inc()
    return requirement


def _update_requirement(ctx: RecordImportContext, requirement: Requirement, values: Mapping[str, Any]) -> None:
    if "owner" in values and values["owner"] is None:
        raise RecordCellError("A requirement must have an owner.")
    component_id = category_id = None
    if "component" in values or "category" in values:
        current = ctx.db.get(ProjectComponent, requirement.component_id)
        current_category = ctx.db.get(ProjectCategory, requirement.category_id)
        component, category = _component_and_category(
            ctx,
            values.get("component", current.prefix if current else ""),
            values.get("category", current_category.prefix if current_category else ""),
        )
        component_id, category_id = component.id, category.id
    target_stage_id = None
    if "target_version" in values:
        if not values["target_version"]:
            raise RecordCellError("A requirement must have a target version.")
        target_stage_id = _stage(ctx, values["target_version"]).id
    custom_fields = None
    changed_custom = _custom_values_in(ctx, values)
    cleared = {
        str(d.id) for d in cached_lookup(ctx, "req:cf", lambda: _custom_field_definitions(ctx.db, ctx.project.id))
        if f"{CUSTOM_FIELD_PREFIX}{d.name}" in values and values[f"{CUSTOM_FIELD_PREFIX}{d.name}"] is None
    }
    if changed_custom or cleared:
        current_version = requirement_service.get_current_version(ctx.db, requirement.id)
        custom_fields = {k: v for k, v in current_version.custom_fields.items() if k not in cleared}
        custom_fields.update(changed_custom)
    requirement_service.edit_requirement(
        ctx.db, ctx.project, requirement, ctx.user,
        name=values.get("name"), reasoning=values.get("reasoning"), clarification=values.get("clarification"),
        description=values.get("description"), owner=values.get("owner"), target_stage_id=target_stage_id,
        level=values.get("level"), change_note="Edited by record import.", custom_fields=custom_fields,
        review_date=values.get("review_date"), review_date_explicitly_set="review_date" in values,
        review_lead_days=values.get("review_lead_days"), review_lead_days_explicitly_set="review_lead_days" in values,
        reviewer=values.get("reviewer"), reviewer_explicitly_set="reviewer" in values,
        component_id=component_id, category_id=category_id, keywords=values.get("keywords"),
        additional_places=values.get(ADDITIONAL_PLACES_KEY),
        type_id=_requirement_type_id(ctx, values.get("type") or "") if "type" in values else None, type_explicitly_set="type" in values,
    )
    log_event(ctx.db, entity_type="requirement", entity_id=requirement.id, action="updated", actor_id=ctx.user.id,
              project_id=ctx.project.id, detail={"via": "record_import"})
    requirements_updated_total.inc()


def count_rows(db: Session, model: Any, project_id: uuid.UUID, *, live: ColumnElement[bool] | None = None) -> int:
    """How many rows of `model` the project holds, only those `live` keeps when given (`live_flat`, `live_versioned` or
    `live_requirement`): the overview's count.

    One `COUNT(*)`; a record-table provider uses it for `count` so the overview does not build the type's whole list.
    Organisation-owned rows have no project, so they are never counted here.
    """
    query = select(func.count()).select_from(model).where(model.project_id == project_id)
    if live is not None:
        query = query.where(live)
    return int(db.scalar(query) or 0)


def _requirement_sort(key: str) -> Callable[[SortRequest], dict[uuid.UUID, Any]]:
    """A sort of the requirements list whose value the database orders by (`requirements.requirement_sort_values`)."""
    return lambda request: requirement_service.requirement_sort_values(request.db, [r.id for r in request.records], key)


REQUIREMENT_TABLE = RecordTableProvider(
    sort_aliases={"references": REFERENCES_COLUMN_KEY},
    sort_lookups={key: _requirement_sort(key) for key in ("component", *requirement_service.ROW_ORDER_COLUMNS)},
    title_column="name",
    label="Requirements",
    columns=_requirement_columns,
    list_records=_list_requirements,
    find=_find_requirement,
    find_many=_find_many_requirements,
    prepare=_prepare_requirements,
    create=_create_requirement,
    update=_update_requirement,
    filter_params=frozenset({
        "include_archived", "open_only", "is_completed", "component_id", "category_id", "keyword", "search", "status",
        "target_stage_id", "target_stage_from_id", "target_stage_to_id", "has_comments", "only_watched", "phase", "type",
    }),
    can_create=_may_edit,
    can_update=_may_edit,
    count=lambda db, user, project_id: count_rows(db, Requirement, project_id, live=live_requirement()),
    approval_gated=True,
    read_only_reason=lambda t, r: (
        "This requirement is approved; changes must be made via a change request."
        if r.id in t.versions and requirement_service.is_locked(t.versions[r.id]) else None
    ),
)


# --- actions ---------------------------------------------------------------------------------------


class _ActionTable:
    """Lookups handed to every action column's `get`: action type names and people."""

    def __init__(self, db: Session, project: Project, actions: list[RequirementAction]) -> None:
        type_ids = {a.action_type_id for a in actions}
        self.types = {t.id: t.name for t in db.scalars(select(ActionTypeDefinition).where(ActionTypeDefinition.id.in_(type_ids)))} if type_ids else {}
        self.people = PrincipalCells.load(db, [principal_ref(a.assignee_type, a.assignee_id) for a in actions])
        ids = [a.id for a in actions]
        self.uses, self.results = action_results.uses_of(db, ids), action_results.results_of(db, ids)

    def results_text(self, action: RequirementAction) -> str:
        """The action's results as one cell: how many uses have one, and how many Failed."""
        summary = action_results.summarise(self.uses.get(action.id, []), self.results.get(action.id, []))
        text = f"{summary.recorded} of {summary.uses} recorded"
        return f"{text}, {summary.failed} Failed" if summary.failed else text


def _list_actions(db: Session, user: User, project_id: uuid.UUID, filters: RecordFilters) -> list[RequirementAction]:
    return action_service.list_actions_filtered(
        db, project_id, outcome_status=enum_filter(filters, "outcome_status", RequirementActionOutcome),
        action_type_id=uuid_filter(filters, "action_type_id"),
        open_only=bool(filters.flag("open_only")) or not includes_ended(ACTION_TYPE, filters),
    )


def _action_type(ctx: RecordImportContext, name: str) -> uuid.UUID:
    types = cached_lookup(ctx, "act:types", lambda: {t.name.casefold(): t.id for t in resolve_effective_action_types(ctx.db, ctx.project.id)})
    found = types.get(name.casefold())
    if found is None:
        raise RecordCellError(f"Unknown action type '{name}'.")
    return found


def _action_columns(db: Session, project: Project) -> list[RecordColumn]:
    type_names = tuple(t.name for t in resolve_effective_action_types(db, project.id))
    return [
        RecordColumn("title", "Title", lambda t, a: a.title, text_parser, editable=True, required=True),
        RecordColumn("description", "Description", lambda t, a: a.description, text_parser, editable=True, markdown=True),
        RecordColumn(
            "action_type", "Action type", lambda t, a: t.types.get(a.action_type_id, ""), text_parser, kind="enum", required=True,
            choices=type_names,
        ),
        RecordColumn("results", "Results", lambda t, a: t.results_text(a), kind="text"),
        RecordColumn(
            "assignee", "Assignee", lambda t, a: t.people.text(a.assignee_type, a.assignee_id), person_parser("assignee"), kind="principal",
        ),
        RecordColumn(
            "due_date", "Due date", lambda t, a: a.due_date.isoformat() if a.due_date else "", date_parser("Due date"), kind="date",
            editable=True,
        ),
    ]


def _create_action(ctx: RecordImportContext, values: Mapping[str, Any]) -> RequirementAction:
    action = action_service.create_action(
        ctx.db, ctx.project, ctx.user, title=values["title"], description=values.get("description", ""),
        action_type_id=_action_type(ctx, values["action_type"]), assignee=values.get("assignee"), due_date=values.get("due_date"),
    )
    return action


def _update_action(ctx: RecordImportContext, action: RequirementAction, values: Mapping[str, Any]) -> None:
    action_service.edit_action(
        ctx.db, ctx.project, ctx.user, action, title=values.get("title"), description=values.get("description"),
        action_type_id=_action_type(ctx, values["action_type"]) if "action_type" in values else None,
        assignee=values["assignee"] if "assignee" in values else action_service.UNSET,
        due_date=values["due_date"] if "due_date" in values else action_service.UNSET,
    )


def _find_action(db: Session, project: Project, code: str) -> RequirementAction | None:
    return db.scalar(select(RequirementAction).where(RequirementAction.project_id == project.id, RequirementAction.unique_code == code.upper()))


def _outcome_text(t: _ActionTable, action: RequirementAction) -> str:
    """The outcome the actions list shows, from the results recorded: any Failed, else all passed, else not recorded."""
    summary = action_results.summarise(t.uses.get(action.id, []), t.results.get(action.id, []))
    if summary.failed:
        return "Has a failed result"
    return "All passed" if summary.passed >= summary.uses else "Not recorded"


ACTION_TABLE = RecordTableProvider(
    sort_keys={"outcome_status": _outcome_text},
    label="Actions",
    columns=_action_columns,
    list_records=_list_actions,
    find=_find_action,
    find_many=find_many_by_code(RequirementAction, "project_id"),
    prepare=lambda db, project, records: _ActionTable(db, project, records),
    create=_create_action,
    update=_update_action,
    filter_params=frozenset({"include_archived", "open_only", "outcome_status", "action_type_id"}),
    can_create=action_service.may_edit_actions,
    can_update=action_service.may_edit_actions,
    count=lambda db, user, project_id: count_rows(db, RequirementAction, project_id, live=live_flat(ACTION_TYPE, RequirementAction.status)),
)


# --- change requests -------------------------------------------------------------------------------

#: Field names a change request lists as changed, by the label the form shows (`target_stage_id` -> `Target version`).
CHANGED_FIELD_LABEL = {
    "name": "Name", "reasoning": "Reasoning", "clarification": "Clarification", "description": "Description",
    "target_stage_id": "Target version", "level": "Level", "review_date": "Review date",
    "review_lead_days": "Reminder lead time", "reviewer_id": "Assigned reviewer", "type_id": "Type", "custom_fields": "Custom fields",
    "attachments": "Attachments",
}


class _ChangeRequestTable:
    """Lookups handed to every change request column's `get`: latest versions, target requirements, stages, people, tags."""

    def __init__(self, db: Session, project: Project, change_requests: list[ChangeRequest]) -> None:
        ids = [cr.id for cr in change_requests]
        self.versions: dict[uuid.UUID, ChangeRequestVersion] = change_request_service.latest_versions(db, change_requests)
        requirement_ids = {cr.requirement_id for cr in change_requests if cr.requirement_id}
        self.requirements: dict[uuid.UUID, tuple[str, str]] = {}
        if requirement_ids:
            self.requirements = {
                requirement_id: (code, name) for requirement_id, code, name in db.execute(
                    select(Requirement.id, Requirement.unique_code, RequirementVersion.name)
                    .join(RequirementVersion, RequirementVersion.requirement_id == Requirement.id)
                    .where(Requirement.id.in_(requirement_ids), RequirementVersion.valid_to.is_(None))
                ).all()
            }
        stage_ids = {v.proposed_target_stage_id for v in self.versions.values() if v.proposed_target_stage_id}
        self.stages = {s.id: s.name for s in db.scalars(select(ProjectStage).where(ProjectStage.id.in_(stage_ids)))} if stage_ids else {}
        refs = [principal_ref("user", cr.creator_id) for cr in change_requests]
        refs += [principal_ref("user", cr.decided_by) for cr in change_requests if cr.decided_by]
        refs += [principal_ref(v.proposed_reviewer_type, v.proposed_reviewer_id) for v in self.versions.values()]
        self.people = PrincipalCells.load(db, refs)
        self.type_names = requirement_type_names(db, [v.proposed_project_type_id for v in self.versions.values()])
        self.tags = tag_service.tag_names_for_records(db, "change_request", ids) if ids else {}

    def version(self, cr: ChangeRequest) -> ChangeRequestVersion:
        return self.versions[cr.id]


def _list_change_requests(db: Session, user: User, project_id: uuid.UUID, filters: RecordFilters) -> list[ChangeRequest]:
    found = change_request_service.query_change_requests(
        db, project_id, cr_status=enum_filter(filters, "cr_status", ChangeRequestStatus), active_only=bool(filters.flag("active_only")),
    )
    return [cr for cr, _ in change_request_service.narrow_change_requests(
        db, found, target_stage_id=uuid_filter(filters, "target_stage_id"), search=filters.one("search"),
    )]


def _find_change_request(db: Session, project: Project, code: str) -> ChangeRequest | None:
    return db.scalar(select(ChangeRequest).where(ChangeRequest.project_id == project.id, ChangeRequest.unique_code == code.upper()))


def instant_cell(value: datetime | None) -> str:
    """A past instant as UTC ISO 8601 (empty for none)."""
    return value.astimezone(UTC).isoformat() if value else ""


def _change_request_custom_column(definition: CustomFieldDefinition) -> RecordColumn:
    """An export-only `cf_<name>` column: the value this request proposes for one custom field."""
    field_id = str(definition.id)

    def get(t: _ChangeRequestTable, cr: ChangeRequest) -> str:
        value = t.version(cr).custom_fields.get(field_id)
        if value is None:
            return ""
        return ("true" if value else "false") if definition.field_type == CustomFieldType.CHECKBOX else str(value)

    return RecordColumn(
        f"{CUSTOM_FIELD_PREFIX}{definition.name}", definition.name, get, kind="bool" if definition.field_type == CustomFieldType.CHECKBOX else "text",
    )


def _change_request_columns(db: Session, project: Project) -> list[RecordColumn]:
    kinds, statuses, levels = label_map(ChangeRequestKind), dict(CHANGE_REQUEST_STATUS_LABEL), label_map(RequirementLevel)

    def target(t: _ChangeRequestTable, cr: ChangeRequest) -> tuple[str, str]:
        return t.requirements.get(cr.requirement_id, ("", "")) if cr.requirement_id else ("", "")

    columns = [
        RecordColumn("title", "Title", lambda t, cr: t.version(cr).proposed_name or target(t, cr)[1]),
        RecordColumn("kind", "Kind", lambda t, cr: kinds[cr.kind.value], kind="enum"),
        RecordColumn(
            "status", "Status", lambda t, cr: statuses[cr.status.value], kind="enum",
            tones={statuses[value]: tone for value, tone in CHANGE_REQUEST_STATUS_TONE.items() if value in statuses},
        ),
        RecordColumn("requirement", "Requirement", lambda t, cr: target(t, cr)[0]),
        RecordColumn("reason", "Reason", lambda t, cr: t.version(cr).reason),
        RecordColumn(
            "changed_fields", "Changed fields",
            lambda t, cr: list_cell([CHANGED_FIELD_LABEL.get(f, f) for f in t.version(cr).changed_fields]), kind="list",
        ),
        RecordColumn("proposed_reasoning", "Proposed reasoning", lambda t, cr: t.version(cr).proposed_reasoning or "", markdown=True),
        RecordColumn("proposed_clarification", "Proposed clarification", lambda t, cr: t.version(cr).proposed_clarification or "", markdown=True),
        RecordColumn("proposed_description", "Proposed description", lambda t, cr: t.version(cr).proposed_description or "", markdown=True),
        RecordColumn(
            "proposed_level", "Proposed level", lambda t, cr: levels[t.version(cr).proposed_level.value] if t.version(cr).proposed_level else "",
            kind="enum",
        ),
        RecordColumn(
            "proposed_type", "Proposed type", lambda t, cr: t.type_names.get(t.version(cr).proposed_project_type_id, ""), kind="enum",
        ),
        RecordColumn(
            "proposed_target_version", "Proposed target version", lambda t, cr: t.stages.get(t.version(cr).proposed_target_stage_id, ""), kind="enum",
        ),
        RecordColumn(
            "proposed_reviewer", "Proposed reviewer",
            lambda t, cr: t.people.text(t.version(cr).proposed_reviewer_type, t.version(cr).proposed_reviewer_id), kind="principal",
        ),
        RecordColumn(
            "proposed_review_date", "Proposed review date",
            lambda t, cr: t.version(cr).proposed_review_date.isoformat() if t.version(cr).proposed_review_date else "", kind="date",
        ),
        RecordColumn(
            "proposed_review_lead_days", "Proposed review lead days",
            lambda t, cr: str(t.version(cr).proposed_review_lead_days) if t.version(cr).proposed_review_lead_days is not None else "", kind="number",
        ),
        RecordColumn("creator", "Created by", lambda t, cr: t.people.text("user", cr.creator_id), kind="principal"),
        RecordColumn("keywords", "Tags", lambda t, cr: list_cell(t.tags.get(cr.id, [])), kind="list"),
        RecordColumn("created_at", "Created at", lambda t, cr: instant_cell(cr.created_at), kind="instant"),
        RecordColumn("submitted_at", "Submitted at", lambda t, cr: instant_cell(cr.submitted_at), kind="instant"),
        RecordColumn("decided_at", "Decided at", lambda t, cr: instant_cell(cr.decided_at), kind="instant"),
        RecordColumn("decided_by", "Decided by", lambda t, cr: t.people.text("user", cr.decided_by) if cr.decided_by else "", kind="principal"),
        RecordColumn("decision_note", "Decision note", lambda t, cr: cr.decision_note),
    ]
    columns.extend(_change_request_custom_column(d) for d in _custom_field_definitions(db, project.id))
    return columns


def _may_submit_change_request(db: Session, user: User, project_id: uuid.UUID) -> bool:
    """The create endpoint's gate: a manager, administrator or stakeholder, or a member when the project allows it."""
    project = db.get(Project, project_id)
    return project is not None and change_request_service.may_submit_change_request(db, user, project)


def _change_request_sort(key: str) -> Callable[[SortRequest], dict[uuid.UUID, Any]]:
    """A sort of the change request list whose value is in no column of the request (`lookup_sort_values`)."""

    def values(request: SortRequest) -> dict[uuid.UUID, Any]:
        table: _ChangeRequestTable = request.prepared
        return change_request_service.lookup_sort_values(request.db, [
            change_request_service.SortedChangeRequest(
                cr.id, cr.requirement_id, table.version(cr).proposed_target_stage_id, table.version(cr).proposed_level,
            ) for cr in request.records
        ], key)

    return values


CHANGE_REQUEST_TABLE = RecordTableProvider(
    sort_keys={"proposed_name": lambda t, cr: t.version(cr).proposed_name},
    sort_lookups={key: _change_request_sort(key) for key in change_request_service.LOOKUP_SORTS},
    label="Change requests",
    columns=_change_request_columns,
    list_records=_list_change_requests,
    find=_find_change_request,
    find_many=find_many_by_code(ChangeRequest, "project_id"),
    prepare=lambda db, project, records: _ChangeRequestTable(db, project, records),
    filter_params=frozenset({"cr_status", "active_only", "target_stage_id", "search"}),
    count=lambda db, user, project_id: count_rows(db, ChangeRequest, project_id),
    can_create=_may_submit_change_request,
    approval_gated=True,
)


CORE_RECORD_TABLES: dict[str, RecordTableProvider] = {
    "requirement": REQUIREMENT_TABLE,
    "requirement_action": ACTION_TABLE,
    "change_request": CHANGE_REQUEST_TABLE,
}

#: `{core artefact type: reason}` for a core type whose table is export-only (a module gives its reason in
#: `ModuleDefinition.not_importable`).
CORE_NOT_IMPORTABLE: dict[str, str] = {
    "change_request": (
        "A change request is a proposal whose content depends on its kind (which requirement fields change, proposed "
        "links, attachments, an action to add or remove) and it moves through submit and approval, so it is authored "
        "in its form, not in a file."
    ),
}

#: `{core artefact type: reason}` for a core type that cannot be copied (none: a change request is copied through
#: `services.change_request_copy`).
CORE_NOT_COPYABLE: dict[str, str] = {}

__all__ = [
    "CORE_NOT_COPYABLE", "CORE_NOT_IMPORTABLE", "CORE_RECORD_TABLES", "bool_cell", "bool_parser", "cached_lookup", "date_parser", "enum_filter",
    "enum_parser", "instant_cell", "int_parser", "label_map", "list_cell", "list_parser", "person_parser", "text_parser",
    "uuid_filter",
]
