"""
Module: modules.stakeholders._need_shared

Helpers behind the project-scoped Stakeholder Need router: the manage gate, API
shape, create/update/lifecycle and the "has need"/"gives rise to" links;
comments and files use `services.module_attachments`. Viewing needs the
sub-component; changes need `stakeholder_need_owner` or `(stakeholder_need,
manage)`. A need links only to records its project can see and Requirements of
the same project (else 404).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.models.enums import PermissionLevel
from app.models.file import FileAsset
from app.models.project import Project
from app.models.requirement import Requirement
from app.models.user import User
from app.modules.stakeholders._principals import (
    NEED_PRINCIPAL_FIELDS,
    Labels,
    columns_for_create,
    expand_sent,
    principals_of,
    resolve_labels,
    validate_principals,
)
from app.modules.stakeholders._shared import (
    apply_value_error_as_conflict,
    get_visible_holder,
    holder_name,
)
from app.modules.stakeholders.enums import NeedStatus
from app.modules.stakeholders.models import (
    Persona,
    Stakeholder,
    StakeholderNeed,
    StakeholderNeedFile,
    StakeholderNeedVersion,
)
from app.modules.stakeholders.schemas import (
    HeldNeedOut,
    NeedCommentOut,
    NeedCreate,
    NeedHolderOut,
    NeedOut,
    NeedRequirementOut,
    NeedUpdate,
)
from app.modules.stakeholders.service import (
    NEED_ARTEFACT_TYPE,
    STAKEHOLDERS_MODULE_KEY,
    add_gives_rise_to_link,
    add_has_need_link,
    apply_need_new_version,
    create_need,
    get_current_need_version,
    list_need_holders,
    list_need_requirement_links,
    transition_need,
)
from app.services import module_attachments as att
from app.services import withdrawal
from app.services.audit import log_event
from app.services.current_versions import current_versions
from app.services.permissions import encode_permission
from app.services.rbac import get_effective_permissions, lock_row_for_update, permission_satisfied, user_satisfies_module_role
from app.services.relationships import delete_link
from app.services.requirements import get_current_version as get_current_requirement_version

NEED_MANAGE_PERMISSION = encode_permission(NEED_ARTEFACT_TYPE, PermissionLevel.MANAGE.value)

_TEXT_FIELDS = ("description", "rationale")

NEED_ATTACHMENTS = att.AttachmentKit(
    artefact_type=NEED_ARTEFACT_TYPE, label="Stakeholder Need", file_model=StakeholderNeedFile, fk="need_id",
    comment_out=NeedCommentOut,
)


def need_to_out(
    db: Session, need: StakeholderNeed, version: StakeholderNeedVersion, *, labels: Labels | None = None
) -> NeedOut:
    """Merges a need with its current version (`labels` is a pre-resolved batch for list endpoints)."""
    return NeedOut.model_validate(dict(
        id=need.id, project_id=need.project_id, unique_code=need.unique_code, creator_id=need.creator_id,
        is_archived=need.is_archived,
        archived_at=need.archived_at, archived_by=need.archived_by, name=version.name,
        description=version.description, rationale=version.rationale, status=version.status,
        version_number=version.version_number, created_at=need.created_at, updated_at=need.updated_at,
        **principals_of(
            labels if labels is not None else resolve_labels(db, [version], NEED_PRINCIPAL_FIELDS),
            version, NEED_PRINCIPAL_FIELDS,
        ),
    ))


def needs_to_out(db: Session, needs: Sequence[StakeholderNeed]) -> list[NeedOut]:
    """`need_to_out` for many needs, resolving every owner in one batch."""
    by_id = current_versions(db, StakeholderNeedVersion, "need_id", [n.id for n in needs])
    versions = [by_id[n.id] for n in needs]
    labels = resolve_labels(db, versions, NEED_PRINCIPAL_FIELDS)
    return [need_to_out(db, n, v, labels=labels) for n, v in zip(needs, versions, strict=True)]


def get_need_in_project(db: Session, project_id: uuid.UUID, need_id: uuid.UUID) -> StakeholderNeed:
    """Loads a need, 404ing unless it belongs to `project_id` (so another
    project's ids look absent)."""
    need = db.get(StakeholderNeed, need_id)
    if need is None or need.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stakeholder Need not found.")
    return need


def require_need_manage(db: Session, current_user: User, project: Project) -> None:
    """Gate for create/edit/archive/retire/link/attachment actions: the project
    `stakeholder_need_owner` role (composing with org admin and
    project manager) or an FGAC `(stakeholder_need, manage)` grant.

    Raises:
        HTTPException: 403 if neither holds.
    """
    if user_satisfies_module_role(
        db, current_user, STAKEHOLDERS_MODULE_KEY, "stakeholder_need_owner",
        organization_id=project.organization_id, project_id=project.id,
    ):
        return
    held = get_effective_permissions(
        db, current_user.id, organization_id=project.organization_id, project_id=project.id
    )
    if permission_satisfied(held, NEED_MANAGE_PERMISSION):
        return
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a Stakeholder Need Owner (or admin/manager) may do this.")


def stage_need(db: Session, payload: NeedCreate, creator: User, project: Project) -> StakeholderNeed:
    """Validates a create payload, creates the need and audit-logs, without committing (the caller owns the
    transaction).

    With `payload.activate` the need is also moved to `ACTIVE` before the single commit (both audit events,
    same actor, all or nothing). Activation has the same gate as creation, checked by the caller."""
    validate_principals(db, project.organization_id, project.id, owner=payload.owner)
    content = payload.model_dump(exclude={"activate", *NEED_PRINCIPAL_FIELDS})
    content.update(columns_for_create(payload, NEED_PRINCIPAL_FIELDS))
    need = create_need(db, project=project, creator=creator, **content)
    log_event(db, entity_type=NEED_ARTEFACT_TYPE, entity_id=need.id, action="created", actor_id=creator.id,
              project_id=project.id, detail={"name": payload.name})
    if payload.activate:
        transition_need(db, need, get_current_need_version(db, need.id), NeedStatus.ACTIVE, creator, action="activated")
    return need


def create_need_from_payload(db: Session, payload: NeedCreate, creator: User, project: Project) -> NeedOut:
    """`stage_need`, then commits and returns the API shape."""
    need = stage_need(db, payload, creator, project)
    db.commit()
    db.refresh(need)
    return need_to_out(db, need, get_current_need_version(db, need.id))


def stage_need_update(db: Session, need: StakeholderNeed, payload: NeedUpdate, actor: User, project: Project) -> None:
    """Applies a partial update as a new version (only fields present in the request body change) and
    audit-logs, without committing."""
    sent = payload.model_dump(exclude_unset=True, exclude={"change_note"})
    if "name" in sent and sent["name"] is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A Stakeholder Need name cannot be null.")
    for text_field in _TEXT_FIELDS:
        if text_field in sent and sent[text_field] is None:
            sent[text_field] = ""
    if "owner" in sent:
        validate_principals(db, project.organization_id, project.id, owner=payload.owner)
    expand_sent(payload, sent, NEED_PRINCIPAL_FIELDS)
    lock_row_for_update(db, StakeholderNeed, need.id)
    current = get_current_need_version(db, need.id)
    apply_need_new_version(db, need, current, actor, changes=sent, change_note=payload.change_note)
    log_event(db, entity_type=NEED_ARTEFACT_TYPE, entity_id=need.id, action="updated", actor_id=actor.id,
              project_id=need.project_id)


def update_need_from_payload(
    db: Session, need: StakeholderNeed, payload: NeedUpdate, actor: User, project: Project
) -> NeedOut:
    """`stage_need_update`, then commits and returns the API shape."""
    stage_need_update(db, need, payload, actor, project)
    db.commit()
    return need_to_out(db, need, get_current_need_version(db, need.id))


def transition_need_endpoint(
    db: Session, need: StakeholderNeed, new_status: NeedStatus, actor: User, *, action: str, comment: str | None
) -> NeedOut:
    """Runs a lifecycle transition (409 if illegal), commits and returns the API shape. Moving to Withdrawn is a withdrawal
    with the reason Retired and moving a withdrawn need to Active is a reinstatement (`services.withdrawal`)."""
    lock_row_for_update(db, StakeholderNeed, need.id)
    current = get_current_need_version(db, need.id)
    if new_status == NeedStatus.WITHDRAWN:
        withdrawal.withdraw(db, actor, "stakeholder_need", need.id, withdrawal.WithdrawalRequest(reason_kind="retired", note=comment))
    elif current.status == NeedStatus.WITHDRAWN and new_status == NeedStatus.ACTIVE:
        withdrawal.reinstate(db, actor, "stakeholder_need", need.id, comment or "Reinstated.")
    else:
        apply_value_error_as_conflict(transition_need, db, need, current, new_status, actor, action=action, comment=comment)
    db.commit()
    return need_to_out(db, need, get_current_need_version(db, need.id))


# --- Links -------------------------------------------------------------------


def holder_to_out(db: Session, link, kind: str, record: Stakeholder | Persona) -> NeedHolderOut:
    """API shape of a "has need" link seen from the need."""
    return NeedHolderOut.model_validate(dict(
        link_id=link.id, kind=kind, id=record.id, name=holder_name(db, kind, record), scope=record.scope.value,
        unique_code=record.unique_code, organization_id=record.organization_id,
    ))


def held_need_to_out(db: Session, link, need: StakeholderNeed) -> HeldNeedOut:
    """API shape of a "has need" link seen from a Stakeholder/Persona."""
    version = get_current_need_version(db, need.id)
    return HeldNeedOut(link_id=link.id, id=need.id, unique_code=need.unique_code, name=version.name, status=version.status)


def requirement_to_out(db: Session, link, requirement: Requirement) -> NeedRequirementOut:
    """API shape of a "gives rise to" link."""
    return NeedRequirementOut(
        link_id=link.id, id=requirement.id, unique_code=requirement.unique_code,
        title=get_current_requirement_version(db, requirement.id).name,
    )


def list_holders(db: Session, need: StakeholderNeed, project: Project) -> list[NeedHolderOut]:
    """The Stakeholders/Personas that have `need`, restricted to those the need's
    project can see."""
    out = []
    for link, kind, record in list_need_holders(db, need, project.organization_id):
        try:
            get_visible_holder(db, project, kind, record.id)
        except HTTPException:
            continue
        out.append(holder_to_out(db, link, kind, record))
    return out


def add_holder(
    db: Session, need: StakeholderNeed, kind: str, holder_id: uuid.UUID, actor: User, project: Project
) -> NeedHolderOut:
    """Links a visible Stakeholder/Persona to `need` ("has need"), audit-logs and
    commits (409 on a duplicate)."""
    record = get_visible_holder(db, project, kind, holder_id)
    link = apply_value_error_as_conflict(
        add_has_need_link, db, kind, record.id, need, actor, organization_id=project.organization_id,
        project_id=project.id,
    )
    log_event(db, entity_type=NEED_ARTEFACT_TYPE, entity_id=need.id, action="holder_added", actor_id=actor.id,
              project_id=need.project_id, detail={"kind": kind, "id": str(record.id)})
    db.commit()
    return holder_to_out(db, link, kind, record)


def remove_holder(
    db: Session, need: StakeholderNeed, kind: str, holder_id: uuid.UUID, actor: User, project: Project
) -> None:
    """Removes a "has need" link (404 if there is none), audit-logs and commits."""
    for link, link_kind, record in list_need_holders(db, need, project.organization_id):
        if link_kind == kind and record.id == holder_id:
            delete_link(db, link)
            log_event(db, entity_type=NEED_ARTEFACT_TYPE, entity_id=need.id, action="holder_removed",
                      actor_id=actor.id, project_id=need.project_id, detail={"kind": kind, "id": str(holder_id)})
            db.commit()
            return
    raise HTTPException(status.HTTP_404_NOT_FOUND, "That record does not have this need.")


def get_project_requirement(db: Session, project: Project, requirement_id: uuid.UUID) -> Requirement:
    """A Requirement of `project` (404 for another project's)."""
    requirement = db.get(Requirement, requirement_id)
    if requirement is None or requirement.project_id != project.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Requirement not found.")
    return requirement


def list_requirements(db: Session, need: StakeholderNeed, project: Project) -> list[NeedRequirementOut]:
    """The Requirements `need` gave rise to."""
    out = []
    for link in list_need_requirement_links(db, need, project.organization_id):
        requirement = db.get(Requirement, link.target_id)
        if requirement is not None and requirement.project_id == project.id:
            out.append(requirement_to_out(db, link, requirement))
    return out


def add_requirement(
    db: Session, need: StakeholderNeed, requirement_id: uuid.UUID, actor: User, project: Project
) -> NeedRequirementOut:
    """Links `need` to a Requirement of the same project ("gives rise to"),
    audit-logs and commits (409 on a duplicate)."""
    requirement = get_project_requirement(db, project, requirement_id)
    link = apply_value_error_as_conflict(
        add_gives_rise_to_link, db, need, requirement.id, actor, organization_id=project.organization_id,
        project_id=project.id,
    )
    log_event(db, entity_type=NEED_ARTEFACT_TYPE, entity_id=need.id, action="requirement_linked",
              actor_id=actor.id, project_id=need.project_id, detail={"requirement_id": str(requirement.id)})
    db.commit()
    return requirement_to_out(db, link, requirement)


def remove_requirement(
    db: Session, need: StakeholderNeed, requirement_id: uuid.UUID, actor: User, project: Project
) -> None:
    """Removes a "gives rise to" link (404 if there is none), audit-logs and commits."""
    for link in list_need_requirement_links(db, need, project.organization_id):
        if link.target_id == requirement_id:
            delete_link(db, link)
            log_event(db, entity_type=NEED_ARTEFACT_TYPE, entity_id=need.id, action="requirement_unlinked",
                      actor_id=actor.id, project_id=need.project_id, detail={"requirement_id": str(requirement_id)})
            db.commit()
            return
    raise HTTPException(status.HTTP_404_NOT_FOUND, "This need did not give rise to that Requirement.")


# --- Comments and files ------------------------------------------------------


def add_comment(db: Session, need: StakeholderNeed, user: User, body: str, **scope_ids) -> NeedCommentOut:
    """Adds and audit-logs a comment."""
    return att.add_comment(db, NEED_ATTACHMENTS, need, user, body, **scope_ids)


def list_comments(db: Session, need: StakeholderNeed, user: User) -> list[NeedCommentOut]:
    """Comments on a need, oldest first."""
    return att.list_comments(db, NEED_ATTACHMENTS, need, user)


def edit_comment(
    db: Session, need: StakeholderNeed, comment_id: uuid.UUID, user: User, body: str, **scope_ids
) -> NeedCommentOut:
    """Author-only edit; audit-logged."""
    return att.edit_comment(db, NEED_ATTACHMENTS, need, comment_id, user, body, **scope_ids)


def delete_comment(db: Session, need: StakeholderNeed, comment_id: uuid.UUID, user: User, **scope_ids) -> None:
    """Deletes a comment and its files (its author, or a person holding `manage` on the type); audit-logged."""
    att.delete_comment(db, NEED_ATTACHMENTS, need, comment_id, user, **scope_ids)


async def attach_to_comment(
    db: Session, need: StakeholderNeed, comment_id: uuid.UUID, user: User, file: UploadFile, *,
    organization_id: uuid.UUID, **scope_ids,
) -> FileAsset:
    """Author-only comment attachment."""
    return await att.attach_to_comment(
        db, NEED_ATTACHMENTS, need, comment_id, user, file, organization_id=organization_id, **scope_ids
    )


def remove_comment_attachment(
    db: Session, need: StakeholderNeed, comment_id: uuid.UUID, file_id: uuid.UUID, user: User, **scope_ids
) -> None:
    """Author-only removal of a comment attachment; audit-logged."""
    att.remove_comment_attachment(db, NEED_ATTACHMENTS, need, comment_id, file_id, user, **scope_ids)


async def attach_file(
    db: Session, need: StakeholderNeed, user: User, file: UploadFile, *, organization_id: uuid.UUID, **scope_ids
) -> FileAsset:
    """Uploads and links a file to a need (caller has checked manage)."""
    return await att.attach_file(db, NEED_ATTACHMENTS, need, user, file, organization_id=organization_id, **scope_ids)


def list_files(db: Session, need: StakeholderNeed) -> list[FileAsset]:
    """Files directly attached to a need."""
    return att.list_files(db, NEED_ATTACHMENTS, need)


def unlink_file(db: Session, need: StakeholderNeed, file_id: uuid.UUID, user: User, **scope_ids) -> None:
    """Unlinks and deletes a directly attached file (caller has checked manage)."""
    att.unlink_file(db, NEED_ATTACHMENTS, need, file_id, user, **scope_ids)
