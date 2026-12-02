"""
Module: modules.traceability.matrices

Saved traceability matrix definitions, owned by a governance profile or by a project, plus the one built-in matrix every
project is offered. Registered as a profile contributor and in the project bundle.

Responsibilities:
- Validate and store a definition (`create_matrix`, `update_matrix`, `delete_matrix`) with one audit event each (names
  only).
- Resolve the definitions in effect for a project (`effective_matrices`): the built-in one, those of the profiles that
  apply, then the project's own, or when it has none the nearest ancestor's.
- Hide a definition the product or an optional profile gives a project and restore it (`hide_matrix`,
  `restore_matrices`).
- Describe what stops a definition being shown (`problems`).
- Count, export and import a profile's definitions and a project's own and hidden ones, naming link types by name.

Design decisions:
- A matrix is a saved question about the links, never a copy of them: it is generated each time it is read.
- Definitions follow the traceability rules' ownership: profiles accumulate, a project's own replace the nearest
  ancestor's, and a project hides what the product or an optional profile gives it, never what an Enforced profile does.
- The built-in **Requirements to actions** matrix lets coverage report which requirements have actions in a project that
  has configured nothing. It has a fixed id, cannot be edited or deleted, and can be hidden like a default.
- A definition naming something no longer available is kept and reported as a problem; it is never generated.
- A definition owned by a profile names only organisation-wide link types, since a project-local type exists in one
  project's tree.
- Import writes definitions without per-definition audit events: the import itself is the recorded act.

Dependencies: `matrix_definition`, `profile_resolution`, `rules` (what a definition may name),
`services.definition_suppression`, `services.project_hierarchy`, `services.audit`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import ArtefactType
from app.models.project import Project
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.modules import registry
from app.modules.traceability import matrix_definition, rules
from app.modules.traceability._shared import MATRIX_DEFINITION_KIND, removal_actor_id
from app.modules.traceability.enums import ProfileMode
from app.modules.traceability.matrix_definition import Matrix
from app.modules.traceability.models import (
    MATRIX_DESCRIPTION_MAX_LENGTH,
    MATRIX_NAME_MAX_LENGTH,
    GovernanceProfile,
    GovernanceTraceabilityMatrix,
)
from app.modules.traceability.profile_resolution import applicable_profiles
from app.modules.traceability.rule_tree import RuleTreeError
from app.services import definition_suppression, project_definitions, reading_terms
from app.services.audit import change_detail, log_event

MATRIX_AUDIT_ENTITY_TYPE = "governance_traceability_matrix"
MATRIX_KIND = "traceability_matrix"
KIND_MATRICES = "traceability_matrices"
PROJECT_ROWS_KEY = "governance_traceability_matrices"
HIDDEN_KEY = "governance_traceability_hidden_matrices"

definition_suppression.register_definition_kind(MATRIX_KIND)

MAX_MATRICES_PER_OWNER = 100

BUILT_IN_ID = uuid.uuid5(uuid.NAMESPACE_URL, "reqtrackmanager:traceability:matrix:requirements-to-actions")
BUILT_IN_NAME = "Requirements to actions"
BUILT_IN_DESCRIPTION = "Each requirement with the actions linked to it."
BUILT_IN_DEFINITION: dict[str, Any] = {
    "rows": {"artefact_type": ArtefactType.REQUIREMENT.value, "subtype": None, "applies_when": None},
    "levels": [{
        "label": "", "direction": "either", "link_types": {"mode": "any"},
        "targets": [{"artefact_type": ArtefactType.REQUIREMENT_ACTION.value, "subtype": None}], "projects": [],
    }],
}

Source = Literal["built_in", "profile", "project", "parent_project"]


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


@dataclass(frozen=True)
class EffectiveMatrix:
    """One definition in effect for a project with where it came from.

    Attributes:
        id: The definition's id (`BUILT_IN_ID` for the built-in one).
        name / description / definition / sort_order: What it holds.
        source: `built_in`, `profile`, `project` (the project's own) or `parent_project` (the nearest ancestor's).
        source_name: The profile's name or the ancestor project's name, else `None`.
        enforced: An Enforced profile gave it, so the project cannot hide it.
        hidden: The project has hidden it.
    """

    id: uuid.UUID
    name: str
    description: str
    definition: Mapping[str, Any]
    sort_order: int
    source: Source
    source_name: str | None = None
    enforced: bool = False
    hidden: bool = False


# --- validation ------------------------------------------------------------------------------------


def _clean_name(name: str) -> str:
    cleaned = " ".join(name.split())
    if not cleaned:
        raise _unprocessable("A matrix needs a name.")
    if len(cleaned) > MATRIX_NAME_MAX_LENGTH:
        raise _unprocessable(f"A matrix name may be at most {MATRIX_NAME_MAX_LENGTH} characters.")
    return cleaned


def _clean_description(description: str) -> str:
    cleaned = description.strip()
    if len(cleaned) > MATRIX_DESCRIPTION_MAX_LENGTH:
        raise _unprocessable(f"A matrix description may be at most {MATRIX_DESCRIPTION_MAX_LENGTH} characters.")
    return cleaned


def parse_definition(db: Session, organization_id: uuid.UUID, project: Project | None, document: Any) -> Matrix:
    """Parses and validates a definition against what its owner may name.

    Raises:
        HTTPException: 422 with the fault and its place.
    """
    vocab = rules.vocabulary(db, organization_id, project, "")
    try:
        return matrix_definition.parse(document, vocab)
    except RuleTreeError as error:
        where = f" (part {error.path})" if error.path else ""
        raise _unprocessable(f"{error}{where}") from None


def problems(
    db: Session, items: Sequence[EffectiveMatrix], organization_id: uuid.UUID, project: Project | None,
) -> dict[uuid.UUID, list[str]]:
    """Why each definition cannot be generated for the owner: an unregistered record type or condition field, or a link
    type its owner cannot use.

    Returns:
        `{matrix id: problems}`; one with none is absent. The vocabulary is read once for all.
    """
    vocab = rules.vocabulary(db, organization_id, project, "")
    found: dict[uuid.UUID, list[str]] = {}
    registered = registry.get_linkable_artefact_types()
    for item in items:
        try:
            matrix = matrix_definition.parse(item.definition, None if item.source == "built_in" else vocab)
        except RuleTreeError as error:
            found[item.id] = [f"{error}" + (f" (part {error.path})" if error.path else "")]
            continue
        missing = sorted(matrix_definition.record_types(matrix) - registered)
        if missing:
            found[item.id] = [f"The record type {t!r} is not available." for t in missing]
    return found


def _require_unique_name(
    db: Session, *, profile_id: uuid.UUID | None, project_id: uuid.UUID | None, name: str, except_id: uuid.UUID | None = None,
) -> None:
    query = select(GovernanceTraceabilityMatrix.id).where(func.lower(GovernanceTraceabilityMatrix.name) == name.lower())
    query = query.where(
        GovernanceTraceabilityMatrix.profile_id == profile_id if profile_id is not None
        else GovernanceTraceabilityMatrix.project_id == project_id
    )
    if except_id is not None:
        query = query.where(GovernanceTraceabilityMatrix.id != except_id)
    if db.scalar(query.limit(1)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A matrix named {name!r} already exists here.")


# --- writes ----------------------------------------------------------------------------------------


def _values(row: GovernanceTraceabilityMatrix) -> dict[str, Any]:
    """A matrix definition as the audit trail records it."""
    return {"name": row.name, "description": row.description, "sort_order": row.sort_order, "definition": row.definition}


def _audit(
    db: Session, row: GovernanceTraceabilityMatrix, action: str, actor_id: uuid.UUID | None, organization_id: uuid.UUID,
    before: dict[str, Any] | None, after: dict[str, Any] | None,
) -> None:
    """Records a change to a definition, in the owning project's change log when a project owns it."""
    log_event(
        db, entity_type=MATRIX_AUDIT_ENTITY_TYPE, entity_id=row.id, action=action, actor_id=actor_id,
        organization_id=organization_id, project_id=row.project_id,
        detail=change_detail(before, after, name=row.name),
    )


