"""
Module: routers.record_reviews

The review date API for every record type that has one (`ModuleDefinition.review_dates`), under
`/projects/{project_id}/artefacts/{artefact_type}/{record_id}/review` and, for a record the organisation owns and opens
at organisation level, `/orgs/{organization_id}/artefacts/{artefact_type}/{record_id}/review`:
- `GET` the review, with what the caller may do (`DRAFT_ARTEFACT_ID` stands for a record being created);
- `PUT` the date and reviewer;
- `POST .../record` that the record was reviewed, which sets the next date.
Also `GET /projects/{project_id}/review-types`, the types the project can give a review date.

Authorisation: reading follows the record (a record the caller cannot open is a 404, never a 403); changing the date
and reviewer needs the authority to tag the type (an organisation administrator on an organisation page); recording a
review also admits the record's reviewer and, for a record with no reviewer, the review policy's default owner.
A type with no review date in the project answers `supported: false` to a read and 404 to a write.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.enums import OrgRole
from app.models.project import Project
from app.models.record_review import RecordReview
from app.models.user import User
from app.modules.registry import get_all_registered_artefact_types, get_organization_artefact_summary
from app.schemas.record_review import RecordReviewOut, RecordReviewRecord, RecordReviewSet, ReviewTypesOut
from app.services import record_reviews as reviews
from app.services.client_date import effective_today
from app.services.link_authoring import DRAFT_ARTEFACT_ID
from app.services.link_graph import ArtefactResolver
from app.services.lookups import project_or_404
from app.services.principals import principal_out
from app.services.rbac import is_org_admin, require_org_role, require_project_view
from app.services.tags import require_visible_record

router = APIRouter(prefix="/api/v1/projects/{project_id}", tags=["record-reviews"])
org_router = APIRouter(prefix="/api/v1/orgs/{organization_id}/artefacts/{artefact_type}/{record_id}/review", tags=["record-reviews"])

_ANY_ORG_MEMBER = require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)
_NOT_SUPPORTED = "That record type has no review date."


def _out(
    db: Session, user: User, resolver: ArtefactResolver | None, owner: reviews.ReviewOwner, artefact_type: str,
    artefact_id: UUID, *, organization_admin: bool = False,
) -> RecordReviewOut:
    """The record's review with what the caller may do."""
    row = reviews.get_review(db, artefact_type, artefact_id)
    today = effective_today()
    policy = reviews.policy_for(db, owner, artefact_type)
    return RecordReviewOut(
        review_date=None if row is None else row.review_date,
        reviewer=None if row is None else principal_out(db, row.reviewer_type, row.reviewer_id),
        overdue=row is not None and row.review_date is not None and row.review_date < today,
        last_reviewed_at=None if row is None else row.last_reviewed_at,
        last_reviewed_by=None if row is None else principal_out(db, "user", row.last_reviewed_by),
        last_review_note=None if row is None else row.last_review_note,
        interval_days=policy.interval_days, organization_id=owner.organization_id,
        can_edit=organization_admin or (resolver is not None and reviews.can_set(resolver, artefact_type)),
        can_record=reviews.can_record(db, user, resolver, owner, artefact_type, row, organization_admin=organization_admin),
    )


