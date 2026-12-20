"""
Module: modules.product_feedback.service

Business logic for Product Feedback: `create_request`/`apply_new_version`,
`transition_request` with `ALLOWED_TRANSITIONS`, `RecordOwner`, scoring-level
validation, list queries and the submission policy. Nothing commits or checks
the role; the caller owns both. `DUPLICATE` is set only by a merge; rejecting
needs a reason; content is never locked (each edit is a version).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.scoring import ScoringLevel
from app.models.user import User
from app.modules.product_feedback.enums import EnhancementRequestScope, EnhancementRequestStatus, SubmissionPolicy
from app.modules.product_feedback.labels import request_status_label
from app.modules.product_feedback.models import (
    EnhancementRequest,
    EnhancementRequestMerge,
    EnhancementRequestVersion,
    EnhancementRequestVersionScore,
    ProjectFeedbackSettings,
)
from app.modules.product_feedback.scoring import REQUEST_SCORING_SCHEME, REQUEST_SCORING_SCHEME_KEY
from app.modules.product_feedback.scoring_filter import ScoredFilter, keep_by_scoring
from app.services.current_versions import current_versions
from app.services.external_references import EXTERNAL_REFERENCES_SUBCOMPONENT_KEY as SHARED_REFERENCES_SUBCOMPONENT_KEY
from app.services.lifecycles import check_move
from app.services.scoring_custom import effective_scheme
from app.services.sequences import code_owner, generate_unique_code

PRODUCT_FEEDBACK_MODULE_KEY = "product_feedback"
REQUEST_ARTEFACT_TYPE = "enhancement_request"
REQUEST_CODE_PREFIX = "ENH"
REQUEST_SUBCOMPONENT_KEY = "enhancement_request"
ORGANIZATION_REQUESTS_SUBCOMPONENT_KEY = "organization_requests"
#: Links to items in outside tools (Jira, ServiceNow) and the list of systems they point at; switchable per project and
#: by organisation default like any sub-component. Turning it off hides the feature; stored references are kept.
EXTERNAL_REFERENCES_SUBCOMPONENT_KEY = SHARED_REFERENCES_SUBCOMPONENT_KEY

#: The content fields a version carries (everything an edit may change except the status and the scoring
#: levels, which are rows of their own: `version_levels`).
REQUEST_CONTENT_FIELDS = (
    "title", "description", "owner_type", "owner_id", "decline_reason",
)

_S = EnhancementRequestStatus

#: Legal status moves. A request merged into another is Rejected by the merge and returns by unmerging, so a merged
#: duplicate has no direct move; Withdrawn is reached only through `services.withdrawal`.
ALLOWED_TRANSITIONS: dict[EnhancementRequestStatus, frozenset[EnhancementRequestStatus]] = {
    _S.NEW: frozenset({_S.UNDER_REVIEW, _S.REJECTED}),
    _S.UNDER_REVIEW: frozenset({_S.NEW, _S.ACCEPTED, _S.REJECTED}),
    _S.ACCEPTED: frozenset({_S.UNDER_REVIEW, _S.COMPLETED, _S.REJECTED, _S.WITHDRAWN}),
    _S.COMPLETED: frozenset({_S.ACCEPTED}),
    _S.REJECTED: frozenset({_S.NEW}),
    _S.WITHDRAWN: frozenset({_S.ACCEPTED, _S.NEW}),
}


def validate_levels(
    db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None, levels: dict[str, uuid.UUID | None],
) -> None:
    """Checks each given level is a level of this organisation on the right axis of the `enhancement_request`
    scoring scheme as it applies to the request's project (or the organisation, for the inbox), so an axis the
    project cannot see, or has hidden, is refused.

    Args:
        db: Active session (read only).
        organization_id: The owning organisation.
        project_id: The request's project, or `None` for an inbox request.
        levels: Axis key -> level id (`None` entries, which clear an axis, are skipped).

    Raises:
        ValueError: If an axis is not one the request can use, or a level belongs to another organisation, scheme
            or axis.
    """
    scheme = effective_scheme(db, organization_id, REQUEST_SCORING_SCHEME, project_id)
    for axis_key, level_id in levels.items():
        if scheme.axis(axis_key) is None:
            raise ValueError(f"'{axis_key}' is not a scoring axis of enhancement requests.")
        if level_id is None:
            continue
        level = db.get(ScoringLevel, level_id)
        if (
            level is None or level.organization_id != organization_id
            or level.scheme_key != REQUEST_SCORING_SCHEME_KEY or level.axis_key != axis_key
        ):
            raise ValueError(f"This is not a valid {axis_key} level for this organisation.")


def version_levels(db: Session, version_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, dict[str, uuid.UUID]]:
    """The scoring levels of many versions, `{version id: {axis key: level id}}`, in one statement. A version
    with no levels is present with an empty mapping."""
    out: dict[uuid.UUID, dict[str, uuid.UUID]] = {version_id: {} for version_id in version_ids}
    if not out:
        return out
    for version_id, axis_key, level_id in db.execute(  # query-order-ok: fills a dict keyed by version and axis
        select(
            EnhancementRequestVersionScore.version_id, EnhancementRequestVersionScore.axis_key,
            EnhancementRequestVersionScore.level_id,
        ).where(EnhancementRequestVersionScore.version_id.in_(list(out)))
    ):
        out[version_id][axis_key] = level_id
    return out


def _write_levels(db: Session, version_id: uuid.UUID, levels: dict[str, uuid.UUID]) -> None:
    """Adds one score row per axis of `levels` to a new version (not flushed)."""
    for axis_key, level_id in levels.items():
        db.add(EnhancementRequestVersionScore(version_id=version_id, axis_key=axis_key, level_id=level_id))


@dataclass(frozen=True)
class RecordOwner:
    """Who owns a request being created or edited: a project, or (without `project_id`) the organisation.

    Attributes:
        organization_id: The owning organisation (also the project's organisation).
        project_id: The owning project, or `None` for an organisation-owned request.
    """

    organization_id: uuid.UUID
    project_id: uuid.UUID | None = None

    @classmethod
    def of_project(cls, project: Project) -> RecordOwner:
        """The owner of a project's own request."""
        return cls(project.organization_id, project.id)

    @property
    def is_project(self) -> bool:
        return self.project_id is not None

    @property
    def scope(self) -> EnhancementRequestScope:
        return EnhancementRequestScope.PROJECT if self.is_project else EnhancementRequestScope.ORGANIZATION

    @property
    def audit_organization_id(self) -> uuid.UUID | None:
        """The organisation to place an audit event under: set only for an organisation-owned request (a
        project-owned one is placed by its project)."""
        return None if self.is_project else self.organization_id


def get_current_version(db: Session, request_id: uuid.UUID) -> EnhancementRequestVersion:
    """The current (`valid_to IS NULL`) version of a request.

    Raises:
        ValueError: If none exists (a data-integrity fault).
    """
    version = db.scalar(select(EnhancementRequestVersion).where(
        EnhancementRequestVersion.request_id == request_id, EnhancementRequestVersion.valid_to.is_(None),
    ))
    if version is None:
        raise ValueError(f"Enhancement request {request_id} has no current version.")
    return version


def create_request(db: Session, holder: RecordOwner, creator: User, **content: Any) -> EnhancementRequest:
    """Creates a request and its version 1 in `NEW`.

    Args:
        db: Active session; the caller commits.
        holder: The owning project, or the organisation.
        creator: The acting user.
        **content: Any `REQUEST_CONTENT_FIELDS`, and `levels` (axis key -> level id; the caller has validated
            it); `title` is required.

    Returns:
        The new request (flushed, not committed).
    """
    owner = code_owner(
        db, is_org_scope=not holder.is_project, organization_id=holder.organization_id, project_id=holder.project_id,
    )
    request = EnhancementRequest(
        scope=holder.scope,
        organization_id=None if holder.is_project else holder.organization_id,
        project_id=holder.project_id, creator_id=creator.id,
        unique_code=generate_unique_code(db, owner, REQUEST_ARTEFACT_TYPE, REQUEST_CODE_PREFIX),
    )
    db.add(request)
    db.flush()
    now = datetime.now(UTC)
    levels = {axis: level_id for axis, level_id in (content.get("levels") or {}).items() if level_id is not None}
    content = {k: v for k, v in content.items() if k in REQUEST_CONTENT_FIELDS}
    version = EnhancementRequestVersion(
        request_id=request.id, version_number=1, valid_from=now, valid_to=None, status=_S.NEW,
        change_note="Initial creation.", created_by=creator.id, created_at=now, **content,
    )
    db.add(version)
    db.flush()
    _write_levels(db, version.id, levels)
    db.flush()
    return request


def apply_new_version(
    db: Session, request: EnhancementRequest, current_version: EnhancementRequestVersion, actor: User,
    *, changes: dict[str, Any], change_note: str = "",
) -> EnhancementRequestVersion:
    """Closes `current_version` and inserts a new one with `changes` applied over the carried-forward content.

    A key present in `changes` is applied even when `None`, so nullable fields can be cleared; absent keys are
    carried forward. `status` is a valid key. `levels` (axis key -> level id) is merged over the current
    version's levels: an axis it names is set, or cleared when `None`; the others are carried forward.
    """
    now = datetime.now(UTC)
    current_version.valid_to = now
    request.updated_at = now  # a new version is a change to the record: its Modified time moves
    values = {f: getattr(current_version, f) for f in (*REQUEST_CONTENT_FIELDS, "status")}
    values.update({k: v for k, v in changes.items() if k in (*REQUEST_CONTENT_FIELDS, "status")})
    levels = dict(version_levels(db, [current_version.id])[current_version.id])
    for axis_key, level_id in (changes.get("levels") or {}).items():
        if level_id is None:
            levels.pop(axis_key, None)
        else:
            levels[axis_key] = level_id
    new_version = EnhancementRequestVersion(
        request_id=request.id, version_number=current_version.version_number + 1, valid_from=now, valid_to=None,
        change_note=change_note, created_by=actor.id, created_at=now, **values,
    )
    db.add(new_version)
    db.flush()
    _write_levels(db, new_version.id, levels)
    db.flush()
    return new_version


def transition_request(
    db: Session, request: EnhancementRequest, current: EnhancementRequestVersion, target: EnhancementRequestStatus,
    actor: User, *, comment: str = "", via_withdrawal: bool = False,
) -> EnhancementRequestVersion:
    """Moves a request to `target` as a new version.

    Rejecting stores `comment` as the rejection reason; a request moved out of `REJECTED` clears it.

    Args:
        db: Active session.
        request: The request.
        current: Its current version (locked by the caller).
        target: The state to move to.
        actor: The acting user.
        comment: The reason or note.
        via_withdrawal: True for the move `services.withdrawal` makes (Withdraw, Reinstate, Restart).

    Raises:
        ValueError: For an illegal move, a direct move to `WITHDRAWN`, a merged duplicate (unmerge it), an archived
            request, or rejecting without a reason.
    """
    if request.is_archived:
        raise ValueError("An archived request cannot change status; unarchive it first.")
    if target == _S.WITHDRAWN and not via_withdrawal:
        raise ValueError("A request is withdrawn with Withdraw, which records the reason.")
    if current.status == _S.REJECTED and has_active_merge(db, request.id):
        raise ValueError("A request merged into another is restored by unmerging it.")
    check_move(
        db, request.project_id, REQUEST_ARTEFACT_TYPE, current.status.value, target.value, record_id=request.id,
    )
    changes: dict[str, Any] = {"status": target}
    if target == _S.REJECTED:
        if not comment.strip():
            raise ValueError("A reason is required to reject a request.")
        changes["decline_reason"] = comment.strip()
    elif current.status == _S.REJECTED:
        changes["decline_reason"] = ""
    note = comment.strip() or (
        f"Status: {request_status_label(current.status.value)} -> {request_status_label(target.value)}."
    )
    return apply_new_version(db, request, current, actor, changes=changes, change_note=note)


def has_active_merge(db: Session, duplicate_id: uuid.UUID) -> bool:
    """Whether `duplicate_id` is the duplicate of an active merge (a request Rejected by merging)."""
    return db.scalar(select(EnhancementRequestMerge.id).where(
        EnhancementRequestMerge.duplicate_id == duplicate_id, EnhancementRequestMerge.unmerged_at.is_(None),
    ).limit(1)) is not None


def set_request_archive_flag(request: EnhancementRequest, actor: User | None, archived: bool) -> None:
    """Sets or clears the archive flag on a request (no state change)."""
    request.is_archived = archived
    request.archived_at = datetime.now(UTC) if archived else None
    request.archived_by = actor.id if archived and actor is not None else None


def archive_request(db: Session, request: EnhancementRequest, actor: User) -> None:
    """Soft-archives a request: an Accepted one is withdrawn with the reason Archived (`services.withdrawal`), any other
    only gets the flag.

    Raises:
        HTTPException: From the withdrawal when the person may not withdraw the request.
    """
    from app.services import withdrawal

    if get_current_version(db, request.id).status == _S.ACCEPTED:
        withdrawal.archive_record(db, actor, REQUEST_ARTEFACT_TYPE, request.id)
    else:
        set_request_archive_flag(request, actor, True)


def unarchive_request(db: Session, request: EnhancementRequest, actor: User) -> None:
    """Reverses `archive_request`: a request withdrawn by archiving is reinstated inside the window, any other only loses
    the flag."""
    from app.services import withdrawal

    withdrawal.unarchive_record(db, actor, REQUEST_ARTEFACT_TYPE, request.id)


def list_project_requests(db: Session, project_id: uuid.UUID, *, include_archived: bool = False) -> list[EnhancementRequest]:
    """The project's own requests in identifier order (oldest first); archived ones only when asked."""
    query = select(EnhancementRequest).where(EnhancementRequest.project_id == project_id)
    if not include_archived:
        query = query.where(EnhancementRequest.is_archived.is_(False))
    return list(db.scalars(query.order_by(EnhancementRequest.created_at, EnhancementRequest.unique_code)).all())


def list_organization_requests(
    db: Session, organization_id: uuid.UUID, *, include_archived: bool = False
) -> list[EnhancementRequest]:
    """The organisation's own (inbox) requests in identifier order; archived ones only when asked."""
    query = select(EnhancementRequest).where(
        EnhancementRequest.organization_id == organization_id,
        EnhancementRequest.scope == EnhancementRequestScope.ORGANIZATION,
    )
    if not include_archived:
        query = query.where(EnhancementRequest.is_archived.is_(False))
    return list(db.scalars(query.order_by(EnhancementRequest.created_at, EnhancementRequest.unique_code)).all())


#: The list's Pain Points filter: `none` keeps requests that address no Pain Point, `some` those that address at least one.
PainPointFilter = Literal["none", "some"]

#: Statuses the list's "Open only" view keeps (mirrors `REQUEST_OPEN_STATUSES` in the frontend types).
REQUEST_OPEN_STATUSES = frozenset({_S.NEW, _S.UNDER_REVIEW, _S.ACCEPTED})


def filter_requests(
    db: Session, holder: RecordOwner, requests: list[EnhancementRequest], *,
    status: EnhancementRequestStatus | None = None, open_only: bool = False, search: str | None = None,
    scored: ScoredFilter | None = None, missing_axis: str | None = None, scoring_model: Sequence[str] | None = None,
    pain_points: PainPointFilter | None = None,
) -> list[EnhancementRequest]:
    """The requests a list's filters keep, in their given order: one status, only open ones, a
    case-insensitive match on the code, title or description, and/or their scoring state. The list endpoints,
    the record-table export and the MCP list tools share this, so a filter added here reaches all of them.

    Args:
        db: Active session (read only).
        holder: The project (or organisation inbox) the requests belong to.
        requests: Candidate requests of that one owner.
        status: Keep only this status.
        open_only: Keep only `REQUEST_OPEN_STATUSES`.
        search: Keep only requests whose code, title or description contains this text.
        scored: Keep only requests scored, or not scored, under the first of `scoring_model` (else the default).
        missing_axis: Keep only requests with no level on this scoring axis, or (`any`) on at least one criterion.
        scoring_model: The model keys chosen when viewing.
        pain_points: `none` keeps requests addressing no Pain Point, `some` those addressing at least one (a merged
            duplicate's count too, as on the row); ignored for an organisation inbox request, which has no links.
    """
    requests = keep_by_scoring(
        db, holder.organization_id, holder.project_id, requests,
        scored=scored, missing_axis=missing_axis, model_keys=scoring_model,
    )
    if pain_points and requests and holder.project_id is not None:
        from app.modules.product_feedback.relationships import compute_links  # relationships imports this module

        project = db.get(Project, holder.project_id)
        if project is not None:
            links = compute_links(db, project, [r.id for r in requests])
            requests = [r for r in requests if bool(links[r.id].pain_point_ids) == (pain_points == "some")]
    if not requests or (status is None and not open_only and not search):
        return requests
    versions = current_versions(db, EnhancementRequestVersion, "request_id", [r.id for r in requests])
    needle = search.casefold() if search else None
    kept = []
    for request in requests:
        version = versions[request.id]
        if status is not None and version.status != status:
            continue
        if open_only and version.status not in REQUEST_OPEN_STATUSES:
            continue
        if needle and needle not in f"{request.unique_code} {version.title} {version.description}".casefold():
            continue
        kept.append(request)
    return kept


def get_submission_policy(db: Session, project_id: uuid.UUID) -> SubmissionPolicy:
    """The project's submission policy (`MEMBERS` until an administrator sets one)."""
    row = db.scalar(select(ProjectFeedbackSettings).where(ProjectFeedbackSettings.project_id == project_id))
    return row.submission_policy if row is not None else SubmissionPolicy.MEMBERS


def get_request_page_sections(db: Session, project_id: uuid.UUID) -> list[str] | None:
    """The project's default order of the request page's sections, or `None` for the built-in order."""
    row = db.scalar(select(ProjectFeedbackSettings).where(ProjectFeedbackSettings.project_id == project_id))
    return list(row.request_page_sections) if row is not None and row.request_page_sections else None


def set_request_page_sections(db: Session, project_id: uuid.UUID, sections: list[str] | None) -> ProjectFeedbackSettings:
    """Sets (or, with `None`, clears) the project's default section order, creating its settings row on first use
    (the caller commits)."""
    row = db.scalar(select(ProjectFeedbackSettings).where(ProjectFeedbackSettings.project_id == project_id))
    if row is None:
        row = ProjectFeedbackSettings(project_id=project_id, submission_policy=SubmissionPolicy.MEMBERS)
        db.add(row)
    row.request_page_sections = sections or None
    db.flush()
    return row


def set_submission_policy(db: Session, project_id: uuid.UUID, policy: SubmissionPolicy) -> ProjectFeedbackSettings:
    """Sets the project's submission policy, creating its settings row on first use (the caller commits)."""
    row = db.scalar(select(ProjectFeedbackSettings).where(ProjectFeedbackSettings.project_id == project_id))
    if row is None:
        row = ProjectFeedbackSettings(project_id=project_id, submission_policy=policy)
        db.add(row)
    else:
        row.submission_policy = policy
    db.flush()
    return row


def resolve_request_file_project_id(db: Session, file_id: uuid.UUID) -> uuid.UUID | None:
    """The project owning a file attached to a project request (or its comment); `None` for an unknown file
    or an organisation request's file (organisation shared resources are authorised by membership)."""
    from app.modules.product_feedback._shared import REQUEST_ATTACHMENTS
    from app.services.module_attachments import resolve_file_project_id

    return resolve_file_project_id(db, REQUEST_ATTACHMENTS, EnhancementRequest, file_id)
