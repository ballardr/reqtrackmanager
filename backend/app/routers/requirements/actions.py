"""
Module: routers.requirements.actions

Requirement<->action linking (see `models.requirement_action`). A
`RequirementAction` has its own project-scoped identity (`routers.actions`)
so it can be linked from multiple requirements; these four endpoints are
the requirement-side half of that many-to-many relationship, each gated by
the same creation-or-change-request-only rule as every other requirement
content field once it's locked (C-G-12).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.action_type import ActionTypeDefinition
from app.models.enums import ArtefactType
from app.models.requirement_action import RequirementAction
from app.models.user import User
from app.routers.requirements.core import _get_requirement_in_project, _require_edit_role
from app.schemas.action import (
    LinkedRequirementActionOut,
    RequirementActionCreate,
    RequirementActionLinkCreate,
    RequirementActionOut,
)
from app.services import action_results
from app.services.actions import (
    action_to_out,
    assignee_labels,
    generate_unique_code,
    get_requirement_action_in_project,
    result_out,
)
from app.services.audit import log_event
from app.services.lookups import project_or_404
from app.services.principals import principal_columns, validate_principal
from app.services.rbac import require_project_view
from app.services.relationships import create_link as create_artefact_link
from app.services.relationships import delete_link as delete_artefact_link
from app.services.relationships import get_all_links as get_all_artefact_links
from app.services.relationships import get_link_between as get_artefact_link_between
from app.services.requirements import get_current_version, is_locked

router = APIRouter(tags=["requirements-actions"])


@router.post("/{requirement_id}/actions", status_code=status.HTTP_204_NO_CONTENT)
def link_action(
    project_id: UUID, requirement_id: UUID, payload: RequirementActionLinkCreate,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Links an existing action to this requirement. Unlike `create_link` (requirement-to-requirement, in
    `routers.requirements.links`), linking an action is membership in the action's "which requirements does
    this satisfy" set with no display direction, so this returns no body.

    Governed by the same creation-or-change-request-only rule as other requirement content once it is locked
    (C-G-12); see `routers.requirements.files.upload_requirement_attachment`. A locked requirement's action
    links change only through a change request.
    """
    _require_edit_role(db, current_user, project_id)
    requirement = _get_requirement_in_project(db, project_id, requirement_id)
    if is_locked(get_current_version(db, requirement.id)):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This requirement is approved; actions can only be added via a change request.",
        )
    action = get_requirement_action_in_project(db, project_id, payload.action_id)
    existing = get_artefact_link_between(
        db, source_type=ArtefactType.REQUIREMENT_ACTION, source_id=action.id,
        target_type=ArtefactType.REQUIREMENT, target_id=requirement_id,
    )
    if existing is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This action is already linked to this requirement.")
    create_artefact_link(
        db, source_type=ArtefactType.REQUIREMENT_ACTION, source_id=action.id,
        target_type=ArtefactType.REQUIREMENT, target_id=requirement_id,
        link_type_id=None, created_by=current_user.id,
    )
    log_event(db, entity_type="requirement_action_link", entity_id=action.id, action="linked",
              actor_id=current_user.id, project_id=project_id,
              detail={"requirement_id": str(requirement_id), "action_id": str(action.id)})
    db.commit()