def _apply_set(
    db: Session, user: User, owner: reviews.ReviewOwner, artefact_type: str, artefact_id: UUID, body: RecordReviewSet,
) -> RecordReview | None:
    """Stores a `PUT`, turning a refused date into a 422."""
    try:
        row = reviews.set_schedule(
            db, owner=owner, actor_id=user.id, artefact_type=artefact_type, artefact_id=artefact_id,
            review_date=body.review_date, reviewer=body.reviewer, today=effective_today(),
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    db.commit()
    return row


def _apply_record(
    db: Session, user: User, owner: reviews.ReviewOwner, artefact_type: str, artefact_id: UUID, body: RecordReviewRecord,
) -> None:
    """Stores a `POST .../record`, turning a refused note or date into a 422."""
    try:
        reviews.record_review(
            db, owner=owner, actor=user, artefact_type=artefact_type, artefact_id=artefact_id, note=body.note,
            next_review_date=body.next_review_date, today=effective_today(),
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    db.commit()


# --- a record in a project ---------------------------------------------------------------------


@router.get("/review-types", response_model=ReviewTypesOut)
def get_review_types(
    project_id: UUID, current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> ReviewTypesOut:
    """The record types the project can give a review date."""
    project_or_404(db, project_id)
    return ReviewTypesOut(types=reviews.types_in_effect(db, project_id))


def _project_record(
    db: Session, project_id: UUID, user: User, artefact_type: str, artefact_id: UUID, *, write: bool,
) -> tuple[Project, ArtefactResolver, reviews.ReviewOwner | None]:
    """The project, the caller's resolver and the record's owner (`None` for a type with no review date, which a write
    refuses).

    Raises:
        HTTPException: 404 for a record the caller cannot open, or a type with no review date on a write.
    """
    project = project_or_404(db, project_id)
    resolver = ArtefactResolver(db, project, user.id)
    owner_project_id = require_visible_record(resolver, project, artefact_type, artefact_id)
    if artefact_type not in reviews.types_in_effect(db, project_id):
        if write:
            raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_SUPPORTED)
        return project, resolver, None
    owner = reviews.ReviewOwner(project.organization_id, project.id if owner_project_id is not None else None)
    return project, resolver, owner


@router.get("/artefacts/{artefact_type}/{record_id}/review", response_model=RecordReviewOut)
def get_record_review(
    project_id: UUID, artefact_type: str, record_id: UUID, current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
) -> RecordReviewOut:
    """The record's review date, reviewer and last review, and whether the caller may change or record them.

    `DRAFT_ARTEFACT_ID` stands for a record being created: nothing set, with the `can_edit` a create form needs."""
    if record_id == DRAFT_ARTEFACT_ID:
        project = project_or_404(db, project_id)
        if artefact_type not in get_all_registered_artefact_types():
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Artefact not found.")
        if artefact_type not in reviews.types_in_effect(db, project_id):
            return RecordReviewOut(supported=False)
        policy = reviews.policy_for(db, reviews.ReviewOwner(project.organization_id, project.id), artefact_type)
        return RecordReviewOut(
            interval_days=policy.interval_days, organization_id=project.organization_id,
            can_edit=reviews.can_set(ArtefactResolver(db, project, current_user.id), artefact_type),
        )
    _, resolver, owner = _project_record(db, project_id, current_user, artefact_type, record_id, write=False)
    if owner is None:
        return RecordReviewOut(supported=False)
    return _out(db, current_user, resolver, owner, artefact_type, record_id)


@router.put("/artefacts/{artefact_type}/{record_id}/review", response_model=RecordReviewOut)
def set_record_review(
    project_id: UUID, artefact_type: str, record_id: UUID, body: RecordReviewSet,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> RecordReviewOut:
    """Makes the record's review date and reviewer exactly these (the authority to tag the type)."""
    _, resolver, owner = _project_record(db, project_id, current_user, artefact_type, record_id, write=True)
    assert owner is not None  # a write on a type with no review date was refused above
    if not reviews.can_set(resolver, artefact_type):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to change the review date of this record.")
    _apply_set(db, current_user, owner, artefact_type, record_id, body)
    return _out(db, current_user, resolver, owner, artefact_type, record_id)


@router.post("/artefacts/{artefact_type}/{record_id}/review/record", response_model=RecordReviewOut)
def record_record_review(
    project_id: UUID, artefact_type: str, record_id: UUID, body: RecordReviewRecord,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> RecordReviewOut:
    """Records that the record was reviewed and sets the next review date."""
    _, resolver, owner = _project_record(db, project_id, current_user, artefact_type, record_id, write=True)
    assert owner is not None  # a write on a type with no review date was refused above
    row = reviews.get_review(db, artefact_type, record_id)
    if not reviews.can_record(db, current_user, resolver, owner, artefact_type, row):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to record a review of this record.")
    _apply_record(db, current_user, owner, artefact_type, record_id, body)
    return _out(db, current_user, resolver, owner, artefact_type, record_id)


# --- a record the organisation owns, at organisation level -----------------------------------


def _organization_record(db: Session, organization_id: UUID, artefact_type: str, record_id: UUID) -> None:
    """Checks that the organisation owns the record and has its module on.

    Raises:
        HTTPException: 404 when the record is not the organisation's, or the type has no review date.
    """
    if reviews.schedule_of(artefact_type) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_SUPPORTED)
    if get_organization_artefact_summary(db, organization_id, artefact_type, record_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artefact not found.")


@org_router.get("", response_model=RecordReviewOut)
def get_organization_record_review(
    organization_id: UUID, artefact_type: str, record_id: UUID, current_user: User = Depends(_ANY_ORG_MEMBER),
    db: Session = Depends(get_db),
) -> RecordReviewOut:
    """The organisation's record's review, with what the caller may do (organisation administrators change it)."""
    _organization_record(db, organization_id, artefact_type, record_id)
    return _out(
        db, current_user, None, reviews.ReviewOwner(organization_id), artefact_type, record_id,
        organization_admin=is_org_admin(db, current_user.id, organization_id),
    )


@org_router.put("", response_model=RecordReviewOut)
def set_organization_record_review(
    organization_id: UUID, artefact_type: str, record_id: UUID, body: RecordReviewSet,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> RecordReviewOut:
    """Makes the organisation's record's review date and reviewer exactly these (organisation administrators)."""
    _require_admin(db, current_user, organization_id)
    _organization_record(db, organization_id, artefact_type, record_id)
    owner = reviews.ReviewOwner(organization_id)
    _apply_set(db, current_user, owner, artefact_type, record_id, body)
    return _out(db, current_user, None, owner, artefact_type, record_id, organization_admin=True)


@org_router.post("/record", response_model=RecordReviewOut)
def record_organization_record_review(
    organization_id: UUID, artefact_type: str, record_id: UUID, body: RecordReviewRecord,
    current_user: User = Depends(_ANY_ORG_MEMBER), db: Session = Depends(get_db),
) -> RecordReviewOut:
    """Records that the organisation's record was reviewed (an organisation administrator or its reviewer)."""
    _organization_record(db, organization_id, artefact_type, record_id)
    owner = reviews.ReviewOwner(organization_id)
    admin = is_org_admin(db, current_user.id, organization_id)
    if not reviews.can_record(
        db, current_user, None, owner, artefact_type, reviews.get_review(db, artefact_type, record_id), organization_admin=admin,
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to record a review of this record.")
    _apply_record(db, current_user, owner, artefact_type, record_id, body)
    return _out(db, current_user, None, owner, artefact_type, record_id, organization_admin=admin)


def _require_admin(db: Session, user: User, organization_id: UUID) -> None:
    """Raises 403 unless the caller administers the organisation."""
    if not is_org_admin(db, user.id, organization_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an organisation administrator may change the review date.")
