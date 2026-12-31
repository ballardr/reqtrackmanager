"""
Module: modules.traceability.matrix_router

API of traceability matrices and coverage, in two route groups the module's organisation and project routers include:
`org_routes` (a governance profile's matrices) and `project_routes` (a project's matrices in effect, its own, hiding and
restoring one, generating a saved or ad hoc matrix, exporting it, and the coverage report).

Design decisions:
- Every route needs the `traceability_matrices` part to be in effect; no route needs traceability rules. Changing a
  profile's matrices needs `manage_org_traceability` and a project's own `manage_project_traceability`, with no
  server-administrator bypass.
- Reading, generating and exporting are open to every member who holds `view` on the first column's record type; further
  records are named only where the caller may open them (`matrix_view`), so no matrix reveals more than the Links panel.
- Generating an ad hoc matrix is a `POST` because its definition is a document; it stores nothing.
- The shared list filter applies to the first column, so a matrix can be narrowed by tag, component or to orphans, and
  `?project_scope=` adds the first-column records of related projects the caller can read, with the part in effect there.
- A file is an export: one audit event with counts and filter keys, never cell values.
- Coverage counts only record types the caller may view, and names no record.

Dependencies: `matrices`, `matrix_output`, `coverage`, `rules_router` (the editor's options), `services.rbac`.
"""

from __future__ import annotations

from typing import Any, Literal, get_args
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules import registry
from app.modules.traceability import coverage, cross_project, matrices, matrix_definition, matrix_output
from app.modules.traceability._shared import (
    MANAGE_ORG_TRACEABILITY,
    MANAGE_PROJECT_TRACEABILITY,
    MATRIX_DEFINITION_KIND,
    TRACEABILITY_MATRICES,
    TRACEABILITY_MODULE_KEY,
    TRACEABILITY_RULES,
)
from app.modules.traceability.matrix_schemas import (
    ChainOut,
    ColumnCoverageOut,
    CoverageOut,
    EffectiveMatrixOut,
    GridOut,
    MatrixCoverageOut,
    MatrixCreate,
    MatrixLayout,
    MatrixOptionsOut,
    MatrixOut,
    MatrixRestoreSet,
    MatrixUpdate,
    MatrixViewIn,
    ProjectMatricesOut,
    RuleCoverageOut,
    RulesCoverageOut,
    TypeCoverageOut,
)
from app.modules.traceability.models import GovernanceProfile, GovernanceTraceabilityMatrix
from app.modules.traceability.profile_access import announce, profile_manager, require_may_write
from app.modules.traceability.rule_tree import RuleTreeError
from app.modules.traceability.rules_router import options_for
from app.services import heavy_work, project_definitions, record_summaries
from app.services.audit import log_event
from app.services.downloads import file_response, filename_safe
from app.services.lookups import project_or_404
from app.services.permissions import encode_permission
from app.services.project_scope import ProjectScope
from app.services.rbac import (
    get_effective_permissions,
    permission_satisfied,
    require_org_module_enabled,
    require_org_subcomponent_enabled,
    require_permission,
    require_project_module_enabled,
    require_project_subcomponent_enabled,
)
from app.services.report_document import resolve_branding
from app.services.report_framework import ReportFormat, render_result
from app.services.tags import TagFilter

org_routes = APIRouter()
project_routes = APIRouter()

_org_guards = [
    Depends(require_org_module_enabled(TRACEABILITY_MODULE_KEY)),
    Depends(require_org_subcomponent_enabled(TRACEABILITY_MODULE_KEY, TRACEABILITY_MATRICES)),
]
_org_manage = profile_manager(MANAGE_ORG_TRACEABILITY, MANAGE_PROJECT_TRACEABILITY)
_project_view = require_project_module_enabled(TRACEABILITY_MODULE_KEY)
_project_part = require_project_subcomponent_enabled(TRACEABILITY_MODULE_KEY, TRACEABILITY_MATRICES)
_project_manage = require_permission(MANAGE_PROJECT_TRACEABILITY)
_part = [Depends(_project_part)]