def _audit_visibility(
    db: Session, matrix_id: uuid.UUID, name: str, project: Project, *, hidden: bool, actor_id: uuid.UUID,
) -> None:
    """Records a project hiding or restoring a definition it did not write, in that project's change log."""
    log_event(
        db, entity_type=MATRIX_AUDIT_ENTITY_TYPE, entity_id=matrix_id, action="hidden" if hidden else "restored",
        actor_id=actor_id, organization_id=project.organization_id, project_id=project.id, organization_control=True,
        detail=change_detail({"hidden": not hidden}, {"hidden": hidden}, name=name),
    )


def create_matrix(
    db: Session, *, profile: GovernanceProfile | None = None, project: Project | None = None, actor_id: uuid.UUID | None,
    name: str, description: str, definition: Any, audited: bool = True,
) -> GovernanceTraceabilityMatrix:
    """Creates a definition owned by a profile or by a project (exactly one).

    Args:
        db: Active session (not committed).
        profile: The owning profile, or `None`.
        project: The owning project, or `None`.
        actor_id: The acting user.
        name: Unique among the owner's matrices, ignoring case.
        description: A short summary.
        definition: The definition document (`matrix_definition`).
        audited: Whether to record an audit event; a bundle import passes `False`.

    Raises:
        HTTPException: 422 for a name or definition that is not valid; 409 for a duplicate name or an owner at the limit.
    """
    if profile is not None and project is None:
        organization_id = profile.organization_id
    elif project is not None and profile is None:
        organization_id = project.organization_id
    else:
        raise ValueError("A matrix has exactly one owner.")
    owner = {"profile_id": profile.id if profile is not None else None, "project_id": project.id if project is not None else None}
    cleaned = _clean_name(name)
    _require_unique_name(db, name=cleaned, **owner)
    mine = (
        GovernanceTraceabilityMatrix.profile_id == owner["profile_id"] if profile is not None
        else GovernanceTraceabilityMatrix.project_id == owner["project_id"]
    )
    count, last = db.execute(
        select(func.count(), func.max(GovernanceTraceabilityMatrix.sort_order)).where(mine)
    ).one()
    if count >= MAX_MATRICES_PER_OWNER:
        raise HTTPException(status.HTTP_409_CONFLICT, f"At most {MAX_MATRICES_PER_OWNER} matrices can be held here.")
    parsed = parse_definition(db, organization_id, project, definition)
    row = GovernanceTraceabilityMatrix(
        **owner, name=cleaned, description=_clean_description(description), definition=matrix_definition.to_json(parsed),
        sort_order=0 if last is None else last + 1, schema_version=matrix_definition.SCHEMA_VERSION,
    )
    db.add(row)
    db.flush()
    if audited:
        _audit(db, row, "created", actor_id, organization_id, None, _values(row))
    return row


