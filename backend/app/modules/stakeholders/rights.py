"""
Module: modules.stakeholders.rights

What a person may do to a Persona, Stakeholder, Engagement or Need, for its page (`ModuleDefinition.record_rights`).

Responsibilities:
- `RECORD_RIGHTS`: the providers by record type.

Design decisions:
- Each right calls the check the routes enforce, so the page and the routes cannot disagree.
- A Persona or Stakeholder the organisation owns is also opened from a project. There its content is not editable
  (`edit` is not held), while whether the project shows it, its weight in the project and its relationships to the
  project's records are the project's own (`set_in_project`).

Dependencies: `_shared`, `_stakeholder_shared`, `_group_shared`, `_engagement_shared`, `_need_shared` (the checks),
`services.record_rights`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.seams import RecordRightsProvider
from app.modules.stakeholders import _engagement_shared, _group_shared, _need_shared, _shared, _stakeholder_shared
from app.modules.stakeholders.engagements import ENGAGEMENT_ARTEFACT_TYPE
from app.modules.stakeholders.enums import PersonaScope, StakeholderScope
from app.modules.stakeholders.models import Engagement, Persona, Stakeholder, StakeholderNeed
from app.modules.stakeholders.service import (
    NEED_ARTEFACT_TYPE,
    PERSONA_ARTEFACT_TYPE,
    STAKEHOLDER_ARTEFACT_TYPE,
)
from app.services.record_rights import is_allowed, names

EDIT, SET_IN_PROJECT, GROUPS, FINDINGS = "edit", "set_in_project", "groups", "findings"


def _persona(db: Session, user: User, project: Project, record_id: uuid.UUID) -> frozenset[str]:
    """Edit (content, files and every move) of the project's own persona, and what the project sets on any it shows."""
    persona = db.get(Persona, record_id)
    if persona is None:
        return frozenset()
    manages = is_allowed(
        _shared.require_persona_manage, db, user, PersonaScope.PROJECT, organization_id=project.organization_id, project_id=project.id,
    )
    return names(edit=manages and persona.project_id == project.id, set_in_project=manages)


def _organization_persona(db: Session, user: User, organization_id: uuid.UUID, record_id: uuid.UUID) -> frozenset[str]:
    """Edit (content, files and every move) of a persona of the organisation."""
    return names(edit=is_allowed(
        _shared.require_persona_manage, db, user, PersonaScope.ORGANIZATION, organization_id=organization_id, project_id=None,
    ))


def _stakeholder(db: Session, user: User, project: Project, record_id: uuid.UUID) -> frozenset[str]:
    """Edit (content, files, personas, erasure and every move) of the project's own stakeholder, what the project sets on any
    it shows, and its membership of the project's groups."""
    stakeholder = db.get(Stakeholder, record_id)
    if stakeholder is None:
        return frozenset()
    manages = is_allowed(
        _stakeholder_shared.require_stakeholder_manage, db, user, StakeholderScope.PROJECT,
        organization_id=project.organization_id, project_id=project.id,
    )
    tier = _group_shared.GroupContext(organization_id=project.organization_id, project=project)
    return names(
        edit=manages and stakeholder.project_id == project.id, set_in_project=manages,
        groups=is_allowed(_group_shared.require_group_manage, db, user, tier),
    )


def _organization_stakeholder(db: Session, user: User, organization_id: uuid.UUID, record_id: uuid.UUID) -> frozenset[str]:
    """Edit (content, files, erasure and every move) of a stakeholder of the organisation, and its membership of groups."""
    tier = _group_shared.GroupContext(organization_id=organization_id)
    return names(
        edit=is_allowed(
            _stakeholder_shared.require_stakeholder_manage, db, user, StakeholderScope.ORGANIZATION,
            organization_id=organization_id, project_id=None,
        ),
        groups=is_allowed(_group_shared.require_group_manage, db, user, tier),
    )


def _engagement(db: Session, user: User, project: Project, record_id: uuid.UUID) -> frozenset[str]:
    """Edit (content, people, outcomes, prompts and files), and change its research findings."""
    engagement = db.get(Engagement, record_id)
    if engagement is None or engagement.project_id != project.id:
        return frozenset()
    return names(
        edit=is_allowed(_engagement_shared.require_engagement_manage, db, user, project),
        findings=is_allowed(_engagement_shared.require_finding_manage, db, user, project),
    )


def _need(db: Session, user: User, project: Project, record_id: uuid.UUID) -> frozenset[str]:
    """Edit (content, holders, requirements, files and every move)."""
    need = db.get(StakeholderNeed, record_id)
    if need is None or need.project_id != project.id:
        return frozenset()
    return names(edit=is_allowed(_need_shared.require_need_manage, db, user, project))


RECORD_RIGHTS = {
    PERSONA_ARTEFACT_TYPE: RecordRightsProvider(frozenset({EDIT, SET_IN_PROJECT}), _persona, _organization_persona),
    STAKEHOLDER_ARTEFACT_TYPE: RecordRightsProvider(
        frozenset({EDIT, SET_IN_PROJECT, GROUPS}), _stakeholder, _organization_stakeholder,
    ),
    ENGAGEMENT_ARTEFACT_TYPE: RecordRightsProvider(frozenset({EDIT, FINDINGS}), _engagement),
    NEED_ARTEFACT_TYPE: RecordRightsProvider(frozenset({EDIT}), _need),
}