def _org_or_404(db: Session, organization_id: UUID) -> Organization:
    organization = db.get(Organization, organization_id)
    if organization is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return organization


def _profile_or_404(db: Session, organization_id: UUID, profile_id: UUID) -> GovernanceProfile:
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None or profile.organization_id != organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not found.")
    return profile


def _profile_matrix_or_404(db: Session, profile: GovernanceProfile, matrix_id: UUID) -> GovernanceTraceabilityMatrix:
    row = matrices.get_profile_matrix(db, profile.id, matrix_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Matrix not found.")
    return row


def _own_matrix_or_404(db: Session, project: Project, matrix_id: UUID) -> GovernanceTraceabilityMatrix:
    row = matrices.get_own_matrix(db, project.id, matrix_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Matrix not found.")
    return row


def _changes(payload: MatrixUpdate) -> dict[str, Any]:
    """The fields a matrix update names.

    Raises:
        HTTPException: 422 for a field sent as null.
    """
    changes: dict[str, Any] = {}
    for key in payload.model_fields_set:
        value = getattr(payload, key)
        if value is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"The matrix's {key.replace('_', ' ')} cannot be removed.")
        changes[key] = payload.definition.document() if key == "definition" and payload.definition is not None else value
    return changes


def _profile_outs(db: Session, rows: list[GovernanceTraceabilityMatrix], organization_id: UUID) -> list[MatrixOut]:
    found = matrices.problems(db, [matrices.as_effective(r, "profile") for r in rows], organization_id, None)
    return [
        MatrixOut(
            id=r.id, name=r.name, description=r.description, definition=r.definition, sort_order=r.sort_order,
            problems=found.get(r.id, []), created_at=r.created_at, updated_at=r.updated_at,
        )
        for r in rows
    ]


# --- organisation: a profile's matrices ------------------------------------------------------------


@org_routes.get("/matrices/options", response_model=MatrixOptionsOut, dependencies=_org_guards)
def get_org_matrix_options(
    organization_id: UUID, current_user: User = Depends(_org_manage), db: Session = Depends(get_db),
) -> MatrixOptionsOut:
    """What a profile's matrix may name: record types with the organisation's sub-types, condition fields and
    organisation-wide link types."""
    _org_or_404(db, organization_id)
    return _matrix_options(db, organization_id, None)


@org_routes.get("/profiles/{profile_id}/matrices", response_model=list[MatrixOut], dependencies=_org_guards)
def list_profile_matrices(
    organization_id: UUID, profile_id: UUID, current_user: User = Depends(_org_manage), db: Session = Depends(get_db),
) -> list[MatrixOut]:
    """A governance profile's matrices."""
    profile = _profile_or_404(db, organization_id, profile_id)
    return _profile_outs(db, matrices.profile_matrices(db, profile.id), organization_id)


@org_routes.post(
    "/profiles/{profile_id}/matrices", response_model=MatrixOut, status_code=status.HTTP_201_CREATED,
    dependencies=_org_guards,
)
def create_profile_matrix(
    organization_id: UUID, profile_id: UUID, payload: MatrixCreate, current_user: User = Depends(_org_manage),
    db: Session = Depends(get_db),
) -> MatrixOut:
    """Creates a matrix the profile gives its projects; it may name only organisation-wide link types."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile, MATRIX_DEFINITION_KIND)
    row = matrices.create_matrix(
        db, profile=profile, actor_id=current_user.id, name=payload.name,
        description=payload.description, definition=payload.definition.document(),
    )
    announce(db, profile, current_user, "has a new traceability matrix")
    db.commit()
    return _profile_outs(db, [row], organization_id)[0]


@org_routes.patch("/profiles/{profile_id}/matrices/{matrix_id}", response_model=MatrixOut, dependencies=_org_guards)
def update_profile_matrix(
    organization_id: UUID, profile_id: UUID, matrix_id: UUID, payload: MatrixUpdate,
    current_user: User = Depends(_org_manage), db: Session = Depends(get_db),
) -> MatrixOut:
    """Changes a profile's matrix."""
    profile = _profile_or_404(db, organization_id, profile_id)
    row = _profile_matrix_or_404(db, profile, matrix_id)
    require_may_write(db, profile, MATRIX_DEFINITION_KIND)
    matrices.update_matrix(db, row=row, actor_id=current_user.id, changes=_changes(payload))
    announce(db, profile, current_user, "has a changed traceability matrix")
    db.commit()
    return _profile_outs(db, [row], organization_id)[0]


@org_routes.delete(
    "/profiles/{profile_id}/matrices/{matrix_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=_org_guards,
)
def delete_profile_matrix(
    organization_id: UUID, profile_id: UUID, matrix_id: UUID, current_user: User = Depends(_org_manage),
    db: Session = Depends(get_db),
) -> None:
    """Deletes a profile's matrix."""
    profile = _profile_or_404(db, organization_id, profile_id)
    row = _profile_matrix_or_404(db, profile, matrix_id)
    matrices.delete_matrix(db, row=row, actor_id=current_user.id)
    announce(db, profile, current_user, "no longer has a traceability matrix")
    db.commit()


# --- project: matrices in effect and its own -------------------------------------------------------


def _project_matrices_out(db: Session, project: Project, user: User) -> ProjectMatricesOut:
    """The project's matrices with their sources, problems and the caller's rights."""
    can_manage = permission_satisfied(get_effective_permissions(db, user.id, project_id=project.id), MANAGE_PROJECT_TRACEABILITY)
    entries = matrices.effective_matrices(db, project)
    own = [e for e in entries if e.source != "profile"]
    found = matrices.problems(db, own, project.organization_id, project)
    found.update(matrices.problems(db, [e for e in entries if e.source == "profile"], project.organization_id, None))
    kept: list[matrices.EffectiveMatrix] = []
    if not project_definitions.may_define(db, project.id, MATRIX_DEFINITION_KIND):
        kept = [matrices.as_effective(row, "project") for row in matrices.own_matrices(db, project.id)]
        found.update(matrices.problems(db, kept, project.organization_id, project))
    return ProjectMatricesOut(can_manage=can_manage, matrices=[
        EffectiveMatrixOut(
            id=e.id, name=e.name, description=e.description, definition=dict(e.definition), sort_order=e.sort_order,
            problems=found.get(e.id, []), source=e.source, source_name=e.source_name, enforced=e.enforced,
            hidden=e.hidden, can_edit=can_manage and e.source == "project" and in_effect,
            can_hide=can_manage and e.source in ("built_in", "profile") and not e.enforced,
            grid_available=len(e.definition.get("levels") or []) == 1, in_effect=in_effect,
        )
        for group, in_effect in ((entries, True), (kept, False))
        for e in group
    ])


def _one(db: Session, project: Project, user: User, matrix_id: UUID) -> EffectiveMatrixOut:
    found = next((m for m in _project_matrices_out(db, project, user).matrices if m.id == matrix_id), None)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Matrix not found.")
    return found


@project_routes.get("/matrices", response_model=ProjectMatricesOut, dependencies=_part)
def list_project_matrices(
    project_id: UUID, current_user: User = Depends(_project_view), db: Session = Depends(get_db),
) -> ProjectMatricesOut:
    """The traceability matrices in effect for the project, with where each comes from."""
    return _project_matrices_out(db, project_or_404(db, project_id), current_user)


@project_routes.get("/matrices/options", response_model=MatrixOptionsOut, dependencies=_part)
def get_project_matrix_options(
    project_id: UUID, current_user: User = Depends(_project_view), db: Session = Depends(get_db),
) -> MatrixOptionsOut:
    """What a matrix may name: record types with the project's sub-types, condition fields and usable link types. Open to
    every member, since anyone may generate an ad hoc matrix."""
    project = project_or_404(db, project_id)
    return _matrix_options(db, project.organization_id, project)


def _matrix_options(db: Session, organization_id: UUID, project: Project | None) -> MatrixOptionsOut:
    """What a matrix of this owner may name."""
    offered = options_for(db, organization_id, project)
    return MatrixOptionsOut(
        types=offered.types, fields=offered.fields, link_types=offered.link_types,
        directions=list(matrix_definition.DIRECTIONS), max_levels=matrix_definition.MAX_LEVELS,
    )


@project_routes.post("/matrices", response_model=EffectiveMatrixOut, status_code=status.HTTP_201_CREATED, dependencies=_part)
def create_project_matrix(
    project_id: UUID, payload: MatrixCreate, current_user: User = Depends(_project_manage), db: Session = Depends(get_db),
) -> EffectiveMatrixOut:
    """Saves a matrix the project owns. Once the project has any of its own it no longer follows its ancestor's. 409
    where the organisation does not allow the project its own matrices."""
    project = project_or_404(db, project_id)
    project_definitions.require_may_define(db, project, MATRIX_DEFINITION_KIND)
    row = matrices.create_matrix(
        db, project=project, actor_id=current_user.id, name=payload.name, description=payload.description,
        definition=payload.definition.document(),
    )
    db.commit()
    return _one(db, project, current_user, row.id)


@project_routes.post("/matrices/restore", response_model=ProjectMatricesOut, dependencies=_part)
def restore_project_matrices(
    project_id: UUID, payload: MatrixRestoreSet, current_user: User = Depends(_project_manage), db: Session = Depends(get_db),
) -> ProjectMatricesOut:
    """Shows hidden matrices in the project again (every hidden one when none is named)."""
    project = project_or_404(db, project_id)
    matrices.restore_matrices(
        db, project=project, matrix_ids=None if payload.matrix_ids is None else set(payload.matrix_ids),
        actor_id=current_user.id,
    )
    db.commit()
    return _project_matrices_out(db, project, current_user)


@project_routes.get("/matrices/{matrix_id}", response_model=EffectiveMatrixOut, dependencies=_part)
def get_project_matrix(
    project_id: UUID, matrix_id: UUID, current_user: User = Depends(_project_view), db: Session = Depends(get_db),
) -> EffectiveMatrixOut:
    """One matrix in effect for the project."""
    return _one(db, project_or_404(db, project_id), current_user, matrix_id)


@project_routes.patch("/matrices/{matrix_id}", response_model=EffectiveMatrixOut, dependencies=_part)
def update_project_matrix(
    project_id: UUID, matrix_id: UUID, payload: MatrixUpdate, current_user: User = Depends(_project_manage),
    db: Session = Depends(get_db),
) -> EffectiveMatrixOut:
    """Changes a matrix the project owns. 409 where the organisation does not allow the project its own matrices."""
    project = project_or_404(db, project_id)
    project_definitions.require_may_define(db, project, MATRIX_DEFINITION_KIND)
    matrices.update_matrix(db, row=_own_matrix_or_404(db, project, matrix_id), actor_id=current_user.id, changes=_changes(payload))
    db.commit()
    return _one(db, project, current_user, matrix_id)


@project_routes.delete("/matrices/{matrix_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=_part)
def delete_project_matrix(
    project_id: UUID, matrix_id: UUID, current_user: User = Depends(_project_manage), db: Session = Depends(get_db),
) -> None:
    """Deletes a matrix the project owns."""
    project = project_or_404(db, project_id)
    matrices.delete_matrix(db, row=_own_matrix_or_404(db, project, matrix_id), actor_id=current_user.id)
    db.commit()


@project_routes.post("/matrices/{matrix_id}/hide", response_model=EffectiveMatrixOut, dependencies=_part)
def hide_project_matrix(
    project_id: UUID, matrix_id: UUID, current_user: User = Depends(_project_manage), db: Session = Depends(get_db),
) -> EffectiveMatrixOut:
    """Hides the built-in matrix or one a Default or Opt-in profile gives the project."""
    project = project_or_404(db, project_id)
    matrices.hide_matrix(db, project=project, matrix_id=matrix_id, actor_id=current_user.id)
    db.commit()
    return _one(db, project, current_user, matrix_id)


# --- generating ------------------------------------------------------------------------------------


def _parsed_or_422(db: Session, project: Project, matrix_id: UUID) -> tuple[str, matrix_definition.Matrix]:
    """A saved matrix's name and parsed definition.

    Raises:
        HTTPException: 404 for a matrix the project does not have; 422 for one that cannot be generated, with why.
    """
    entry = matrices.get_matrix_in_project(db, project, matrix_id)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Matrix not found.")
    found = matrices.problems(db, [entry], project.organization_id, None if entry.source == "profile" else project)
    if found:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, " ".join(found[entry.id]))
    try:
        return entry.name, matrix_definition.parse(entry.definition)
    except RuleTreeError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None


def _page(
    db: Session, user: User, project: Project, matrix: matrix_definition.Matrix, tag_filter: TagFilter,
    project_scope: ProjectScope, *, layout: MatrixLayout, offset: int, limit: int, gaps_only: bool,
) -> ChainOut | GridOut:
    generated = matrix_output.generate(
        db, user, project, matrix, tag_filter, project_scope, gaps_only_rows=gaps_only and layout == "grid",
    )
    if layout == "grid":
        return matrix_output.grid_page(db, user, project, generated, offset=offset, limit=limit)
    return matrix_output.chain_page(db, project, generated, offset=offset, limit=limit, gaps_only=gaps_only)


_LAYOUT = Query("chain", description="`chain` (one row per path) or `grid` (rows against columns, a two-column matrix only).")
_OFFSET = Query(0, ge=0, description="Rows to skip.")
_LIMIT = Query(100, ge=1, le=matrix_output.MAX_PAGE_ROWS, description="Rows to return.")
_GAPS = Query(False, description="Only the rows with a gap.")
_FORMAT = Query("csv", description="csv, pdf, docx, html, odt, xlsx or ods.")


@project_routes.get("/matrices/{matrix_id}/view", response_model=ChainOut | GridOut, dependencies=_part)
def view_project_matrix(
    project_id: UUID, matrix_id: UUID, layout: MatrixLayout = _LAYOUT, offset: int = _OFFSET, limit: int = _LIMIT,
    gaps_only: bool = _GAPS, tag_filter: TagFilter = Depends(), project_scope: ProjectScope = Depends(),
    current_user: User = Depends(_project_view), db: Session = Depends(get_db),
) -> ChainOut | GridOut:
    """Generates a saved matrix from the links as they are now; the list filter parameters narrow its first column."""
    project = project_or_404(db, project_id)
    _name, matrix = _parsed_or_422(db, project, matrix_id)
    heavy_work.begin(project.organization_id, "matrix")
    return _page(
        db, current_user, project, matrix, tag_filter, project_scope, layout=layout, offset=offset, limit=limit,
        gaps_only=gaps_only,
    )


@project_routes.post("/matrix-view", response_model=ChainOut | GridOut, dependencies=_part)
def view_ad_hoc_matrix(
    project_id: UUID, payload: MatrixViewIn, layout: MatrixLayout = _LAYOUT, offset: int = _OFFSET, limit: int = _LIMIT,
    gaps_only: bool = _GAPS, tag_filter: TagFilter = Depends(), project_scope: ProjectScope = Depends(),
    current_user: User = Depends(_project_view), db: Session = Depends(get_db),
) -> ChainOut | GridOut:
    """Generates a matrix from the definition sent, without saving it."""
    project = project_or_404(db, project_id)
    matrix = matrices.parse_definition(db, project.organization_id, project, payload.definition.document())
    heavy_work.begin(project.organization_id, "matrix")
    return _page(
        db, current_user, project, matrix, tag_filter, project_scope, layout=layout, offset=offset, limit=limit,
        gaps_only=gaps_only,
    )


def _export(
    db: Session, user: User, project: Project, matrix: matrix_definition.Matrix, tag_filter: TagFilter,
    project_scope: ProjectScope, *, name: str, matrix_id: UUID | None, layout: MatrixLayout, fmt: ReportFormat, gaps_only: bool,
) -> Response:
    """The file of a generated matrix, audited as one export."""
    if fmt == "json":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose a file format.")
    generated = matrix_output.generate(
        db, user, project, matrix, tag_filter, project_scope, gaps_only_rows=gaps_only and layout == "grid",
    )
    result, withheld = matrix_output.export_result(
        db, user, project, generated, title=name, layout=layout, fmt=fmt, gaps_only=gaps_only,
    )
    rendered = render_result(result, fmt, branding=resolve_branding(db, _org_or_404(db, project.organization_id)))
    section = result.sections[0]
    log_event(
        db, entity_type="project", entity_id=project.id, action="traceability_matrix_exported", actor_id=user.id,
        organization_id=project.organization_id, project_id=project.id,
        detail={
            "matrix_id": None if matrix_id is None else str(matrix_id), "layout": layout, "format": fmt,
            "rows": len(section.rows), "columns": len(section.columns),
            "filters": [*tag_filter.applied_keys, *(["project_scope"] if project_scope.widened else [])],
            "titles_withheld": withheld,
        },
    )
    db.commit()
    stem = f"{filename_safe(project.name, fallback='project')}-{filename_safe(name.lower(), fallback='matrix')}"
    return file_response(rendered.content, stem, rendered.extension)


@project_routes.get("/matrices/{matrix_id}/export", dependencies=_part)
def export_project_matrix(
    project_id: UUID, matrix_id: UUID, format: ReportFormat = _FORMAT, layout: MatrixLayout = _LAYOUT,
    gaps_only: bool = _GAPS, tag_filter: TagFilter = Depends(), project_scope: ProjectScope = Depends(),
    current_user: User = Depends(_project_view), db: Session = Depends(get_db),
) -> Response:
    """A saved matrix as a file."""
    project = project_or_404(db, project_id)
    name, matrix = _parsed_or_422(db, project, matrix_id)
    heavy_work.begin(project.organization_id, "matrix")
    return _export(
        db, current_user, project, matrix, tag_filter, project_scope, name=name, matrix_id=matrix_id, layout=layout, fmt=format,
        gaps_only=gaps_only,
    )


@project_routes.post("/matrix-export", dependencies=_part)
def export_ad_hoc_matrix(
    project_id: UUID, payload: MatrixViewIn, format: ReportFormat = _FORMAT, layout: MatrixLayout = _LAYOUT,
    gaps_only: bool = _GAPS, tag_filter: TagFilter = Depends(), project_scope: ProjectScope = Depends(),
    current_user: User = Depends(_project_view), db: Session = Depends(get_db),
) -> Response:
    """An ad hoc matrix as a file."""
    project = project_or_404(db, project_id)
    matrix = matrices.parse_definition(db, project.organization_id, project, payload.definition.document())
    heavy_work.begin(project.organization_id, "matrix")
    return _export(
        db, current_user, project, matrix, tag_filter, project_scope, name="Traceability matrix", matrix_id=None, layout=layout,
        fmt=format, gaps_only=gaps_only,
    )


# --- coverage --------------------------------------------------------------------------------------


def _rules_out(found: coverage.RulesCoverage) -> RulesCoverageOut:
    return RulesCoverageOut(
        applicable=found.applicable, complete=found.complete, inherited=found.inherited, excepted=found.excepted,
        incomplete=found.incomplete, percent_complete=coverage.percent(found.complete, found.applicable),
        percent_excepted=coverage.percent(found.excepted, found.applicable),
        rules=[RuleCoverageOut.model_validate(rule, from_attributes=True) for rule in found.rules],
        unevaluated=list(found.unevaluated),
    )


#: The parts of the coverage read, each computed separately.
CoveragePart = Literal["types", "matrices"]


@project_routes.get("/coverage", response_model=CoverageOut, dependencies=_part)
def get_project_coverage(
    project_id: UUID,
    record_type: list[str] = Query([], description="Only these record types; default every type that has records."),
    matrix_id: list[UUID] = Query([], description="Only these matrices; default every matrix in effect."),
    include: list[CoveragePart] = Query([], description="Only these parts, `types` or `matrices`; default both."),
    current_user: User = Depends(_project_view), db: Session = Depends(get_db),
) -> CoverageOut:
    """Orphans, standing against the rules and matrix reach, computed from the links as they are now.

    Each part is computed from every link of the project, so a screen asks for one part at a time (`include`) and shows
    each when it arrives; a part not asked for is returned empty.

    Only record types the caller may view are counted; a type named that the caller may not view is left out.
    """
    project = project_or_404(db, project_id)
    heavy_work.begin(project.organization_id, "matrix")
    held = get_effective_permissions(db, current_user.id, project_id=project.id)

    def readable(artefact_type: str) -> bool:
        return (
            record_summaries.has_summaries(artefact_type)
            and permission_satisfied(held, encode_permission(artefact_type, "view"))
            and registry.artefact_type_enabled_for_project(db, artefact_type, project.id)
        )

    rules_on = registry.is_module_subcomponent_enabled(db, project.id, TRACEABILITY_MODULE_KEY, TRACEABILITY_RULES)
    parts = set(include) or set(get_args(CoveragePart))
    wanted = set(record_type) or registry.get_linkable_artefact_types()
    measured = sorted(wanted & registry.get_linkable_artefact_types(), key=registry.get_artefact_type_label)
    types = []
    left_out = False
    for artefact_type in measured if "types" in parts else []:
        if not readable(artefact_type):
            continue
        found = coverage.type_coverage(db, project, artefact_type, viewer_id=current_user.id, with_rules=rules_on)
        if not found.total and not record_type:
            continue
        left_out = left_out or (found.rules is not None and found.rules.links_left_out)
        types.append(TypeCoverageOut(
            artefact_type=artefact_type, label=registry.get_artefact_type_label(artefact_type), total=found.total,
            orphans=found.orphans, percent_linked=coverage.percent(found.total - found.orphans, found.total),
            rules=None if found.rules is None else _rules_out(found.rules),
        ))

    entries = [
        e for e in (matrices.effective_matrices(db, project) if "matrices" in parts else [])
        if not e.hidden and (not matrix_id or e.id in matrix_id)
    ]
    problems = matrices.problems(db, [e for e in entries if e.source != "profile"], project.organization_id, project)
    problems.update(matrices.problems(db, [e for e in entries if e.source == "profile"], project.organization_id, None))
    reached = []
    for entry in entries:
        try:
            matrix = matrix_definition.parse(entry.definition)
        except RuleTreeError:
            reached.append(MatrixCoverageOut(
                matrix_id=entry.id, name=entry.name, first_column_label="", total=0, columns=[],
                problems=problems.get(entry.id, []),
            ))
            continue
        if not readable(matrix.rows.artefact_type):
            continue
        total, columns, matrix_left_out = (0, (), False) if entry.id in problems else coverage.matrix_coverage(
            db, project, matrix, viewer_id=current_user.id,
        )
        left_out = left_out or matrix_left_out
        labels = [matrix_output.level_label(level) for level in matrix.levels]
        reached.append(MatrixCoverageOut(
            matrix_id=entry.id, name=entry.name, first_column_label=matrix_output.rows_label(matrix), total=total,
            columns=[
                ColumnCoverageOut(
                    label=label, reached=column.reached, inherited=column.inherited, missing=column.missing,
                    percent_reached=coverage.percent(column.reached, total),
                )
                for label, column in zip(labels, columns, strict=False)
            ],
            problems=problems.get(entry.id, []),
        ))
    return CoverageOut(
        cross_project_counting=cross_project.screen_counting(db, project), rules_available=rules_on, types=types,
        matrices=reached, links_left_out=left_out,
    )
