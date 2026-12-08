"""
Module: modules.workflow_capture.settings_routes

The endpoints for the module's settings, on both routers: whether workflows need approval, what diagrams a workflow
needs before it may be submitted or activated and whether changes made during a review are guarded.

RBAC: any project member reads a project's setting and any organisation member the default, behind the module's gates.
Changing a project's choice needs the right to manage the project's settings; changing the organisation's default or its
lock needs an organisation administrator. The organisation's default is also the setting of its own workflows and the
default of every project, so it needs the module only, not the organisation-level workflows sub-component.

Dependencies: `approval`, `settings`, core `services.rbac`.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import OrgRole
from app.models.project import Project
from app.models.user import User
from app.modules.workflow_capture import approval, settings
from app.modules.workflow_capture._shared import RecordOwner, organization_owner, project_owner
from app.modules.workflow_capture.constants import WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY
from app.modules.workflow_capture.enums import ContentRule
from app.modules.workflow_capture.schemas import (
    OrgApprovalSettingsOut,
    OrgApprovalSettingsUpdate,
    OrgContentSettingsOut,
    OrgContentSettingsUpdate,
    OrgReviewSettingsOut,
    OrgReviewSettingsUpdate,
    ProjectApprovalSettingsOut,
    ProjectApprovalSettingsUpdate,
    ProjectContentSettingsOut,
    ProjectContentSettingsUpdate,
    ProjectReviewSettingsOut,
    ProjectReviewSettingsUpdate,
)
from app.services.rbac import (
    require_org_module_enabled,
    require_org_role,
    require_project_manage,
    require_project_subcomponent_enabled,
)

_PATH = "/approval-settings"
_CONTENT_PATH = "/content-settings"
_REVIEW_PATH = "/review-settings"
_project_member = require_project_subcomponent_enabled(WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY)
_org_member = require_org_module_enabled(WORKFLOW_CAPTURE_MODULE_KEY)


def _project_out(db: Session, owner: RecordOwner) -> ProjectApprovalSettingsOut:
    resolved = approval.resolve(db, owner)
    return ProjectApprovalSettingsOut(
        approval_required=resolved.required, source=resolved.source, own_approval_required=resolved.own,
        organization_default=resolved.organization_default, locked=resolved.locked,
    )


def _org_out(db: Session, owner: RecordOwner) -> OrgApprovalSettingsOut:
    resolved = approval.resolve(db, owner)
    return OrgApprovalSettingsOut(approval_required=resolved.organization_default, locked=resolved.locked)


def _rule(value: str | None) -> ContentRule:
    return ContentRule(value) if value else ContentRule.OPTIONAL


def _project_content(db: Session, owner: RecordOwner) -> ProjectContentSettingsOut:
    resolved = settings.resolve(db, owner, settings.CONTENT_RULE)
    return ProjectContentSettingsOut(
        content_rule=_rule(resolved.value), source=resolved.source,
        own_content_rule=ContentRule(resolved.own) if resolved.own else None,
        organization_default=_rule(resolved.organization_value), locked=resolved.locked,
    )


def _org_content(db: Session, owner: RecordOwner) -> OrgContentSettingsOut:
    resolved = settings.resolve(db, owner, settings.CONTENT_RULE)
    return OrgContentSettingsOut(content_rule=_rule(resolved.value), locked=resolved.locked)


def _project_review(db: Session, owner: RecordOwner) -> ProjectReviewSettingsOut:
    resolved = settings.resolve(db, owner, settings.REVIEW_GUARD)
    return ProjectReviewSettingsOut(
        review_guard=resolved.value == "true", source=resolved.source,
        own_review_guard=None if resolved.own is None else resolved.own == "true",
        organization_default=resolved.organization_value == "true", locked=resolved.locked,
    )


def _org_review(db: Session, owner: RecordOwner) -> OrgReviewSettingsOut:
    resolved = settings.resolve(db, owner, settings.REVIEW_GUARD)
    return OrgReviewSettingsOut(review_guard=resolved.value == "true", locked=resolved.locked)


def add_project_settings_routes(router: APIRouter) -> None:
    """Adds the project's settings."""

    @router.get(_CONTENT_PATH, response_model=ProjectContentSettingsOut)
    def get_project_content_settings(
        project_id: uuid.UUID, _: User = Depends(_project_member), db: Session = Depends(get_db),
    ):
        """What diagrams the project's workflows need before they may be activated, and where that comes from."""
        return _project_content(db, project_owner(db, project_id))

    @router.put(_CONTENT_PATH, response_model=ProjectContentSettingsOut)
    def update_project_content_settings(
        project_id: uuid.UUID, payload: ProjectContentSettingsUpdate, current_user: User = Depends(_project_member),
        project: Project = Depends(require_project_manage), db: Session = Depends(get_db),
    ):
        """Sets the project's own choice, or clears it (null) so the project inherits. 409 while the organisation's
        default is locked."""
        value = None if payload.content_rule is None else payload.content_rule.value
        settings.set_project(db, project, settings.CONTENT_RULE, value, actor_id=current_user.id)
        db.commit()
        return _project_content(db, project_owner(db, project_id))

    @router.get(_REVIEW_PATH, response_model=ProjectReviewSettingsOut)
    def get_project_review_settings(
        project_id: uuid.UUID, _: User = Depends(_project_member), db: Session = Depends(get_db),
    ):
        """Whether changes made during a review are guarded in the project, and where that comes from."""
        return _project_review(db, project_owner(db, project_id))

    @router.put(_REVIEW_PATH, response_model=ProjectReviewSettingsOut)
    def update_project_review_settings(
        project_id: uuid.UUID, payload: ProjectReviewSettingsUpdate, current_user: User = Depends(_project_member),
        project: Project = Depends(require_project_manage), db: Session = Depends(get_db),
    ):
        """Sets the project's own choice, or clears it (null) so the project inherits; child projects with no choice of
        their own follow it. 409 while the organisation's default is locked."""
        value = None if payload.review_guard is None else str(payload.review_guard).lower()
        settings.set_project(db, project, settings.REVIEW_GUARD, value, actor_id=current_user.id)
        db.commit()
        return _project_review(db, project_owner(db, project_id))

    @router.get(_PATH, response_model=ProjectApprovalSettingsOut)
    def get_project_approval_settings(
        project_id: uuid.UUID, _: User = Depends(_project_member), db: Session = Depends(get_db),
    ):
        """Whether the project's workflows need approval, and where that comes from."""
        return _project_out(db, project_owner(db, project_id))

    @router.put(_PATH, response_model=ProjectApprovalSettingsOut)
    def update_project_approval_settings(
        project_id: uuid.UUID, payload: ProjectApprovalSettingsUpdate, current_user: User = Depends(_project_member),
        project: Project = Depends(require_project_manage), db: Session = Depends(get_db),
    ):
        """Sets the project's own choice, or clears it (null) so the project inherits. 409 while the organisation's
        default is locked."""
        approval.set_project_choice(db, project, payload.approval_required, actor_id=current_user.id)
        db.commit()
        return _project_out(db, project_owner(db, project_id))


