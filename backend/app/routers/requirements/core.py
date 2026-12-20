"""
Module: routers.requirements.core

Base CRUD for requirements (create/list/import/export/get/update/delete/
restore), version history, activity, and scoping-stage reordering (C-E-03).

Also home for the shared private helpers used across the `requirements`
package's other bucket files: `_get_requirement_in_project`,
`_require_edit_role`, `_to_out`, and `_has_open_change_request` (the last
used only from inside `_to_out`'s own body). Every other sub-file that needs
one of the first three imports it directly from here rather than
duplicating it.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.metrics import (
    requirements_archived_total,
    requirements_created_total,
    requirements_updated_total,
)
from app.models.change_request import ChangeRequest
from app.models.custom_field import CustomFieldEntityKind
from app.models.enums import (
    ArtefactType,
    ProjectRole,
    RequirementStatus,
    StagePhaseKind,
)
from app.models.project import Project, ProjectCategory, ProjectComponent, ProjectStage
from app.models.requirement import Requirement, RequirementVersion
from app.models.user import User
from app.schemas.changes import ChangeEntryOut
from app.schemas.project import MoveDirection
from app.schemas.requirement import (
    RequirementAliasOut,
    RequirementCreate,
    RequirementOut,
    RequirementUpdate,
    RequirementVersionOut,
)
from app.services import (
    approval_policy,
    approval_separation,
    component_stages,
    engagement,
    pubsub,
    record_extensions,
    withdrawal,
)
from app.services import requirement_aliases as alias_service
from app.services.audit import log_event
from app.services.baseline import check_record_approval
from app.services.changes import get_project_changes
from app.services.custom_fields import validate_custom_field_values
from app.services.external_reference_surfaces import reference_texts
from app.services.list_sort import order_records
from app.services.lookups import project_or_404
from app.services.placements import PlacementPair
from app.services.principals import label_of, validate_principal
from app.services.project_scope import ProjectScope
from app.services.rbac import get_effective_project_roles, require_project_view
from app.services.requirement_aliases import active_aliases
from app.services.requirement_types import REQUIREMENT_TYPES, requirement_subtypes
from app.services.requirement_types import type_names as requirement_type_names
from app.services.requirements import (
    CAN_EDIT_ROLES,
    OPEN_CR_STATUSES,
    ROW_ORDER_COLUMNS,
    ROW_TEXT_SORTS,
    ListPrefetch,
    ListRow,
    RequirementFilters,
    archive_requirement,
    create_requirement,
    edit_requirement,
    filter_requirement_rows,
    get_current_version,
    get_keywords,
    is_locked,
    list_row_sort_value,
    list_sort_column,
    prefetch_for_list,
    requirements_by_ids,
    unarchive_requirement,
    version_people,
)
from app.services.stage_workflows import current_stage_kind

router = APIRouter(tags=["requirements-core"])


def _require_edit_role(db: Session, user: User, project_id: UUID) -> None:
    """Raises 403 unless `user` holds a requirement-editing role on the project.

    No server-admin bypass (I-M-05): requirement content is "data within
    organisations".
    """
    if not get_effective_project_roles(db, user.id, project_id) & set(CAN_EDIT_ROLES):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only stakeholders, administrators, or managers may do this.")


REQUIRES_APPROVAL_STATUSES = {RequirementStatus.DRAFT, RequirementStatus.REVIEWED}


def _approval_subtypes(
    db: Session, project: Project, requirement_id: UUID | None, new_type_id: UUID | None,
) -> list[str | None]:
    """The requirement types an approval is judged under: the requirement's current type and, when the same request changes
    it, the new one, so changing the type cannot be used to approve under a less restrictive policy. `[None]` (the whole
    type) when there is no requirement or it has no type."""
    names: list[str | None] = []
    if requirement_id is not None:
        current = requirement_subtypes(db, project.id, [requirement_id]).get(requirement_id)
        if current is not None:
            names.append(current)
    if new_type_id is not None:
        offered = REQUIREMENT_TYPES.resolve_effective(db, project.id, project.organization_id)
        chosen = next((entry.name for entry in offered if entry.id == new_type_id), None)
        if chosen is not None and chosen not in names:
            names.append(chosen)
    return names or [None]


def require_requirement_approver(
    db: Session, user: User, project: Project, requirement_id: UUID | None = None, new_type_id: UUID | None = None,
) -> None:
    """403 unless `user` may approve requirements of the project: a project manager, a holder of the requirement
    `approve_baseline` permission, or a holder of a role the project's approval policy names for the requirement's type
    (`services.approval_policy`). Shared by every direct approval path of a requirement.

    Args:
        db: Active session (read only).
        user: The approving person.
        project: The project.
        requirement_id: The requirement being approved, so its type selects the policy row; `None` reads the whole-type row.
        new_type_id: The type the same request sets, which is checked as well.

    Raises:
        HTTPException: 403 when the person may not approve.
    """
    for subtype in _approval_subtypes(db, project, requirement_id, new_type_id):
        approval_policy.require_approver(
            db, user, artefact_type="requirement", organization_id=project.organization_id, project_id=project.id,
            default=ProjectRole.PROJECT_MANAGER in get_effective_project_roles(db, user.id, project.id),
            denied="Only a project manager can approve a requirement.", subtype=subtype,
        )


def _has_open_change_request(db: Session, requirement_id: UUID) -> bool:
    return (
        db.scalar(
            select(ChangeRequest.id).where(
                ChangeRequest.requirement_id == requirement_id, ChangeRequest.status.in_(OPEN_CR_STATUSES)
            )
        )
        is not None
    )


def _to_out(
    db: Session, requirement: Requirement, version: RequirementVersion, current_user_id: UUID,
    prefetch: ListPrefetch | None = None,
) -> RequirementOut:
    """Builds the API response shape for a requirement from its identity row
    plus one version snapshot, including `current_user_id`'s subscription
    state (C-N-01) and derived list-view badge indicators. Pass `prefetch`
    (from `prefetch_for_list`) when serialising many rows, so these come
    from batched lookups instead of per-row queries."""
    if prefetch is not None:
        people = prefetch.people
        keywords = prefetch.keywords.get(requirement.id, [])
        aliases = prefetch.aliases.get(requirement.id, [])
        subscribed = requirement.id in prefetch.subscribed
        comment_count = prefetch.comment_counts.get(requirement.id, 0)
        open_cr = requirement.id in prefetch.open_change_request
        type_names = prefetch.type_names
    else:
        people = version_people(db, [version])
        keywords = get_keywords(db, requirement.id)
        aliases = active_aliases(db, requirement.id)
        subscribed = engagement.is_subscribed(db, current_user_id, "requirement", requirement.id)
        comment_count = engagement.get_comment_count(db, ArtefactType.REQUIREMENT.value, requirement.id)
        open_cr = _has_open_change_request(db, requirement.id)
        type_names = requirement_type_names(db, [version.project_type_id])
    return RequirementOut(
        id=requirement.id, project_id=requirement.project_id, unique_code=requirement.unique_code,
        name=version.name, reasoning=version.reasoning, clarification=version.clarification,
        description=version.description,
        status=version.status, owner=people[(version.owner_type, version.owner_id)], component_id=requirement.component_id,
        category_id=requirement.category_id, target_stage_id=version.target_stage_id, level=version.level,
        type_id=version.project_type_id, type_name=type_names.get(version.project_type_id) if version.project_type_id else None,
        sort_order=version.sort_order, creator_id=requirement.creator_id,
        is_archived=requirement.is_archived, is_locked=is_locked(version),
        is_completed=requirement.is_completed, completed_at=requirement.completed_at,
        completed_by=requirement.completed_by,
        keywords=keywords, custom_fields=version.custom_fields,
        aliases=[
            RequirementAliasOut(
                id=a.id, unique_code=a.unique_code, component_id=a.component_id, category_id=a.category_id,
                is_retired=a.is_retired,
            )
            for a in aliases
            if a.component_id is not None and a.category_id is not None
        ],
        created_at=requirement.created_at, updated_at=version.created_at,
        is_subscribed=subscribed,
        comment_count=comment_count,
        has_open_change_request=open_cr,
        requires_approval=version.status in REQUIRES_APPROVAL_STATUSES,
        review_date=version.review_date, review_lead_days=version.review_lead_days,
        reviewer=label_of(people, version.reviewer_type, version.reviewer_id),
    )


@router.post("", response_model=RequirementOut, status_code=status.HTTP_201_CREATED)
def create_requirement_endpoint(
    project_id: UUID, payload: RequirementCreate,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Creates a requirement (C-G-02). Requires stakeholder/administrator/manager."""
    _require_edit_role(db, current_user, project_id)
    project = db.get(Project, project_id)
    component = db.get(ProjectComponent, payload.component_id)
    category = db.get(ProjectCategory, payload.category_id)
    if project is None or component is None or component.project_id != project_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid component.")
    if category is None or category.project_id != project_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid category.")
    if category.component_id != component.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Category does not belong to the selected component.")

    target_stage_id = payload.target_stage_id
    if target_stage_id is None:
        # Not left unset: default to the project's own earliest stage (by
        # sort_order), the same backfill convention migration 0004 and CSV
        # import use — see RequirementCreate.target_stage_id's docstring.
        default_stage = db.scalar(
            select(ProjectStage).where(ProjectStage.project_id == project_id).order_by(ProjectStage.sort_order.asc())
        )
        if default_stage is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This project has no stages; target_stage_id is required.")
        target_stage_id = default_stage.id
    else:
        stage = db.get(ProjectStage, target_stage_id)
        if stage is None or stage.project_id != project_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid target_stage_id.")

    custom_fields = validate_custom_field_values(db, project_id, CustomFieldEntityKind.REQUIREMENT, payload.custom_fields)
    for person_field in ("owner", "reviewer"):
        validate_principal(
            db, getattr(payload, person_field), organization_id=project.organization_id, project_id=project_id,
            field=person_field,
        )

    creator_override_id = None
    if payload.creator_id is not None:
        # PM re-attributing authorship at creation time (C-A-11).
        if ProjectRole.PROJECT_MANAGER not in get_effective_project_roles(db, current_user.id, project_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a project manager can assign the creator.")
        creator_override_id = payload.creator_id

    count = db.scalar(select(func.count()).select_from(Requirement).where(Requirement.project_id == project_id)) or 0
    requirement = create_requirement(
        db, project, component, category, current_user,
        name=payload.name, reasoning=payload.reasoning, clarification=payload.clarification,
        description=payload.description,
        owner=payload.owner, keywords=payload.keywords, sort_order=count,
        target_stage_id=target_stage_id, level=payload.level, type_id=payload.type_id,
        custom_fields=custom_fields, creator_override_id=creator_override_id,
        review_date=payload.review_date, review_lead_days=payload.review_lead_days, reviewer=payload.reviewer,
    )
    log_event(db, entity_type="requirement", entity_id=requirement.id, action="created",
              actor_id=current_user.id, project_id=project_id)
    if payload.additional_places:
        alias_service.set_aliases(
            db, project=project, requirement=requirement, actor_id=current_user.id,
            pairs=[PlacementPair(p.component_id, p.category_id) for p in payload.additional_places],
        )
    requirements_created_total.inc()
    db.commit()
    db.refresh(requirement)
    version = get_current_version(db, requirement.id)
    pubsub.notify(project_id, {"type": "requirement", "action": "created", "id": str(requirement.id)})
    return _to_out(db, requirement, version, current_user.id)


@router.get("", response_model=list[RequirementOut])
def list_requirements(
    project_id: UUID,
    response: Response,
    component_id: list[UUID] = Query([], description="Only requirements in these components (or with an alias there)."),
    category_id: list[UUID] = Query(
        [], description="Only requirements in these categories (or with an alias there); one in any listed component or category matches."
    ),
    keyword: str | None = None,
    tag: list[str] = Query([], description="Only requirements carrying these tags (case-insensitive)."),
    tag_mode: Literal["any", "all"] = Query("any", description="Whether a requirement needs any or all of the `tag`s."),
    external_system: list[str] = Query([], description="Only requirements with an external reference in these systems (by name)."),
    external_key: str | None = Query(None, description="Only requirements with an external reference whose key contains this text."),
    type_name: list[str] = Query([], alias="type", description="Only requirements of these requirement types (by name)."),
    search: str | None = None,
    status_filter: RequirementStatus | None = Query(None, alias="status"),
    is_completed: bool | None = None,
    target_stage_id: UUID | None = None,
    target_stage_from_id: UUID | None = Query(None, description="Only requirements whose target stage is this stage or a later one."),
    target_stage_to_id: UUID | None = Query(None, description="Only requirements whose target stage is this stage or an earlier one."),
    has_comments: bool | None = None,
    only_watched: bool | None = None,
    phase: str | None = Query(
        None, description="Only requirements whose governing status (their component's track, else the stage's) has this name.",
    ),
    include_archived: bool = False,
    record_filter: list[str] = Query([], description="Only requirements matching these named list filters (for example `orphans`)."),
    sort: str | None = Query(
        None, pattern="^(unique_code|code|name|title|status|created_at|created|updated_at|modified|target|placement|type|references)$",
    ),
    order: str = Query("asc", pattern="^(asc|desc)$"),
    limit: int | None = Query(None, ge=1),
    offset: int = Query(0, ge=0),
    project_scope: ProjectScope = Depends(),
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Lists requirements, sorted by component/category (C-G-04) with search (U-E-01) and filter-panel query
    params (status/completed/target version/comments/watched).

    `target_stage_from_id`/`target_stage_to_id` keep the requirements whose target stage lies between two
    stages by the stages' order (either may be omitted); `target_stage_id` is the single-stage form and may be
    combined with them.

    `is_completed` filters on the `Requirement.is_completed` overlay marker (C-G-11) independently of `status`,
    since completion is not a `RequirementStatus` value.

    `limit`/`offset` (U-P-06) are optional: omitting both returns every matching requirement (C-G-05: no
    artificial limit unless the caller asks for a page). When `limit` is given, the total match count (before
    slicing) is returned in the `X-Total-Count` response header.

    `sort` overrides the default component/category/manual-order sort with a single-column sort by
    `unique_code` (`code`), `name` (`title`), `status`, `created_at` (`created`), `updated_at` (`modified`),
    `target` (the target stage's position, then the level), `placement` (the component's then the category's name),
    `type` (the requirement type's rank, then its place in the list; untyped last) or `references`
    (the first external reference's system and key); `order` picks `asc` (default) or `desc`.
    A code orders by its prefix and then its number (`REQ-2` before `REQ-10`). Without `sort` the default ordering applies.

    `X-Total-Unfiltered-Count` is the count within only the mandatory project + default archived-visibility
    scope, before the component/category/search/status/completed/stage/comments/watched filters narrow it;
    unlike `X-Total-Count` it does not change with a filter or search term, so the frontend can show
    "12 matching · 57 total".

    `project_scope` (`parents`/`children`/`both`) adds the requirements of the related projects the caller can
    open (`services.project_scope`); rows from another project carry `from_project_*`, the counts above cover
    every project listed, and project-local filters (component, category, target stage) match only rows of
    their own project.
    """
    unfiltered = 0

    filters = RequirementFilters(
        include_archived=include_archived, is_completed=is_completed, component_ids=tuple(component_id), category_ids=tuple(category_id),
        tag_names=tuple(tag), tag_match_all=tag_mode == "all", keyword=keyword,
        external_systems=tuple(s.strip() for s in external_system if s.strip()), external_key=external_key, search=search, status=status_filter,
        type_names=tuple(t.strip() for t in type_name if t.strip()),
        target_stage_id=target_stage_id, target_stage_from_id=target_stage_from_id, target_stage_to_id=target_stage_to_id,
        has_comments=has_comments, only_watched=only_watched, phase=phase,
        record_filters=tuple(k for k in record_filter if k.strip()),
    )
    # Refused for the request project's list; related projects of a widened scope are filtered by the same definition.
    record_extensions.require_filters(db, project_id, "requirement", filters.record_filters)

    # One project, or a scope widened over related projects. With one project the database sorts and pages,
    # so only the returned page is read; a widened scope needs every project's rows to order and page them
    # together, so those are read whole and cut here.
    single = not project_scope.widened and sort not in ROW_TEXT_SORTS
    matching = 0

    def rows_for(pid: UUID) -> list[ListRow]:
        nonlocal unfiltered, matching
        found = filter_requirement_rows(
            db, pid, current_user.id, filters, sort=sort, descending=order == "desc",
            limit=limit if single else None, offset=offset if single else 0,
        )
        unfiltered += found.unfiltered
        matching += found.total
        return found.rows

    rows = project_scope.collect(db, project_or_404(db, project_id), current_user.id, "requirement", rows_for)
    response.headers["X-Total-Unfiltered-Count"] = str(unfiltered)

    if not single:
        matching = len(rows)
        column = list_sort_column(sort) or (sort if sort in ROW_ORDER_COLUMNS else None)
        if sort in ROW_TEXT_SORTS:
            texts = reference_texts(db, "requirement", [row.id for row in rows])
            rows = order_records(rows, lambda row: texts.get(row.id), descending=order == "desc")
        elif column is not None:
            rows = order_records(rows, lambda row: list_row_sort_value(row, column), descending=order == "desc")
        if limit is not None:
            rows = rows[offset:offset + limit]
    response.headers["X-Total-Count"] = str(matching)
    # Only the rows returned are loaded as records and serialised: their versions, people, keywords and counts
    # are fetched for this page alone, so a page of 50 costs the same in a project of 20,000.
    by_id = {r.id: r for r in requirements_by_ids(db, [row.id for row in rows])}
    prefetch = prefetch_for_list(db, list(by_id), current_user.id)
    phase_of = component_stages.requirement_phase_lookup(db, project_or_404(db, project_id))
    out = []
    for row in rows:
        item = _to_out(db, by_id[row.id], prefetch.versions[row.id], current_user.id, prefetch)
        item.from_project_id, item.from_project_name, item.from_project_code = (
            row.from_project_id, row.from_project_name, row.from_project_code,
        )
        # The governing phase is read for this project's own rows; a row of a related project is not annotated.
        governing = phase_of(item.component_id, item.target_stage_id) if row.from_project_id is None else None
        item.phase_name, item.phase_kind = (governing.name, governing.kind) if governing is not None else (None, None)
        out.append(item)
    return out


@router.get("/{requirement_id}", response_model=RequirementOut)
def get_requirement(
    project_id: UUID, requirement_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    requirement = db.get(Requirement, requirement_id)
    if requirement is None or requirement.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Requirement not found.")
    version = get_current_version(db, requirement.id)
    return _to_out(db, requirement, version, current_user.id)


@router.put("/{requirement_id}", response_model=RequirementOut)
def update_requirement(
    project_id: UUID, requirement_id: UUID, payload: RequirementUpdate,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Direct requirement edit. Rejected once the requirement is locked (C-G-12) —
    at that point, changes must go through a change request instead."""
    _require_edit_role(db, current_user, project_id)
    if payload.status == RequirementStatus.APPROVED:
        # C-U-03 makes approving a requirement a Project Manager capability, not shared with
        # administrators or stakeholders ("Project Managers can also provide approvals for change requests and
        # approval of project requirements"), as `decide_change_request` enforces for change requests. Without
        # this check any of the CAN_EDIT_ROLES (including a plain Stakeholder) could set status="approved"
        # here, become the requirement's approval_authority, and self-approve and lock it.
        require_requirement_approver(
            db, current_user, project_or_404(db, project_id), requirement_id, payload.type_id if "type_id" in payload.model_fields_set else None,
        )
    # `COMPLETED` is not a `RequirementStatus` value (C-G-11: completion is the `Requirement.is_completed`
    # overlay marker), so enum validation rejects it before this handler runs.
    requirement = db.get(Requirement, requirement_id)
    if requirement is None or requirement.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Requirement not found.")
    project = project_or_404(db, project_id)
    if payload.status == RequirementStatus.WITHDRAWN:
        # The status `archived` (accepted as `withdrawn`) means Archive; a withdrawal with a reason uses its own route.
        _archive(db, requirement, current_user)
        log_event(db, entity_type="requirement", entity_id=requirement.id, action="archived",
                  actor_id=current_user.id, project_id=project_id)
        requirements_archived_total.inc()
        db.commit()
        db.refresh(requirement)
        return _to_out(db, requirement, get_current_version(db, requirement.id), current_user.id)
    if payload.status == RequirementStatus.APPROVED:
        approval_separation.enforce_approval(
            db, user=current_user, artefact_type="requirement", record_id=requirement.id,
            creator_id=requirement.creator_id, organization_id=project.organization_id, project_id=project_id,
            comment=payload.change_note, check_record=False,
        )
    new_version = edit_requirement(
        db, project, requirement, current_user,
        name=payload.name, reasoning=payload.reasoning, clarification=payload.clarification,
        description=payload.description,
        status_value=payload.status, owner=payload.owner,
        target_stage_id=payload.target_stage_id,
        level=payload.level,
        change_note=payload.change_note or "Direct edit during scoping.",
        custom_fields=payload.custom_fields,
        review_date=payload.review_date, review_date_explicitly_set=True,
        review_lead_days=payload.review_lead_days, review_lead_days_explicitly_set=True,
        reviewer=payload.reviewer, reviewer_explicitly_set=True,
        component_id=payload.component_id, category_id=payload.category_id,
        keywords=payload.keywords,
        type_id=payload.type_id, type_explicitly_set="type_id" in payload.model_fields_set,
        additional_places=(
            None if payload.additional_places is None
            else [PlacementPair(p.component_id, p.category_id) for p in payload.additional_places]
        ),
    )
    if payload.status == RequirementStatus.APPROVED:
        # After the edit, so the checks read the record as it is approved (a change of type changes the rules that apply).
        check_record_approval(db, project, current_user, "requirement", requirement.id)
    log_event(db, entity_type="requirement", entity_id=requirement.id, action="updated",
              actor_id=current_user.id, project_id=project_id, detail={"change_note": payload.change_note})
    requirements_updated_total.inc()
    db.commit()
    db.refresh(requirement)
    pubsub.notify(project_id, {"type": "requirement", "action": "updated", "id": str(requirement.id)})
    return _to_out(db, requirement, new_version, current_user.id)


def _archive(db: Session, requirement: Requirement, user: User) -> None:
    """Archives a requirement: an approved one is withdrawn with the reason Archived (it leaves force and is hidden), any
    other only gets the archive flag.

    Raises:
        HTTPException: 403 or 409 from the withdrawal when the person may not withdraw it or the project's lifecycle refuses.
    """
    if get_current_version(db, requirement.id).status == RequirementStatus.APPROVED:
        withdrawal.withdraw(db, user, "requirement", requirement.id, withdrawal.WithdrawalRequest(), archive=True)
    else:
        archive_requirement(db, requirement, user)


def _unarchive(db: Session, requirement: Requirement, user: User) -> None:
    """Restores an archived requirement: a withdrawn one is reinstated inside the reinstate window, any other only loses
    the archive flag.

    Raises:
        HTTPException: 403 or 409 from the reinstatement when the person may not or the window has closed.
    """
    if get_current_version(db, requirement.id).status == RequirementStatus.WITHDRAWN:
        withdrawal.reinstate(db, user, "requirement", requirement.id, "Restored from the archive.")
    else:
        unarchive_requirement(db, requirement, user)


@router.delete("/{requirement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_requirement(
    project_id: UUID, requirement_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Archives (soft-deletes) a requirement, preserving its history (C-A-06)."""
    if not get_effective_project_roles(db, current_user.id, project_id) & {
        ProjectRole.PROJECT_MANAGER, ProjectRole.PROJECT_ADMINISTRATOR,
    }:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only administrators or managers may archive requirements.")
    requirement = db.get(Requirement, requirement_id)
    if requirement is None or requirement.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Requirement not found.")
    _archive(db, requirement, current_user)
    log_event(db, entity_type="requirement", entity_id=requirement.id, action="archived",
              actor_id=current_user.id, project_id=project_id)
    requirements_archived_total.inc()
    db.commit()
    pubsub.notify(project_id, {"type": "requirement", "action": "archived", "id": str(requirement.id)})


@router.post("/{requirement_id}/unarchive", response_model=RequirementOut)
def restore_requirement(
    project_id: UUID, requirement_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Restores an archived requirement to the active list, undoing
    `delete_requirement` — same permission gate (managers/administrators),
    same audit-log shape, mirroring `routers.projects::unarchive_project`
. Unlike `delete_requirement`, calling
    this on a requirement that isn't archived is a harmless no-op rather
    than an error, matching `unarchive_project`'s own idempotent shape.
    """
    if not get_effective_project_roles(db, current_user.id, project_id) & {
        ProjectRole.PROJECT_MANAGER, ProjectRole.PROJECT_ADMINISTRATOR,
    }:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only administrators or managers may restore requirements.")
    requirement = db.get(Requirement, requirement_id)
    if requirement is None or requirement.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Requirement not found.")
    _unarchive(db, requirement, current_user)
    log_event(db, entity_type="requirement", entity_id=requirement.id, action="unarchived",
              actor_id=current_user.id, project_id=project_id)
    db.commit()
    db.refresh(requirement)
    version = get_current_version(db, requirement.id)
    pubsub.notify(project_id, {"type": "requirement", "action": "unarchived", "id": str(requirement.id)})
    return _to_out(db, requirement, version, current_user.id)


@router.get("/{requirement_id}/history", response_model=list[RequirementVersionOut])
def requirement_history(
    project_id: UUID, requirement_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Change log for a requirement, excluding discussion comments (C-A-09)."""
    requirement = db.get(Requirement, requirement_id)
    if requirement is None or requirement.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Requirement not found.")
    versions = db.scalars(
        select(RequirementVersion)
        .where(RequirementVersion.requirement_id == requirement_id)
        .order_by(RequirementVersion.version_number)
    ).all()
    people = version_people(db, versions)
    type_names = requirement_type_names(db, [v.project_type_id for v in versions])
    return [
        RequirementVersionOut(
            version_number=v.version_number, name=v.name, reasoning=v.reasoning,
            clarification=v.clarification, description=v.description, status=v.status,
            owner=people[(v.owner_type, v.owner_id)],
            target_stage_id=v.target_stage_id, level=v.level,
            type_name=type_names.get(v.project_type_id) if v.project_type_id else None,
            change_note=v.change_note, change_request_id=v.change_request_id,
            custom_fields=v.custom_fields,
            created_by=v.created_by, created_at=v.created_at, valid_to=v.valid_to,
        )
        for v in versions
    ]


@router.get("/{requirement_id}/activity", response_model=list[ChangeEntryOut])
def requirement_activity(
    project_id: UUID, requirement_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Per-entity activity timeline for the requirement detail view's side
    panel (mock's "Subscribed" activity log): audit events plus version
    history, filtered to this requirement. Excludes discussion comments,
    which are shown separately (C-A-09 clarification)."""
    requirement = db.get(Requirement, requirement_id)
    if requirement is None or requirement.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Requirement not found.")
    return get_project_changes(
        db, project_id, since=None, until=None, include_comments=False,
        entity_type="requirement", entity_id=requirement_id,
    )


@router.post("/{requirement_id}/move", response_model=RequirementOut)
def move_requirement(
    project_id: UUID, requirement_id: UUID, payload: MoveDirection,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Moves a requirement one place up or down among the requirements of its component and category. Allowed only while
    the current stage is in an open status (C-E-03).

    Raises:
        HTTPException: 403 without an editing role; 404 if the requirement is not in the project; 409 outside an open
            stage, or for an archived requirement.
    """
    _require_edit_role(db, current_user, project_id)
    if current_stage_kind(db, project_id) != StagePhaseKind.OPEN:
        raise HTTPException(status.HTTP_409_CONFLICT, "Requirements can only be reordered while the current stage is in an open status.")

    requirement = db.get(Requirement, requirement_id)
    if requirement is None or requirement.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Requirement not found.")
    if requirement.is_archived:
        raise HTTPException(status.HTTP_409_CONFLICT, "An archived requirement cannot be reordered.")

    siblings = list(db.scalars(
        select(Requirement).where(
            Requirement.project_id == project_id, Requirement.component_id == requirement.component_id,
            Requirement.category_id == requirement.category_id, Requirement.is_archived.is_(False),
        ).order_by(Requirement.created_at, Requirement.id)
    ).all())
    versions = {r.id: get_current_version(db, r.id) for r in siblings}
    siblings.sort(key=lambda r: versions[r.id].sort_order)
    idx = next(i for i, r in enumerate(siblings) if r.id == requirement.id)
    swap_idx = idx - 1 if payload.direction == "up" else idx + 1
    if 0 <= swap_idx < len(siblings):
        a, b = siblings[idx], siblings[swap_idx]
        versions[a.id].sort_order, versions[b.id].sort_order = versions[b.id].sort_order, versions[a.id].sort_order
        log_event(
            db, entity_type="requirement", entity_id=requirement.id, action="moved", actor_id=current_user.id,
            project_id=project_id, detail={"direction": payload.direction},
        )
        db.commit()
    version = get_current_version(db, requirement.id)
    return _to_out(db, requirement, version, current_user.id)


def _get_requirement_in_project(db: Session, project_id: UUID, requirement_id: UUID) -> Requirement:
    """Loads a requirement and 404s unless it belongs to `project_id`.

    Without this check, an endpoint that only verifies the caller's role on
    `project_id` (via `require_project_view`/`_require_edit_role`) would let
    any project member read or write links/comments on a requirement
    belonging to a different, inaccessible project by supplying its id —
    an IDOR. Every handler taking both a `project_id` and a `requirement_id`
    must load through this helper rather than trusting `requirement_id` alone.
    """
    requirement = db.get(Requirement, requirement_id)
    if requirement is None or requirement.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Requirement not found.")
    return requirement
