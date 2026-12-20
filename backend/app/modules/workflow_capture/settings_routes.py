"""
Module: modules.workflow_capture.settings_routes

The endpoints for the module's settings, on both routers: what steps a workflow needs before it
may be submitted or approved, whether it needs a type, whether changes made during a review are guarded and which step
types the type chooser lists first.

RBAC: any project member reads a project's setting and any organisation member the default, behind the module's gates.
Changing a project's choice needs the right to manage the project's settings; changing the organisation's default or its
lock needs an organisation administrator. The organisation's default is also the setting of its own workflows and the
default of every project, so it needs the module only, not the organisation-level workflows sub-component.

Dependencies: `settings`, core `services.rbac`.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import OrgRole
from app.models.project import Project
from app.models.user import User
from app.modules.workflow_capture import settings
from app.modules.workflow_capture._shared import RecordOwner, organization_owner, project_owner
from app.modules.workflow_capture.constants import WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY
from app.modules.workflow_capture.enums import DEFAULT_COMMON_STEP_TYPES, ContentRule, StepType, TypeRule
from app.modules.workflow_capture.schemas import (
    OrgContentSettingsOut,
    OrgContentSettingsUpdate,
    OrgReviewSettingsOut,
    OrgReviewSettingsUpdate,
    OrgStepTypeSettingsOut,
    OrgStepTypeSettingsUpdate,
    OrgTypeSettingsOut,
    OrgTypeSettingsUpdate,
    ProjectContentSettingsOut,
    ProjectContentSettingsUpdate,
    ProjectReviewSettingsOut,
    ProjectReviewSettingsUpdate,
    ProjectStepTypeSettingsOut,
    ProjectStepTypeSettingsUpdate,
    ProjectTypeSettingsOut,
    ProjectTypeSettingsUpdate,
)
from app.services import configuration_enforcement
from app.services.rbac import (
    require_org_module_enabled,
    require_org_role,
    require_project_manage,
    require_project_subcomponent_enabled,
)

_CONTENT_PATH = "/content-settings"
_REVIEW_PATH = "/review-settings"
_TYPE_PATH = "/type-settings"
_STEP_TYPE_PATH = "/step-type-settings"
_project_member = require_project_subcomponent_enabled(WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY)
_org_member = require_org_module_enabled(WORKFLOW_CAPTURE_MODULE_KEY)


def _rule(value: str | None) -> ContentRule:
    return ContentRule(value) if value else ContentRule.OPTIONAL


def _project_content(db: Session, owner: RecordOwner) -> ProjectContentSettingsOut:
    resolved = settings.resolve(db, owner, settings.CONTENT_RULE)
    return ProjectContentSettingsOut(
        content_rule=_rule(resolved.value), source=resolved.source,
        own_content_rule=ContentRule(resolved.own) if resolved.own else None,
        organization_default=_rule(resolved.organization_value), locked=resolved.locked,
    )


def _type_rule(value: str | None) -> TypeRule:
    return TypeRule(value) if value else TypeRule.OPTIONAL


def _project_type(db: Session, owner: RecordOwner) -> ProjectTypeSettingsOut:
    resolved = settings.resolve(db, owner, settings.TYPE_RULE)
    return ProjectTypeSettingsOut(
        type_rule=_type_rule(resolved.value), source=resolved.source,
        own_type_rule=TypeRule(resolved.own) if resolved.own else None,
        organization_default=_type_rule(resolved.organization_value), locked=resolved.locked,
    )


def _org_type(db: Session, owner: RecordOwner) -> OrgTypeSettingsOut:
    resolved = settings.resolve(db, owner, settings.TYPE_RULE)
    return OrgTypeSettingsOut(type_rule=_type_rule(resolved.value), locked=resolved.locked)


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


def _step_types(value: str | None) -> list[StepType]:
    """The step types a stored common-types value names; the built-in list when nobody has chosen."""
    return [StepType(member) for member in (settings.split(value) or DEFAULT_COMMON_STEP_TYPES)]


def _project_step_types(db: Session, owner: RecordOwner) -> ProjectStepTypeSettingsOut:
    resolved = settings.resolve(db, owner, settings.COMMON_STEP_TYPES)
    return ProjectStepTypeSettingsOut(
        common_step_types=_step_types(resolved.value), source=resolved.source,
        own_common_step_types=_step_types(resolved.own) if resolved.own else None,
        organization_default=_step_types(resolved.organization_value), locked=resolved.locked,
    )


def _org_step_types(db: Session, owner: RecordOwner) -> OrgStepTypeSettingsOut:
    resolved = settings.resolve(db, owner, settings.COMMON_STEP_TYPES)
    return OrgStepTypeSettingsOut(common_step_types=_step_types(resolved.value), locked=resolved.locked)


def add_project_settings_routes(router: APIRouter) -> None:
    """Adds the project's settings."""

    @router.get(_CONTENT_PATH, response_model=ProjectContentSettingsOut)
    def get_project_content_settings(
        project_id: uuid.UUID, _: User = Depends(_project_member), db: Session = Depends(get_db),
    ):
        """What steps the project's workflows need before they may be approved, and where that comes from."""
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
        configuration_enforcement.require_locked_values_held(db, project, "workflow_capture:content_rule")
        db.commit()
        return _project_content(db, project_owner(db, project_id))

    @router.get(_TYPE_PATH, response_model=ProjectTypeSettingsOut)
    def get_project_type_settings(
        project_id: uuid.UUID, _: User = Depends(_project_member), db: Session = Depends(get_db),
    ):
        """Whether the project's workflows need a type, and where that comes from."""
        return _project_type(db, project_owner(db, project_id))

    @router.put(_TYPE_PATH, response_model=ProjectTypeSettingsOut)
    def update_project_type_settings(
        project_id: uuid.UUID, payload: ProjectTypeSettingsUpdate, current_user: User = Depends(_project_member),
        project: Project = Depends(require_project_manage), db: Session = Depends(get_db),
    ):
        """Sets the project's own choice, or clears it (null) so the project inherits. 409 while the organisation's
        default is locked."""
        value = None if payload.type_rule is None else payload.type_rule.value
        settings.set_project(db, project, settings.TYPE_RULE, value, actor_id=current_user.id)
        configuration_enforcement.require_locked_values_held(db, project, "workflow_capture:type_rule")
        db.commit()
        return _project_type(db, project_owner(db, project_id))

    @router.get(_STEP_TYPE_PATH, response_model=ProjectStepTypeSettingsOut)
    def get_project_step_type_settings(
        project_id: uuid.UUID, _: User = Depends(_project_member), db: Session = Depends(get_db),
    ):
        """The step types the type chooser lists first in the project, and where that comes from."""
        return _project_step_types(db, project_owner(db, project_id))

    @router.put(_STEP_TYPE_PATH, response_model=ProjectStepTypeSettingsOut)
    def update_project_step_type_settings(
        project_id: uuid.UUID, payload: ProjectStepTypeSettingsUpdate, current_user: User = Depends(_project_member),
        project: Project = Depends(require_project_manage), db: Session = Depends(get_db),
    ):
        """Sets the project's own list of common step types, or clears it (null) so the project inherits. 409 while the
        organisation's default is locked."""
        value = None if payload.common_step_types is None else settings.joined(
            settings.COMMON_STEP_TYPES, [kind.value for kind in payload.common_step_types],
        )
        settings.set_project(db, project, settings.COMMON_STEP_TYPES, value, actor_id=current_user.id)
        configuration_enforcement.require_locked_values_held(db, project, "workflow_capture:common_step_types")
        db.commit()
        return _project_step_types(db, project_owner(db, project_id))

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
        configuration_enforcement.require_locked_values_held(db, project, "workflow_capture:review_guard")
        db.commit()
        return _project_review(db, project_owner(db, project_id))