def add_organization_settings_routes(router: APIRouter) -> None:
    """Adds the organisation's defaults."""

    @router.get(_CONTENT_PATH, response_model=OrgContentSettingsOut)
    def get_org_content_settings(
        organization_id: uuid.UUID, _: User = Depends(_org_member), db: Session = Depends(get_db),
    ):
        """The organisation's diagram rule and whether projects are bound by it."""
        return _org_content(db, organization_owner(db, organization_id))

    @router.put(_CONTENT_PATH, response_model=OrgContentSettingsOut)
    def update_org_content_settings(
        organization_id: uuid.UUID, payload: OrgContentSettingsUpdate, _: User = Depends(_org_member),
        current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)), db: Session = Depends(get_db),
    ):
        """Sets the organisation's diagram rule and its lock. Needs an organisation administrator."""
        owner = organization_owner(db, organization_id)
        assert owner.organization is not None
        settings.set_organization(
            db, owner.organization, settings.CONTENT_RULE, payload.content_rule.value, locked=payload.locked,
            actor_id=current_user.id,
        )
        db.commit()
        return _org_content(db, owner)

    @router.get(_REVIEW_PATH, response_model=OrgReviewSettingsOut)
    def get_org_review_settings(
        organization_id: uuid.UUID, _: User = Depends(_org_member), db: Session = Depends(get_db),
    ):
        """Whether the organisation guards reviews by default and whether projects are bound by it."""
        return _org_review(db, organization_owner(db, organization_id))

    @router.put(_REVIEW_PATH, response_model=OrgReviewSettingsOut)
    def update_org_review_settings(
        organization_id: uuid.UUID, payload: OrgReviewSettingsUpdate, _: User = Depends(_org_member),
        current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)), db: Session = Depends(get_db),
    ):
        """Sets the organisation's review guard and its lock. Needs an organisation administrator."""
        owner = organization_owner(db, organization_id)
        assert owner.organization is not None
        settings.set_organization(
            db, owner.organization, settings.REVIEW_GUARD, str(payload.review_guard).lower(), locked=payload.locked,
            actor_id=current_user.id,
        )
        db.commit()
        return _org_review(db, owner)

    @router.get(_PATH, response_model=OrgApprovalSettingsOut)
    def get_org_approval_settings(
        organization_id: uuid.UUID, _: User = Depends(_org_member), db: Session = Depends(get_db),
    ):
        """The organisation's default and whether projects are bound by it."""
        return _org_out(db, organization_owner(db, organization_id))

    @router.put(_PATH, response_model=OrgApprovalSettingsOut)
    def update_org_approval_settings(
        organization_id: uuid.UUID, payload: OrgApprovalSettingsUpdate, _: User = Depends(_org_member),
        current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)), db: Session = Depends(get_db),
    ):
        """Sets the organisation's default and its lock. Needs an organisation administrator."""
        owner = organization_owner(db, organization_id)
        assert owner.organization is not None
        approval.set_organization_default(
            db, owner.organization, required=payload.approval_required, locked=payload.locked, actor_id=current_user.id,
        )
        db.commit()
        return _org_out(db, owner)
