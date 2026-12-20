"""
Module: modules.stakeholders._stakeholder_shared

Helpers shared by the org-scoped and project-scoped Stakeholder routers
(mirroring `_shared.py` for Personas); comments and files use
`services.module_attachments`. Viewing needs the sub-component; changes need the
scope's owner role or `(stakeholder, manage)`; type and scoring configuration
need `stakeholder_type_admin`. A stakeholder is a record about a person, so audit
events carry no name, contact or filename and `erase_stakeholder_endpoint` hard-deletes.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import date

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.models.enums import PermissionLevel
from app.models.file import FileAsset
from app.models.user import User
from app.modules.stakeholders import groups as grp
from app.modules.stakeholders._principals import (
    STAKEHOLDER_PRINCIPAL_FIELDS,
    Labels,
    expand_sent,
    principals_of,
    resolve_labels,
    validate_principals,
)
from app.modules.stakeholders._shared import apply_value_error_as_conflict, validate_people, visibility_fields
from app.modules.stakeholders.engagements import last_engaged_by_stakeholder
from app.modules.stakeholders.enums import StakeholderScope, StakeholderStatus
from app.modules.stakeholders.models import (
    Persona,
    Stakeholder,
    StakeholderFile,
    StakeholderVersion,
)
from app.modules.stakeholders.schemas import (
    RepresentedPersonaOut,
    StakeholderCommentOut,
    StakeholderCreate,
    StakeholderFromUserCreate,
    StakeholderGroupRefOut,
    StakeholderOut,
    StakeholderUpdate,
)
from app.modules.stakeholders.service import (
    STAKEHOLDER_ARTEFACT_TYPE,
    STAKEHOLDER_TYPES,
    STAKEHOLDERS_MODULE_KEY,
    add_represents_link,
    apply_stakeholder_new_version,
    create_stakeholder,
    erase_stakeholder,
    find_stakeholder_for_user,
    get_current_persona_version,
    get_current_stakeholder_version,
    resolve_stakeholder_type_refs,
    resolve_stakeholder_visibility,
    transition_stakeholder,
    validate_scoring_levels,
)
from app.services import module_attachments as att
from app.services import withdrawal
from app.services.audit import log_event
from app.services.current_versions import current_versions
from app.services.lookups import project_or_404
from app.services.permissions import encode_permission
from app.services.rbac import get_effective_permissions, lock_row_for_update, permission_satisfied, user_satisfies_module_role

STAKEHOLDER_MANAGE_PERMISSION = encode_permission(STAKEHOLDER_ARTEFACT_TYPE, PermissionLevel.MANAGE.value)

_OWNER_ROLE_KEY = {StakeholderScope.ORGANIZATION: "org_stakeholder_owner", StakeholderScope.PROJECT: "stakeholder_owner"}

_TEXT_FIELDS = (
    "description", "role", "organisation_group", "interests", "responsibilities", "goals_needs", "priorities",
    "constraints", "workflows_scenarios", "contact_info", "availability_constraints",
)

STAKEHOLDER_ATTACHMENTS = att.AttachmentKit(
    artefact_type=STAKEHOLDER_ARTEFACT_TYPE, label="Stakeholder", file_model=StakeholderFile, fk="stakeholder_id",
    comment_out=StakeholderCommentOut, log_filenames=False,
)


def group_universe(
    db: Session, stakeholder: Stakeholder, project_id: uuid.UUID | None
) -> dict[uuid.UUID, grp.StakeholderGroup]:
    """The groups a viewer of `stakeholder` can see: its organisation's, plus the viewing project's
    own (`project_id`, defaulting to a project stakeholder's own project)."""
    project_id = project_id or stakeholder.project_id
    organization_id = stakeholder.organization_id
    if organization_id is None:
        if project_id is None:
            raise ValueError("A stakeholder owned by a project needs that project to resolve its groups.")
        organization_id = project_or_404(db, project_id).organization_id
    return grp.load_groups(db, organization_id, project_id)


_UNRESOLVED: date = date.min  # sentinel: `last_engaged` not supplied by the caller


def stakeholder_to_out(
    db: Session, stakeholder: Stakeholder, version: StakeholderVersion, *, project_id: uuid.UUID | None = None,
    labels: Labels | None = None, group_refs: list[grp.GroupRef] | None = None,
    last_engaged: date | None = _UNRESOLVED, type_names: dict | None = None,
) -> StakeholderOut:
    """Merges a stakeholder with its current version. When `project_id` is given
    (project router) and the stakeholder is an org one, also resolves its
    visibility to that project (`project_hidden`, `hidden_override`,
    `hidden_source`); `last_engaged` is then the project's latest engagement the
    stakeholder took part in (the caller's batch result, else looked up).
    `groups` lists its direct groups the viewer can see
    (`group_refs` when the caller batched them, else looked up)."""
    if project_id is not None and last_engaged is _UNRESOLVED:
        last_engaged = last_engaged_by_stakeholder(db, project_or_404(db, project_id), [stakeholder.id]).get(stakeholder.id)
    elif project_id is None:
        last_engaged = None
    if group_refs is None:
        group_refs = grp.group_refs(db, [stakeholder.id], group_universe(db, stakeholder, project_id))[stakeholder.id]
    hidden: dict[str, bool | str | None] = {}
    if project_id is not None and stakeholder.scope == StakeholderScope.ORGANIZATION:
        hidden = visibility_fields(resolve_stakeholder_visibility(db, project_id), stakeholder.id)
    return StakeholderOut.model_validate(dict(
        id=stakeholder.id, scope=stakeholder.scope, organization_id=stakeholder.organization_id,
        project_id=stakeholder.project_id, unique_code=stakeholder.unique_code, creator_id=stakeholder.creator_id,
        is_archived=stakeholder.is_archived,
        archived_at=stakeholder.archived_at, archived_by=stakeholder.archived_by, name=version.name,
        description=version.description, stakeholder_type_id=version.project_type_id or version.org_type_id,
        stakeholder_type_name=(
            type_names[(version.org_type_id, version.project_type_id)] if type_names is not None
            else STAKEHOLDER_TYPES.display_name(db, org_type_id=version.org_type_id, project_type_id=version.project_type_id)
        ),
        role=version.role, organisation_group=version.organisation_group, interests=version.interests,
        responsibilities=version.responsibilities, goals_needs=version.goals_needs, priorities=version.priorities,
        constraints=version.constraints, workflows_scenarios=version.workflows_scenarios,
        contact_info=version.contact_info, target_cadence=version.target_cadence,
        availability_constraints=version.availability_constraints, influence_level_id=version.influence_level_id,
        interest_level_id=version.interest_level_id, status=version.status,
        **principals_of(
            labels if labels is not None else resolve_labels(db, [version], STAKEHOLDER_PRINCIPAL_FIELDS),
            version, STAKEHOLDER_PRINCIPAL_FIELDS,
        ),
        user_id=version.user_id, version_number=version.version_number, created_at=stakeholder.created_at,
        updated_at=stakeholder.updated_at, **hidden, last_engaged=last_engaged,
        groups=[
            StakeholderGroupRefOut(
                id=r.id, name=r.name, scope=r.scope, parent_group_id=r.parent_group_id, unique_code=r.unique_code,
                organization_id=r.organization_id,
            )
            for r in group_refs
        ],
    ))


def stakeholders_to_out(
    db: Session, stakeholders: Sequence[Stakeholder], *, project_id: uuid.UUID | None = None
) -> list[StakeholderOut]:
    """`stakeholder_to_out` for many stakeholders, resolving every owner and group in one batch."""
    by_id = current_versions(db, StakeholderVersion, "stakeholder_id", [s.id for s in stakeholders])
    versions = [by_id[s.id] for s in stakeholders]
    labels = resolve_labels(db, versions, STAKEHOLDER_PRINCIPAL_FIELDS)
    refs: dict[uuid.UUID, list[grp.GroupRef]] = {}
    if stakeholders:
        refs = grp.group_refs(db, [s.id for s in stakeholders], group_universe(db, stakeholders[0], project_id))
    last: dict[uuid.UUID, date] = {}
    if project_id is not None and stakeholders:
        last = last_engaged_by_stakeholder(db, project_or_404(db, project_id), [s.id for s in stakeholders])
    type_names = STAKEHOLDER_TYPES.display_names(db, [(v.org_type_id, v.project_type_id) for v in versions])
    return [
        stakeholder_to_out(
            db, s, v, project_id=project_id, labels=labels, group_refs=refs[s.id], last_engaged=last.get(s.id),
            type_names=type_names,
        )
        for s, v in zip(stakeholders, versions, strict=True)
    ]


def get_stakeholder_in_scope(
    db: Session, scope: StakeholderScope, *, organization_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None, stakeholder_id: uuid.UUID,
) -> Stakeholder:
    """Loads a stakeholder, 404ing unless it exists, matches `scope` and
    belongs to the given organisation/project (so cross-tenant ids look absent)."""
    stakeholder = db.get(Stakeholder, stakeholder_id)
    if stakeholder is None or stakeholder.scope != scope:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stakeholder not found.")
    if scope == StakeholderScope.ORGANIZATION and stakeholder.organization_id != organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stakeholder not found.")
    if scope == StakeholderScope.PROJECT and stakeholder.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stakeholder not found.")
    return stakeholder


def require_stakeholder_manage(
    db: Session, current_user: User, scope: StakeholderScope, *, organization_id: uuid.UUID,
    project_id: uuid.UUID | None,
) -> None:
    """Gate for create/edit/archive/retire/erase/attachment actions: the
    scope's owner role (which composes with org admin and, for
    project scope, project manager) or an FGAC `(stakeholder, manage)` grant.

    Raises:
        HTTPException: 403 if neither holds.
    """
    if user_satisfies_module_role(
        db, current_user, STAKEHOLDERS_MODULE_KEY, _OWNER_ROLE_KEY[scope],
        organization_id=organization_id, project_id=project_id,
    ):
        return
    held = get_effective_permissions(db, current_user.id, organization_id=organization_id, project_id=project_id)
    if permission_satisfied(held, STAKEHOLDER_MANAGE_PERMISSION):
        return
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a Stakeholder Owner (or admin/manager) may do this.")


def require_stakeholder_type_admin(db: Session, current_user: User, *, organization_id: uuid.UUID) -> None:
    """Gate for org-level Stakeholder type CRUD (`stakeholder_type_admin`,
    composing with org admin)."""
    if not user_satisfies_module_role(
        db, current_user, STAKEHOLDERS_MODULE_KEY, "stakeholder_type_admin", organization_id=organization_id,
        project_id=None,
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a Stakeholder Type Admin (or org admin) may do this.")


def _validate_refs(
    db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None, content: dict, payload: StakeholderCreate | StakeholderUpdate,
) -> None:
    """Owner/user tenancy and scoring-level checks for a payload's fields. `content` holds the
    fields being written (all of them on create, only those sent on update); the owner is read
    from `payload` because `content` has it as a plain dict.

    Raises:
        HTTPException: 400 on the first violation.
    """
    if "owner" in content:
        validate_principals(db, organization_id, project_id, owner=payload.owner)
    validate_people(db, organization_id, content.get("user_id"))
    try:
        validate_scoring_levels(
            db, organization_id, influence_level_id=content.get("influence_level_id"),
            interest_level_id=content.get("interest_level_id"),
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


def stage_stakeholder(
    db: Session, scope: StakeholderScope, payload: StakeholderCreate, creator: User, *, organization_id: uuid.UUID,
    project_id: uuid.UUID | None,
) -> Stakeholder:
    """Validates a create payload, creates the stakeholder and audit-logs (no personal data), without
    committing (the caller owns the transaction).

    With `payload.activate` the stakeholder is also moved to `ACTIVE` before the single commit (both audit
    events, same actor, all or nothing). Activation has the same gate as creation, checked by every caller."""
    content = payload.model_dump(exclude={"stakeholder_type_id", "activate"})
    _validate_refs(db, organization_id, project_id, content, payload)
    expand_sent(payload, content, STAKEHOLDER_PRINCIPAL_FIELDS)
    try:
        org_type_id, project_type_id = resolve_stakeholder_type_refs(
            db, scope, organization_id=organization_id, project_id=project_id, type_id=payload.stakeholder_type_id,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    stakeholder = create_stakeholder(
        db, scope=scope, organization_id=organization_id, project_id=project_id, creator=creator,
        org_type_id=org_type_id, project_type_id=project_type_id, **content,
    )
    log_event(db, entity_type=STAKEHOLDER_ARTEFACT_TYPE, entity_id=stakeholder.id, action="created",
              actor_id=creator.id, organization_id=stakeholder.organization_id, project_id=stakeholder.project_id)
    if payload.activate:
        transition_stakeholder(
            db, stakeholder, get_current_stakeholder_version(db, stakeholder.id), StakeholderStatus.ACTIVE, creator,
            action="activated",
        )
    return stakeholder


def create_stakeholder_from_payload(
    db: Session, scope: StakeholderScope, payload: StakeholderCreate, creator: User, *, organization_id: uuid.UUID,
    project_id: uuid.UUID | None,
) -> StakeholderOut:
    """`stage_stakeholder`, then commits and returns the API shape."""
    stakeholder = stage_stakeholder(db, scope, payload, creator, organization_id=organization_id, project_id=project_id)
    db.commit()
    db.refresh(stakeholder)
    return stakeholder_to_out(db, stakeholder, get_current_stakeholder_version(db, stakeholder.id))


def create_stakeholder_from_user(
    db: Session, scope: StakeholderScope, payload: StakeholderFromUserCreate, creator: User, *,
    organization_id: uuid.UUID, project_id: uuid.UUID | None,
) -> StakeholderOut:
    """"Create stakeholder from org user": prefills the name
    and contact info from the user's account.

    Raises:
        HTTPException: 400 if the user is not an org member; 409 if a live
            stakeholder in this scope already represents them.
    """
    validate_people(db, organization_id, payload.user_id)
    if find_stakeholder_for_user(
        db, scope, organization_id=organization_id, project_id=project_id, user_id=payload.user_id
    ) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A Stakeholder already represents this user.")
    user = db.get(User, payload.user_id)
    assert user is not None  # validate_people proved membership
    return create_stakeholder_from_payload(
        db, scope,
        StakeholderCreate(
            name=user.display_name, contact_info=user.email, user_id=user.id,
            stakeholder_type_id=payload.stakeholder_type_id, role=payload.role,
            organisation_group=payload.organisation_group, target_cadence=payload.target_cadence,
            activate=payload.activate,
        ),
        creator, organization_id=organization_id, project_id=project_id,
    )


def stage_stakeholder_update(
    db: Session, stakeholder: Stakeholder, payload: StakeholderUpdate, actor: User, *, organization_id: uuid.UUID,
    project_id: uuid.UUID | None,
) -> None:
    """Applies a partial update as a new version (only fields present in the request body change) and
    audit-logs, without committing."""
    sent = payload.model_dump(exclude_unset=True, exclude={"change_note"})
    if "name" in sent and sent["name"] is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A Stakeholder name cannot be null.")
    for text_field in _TEXT_FIELDS:
        if text_field in sent and sent[text_field] is None:
            sent[text_field] = ""
    _validate_refs(db, organization_id, project_id, sent, payload)
    expand_sent(payload, sent, STAKEHOLDER_PRINCIPAL_FIELDS)
    if "stakeholder_type_id" in sent:
        try:
            sent["org_type_id"], sent["project_type_id"] = resolve_stakeholder_type_refs(
                db, stakeholder.scope, organization_id=organization_id, project_id=project_id,
                type_id=sent.pop("stakeholder_type_id"),
            )
        except ValueError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    lock_row_for_update(db, Stakeholder, stakeholder.id)
    current = get_current_stakeholder_version(db, stakeholder.id)
    apply_stakeholder_new_version(db, stakeholder, current, actor, changes=sent, change_note=payload.change_note)
    log_event(db, entity_type=STAKEHOLDER_ARTEFACT_TYPE, entity_id=stakeholder.id, action="updated",
              actor_id=actor.id, organization_id=stakeholder.organization_id, project_id=stakeholder.project_id)


def update_stakeholder_from_payload(
    db: Session, stakeholder: Stakeholder, payload: StakeholderUpdate, actor: User, *, organization_id: uuid.UUID,
    project_id: uuid.UUID | None,
) -> StakeholderOut:
    """`stage_stakeholder_update`, then commits and returns the API shape."""
    stage_stakeholder_update(db, stakeholder, payload, actor, organization_id=organization_id, project_id=project_id)
    db.commit()
    return stakeholder_to_out(db, stakeholder, get_current_stakeholder_version(db, stakeholder.id))


def transition_stakeholder_endpoint(
    db: Session, stakeholder: Stakeholder, new_status: StakeholderStatus, actor: User, *, action: str,
    comment: str | None,
) -> StakeholderOut:
    """Runs a lifecycle transition (409 if illegal), commits and returns the API shape. Moving to Withdrawn is a withdrawal
    with the reason Retired and moving a withdrawn stakeholder to Active is a reinstatement (`services.withdrawal`)."""
    lock_row_for_update(db, Stakeholder, stakeholder.id)
    current = get_current_stakeholder_version(db, stakeholder.id)
    if new_status == StakeholderStatus.WITHDRAWN:
        withdrawal.withdraw(
            db, actor, "stakeholder", stakeholder.id, withdrawal.WithdrawalRequest(reason_kind="retired", note=comment),
        )
    elif current.status == StakeholderStatus.WITHDRAWN and new_status == StakeholderStatus.ACTIVE:
        withdrawal.reinstate(db, actor, "stakeholder", stakeholder.id, comment or "Reinstated.")
    else:
        apply_value_error_as_conflict(
            transition_stakeholder, db, stakeholder, current, new_status, actor, action=action, comment=comment
        )
    db.commit()
    return stakeholder_to_out(db, stakeholder, get_current_stakeholder_version(db, stakeholder.id))


def erase_stakeholder_endpoint(db: Session, stakeholder: Stakeholder, actor: User) -> None:
    """Hard-deletes a stakeholder and all data held about them, then commits."""
    erase_stakeholder(db, stakeholder, actor)
    db.commit()


# --- Represents Persona ------------------------------------------------------


def represents_to_out(db: Session, link, persona: Persona) -> RepresentedPersonaOut:
    """API shape of a link seen from the stakeholder side."""
    return RepresentedPersonaOut(
        link_id=link.id, id=persona.id, name=get_current_persona_version(db, persona.id).name,
        scope=persona.scope.value, unique_code=persona.unique_code, organization_id=persona.organization_id,
    )


def stakeholder_link_to_out(db: Session, link, stakeholder: Stakeholder) -> RepresentedPersonaOut:
    """API shape of a link seen from the persona side (the other end is a stakeholder)."""
    return RepresentedPersonaOut(
        link_id=link.id, id=stakeholder.id, name=get_current_stakeholder_version(db, stakeholder.id).name,
        scope=stakeholder.scope.value, unique_code=stakeholder.unique_code, organization_id=stakeholder.organization_id,
    )


def add_represents(
    db: Session, stakeholder: Stakeholder, persona: Persona, actor: User, *, organization_id: uuid.UUID
) -> RepresentedPersonaOut:
    """Links `stakeholder` to `persona`, audit-logs and commits (409 on a
    duplicate or an incompatible pair)."""
    link = apply_value_error_as_conflict(
        add_represents_link, db, stakeholder, persona, actor, organization_id=organization_id,
        project_id=stakeholder.project_id,
    )
    log_event(db, entity_type=STAKEHOLDER_ARTEFACT_TYPE, entity_id=stakeholder.id, action="represents_added",
              actor_id=actor.id, organization_id=stakeholder.organization_id, project_id=stakeholder.project_id,
              detail={"persona_id": str(persona.id)})
    db.commit()
    return represents_to_out(db, link, persona)


# --- Comments and files ------------------------------------------------------


def add_comment(db: Session, stakeholder: Stakeholder, user: User, body: str, **scope_ids) -> StakeholderCommentOut:
    """Adds and audit-logs a comment."""
    return att.add_comment(db, STAKEHOLDER_ATTACHMENTS, stakeholder, user, body, **scope_ids)


def list_comments(db: Session, stakeholder: Stakeholder, user: User) -> list[StakeholderCommentOut]:
    """Comments on a stakeholder, oldest first."""
    return att.list_comments(db, STAKEHOLDER_ATTACHMENTS, stakeholder, user)


def edit_comment(
    db: Session, stakeholder: Stakeholder, comment_id: uuid.UUID, user: User, body: str, **scope_ids
) -> StakeholderCommentOut:
    """Author-only edit; audit-logged."""
    return att.edit_comment(db, STAKEHOLDER_ATTACHMENTS, stakeholder, comment_id, user, body, **scope_ids)


def delete_comment(db: Session, stakeholder: Stakeholder, comment_id: uuid.UUID, user: User, **scope_ids) -> None:
    """Deletes a comment and its files (its author, or a person holding `manage` on the type); audit-logged."""
    att.delete_comment(db, STAKEHOLDER_ATTACHMENTS, stakeholder, comment_id, user, **scope_ids)


async def attach_to_comment(
    db: Session, stakeholder: Stakeholder, comment_id: uuid.UUID, user: User, file: UploadFile, *,
    organization_id: uuid.UUID, **scope_ids,
) -> FileAsset:
    """Author-only comment attachment."""
    return await att.attach_to_comment(
        db, STAKEHOLDER_ATTACHMENTS, stakeholder, comment_id, user, file, organization_id=organization_id, **scope_ids
    )


def remove_comment_attachment(
    db: Session, stakeholder: Stakeholder, comment_id: uuid.UUID, file_id: uuid.UUID, user: User, **scope_ids
) -> None:
    """Author-only removal of a comment attachment; audit-logged."""
    att.remove_comment_attachment(db, STAKEHOLDER_ATTACHMENTS, stakeholder, comment_id, file_id, user, **scope_ids)


async def attach_file(
    db: Session, stakeholder: Stakeholder, user: User, file: UploadFile, *, organization_id: uuid.UUID, **scope_ids
) -> FileAsset:
    """Uploads and links a file to a stakeholder (caller has checked manage)."""
    return await att.attach_file(
        db, STAKEHOLDER_ATTACHMENTS, stakeholder, user, file, organization_id=organization_id, **scope_ids
    )


def list_files(db: Session, stakeholder: Stakeholder) -> list[FileAsset]:
    """Files directly attached to a stakeholder."""
    return att.list_files(db, STAKEHOLDER_ATTACHMENTS, stakeholder)


def unlink_file(db: Session, stakeholder: Stakeholder, file_id: uuid.UUID, user: User, **scope_ids) -> None:
    """Unlinks and deletes a directly attached file (caller has checked manage)."""
    att.unlink_file(db, STAKEHOLDER_ATTACHMENTS, stakeholder, file_id, user, **scope_ids)