def add_organization_settings_routes(router: APIRouter) -> None:
    """Adds the organisation's defaults."""

    @router.get(_CONTENT_PATH, response_model=OrgContentSettingsOut)
    def get_org_content_settings(
        organization_id: uuid.UUID, _: User = Depends(_org_member), db: Session = Depends(get_db),
    ):
        """The organisation's content rule and whether projects are bound by it."""
        return _org_content(db, organization_owner(db, organization_id))

    @router.put(_CONTENT_PATH, response_model=OrgContentSettingsOut)
    def update_org_content_settings(
        organization_id: uuid.UUID, payload: OrgContentSettingsUpdate, _: User = Depends(_org_member),
        current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)), db: Session = Depends(get_db),
    ):
        """Sets the organisation's content rule and its lock. Needs an organisation administrator."""
        owner = organization_owner(db, organization_id)
        assert owner.organization is not None
        settings.set_organization(
            db, owner.organization, settings.CONTENT_RULE, payload.content_rule.value, locked=payload.locked,
            actor_id=current_user.id,
        )
        db.commit()
        return _org_content(db, owner)

    @router.get(_TYPE_PATH, response_model=OrgTypeSettingsOut)
    def get_org_type_settings(
        organization_id: uuid.UUID, _: User = Depends(_org_member), db: Session = Depends(get_db),
    ):
        """The organisation's type rule and whether projects are bound by it."""
        return _org_type(db, organization_owner(db, organization_id))

    @router.put(_TYPE_PATH, response_model=OrgTypeSettingsOut)
    def update_org_type_settings(
        organization_id: uuid.UUID, payload: OrgTypeSettingsUpdate, _: User = Depends(_org_member),
        current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)), db: Session = Depends(get_db),
    ):
        """Sets the organisation's type rule and its lock. Needs an organisation administrator."""
        owner = organization_owner(db, organization_id)
        assert owner.organization is not None
        settings.set_organization(
            db, owner.organization, settings.TYPE_RULE, payload.type_rule.value, locked=payload.locked,
            actor_id=current_user.id,
        )
        db.commit()
        return _org_type(db, owner)

    @router.get(_STEP_TYPE_PATH, response_model=OrgStepTypeSettingsOut)
    def get_org_step_type_settings(
        organization_id: uuid.UUID, _: User = Depends(_org_member), db: Session = Depends(get_db),
    ):
        """The organisation's list of common step types and whether projects are bound by it."""
        return _org_step_types(db, organization_owner(db, organization_id))

    @router.put(_STEP_TYPE_PATH, response_model=OrgStepTypeSettingsOut)
    def update_org_step_type_settings(
        organization_id: uuid.UUID, payload: OrgStepTypeSettingsUpdate, _: User = Depends(_org_member),
        current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)), db: Session = Depends(get_db),
    ):
        """Sets the organisation's list of common step types and its lock. Needs an organisation administrator."""
        owner = organization_owner(db, organization_id)
        assert owner.organization is not None
        settings.set_organization(
            db, owner.organization, settings.COMMON_STEP_TYPES,
            settings.joined(settings.COMMON_STEP_TYPES, [kind.value for kind in payload.common_step_types]),
            locked=payload.locked, actor_id=current_user.id,
        )
        db.commit()
        return _org_step_types(db, owner)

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
