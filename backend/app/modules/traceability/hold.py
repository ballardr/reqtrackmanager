"""
Module: modules.traceability.hold

Keeps this module switched on in each project an Enforced governance profile applies to (every part), and in each
project the organisation does not allow to define a kind of policy (the part of that kind)
(`ModuleDefinition.hold_provider`).

Responsibilities:
- `project_hold`: one project's hold, for the registry's state resolution.
- `organization_holds`: every held project of an organisation, for the warnings shown before the module is switched off.

Design decisions:
- The control of project policy keeps only the parts of the kinds refused, so that switching a part off in a project
  cannot lift a refusal; with a profile applying too, the hold names both and covers every part.
- Under a profile every part is kept on, whatever the profile holds policy for, so adding policy of a new kind to an applying profile
  never meets a part the project has switched off.
- A hold is not asked of an organisation with no Enforced profile and no refusal beyond two existence checks, because the question is
  put for every project that has the module off.
- A project's Enforced profile holds the module on in the projects it reaches, as an organisation's does, and is named
  with its owner.
- Which profiles apply is `profile_resolution`'s decision (mode, targets, exemptions) and which kinds are refused
  `definition_control`'s; this file never asks whether the
  module is enabled, which would recurse into the resolution that is asking.

Dependencies: `modules.traceability.models`, `profile_resolution`, `definition_control`, `modules.registry`, `modules.seams`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules import registry
from app.modules.registry import scoped_memo
from app.modules.seams import ModuleHold, ModuleHoldProvider
from app.modules.traceability import definition_control, profile_resolution
from app.modules.traceability._shared import TRACEABILITY_MODULE_KEY
from app.modules.traceability.enums import ProfileMode, ProfileOutcome
from app.modules.traceability.models import GovernanceProfile
from app.services.rbac import _project_organization_id

#: What the hold of the control of project policy is called, alone or beside profiles.
CONTROL_SOURCE = "Project policy control"
CONTROL_SOURCE_LABEL = "organisation setting"


@scoped_memo
def _organization_has_enforced_profile(db: Session, organization_id: uuid.UUID) -> bool:
    """Whether the organisation has any Enforced profile at all."""
    return db.scalar(
        select(GovernanceProfile.id).where(
            GovernanceProfile.organization_id == organization_id, GovernanceProfile.mode == ProfileMode.ENFORCED.value,
        ).limit(1)
    ) is not None


def _hold(names: Iterable[str], control_parts: frozenset[str]) -> ModuleHold | None:
    """The hold of the named Enforced profiles and of the control of project policy, or `None` when neither holds.

    Args:
        names: The Enforced profiles that apply.
        control_parts: The parts of the kinds of policy the project is not allowed to define.
    """
    profiles = sorted(names, key=str.casefold)
    if not profiles and not control_parts:
        return None
    definition = registry.get_module(TRACEABILITY_MODULE_KEY)
    parts = frozenset(sub.key for sub in definition.sub_components) if definition is not None else frozenset()
    if not control_parts:
        return ModuleHold(tuple(profiles), parts)
    return ModuleHold(
        (*profiles, CONTROL_SOURCE), parts if profiles else control_parts, source_label=CONTROL_SOURCE_LABEL,
    )


def project_hold(db: Session, project_id: uuid.UUID) -> ModuleHold | None:
    """`ModuleHoldProvider.for_project`: the Enforced profiles that apply to the project, and the control of project
    policy where it refuses the project a kind."""
    organization_id = _project_organization_id(db, project_id)
    if organization_id is None:
        return None
    names = [
        applied.name for applied in profile_resolution.applicable_profiles(db, project_id)
        if applied.outcome is ProfileOutcome.ENFORCED
    ] if _organization_has_enforced_profile(db, organization_id) else []
    return _hold(names, definition_control.held_parts(db, project_id))


def organization_holds(db: Session, organization_id: uuid.UUID) -> dict[uuid.UUID, ModuleHold]:
    """`ModuleHoldProvider.for_organization`: every held project of the organisation, from one read of the profiles, the
    control and the project tree."""
    controlled = definition_control.organization_held_parts(db, organization_id)
    names: dict[uuid.UUID, list[str]] = {}
    if _organization_has_enforced_profile(db, organization_id):
        rows = profile_resolution.rows_for_all_profiles(db, organization_id)
        projects, ancestors = profile_resolution.ancestors_by_project(db, organization_id)
        blocked = profile_resolution.blocked_owners_by_project(db, organization_id)
        enforced = [p for p in rows.profiles if p.mode == ProfileMode.ENFORCED.value]
        owner_names = profile_resolution.project_names(db, {p.project_id for p in enforced if p.project_id is not None})
        for project_id in projects:
            names[project_id] = [
                profile_resolution.display_name(p, owner_names) for p in enforced
                if profile_resolution.outcome_for(
                    rows, p, project_id, ancestors[project_id], blocked.get(project_id, ()),
                ) is ProfileOutcome.ENFORCED
            ]
    holds: dict[uuid.UUID, ModuleHold] = {}
    for project_id in names.keys() | controlled.keys():
        hold = _hold(names.get(project_id, ()), controlled.get(project_id, frozenset()))
        if hold is not None:
            holds[project_id] = hold
    return holds


PROVIDER = ModuleHoldProvider(
    source_label="Enforced governance profile", for_project=project_hold, for_organization=organization_holds,
)