def _owner(db: Session, row: GovernanceTraceabilityMatrix) -> tuple[uuid.UUID, Project | None]:
    """The organisation and, for a project's definition, the project that own `row`."""
    if row.project_id is not None:
        project = db.get(Project, row.project_id)
        if project is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
        return project.organization_id, project
    profile = db.get(GovernanceProfile, row.profile_id)
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not found.")
    return profile.organization_id, None


def update_matrix(
    db: Session, *, row: GovernanceTraceabilityMatrix, actor_id: uuid.UUID | None, changes: Mapping[str, Any],
    audited: bool = True,
) -> GovernanceTraceabilityMatrix:
    """Changes the fields named in `changes` (`name`, `description`, `definition`, `sort_order`); the others are kept.
    `audited` is `False` for a file or bundle import, whose own event is the recorded act.

    Raises:
        HTTPException: As `create_matrix`.
    """
    organization_id, project = _owner(db, row)
    before = _values(row)
    if "name" in changes:
        cleaned = _clean_name(changes["name"])
        _require_unique_name(db, profile_id=row.profile_id, project_id=row.project_id, name=cleaned, except_id=row.id)
        row.name = cleaned
    if "description" in changes:
        row.description = _clean_description(changes["description"])
    if "sort_order" in changes:
        row.sort_order = int(changes["sort_order"])
    if "definition" in changes:
        parsed = parse_definition(db, organization_id, project, changes["definition"])
        row.definition = matrix_definition.to_json(parsed)
        row.schema_version = matrix_definition.SCHEMA_VERSION
    db.flush()
    if audited:
        _audit(db, row, "updated", actor_id, organization_id, before, _values(row))
    return row


