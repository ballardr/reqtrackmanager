"""
Module: routers.orgs.handles

Member handles (`@vanbergj`): the organisation's handle settings and generation rule, a live preview of a rule,
regeneration for chosen people after a before-and-after preview, and a member's handle changed by the person or an
organisation administrator. The rules live in `services.handles` and `handle_rules`.

Access: settings, preview and regeneration are organisation administrators only; changing a handle is the person
themselves (unless the organisation turned self-service off) or an administrator. A personal access token may not
change handles (the person is acting as themselves).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import handle_rules
from app.database import get_db
from app.deps import refuse_personal_access_token
from app.models.enums import OrgRole
from app.models.organization import Organization, UserOrgRole
from app.models.user import User
from app.schemas.org import (
    HandleOut,
    HandlePreviewRowOut,
    HandleRegenerateRequest,
    HandleRegenerateResult,
    HandleRulePreviewRequest,
    HandleSet,
    HandleSettingsOut,
    HandleSettingsUpdate,
)
from app.services import handles
from app.services.audit import log_event
from app.services.rbac import get_effective_org_roles, require_org_role

router = APIRouter(tags=["organizations-handles"])


def _organization_or_404(db: Session, organization_id: UUID) -> Organization:
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return org


def _require_valid_rule(rule: str) -> None:
    """Raises 422 with the rule's problem, if it has one."""
    problem = handle_rules.rule_problem(rule)
    if problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)


def _settings_out(org: Organization) -> HandleSettingsOut:
    return HandleSettingsOut(
        enabled=org.handles_enabled, self_service=org.handles_self_service, rule=org.handle_rule, presets=list(handle_rules.RULE_PRESETS),
        reserved=sorted(handle_rules.RESERVED_HANDLES),
    )


def _rows_out(rows: list[handles.PreviewRow]) -> list[HandlePreviewRowOut]:
    return [
        HandlePreviewRowOut(
            user_id=r.user_id, display_name=r.display_name, current=r.current, proposed=r.proposed, manual=r.manual
        )
        for r in rows
    ]


@router.get("/{organization_id}/handles/settings", response_model=HandleSettingsOut)
def get_handle_settings(
    organization_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
) -> HandleSettingsOut:
    """The organisation's handle settings: whether handles are shown, and the generation rule."""
    return _settings_out(_organization_or_404(db, organization_id))


@router.put("/{organization_id}/handles/settings", response_model=HandleSettingsOut)
def update_handle_settings(
    organization_id: UUID,
    payload: HandleSettingsUpdate,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
) -> HandleSettingsOut:
    """Turns handles on or off and sets the rule for handles generated from now on.

    A rule change keeps every existing handle; regeneration is a separate, previewed step. Turning handles off hides
    and un-indexes them but keeps them, so turning them on again restores the same ones.
    """
    org = _organization_or_404(db, organization_id)
    rule = payload.rule.strip()
    _require_valid_rule(rule)
    changed = {
        "enabled": org.handles_enabled != payload.enabled, "self_service": org.handles_self_service != payload.self_service,
        "rule": org.handle_rule != rule,
    }
    org.handles_enabled = payload.enabled
    org.handles_self_service = payload.self_service
    org.handle_rule = rule
    if any(changed.values()):
        log_event(
            db, entity_type="organization", entity_id=organization_id, action="handle_settings_changed",
            actor_id=current_user.id, organization_id=organization_id,
            detail={"enabled": payload.enabled, "self_service": payload.self_service, "rule": rule},
        )
    db.commit()
    return _settings_out(org)


@router.post("/{organization_id}/handles/preview", response_model=list[HandlePreviewRowOut])
def preview_handle_rule(
    organization_id: UUID,
    payload: HandleRulePreviewRequest,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
) -> list[HandlePreviewRowOut]:
    """What a rule would give for an example name and a few members; nothing is saved."""
    _organization_or_404(db, organization_id)
    _require_valid_rule(payload.rule.strip())
    return _rows_out(handles.preview_rule(db, organization_id, payload.rule.strip()))


@router.post("/{organization_id}/handles/regenerate/preview", response_model=list[HandlePreviewRowOut])
def preview_regeneration(
    organization_id: UUID,
    payload: HandleRegenerateRequest,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
) -> list[HandlePreviewRowOut]:
    """The before and after of regenerating handles with the saved rule.

    With no `user_ids`, every member whose handle was not set manually; a manual handle changes only when its
    person is chosen. Only people whose handle would change are listed.
    """
    _organization_or_404(db, organization_id)
    return _rows_out(handles.regeneration_plan(db, organization_id, payload.user_ids))


@router.post(
    "/{organization_id}/handles/regenerate", response_model=HandleRegenerateResult,
    dependencies=[Depends(refuse_personal_access_token)],
)
def regenerate_handles(
    organization_id: UUID,
    payload: HandleRegenerateRequest,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
) -> HandleRegenerateResult:
    """Applies the regeneration that `regenerate/preview` lists; released handles are never given to anyone else."""
    _organization_or_404(db, organization_id)
    changed = handles.apply_regeneration(db, organization_id, payload.user_ids, actor_id=current_user.id)
    db.commit()
    return HandleRegenerateResult(changed=changed)


@router.put(
    "/{organization_id}/users/{user_id}/handle", response_model=HandleOut,
    dependencies=[Depends(refuse_personal_access_token)],
)
def set_member_handle(
    organization_id: UUID,
    user_id: UUID,
    payload: HandleSet,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
) -> HandleOut:
    """Changes a member's handle: the person's own (unless the organisation turned self-service off), or any member's
    for an organisation administrator.

    Raises:
        HTTPException: 403 for another person's handle without the administrator role, or for one's own when
            self-service is off; 404 for a non-member; 409 when the handle is or was held by someone else; 422 when it
            breaks the handle rules.
    """
    is_admin = OrgRole.ORG_ADMIN in get_effective_org_roles(db, current_user.id, organization_id)
    if user_id != current_user.id and not is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an organisation administrator can change another person's handle.")
    if user_id == current_user.id and not is_admin and not _organization_or_404(db, organization_id).handles_self_service:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your organisation does not let members change their own handle.")
    if not db.scalar(select(UserOrgRole.id).where(UserOrgRole.organization_id == organization_id, UserOrgRole.user_id == user_id).limit(1)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found.")
    row = handles.set_handle(db, organization_id, user_id, payload.handle, actor_id=current_user.id)
    db.commit()
    return HandleOut(handle=row.handle or "")