@router.post(
    "/{requirement_id}/actions/create-and-link", response_model=RequirementActionOut, status_code=status.HTTP_201_CREATED
)
def create_and_link_action(
    project_id: UUID, requirement_id: UUID, payload: RequirementActionCreate,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Creates a new action and links it to this requirement in one
    transaction — avoids a two-request create-then-link race in the
    inline-create UI (create the action, then have the very next `POST
    .../actions` fail or double-submit).

    Same lock rule as `link_action`, above — see its docstring.
    """
    _require_edit_role(db, current_user, project_id)
    requirement = _get_requirement_in_project(db, project_id, requirement_id)
    if is_locked(get_current_version(db, requirement.id)):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This requirement is approved; actions can only be added via a change request.",
        )
    project = project_or_404(db, project_id)
    action_type = db.get(ActionTypeDefinition, payload.action_type_id)
    if action_type is None or action_type.project_id != project_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "action_type_id must be an action type defined in this project.")
    validate_principal(db, payload.assignee, organization_id=project.organization_id, project_id=project_id, field="assignee")
    action = RequirementAction(
        project_id=project_id, unique_code=generate_unique_code(project), action_type_id=payload.action_type_id,
        title=payload.title, description=payload.description, **principal_columns("assignee", payload.assignee),
        due_date=payload.due_date, creator_id=current_user.id,
    )
    db.add(action)
    db.flush()
    create_artefact_link(
        db, source_type=ArtefactType.REQUIREMENT_ACTION, source_id=action.id,
        target_type=ArtefactType.REQUIREMENT, target_id=requirement_id,
        link_type_id=None, created_by=current_user.id,
    )
    log_event(db, entity_type="requirement_action", entity_id=action.id, action="created",
              actor_id=current_user.id, project_id=project_id, organization_id=project.organization_id,
              detail={"unique_code": action.unique_code, "title": action.title, "linked_requirement_id": str(requirement_id)})
    db.commit()
    db.refresh(action)
    return action_to_out(db, action)


@router.get("/{requirement_id}/actions", response_model=list[LinkedRequirementActionOut])
def list_requirement_actions(
    project_id: UUID, requirement_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Lists every action linked to this requirement, each with the link that joins them and its result for this requirement."""
    _get_requirement_in_project(db, project_id, requirement_id)
    links = {
        link.source_id: link
        for link in get_all_artefact_links(db, ArtefactType.REQUIREMENT, requirement_id)
        if link.source_type == ArtefactType.REQUIREMENT_ACTION
    }
    if not links:
        return []
    actions = db.scalars(
        select(RequirementAction).where(RequirementAction.id.in_(links)).order_by(RequirementAction.unique_code)
    ).all()
    labels = assignee_labels(db, actions)
    ids = [a.id for a in actions]
    results, uses = action_results.results_of(db, ids), action_results.uses_of(db, ids)
    return [
        LinkedRequirementActionOut(
            **action_to_out(db, a, labels=labels, results=results, uses=uses).model_dump(),
            link_id=links[a.id].id, link_note=links[a.id].note,
            result=next((result_out(r) for r in results.get(a.id, []) if r.requirement_id == requirement_id), None),
        )
        for a in actions
    ]


@router.delete("/{requirement_id}/actions/{action_id}", status_code=status.HTTP_204_NO_CONTENT)
def unlink_action(
    project_id: UUID, requirement_id: UUID, action_id: UUID,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Unlinks an action from this requirement; never deletes the action, which may still be linked from other
    requirements.

    Governed by the same creation-or-change-request-only rule as `link_action`/`create_and_link_action`
    (C-G-12), so an action cannot be silently unlinked from an approved requirement without review.
    Unconditional across every project, unlike the traceability-link gate in `routers.requirements.links`,
    which depends on a project/org opt-in.
    """
    _require_edit_role(db, current_user, project_id)
    requirement = _get_requirement_in_project(db, project_id, requirement_id)
    if is_locked(get_current_version(db, requirement.id)):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This requirement is approved; actions can only be removed via a change request.",
        )
    link = get_artefact_link_between(
        db, source_type=ArtefactType.REQUIREMENT_ACTION, source_id=action_id,
        target_type=ArtefactType.REQUIREMENT, target_id=requirement_id,
    )
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This action is not linked to this requirement.")
    log_event(db, entity_type="requirement_action_link", entity_id=action_id, action="unlinked",
              actor_id=current_user.id, project_id=project_id,
              detail={"requirement_id": str(requirement_id), "action_id": str(action_id)})
    delete_artefact_link(db, link)
    db.commit()