def delete_matrix(db: Session, *, row: GovernanceTraceabilityMatrix, actor_id: uuid.UUID) -> None:
    """Deletes a definition and every project's hiding of it."""
    organization_id, _project = _owner(db, row)
    _audit(db, row, "deleted", actor_id, organization_id, _values(row), None)
    definition_suppression.forget_definition(db, MATRIX_KIND, row.id)
    db.delete(row)
    db.flush()


def forget_profile_matrices(db: Session, profile_id: uuid.UUID) -> None:
    """Removes every project's hiding of the definitions a profile owns, before the profile is deleted."""
    for matrix_id in db.scalars(  # query-order-ok: forgets every matrix
        select(GovernanceTraceabilityMatrix.id).where(GovernanceTraceabilityMatrix.profile_id == profile_id)
    ).all():
        definition_suppression.forget_definition(db, MATRIX_KIND, matrix_id)


# --- reading ---------------------------------------------------------------------------------------


def profile_matrices(db: Session, profile_id: uuid.UUID) -> list[GovernanceTraceabilityMatrix]:
    """A profile's definitions in display order."""
    return list(db.scalars(
        select(GovernanceTraceabilityMatrix).where(GovernanceTraceabilityMatrix.profile_id == profile_id)
        .order_by(GovernanceTraceabilityMatrix.sort_order, func.lower(GovernanceTraceabilityMatrix.name))
    ))


def own_matrices(db: Session, project_id: uuid.UUID) -> list[GovernanceTraceabilityMatrix]:
    """A project's own definitions in display order."""
    return list(db.scalars(
        select(GovernanceTraceabilityMatrix).where(GovernanceTraceabilityMatrix.project_id == project_id)
        .order_by(GovernanceTraceabilityMatrix.sort_order, func.lower(GovernanceTraceabilityMatrix.name))
    ))


def get_profile_matrix(db: Session, profile_id: uuid.UUID, matrix_id: uuid.UUID) -> GovernanceTraceabilityMatrix | None:
    """A profile's definition by id, or `None` (also for one of another owner)."""
    row = db.get(GovernanceTraceabilityMatrix, matrix_id)
    return row if row is not None and row.profile_id == profile_id else None


def get_own_matrix(db: Session, project_id: uuid.UUID, matrix_id: uuid.UUID) -> GovernanceTraceabilityMatrix | None:
    """A project's own definition by id, or `None` (also for one of another owner)."""
    row = db.get(GovernanceTraceabilityMatrix, matrix_id)
    return row if row is not None and row.project_id == project_id else None


def as_effective(row: GovernanceTraceabilityMatrix, source: Source, source_name: str | None = None) -> EffectiveMatrix:
    """A stored row as an effective definition."""
    return EffectiveMatrix(row.id, row.name, row.description, row.definition, row.sort_order, source, source_name)


def _built_in_text() -> tuple[str, str]:
    """The built-in matrix's name and description, in the terms being read (`services.reading_terms`)."""
    plural = reading_terms.type_name("requirement", "Requirements")
    singular = reading_terms.type_noun(reading_terms.type_name("requirement", "Requirement"))
    return BUILT_IN_NAME.replace("Requirements", plural), BUILT_IN_DESCRIPTION.replace("requirement", singular)


