"""
Module: routers.actions

CRUD for requirement actions (`RequirementAction`) — a required task (e.g.
review, test) with its own project-scoped identity, independent of any one
requirement (see `models.requirement_action`'s module docstring). Also
carries the action's own discussion thread and direct file attachments,
each a close mirror of the equivalent requirement endpoints in
`routers.requirements` (comments, files and reactions are the shared comment kit of `services.core_comments`).

Requirement<->action linking itself (create-and-link, list-for-requirement,
unlink) lives in `routers.requirements` instead, alongside the requirement
it's linking from — see that module's "Requirement<->action linking"
section.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.enums import ArtefactType, ProjectRole, RequirementActionOutcome
from app.models.file import FileAsset, RequirementActionFile
from app.models.project import Project
from app.models.requirement import Requirement, RequirementVersion
from app.models.user import User
from app.schemas.action import (
    ActionResultIn,
    LinkedRequirementOut,
    RequirementActionCreate,
    RequirementActionOut,
    RequirementActionUpdate,
)
from app.schemas.file import FileAssetOut
from app.schemas.requirement import CommentCreate, CommentOut, CommentUpdate
from app.services import action_results, engagement
from app.services import module_attachments as att
from app.services.actions import (
    action_to_out,
    assignee_labels,
    edit_action,
    get_requirement_action_in_project,
    list_actions_filtered,
)
from app.services.actions import (
    create_action as create_action_record,
)
from app.services.audit import log_event
from app.services.comment_reaction_routes import add_reaction_routes
from app.services.core_comments import ACTION_COMMENTS as COMMENTS
from app.services.files import delete_file, upload_file
from app.services.lookups import project_or_404
from app.services.project_scope import ProjectScope
from app.services.rbac import get_effective_project_roles, require_project_manage, require_project_view
from app.services.relationships import get_all_links as get_all_artefact_links
from app.services.tags import TagFilter

router = APIRouter(prefix="/api/v1/projects/{project_id}/actions", tags=["actions"])

# Mirrors `routers.requirements.CAN_EDIT_ROLES`; routers do not import each other, so this small role
# tuple is duplicated (the IDOR-guard helper lives in `services.actions` for the same reason).
CAN_EDIT_ROLES = (ProjectRole.PROJECT_MANAGER, ProjectRole.PROJECT_ADMINISTRATOR, ProjectRole.STAKEHOLDER)


def _require_edit_role(db: Session, user: User, project_id: UUID) -> None:
    """Raises 403 unless `user` holds an action-editing role on the project."""
    if not get_effective_project_roles(db, user.id, project_id) & set(CAN_EDIT_ROLES):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only stakeholders, administrators, or managers may do this.")


@router.post("", response_model=RequirementActionOut, status_code=status.HTTP_201_CREATED)
def create_action(
    project_id: UUID, payload: RequirementActionCreate,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Creates a standalone requirement action. Does not link it to any
    requirement — see `routers.requirements`'s create-and-link endpoint for
    that in one step."""
    _require_edit_role(db, current_user, project_id)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    action = create_action_record(
        db, project, current_user, title=payload.title, description=payload.description,
        action_type_id=payload.action_type_id, assignee=payload.assignee, due_date=payload.due_date,
    )
    db.commit()
    db.refresh(action)
    return action_to_out(db, action)


