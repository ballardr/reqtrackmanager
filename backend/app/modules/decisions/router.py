"""
Module: modules.decisions.router

Org-scoped API: CRUD for `DecisionTemplateDefinition` (org-managed ADR template
packs) and the organisation's Decision type and comparison type lists (`/decision-types`, `/comparison-types`, through
the shared registrar), and its comparison settings (`/comparison-settings`), mounted at
`/api/v1/orgs/{organization_id}/modules/decisions`.
Reads need the part of the module the list belongs to (Decisions or Options comparisons) to be on; mutations need
`OrgRole.ORG_ADMIN` (the module declares no org-scoped role). A template has no
FK from `Decision`, so deletion is a plain delete and an organisation may have
none.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import OrgRole
from app.models.organization import Organization
from app.models.user import User
from app.modules.decisions.comparisons import service as comparison_service
from app.modules.decisions.comparisons.schemas import TYPE_SCHEMAS, ComparisonSettingsUpdate, OrgComparisonSettingsOut
from app.modules.decisions.comparisons.service import COMPARISON_TYPES
from app.modules.decisions.models import DecisionTemplateDefinition
from app.modules.decisions.schemas import DecisionTemplateCreate, DecisionTemplateOut, DecisionTemplateUpdate
from app.modules.decisions.service import COMPARISON_SUBCOMPONENT_KEY, DECISION_SUBCOMPONENT_KEY, DECISION_TYPES, DECISIONS_MODULE_KEY
from app.services import configuration_enforcement
from app.services.audit import log_event
from app.services.rbac import get_effective_org_roles, is_org_admin, require_org_subcomponent_enabled
from app.services.vocabulary_endpoints import register_org_vocabulary

router = APIRouter(prefix="/api/v1/orgs/{organization_id}/modules/decisions", tags=["decisions"])

_require_view = require_org_subcomponent_enabled(DECISIONS_MODULE_KEY, DECISION_SUBCOMPONENT_KEY)
_require_comparison_view = require_org_subcomponent_enabled(DECISIONS_MODULE_KEY, COMPARISON_SUBCOMPONENT_KEY)


def _require_type_admin(db: Session, current_user: User, organization_id: UUID) -> None:
    """Gate for changing the organisation's Decision or comparison types (a type name scopes approval rights and Traceability rules).

    Raises:
        HTTPException: 403 unless the caller is an organisation administrator.
    """
    if not is_org_admin(db, current_user.id, organization_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an organisation admin may change the types.")


def _require_template_manage(db: Session, current_user: User, organization_id: UUID) -> None:
    if OrgRole.ORG_ADMIN not in get_effective_org_roles(db, current_user.id, organization_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an organisation admin may manage Decision templates.")


def _get_template_in_org(db: Session, organization_id: UUID, template_id: UUID) -> DecisionTemplateDefinition:
    template = db.get(DecisionTemplateDefinition, template_id)
    if template is None or template.organization_id != organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Decision Template not found.")
    return template


@router.get("/templates", response_model=list[DecisionTemplateOut])
def list_decision_templates(
    organization_id: UUID, current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    return db.scalars(
        select(DecisionTemplateDefinition)
        .where(DecisionTemplateDefinition.organization_id == organization_id)
        .order_by(DecisionTemplateDefinition.sort_order, DecisionTemplateDefinition.id)
    ).all()


@router.post("/templates", response_model=DecisionTemplateOut, status_code=status.HTTP_201_CREATED)
def create_decision_template(
    organization_id: UUID, payload: DecisionTemplateCreate,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    _require_template_manage(db, current_user, organization_id)
    existing = db.scalar(
        select(DecisionTemplateDefinition.id).where(
            DecisionTemplateDefinition.organization_id == organization_id,
            DecisionTemplateDefinition.name == payload.name,
        )
    )
    if existing is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A Decision Template with this name already exists.")
    count = len(
        db.scalars(
            select(DecisionTemplateDefinition.id).where(DecisionTemplateDefinition.organization_id == organization_id)
        ).all()
    )
    template = DecisionTemplateDefinition(
        organization_id=organization_id, name=payload.name, description=payload.description,
        context_prompt=payload.context_prompt, options_considered_prompt=payload.options_considered_prompt,
        chosen_option_prompt=payload.chosen_option_prompt, rationale_prompt=payload.rationale_prompt,
        consequences_prompt=payload.consequences_prompt, assumptions_prompt=payload.assumptions_prompt,
        constraints_prompt=payload.constraints_prompt, sort_order=count,
    )
    db.add(template)
    db.flush()
    log_event(db, entity_type="decision_template_definition", entity_id=template.id, action="created",
              actor_id=current_user.id, organization_id=organization_id, detail={"name": template.name})
    db.commit()
    db.refresh(template)
    return template


@router.patch("/templates/{template_id}", response_model=DecisionTemplateOut)
def update_decision_template(
    organization_id: UUID, template_id: UUID, payload: DecisionTemplateUpdate,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    _require_template_manage(db, current_user, organization_id)
    template = _get_template_in_org(db, organization_id, template_id)
    existing = db.scalar(
        select(DecisionTemplateDefinition.id).where(
            DecisionTemplateDefinition.organization_id == organization_id,
            DecisionTemplateDefinition.name == payload.name,
            DecisionTemplateDefinition.id != template_id,
        )
    )
    if existing is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A Decision Template with this name already exists.")
    template.name = payload.name
    template.description = payload.description
    template.context_prompt = payload.context_prompt
    template.options_considered_prompt = payload.options_considered_prompt
    template.chosen_option_prompt = payload.chosen_option_prompt
    template.rationale_prompt = payload.rationale_prompt
    template.consequences_prompt = payload.consequences_prompt
    template.assumptions_prompt = payload.assumptions_prompt
    template.constraints_prompt = payload.constraints_prompt
    log_event(db, entity_type="decision_template_definition", entity_id=template.id, action="updated",
              actor_id=current_user.id, organization_id=organization_id)
    db.commit()
    db.refresh(template)
    return template


@router.delete("/templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_decision_template(
    organization_id: UUID, template_id: UUID,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """A plain delete — no reassignment machinery needed (see this module's
    own docstring)."""
    _require_template_manage(db, current_user, organization_id)
    template = _get_template_in_org(db, organization_id, template_id)
    log_event(db, entity_type="decision_template_definition", entity_id=template.id, action="deleted",
              actor_id=current_user.id, organization_id=organization_id, detail={"name": template.name})
    db.delete(template)
    db.commit()


register_org_vocabulary(
    router, path="/decision-types", vocabulary=DECISION_TYPES, entity_type="decision_type_definition",
    view_dependency=_require_view, require_admin=_require_type_admin,
)
register_org_vocabulary(
    router, path="/comparison-types", vocabulary=COMPARISON_TYPES, entity_type="comparison_type_definition",
    view_dependency=_require_comparison_view, require_admin=_require_type_admin, schemas=TYPE_SCHEMAS,
)


# --- comparison settings ----------------------------------------------------------------------------------------------


def _comparison_settings_out(db: Session, organization: Organization) -> OrgComparisonSettingsOut:
    own = comparison_service.own_settings(db, organization)
    in_effect = {name: default if own[name] is None else own[name] for name, default in comparison_service.SETTING_DEFAULTS.items()}
    return OrgComparisonSettingsOut(**in_effect, **{f"own_{name}": value for name, value in own.items()})


@router.get("/comparison-settings", response_model=OrgComparisonSettingsOut)
def get_comparison_settings(organization_id: UUID, _: User = Depends(_require_comparison_view), db: Session = Depends(get_db)):
    """What applies to the comparisons of projects that have chosen nothing themselves."""
    return _comparison_settings_out(db, db.get_one(Organization, organization_id))


@router.put("/comparison-settings", response_model=OrgComparisonSettingsOut)
def update_comparison_settings(
    organization_id: UUID, payload: ComparisonSettingsUpdate, current_user: User = Depends(_require_comparison_view),
    db: Session = Depends(get_db),
):
    """Sets the organisation's choices, which reach every project with no choice of its own or of an ancestor. Null returns a
    setting to its default; a setting left out is kept. Organisation administrators only."""
    if not is_org_admin(db, current_user.id, organization_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an organisation admin may change the comparison settings.")
    organization = db.get_one(Organization, organization_id)
    comparison_service.set_settings(db, organization, payload.choices(), actor_id=current_user.id)
    configuration_enforcement.sync_organization(db, organization_id, actor=current_user)
    db.commit()
    return _comparison_settings_out(db, organization)