def effective_matrices(db: Session, project: Project) -> list[EffectiveMatrix]:
    """Every definition in effect for a project, hidden ones included and flagged.

    Returns:
        The built-in definition, those of the profiles that apply (Enforced first, then Default, then Opt-in, each by
        name), then the project's own or, when it has none, the nearest ancestor's that has any.
    """
    hidden = definition_suppression.get_suppressed_ids(db, project.id, MATRIX_KIND)
    out = [EffectiveMatrix(
        BUILT_IN_ID, *_built_in_text(), BUILT_IN_DEFINITION, 0, "built_in",
        hidden=BUILT_IN_ID in hidden,
    )]
    applied = applicable_profiles(db, project.id)
    if applied:
        by_profile: dict[uuid.UUID, list[GovernanceTraceabilityMatrix]] = defaultdict(list)
        for row in db.scalars(
            select(GovernanceTraceabilityMatrix)
            .where(GovernanceTraceabilityMatrix.profile_id.in_([a.profile_id for a in applied]))
            .order_by(GovernanceTraceabilityMatrix.sort_order, func.lower(GovernanceTraceabilityMatrix.name))
        ):
            if row.profile_id is not None:
                by_profile[row.profile_id].append(row)
        for profile in applied:
            enforced = profile.mode == ProfileMode.ENFORCED.value
            out.extend(
                EffectiveMatrix(
                    row.id, row.name, row.description, row.definition, row.sort_order, "profile", profile.name,
                    enforced, not enforced and row.id in hidden,
                )
                for row in by_profile.get(profile.profile_id, [])
            )
    for owner_id in project_definitions.effective_chain(db, project.id, MATRIX_DEFINITION_KIND):
        found = own_matrices(db, owner_id)
        if found:
            name = None if owner_id == project.id else db.scalar(select(Project.name).where(Project.id == owner_id))
            source: Source = "project" if owner_id == project.id else "parent_project"
            out.extend(as_effective(row, source, name) for row in found)
            break
    return out


def get_matrix_in_project(db: Session, project: Project, matrix_id: uuid.UUID) -> EffectiveMatrix | None:
    """The effective entry for a definition id among the project's, or `None`."""
    return next((m for m in effective_matrices(db, project) if m.id == matrix_id), None)


# --- hide and restore ------------------------------------------------------------------------------