@router.get("", response_model=list[RequirementActionOut])
def list_actions(
    project_id: UUID, outcome_status: RequirementActionOutcome | None = None,
    action_type_id: UUID | None = None, include_archived: bool = False, tag_filter: TagFilter = Depends(),
    project_scope: ProjectScope = Depends(),
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Lists the project's actions; `tag`/`tag_mode` narrow to actions carrying those tags and
    `project_scope` widens the list to the parent and/or child projects the caller can open."""

    def rows_for(pid: UUID) -> list[RequirementActionOut]:
        actions = list_actions_filtered(
            db, pid, outcome_status=outcome_status, action_type_id=action_type_id, include_archived=include_archived,
        )
        actions = tag_filter.keep(db, pid, "requirement_action", actions)
        ids = [a.id for a in actions]
        counts = engagement.get_comment_counts(db, ArtefactType.REQUIREMENT_ACTION.value, ids)
        labels = assignee_labels(db, actions)
        results, uses = action_results.results_of(db, ids), action_results.uses_of(db, ids)
        return [action_to_out(db, a, counts.get(a.id, 0), labels, results, uses) for a in actions]

    return project_scope.collect(db, project_or_404(db, project_id), current_user.id, "requirement_action", rows_for)


@router.get("/{action_id}", response_model=RequirementActionOut)
def get_action(
    project_id: UUID, action_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    action = get_requirement_action_in_project(db, project_id, action_id)
    return action_to_out(db, action)


@router.get("/{action_id}/requirements", response_model=list[LinkedRequirementOut])
def list_linked_requirements(
    project_id: UUID, action_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Lists the active requirements this action is linked to, by code: the reverse of
    `GET /requirements/{id}/actions`, so the action detail page needs no per-requirement request.

    Only requirements in this same project are returned, whatever the link rows say (defence in depth
    against a cross-tenant link).

    Raises:
        HTTPException: 404 if the action isn't in this project.
    """
    get_requirement_action_in_project(db, project_id, action_id)
    requirement_ids = {
        link.target_id
        for link in get_all_artefact_links(db, ArtefactType.REQUIREMENT_ACTION, action_id)
        if link.source_type == ArtefactType.REQUIREMENT_ACTION and link.target_type == ArtefactType.REQUIREMENT
    }
    if not requirement_ids:
        return []
    rows = db.execute(
        select(Requirement.id, Requirement.unique_code, RequirementVersion.name)
        .join(RequirementVersion, RequirementVersion.requirement_id == Requirement.id)
        .where(
            Requirement.id.in_(requirement_ids), Requirement.project_id == project_id,
            Requirement.is_archived.is_(False), RequirementVersion.valid_to.is_(None),
        )
        .order_by(Requirement.unique_code)
    ).all()
    return [LinkedRequirementOut(id=rid, unique_code=code, name=name) for rid, code, name in rows]


@router.patch("/{action_id}", response_model=RequirementActionOut)
def update_action(
    project_id: UUID, action_id: UUID, payload: RequirementActionUpdate,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Edits an action's fields. A legacy `outcome_status` is applied as a result on every requirement the action
    serves (`services.action_results.apply_legacy_outcome`); leaving it unset changes no result."""
    _require_edit_role(db, current_user, project_id)
    action = get_requirement_action_in_project(db, project_id, action_id)
    project = project_or_404(db, project_id)
    edit_action(
        db, project, current_user, action, title=payload.title, description=payload.description,
        action_type_id=payload.action_type_id, assignee=payload.assignee, due_date=payload.due_date,
        outcome_status=payload.outcome_status,
    )
    db.commit()
    db.refresh(action)
    return action_to_out(db, action)


@router.put("/{action_id}/results", response_model=RequirementActionOut)
def record_action_result(
    project_id: UUID, action_id: UUID, payload: ActionResultIn,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Records (or replaces) the action's result for one requirement it serves; `requirement_id` is omitted for an
    action that serves none.

    Raises:
        HTTPException: 400 for a requirement the action does not serve; 403 without an action-editing role.
    """
    _require_edit_role(db, current_user, project_id)
    action = get_requirement_action_in_project(db, project_id, action_id)
    action_results.record_result(
        db, project_or_404(db, project_id), current_user, action, requirement_id=payload.requirement_id,
        result=payload.result, note=payload.note,
    )
    db.commit()
    db.refresh(action)
    return action_to_out(db, action)


@router.delete("/{action_id}/results", response_model=RequirementActionOut)
def clear_action_result(
    project_id: UUID, action_id: UUID, requirement_id: UUID | None = None,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Clears the action's result for one requirement (`requirement_id` omitted for the action's unlinked result).
    Clearing a result that does not exist changes nothing.

    Raises:
        HTTPException: 403 without an action-editing role.
    """
    _require_edit_role(db, current_user, project_id)
    action = get_requirement_action_in_project(db, project_id, action_id)
    action_results.clear_result(db, project_or_404(db, project_id), current_user, action, requirement_id=requirement_id)
    db.commit()
    db.refresh(action)
    return action_to_out(db, action)


@router.post("/{action_id}/archive", response_model=RequirementActionOut)
def archive_action(
    project_id: UUID, action_id: UUID,
    current_user: User = Depends(get_current_user), project: Project = Depends(require_project_manage),
    db: Session = Depends(get_db),
):
    """Archives (soft-deletes) an action, preserving its history — mirrors
    `routers.requirements::delete_requirement`'s archive-not-delete
    behaviour (C-A-06), gated the same way (managers/administrators)."""
    action = get_requirement_action_in_project(db, project_id, action_id)
    if action.is_archived:
        raise HTTPException(status.HTTP_409_CONFLICT, "This action is already archived.")
    action.is_archived = True
    action.archived_at = datetime.now(UTC)
    action.archived_by = current_user.id
    log_event(db, entity_type="requirement_action", entity_id=action.id, action="archived",
              actor_id=current_user.id, project_id=project_id, organization_id=project.organization_id)
    db.commit()
    db.refresh(action)
    return action_to_out(db, action)


@router.post("/{action_id}/unarchive", response_model=RequirementActionOut)
def unarchive_action(
    project_id: UUID, action_id: UUID,
    current_user: User = Depends(get_current_user), project: Project = Depends(require_project_manage),
    db: Session = Depends(get_db),
):
    """Restores an archived action to the active list, undoing `archive_action`
    — same permission gate, mirroring `routers.projects::unarchive_project`
. Unlike `archive_action`'s 409-on-
    already-archived, calling this on an action that isn't archived is a
    harmless no-op rather than an error, matching `unarchive_project`'s own
    idempotent shape.
    """
    action = get_requirement_action_in_project(db, project_id, action_id)
    action.is_archived = False
    action.archived_at = None
    action.archived_by = None
    log_event(db, entity_type="requirement_action", entity_id=action.id, action="unarchived",
              actor_id=current_user.id, project_id=project_id, organization_id=project.organization_id)
    db.commit()
    db.refresh(action)
    return action_to_out(db, action)


# --- Discussion thread (C-R-01), the shared comment kit ------------------------------------------


@router.post("/{action_id}/comments", response_model=CommentOut, status_code=status.HTTP_201_CREATED)
def add_comment(
    project_id: UUID, action_id: UUID, payload: CommentCreate,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Adds a discussion thread comment to an action (C-R-01). Unlike the requirement equivalent, this notifies no one:
    actions have no subscription mechanism of their own."""
    action = get_requirement_action_in_project(db, project_id, action_id)
    return att.add_comment(db, COMMENTS, action, current_user, payload.body, project_id=project_id)


@router.get("/{action_id}/comments", response_model=list[CommentOut])
def list_comments(
    project_id: UUID, action_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    return att.list_comments(db, COMMENTS, get_requirement_action_in_project(db, project_id, action_id), current_user)


@router.patch("/{action_id}/comments/{comment_id}", response_model=CommentOut)
def edit_comment(
    project_id: UUID, action_id: UUID, comment_id: UUID, payload: CommentUpdate,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Edits a comment's body: author-only, same reasoning as `routers.requirements::edit_comment`."""
    action = get_requirement_action_in_project(db, project_id, action_id)
    return att.edit_comment(db, COMMENTS, action, comment_id, current_user, payload.body, project_id=project_id)


@router.delete("/{action_id}/comments/{comment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_comment(
    project_id: UUID, action_id: UUID, comment_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """The comment's author, or a manager of the project; its files are deleted with it."""
    action = get_requirement_action_in_project(db, project_id, action_id)
    att.delete_comment(db, COMMENTS, action, comment_id, current_user, project_id=project_id)


add_reaction_routes(
    router, COMMENTS, record_param="action_id", view=require_project_view,
    get_record=lambda db, ids, _user: get_requirement_action_in_project(db, ids["project_id"], ids["action_id"]),
)


@router.post("/{action_id}/comments/{comment_id}/files", response_model=FileAssetOut, status_code=status.HTTP_201_CREATED)
async def upload_comment_attachment(
    project_id: UUID, action_id: UUID, comment_id: UUID, file: UploadFile = File(...),
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Uploads a file attached to a discussion comment: author-only, same reasoning as
    `routers.requirements::upload_comment_attachment`."""
    project = project_or_404(db, project_id)
    action = get_requirement_action_in_project(db, project_id, action_id)
    return await att.attach_to_comment(
        db, COMMENTS, action, comment_id, current_user, file, organization_id=project.organization_id,
        project_id=project_id,
    )


@router.delete("/{action_id}/comments/{comment_id}/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_comment_attachment(
    project_id: UUID, action_id: UUID, comment_id: UUID, file_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    action = get_requirement_action_in_project(db, project_id, action_id)
    att.remove_comment_attachment(db, COMMENTS, action, comment_id, file_id, current_user, project_id=project_id)


# --- Direct file attachments (separate from comment attachments) -----------


@router.post("/{action_id}/files", response_model=FileAssetOut, status_code=status.HTTP_201_CREATED)
async def upload_action_attachment(
    project_id: UUID, action_id: UUID, file: UploadFile = File(...),
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Uploads and attaches a file directly to an action — mirrors
    `routers.requirements::upload_requirement_attachment`, minus the
    lock/change-request gating (an action has no locked/approved content
    state the way a requirement does)."""
    _require_edit_role(db, current_user, project_id)
    action = get_requirement_action_in_project(db, project_id, action_id)
    project = project_or_404(db, project_id)
    data = await file.read()
    asset = upload_file(
        db, organization_id=project.organization_id, uploaded_by=current_user.id,
        filename=file.filename or "file", content_type=file.content_type or "application/octet-stream", data=data,
    )
    db.flush()
    db.add(RequirementActionFile(action_id=action.id, file_id=asset.id, linked_by=current_user.id, created_at=asset.created_at))
    log_event(db, entity_type="requirement_action", entity_id=action.id, action="file_attached",
              actor_id=current_user.id, project_id=project_id, detail={"filename": asset.filename})
    db.commit()
    db.refresh(asset)
    return asset


@router.get("/{action_id}/files", response_model=list[FileAssetOut])
def list_action_files(
    project_id: UUID, action_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    get_requirement_action_in_project(db, project_id, action_id)
    return db.scalars(
        select(FileAsset)
        .join(RequirementActionFile, RequirementActionFile.file_id == FileAsset.id)
        .where(RequirementActionFile.action_id == action_id)
        .order_by(RequirementActionFile.created_at, RequirementActionFile.id)
    ).all()


@router.delete("/{action_id}/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def unlink_action_file(
    project_id: UUID, action_id: UUID, file_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Removes a file from an action. Direct attachments are always deleted
    outright (unlike requirement attachments, actions have no shared
    org-resource-linking path — see §4.5's endpoint list)."""
    _require_edit_role(db, current_user, project_id)
    action = get_requirement_action_in_project(db, project_id, action_id)
    link = db.scalar(
        select(RequirementActionFile).where(RequirementActionFile.action_id == action.id, RequirementActionFile.file_id == file_id)
    )
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not attached to this action.")
    asset = db.get(FileAsset, file_id)
    db.delete(link)
    db.flush()
    if asset is not None:
        delete_file(db, asset)
    log_event(db, entity_type="requirement_action", entity_id=action.id, action="file_unlinked",
              actor_id=current_user.id, project_id=project_id, detail={"file_id": str(file_id)})
    db.commit()