def hide_matrix(db: Session, *, project: Project, matrix_id: uuid.UUID, actor_id: uuid.UUID) -> None:
    """Hides the built-in definition or one an optional profile gives the project.

    Raises:
        HTTPException: 404 for any other definition; 409 for one of an Enforced profile.
    """
    entry = get_matrix_in_project(db, project, matrix_id)
    if entry is None or entry.source not in ("built_in", "profile"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Matrix not found.")
    if entry.enforced:
        raise HTTPException(status.HTTP_409_CONFLICT, "A matrix of an enforced profile cannot be hidden by a project.")
    if definition_suppression.hide_definition(db, project.id, MATRIX_KIND, matrix_id):
        _audit_visibility(db, matrix_id, entry.name, project, hidden=True, actor_id=actor_id)


def restore_matrices(db: Session, *, project: Project, matrix_ids: set[uuid.UUID] | None, actor_id: uuid.UUID) -> int:
    """Shows hidden definitions in the project again (every one when `matrix_ids` is `None`).

    Returns:
        How many were restored.
    """
    restored = definition_suppression.restore_definitions(db, project.id, MATRIX_KIND, matrix_ids)
    for matrix_id in sorted(restored, key=str):
        row = db.get(GovernanceTraceabilityMatrix, matrix_id)
        name = BUILT_IN_NAME if matrix_id == BUILT_IN_ID else None if row is None else row.name
        if name is not None:
            _audit_visibility(db, matrix_id, name, project, hidden=False, actor_id=actor_id)
    return len(restored)


# --- bundles ---------------------------------------------------------------------------------------


def _link_type_names(db: Session, ids: set[uuid.UUID]) -> dict[str, str]:
    if not ids:
        return {}
    return {
        str(row_id): name for row_id, name in db.execute(
            select(RequirementLinkTypeDefinition.id, RequirementLinkTypeDefinition.forward_name)
            .where(RequirementLinkTypeDefinition.id.in_(ids))
        ).tuples()
    }


def _with_link_types(definition: Mapping[str, Any], change: Callable[[list[Any]], list[Any]]) -> dict[str, Any]:
    """A copy of a definition document with each level's link type list passed through `change`."""
    levels = []
    for level in definition.get("levels") or []:
        level = dict(level) if isinstance(level, Mapping) else level
        types = level.get("link_types") if isinstance(level, dict) else None
        if isinstance(types, Mapping) and types.get("mode") == "types":
            level["link_types"] = {"mode": "types", "ids": change(list(types.get("ids") or []))}
        levels.append(level)
    return {**definition, "levels": levels}


def _export(db: Session, rows: Sequence[GovernanceTraceabilityMatrix]) -> list[dict[str, Any]]:
    named: set[uuid.UUID] = set()

    def collect(ids: list[Any]) -> list[Any]:
        named.update(uuid.UUID(str(i)) for i in ids)
        return ids

    for row in rows:
        _with_link_types(row.definition, collect)
    names = _link_type_names(db, named)
    return [
        {
            "name": row.name, "description": row.description, "sort_order": row.sort_order,
            "definition": _with_link_types(row.definition, lambda ids: [names.get(str(i), "") for i in ids]),
        }
        for row in rows
    ]


def _import_matrix(
    db: Session, entry: Mapping[str, Any], *, organization_id: uuid.UUID, profile: GovernanceProfile | None,
    project: Project | None, warn: Callable[[str], None],
) -> None:
    """Writes one bundled definition, translating link type names to this organisation's ids. A definition of the same
    name (ignoring case) that the owner already holds is updated in place. One that cannot be written is reported and
    left out."""
    name = str(entry.get("name", ""))
    usable = rules.link_type_ids_for(db, organization_id, project)
    by_name = {n.casefold(): i for i, n in _link_type_names(db, usable).items()}
    missing: list[str] = []

    def to_ids(names: list[Any]) -> list[Any]:
        ids = []
        for n in names:
            found = by_name.get(str(n).casefold())
            if found is None:
                missing.append(str(n))
            else:
                ids.append(found)
        return ids

    definition = entry.get("definition")
    definition = _with_link_types(definition, to_ids) if isinstance(definition, Mapping) else definition
    if missing:
        warn(f"The traceability matrix {name!r} was not imported: the link type {missing[0]!r} does not exist here.")
        return
    owner_filter = (
        GovernanceTraceabilityMatrix.profile_id == profile.id if profile is not None
        else GovernanceTraceabilityMatrix.project_id == (project.id if project is not None else None)
    )
    existing = db.scalar(select(GovernanceTraceabilityMatrix).where(
        func.lower(GovernanceTraceabilityMatrix.name) == name.strip().lower(), owner_filter,
    ))
    try:
        if existing is not None:
            update_matrix(
                db, row=existing, actor_id=None, audited=False,
                changes={"description": str(entry.get("description") or ""), "definition": definition},
            )
            return
        create_matrix(
            db, profile=profile, project=project, actor_id=None, audited=False, name=name,
            description=str(entry.get("description") or ""), definition=definition,
        )
    except HTTPException as error:
        warn(f"The traceability matrix {name!r} was not imported: {error.detail}")


def count_rows(db: Session, profile_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
    """`ProfileContributor.count_rows`: per profile, the matrices it owns."""
    return {
        profile_id: count
        for profile_id, count in db.execute(
            select(GovernanceTraceabilityMatrix.profile_id, func.count())
            .where(GovernanceTraceabilityMatrix.profile_id.in_(profile_ids))
            .group_by(GovernanceTraceabilityMatrix.profile_id)
        ).tuples()
        if profile_id is not None
    }


def export_rows(db: Session, profile_id: uuid.UUID) -> list[dict[str, Any]]:
    """`ProfileContributor.export_rows`: one entry per matrix of the profile, in display order."""
    return [{"kind": KIND_MATRICES, **entry} for entry in _export(db, profile_matrices(db, profile_id))]


def import_rows(db: Session, profile_id: uuid.UUID, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.import_rows`: writes the bundle's matrices into the profile."""
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None:
        return
    for entry in rows:
        if entry.get("kind") != KIND_MATRICES:
            warn("A traceability matrix entry of an unknown kind was not imported.")
            continue
        _import_matrix(db, entry, organization_id=profile.organization_id, profile=profile, project=None, warn=warn)


def export_project_rows(db: Session, project: Project) -> list[dict[str, Any]]:
    """The project's own matrices as bundle entries."""
    return _export(db, own_matrices(db, project.id))


def import_project_rows(db: Session, project: Project, rows: Sequence[Mapping[str, Any]], warn: Callable[[str], None]) -> None:
    """Writes the bundle's entries as the project's own matrices."""
    for entry in rows:
        _import_matrix(db, entry, organization_id=project.organization_id, profile=None, project=project, warn=warn)


def export_hidden(db: Session, project: Project) -> list[dict[str, Any]]:
    """What the project hides: the built-in matrix, and profile matrices by profile and matrix name."""
    hidden = definition_suppression.get_suppressed_ids(db, project.id, MATRIX_KIND)
    if not hidden:
        return []
    entries: list[dict[str, Any]] = [{"built_in": True}] if BUILT_IN_ID in hidden else []
    rows = db.execute(
        select(GovernanceProfile.name, GovernanceTraceabilityMatrix.name)
        .join(GovernanceTraceabilityMatrix, GovernanceTraceabilityMatrix.profile_id == GovernanceProfile.id)
        .where(
            GovernanceTraceabilityMatrix.id.in_(hidden), GovernanceProfile.organization_id == project.organization_id,
            GovernanceProfile.project_id.is_(None),
        )
        .order_by(GovernanceProfile.name, GovernanceTraceabilityMatrix.name)
    ).tuples().all()
    return entries + [{"profile": profile, "matrix": matrix} for profile, matrix in rows]


def import_hidden(db: Session, project: Project, rows: Sequence[Mapping[str, Any]], warn: Callable[[str], None]) -> None:
    """Hides the bundle's matrices in the project. One the organisation lacks, and one of an Enforced profile, are
    reported and left visible."""
    for entry in rows:
        if entry.get("built_in"):
            definition_suppression.hide_definition(db, project.id, MATRIX_KIND, BUILT_IN_ID)
            continue
        profile_name, matrix_name = str(entry.get("profile", "")), str(entry.get("matrix", ""))
        found = db.scalar(
            select(GovernanceTraceabilityMatrix)
            .join(GovernanceProfile, GovernanceProfile.id == GovernanceTraceabilityMatrix.profile_id)
            .where(
                GovernanceProfile.organization_id == project.organization_id, GovernanceProfile.project_id.is_(None),
                func.lower(GovernanceProfile.name) == profile_name.lower(),
                func.lower(GovernanceTraceabilityMatrix.name) == matrix_name.lower(),
            )
        )
        profile = None if found is None else db.get(GovernanceProfile, found.profile_id)
        if found is None or profile is None:
            warn(f"The traceability matrix {matrix_name!r} of the profile {profile_name!r} does not exist here; it was not hidden.")
        elif profile.mode == ProfileMode.ENFORCED.value:
            warn(f"The traceability matrix {matrix_name!r} belongs to an enforced profile and was not hidden.")
        else:
            definition_suppression.hide_definition(db, project.id, MATRIX_KIND, found.id)


def row_key(row: Mapping[str, Any]) -> str:
    """`ProfileContributor.row_key`: a matrix is identified by its name, ignoring case."""
    return str(row.get("name", "")).strip().casefold()


def export_project(db: Session, project: Project) -> list[dict[str, Any]]:
    """`ProfileContributor.export_project`: the project's own matrices in the profile row shape."""
    return [{"kind": KIND_MATRICES, **entry} for entry in export_project_rows(db, project)]


def _remove_named(
    db: Session, owned: Sequence[GovernanceTraceabilityMatrix], rows: Sequence[Mapping[str, Any]], warn: Callable[[str], None],
) -> None:
    """Deletes the owner's matrices named by `rows` (by `row_key`) through `delete_matrix`; a name the owner does not hold is
    reported."""
    by_key = {row_key({"name": matrix.name}): matrix for matrix in owned}
    actor_id = removal_actor_id()
    for entry in rows:
        matrix = by_key.get(row_key(entry))
        if matrix is None:
            warn(f"The traceability matrix {str(entry.get('name', ''))!r} was not removed: it does not exist here.")
        else:
            delete_matrix(db, row=matrix, actor_id=actor_id)


def remove_rows(db: Session, profile_id: uuid.UUID, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.remove_rows`: deletes the profile's matrices named by `rows` through `delete_matrix`, so each
    deletion is audited as on the screen and every project's hiding of it is forgotten."""
    _remove_named(db, profile_matrices(db, profile_id), rows, warn)


def remove_project(db: Session, project: Project, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.remove_project`: deletes the project's own matrices named by `rows` through `delete_matrix`."""
    _remove_named(db, own_matrices(db, project.id), rows, warn)
