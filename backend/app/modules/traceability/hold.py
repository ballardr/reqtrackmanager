"""
Module: modules.traceability.hold

Keeps this module switched on, with every part, in each project an Enforced governance profile applies to
(`ModuleDefinition.hold_provider`).

Responsibilities:
- `project_hold`: one project's hold, for the registry's state resolution.
- `organization_holds`: every held project of an organisation, for the warnings shown before the module is switched off.

Design decisions:
- Every part is kept on, whatever the profile holds policy for, so adding policy of a new kind to an applying profile
  never meets a part the project has switched off.
- A hold is not asked of an organisation without an Enforced profile beyond one existence check, because the question is
  put for every project that has the module off.
- Which profiles apply is `profile_resolution`'s decision (mode, targets, exemptions); this file never asks whether the
  module is enabled, which would recurse into the resolution that is asking.

Dependencies: `modules.traceability.models`, `profile_resolution`, `modules.registry`, `modules.seams`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules import registry
from app.modules.registry import scoped_memo
from app.modules.seams import ModuleHold, ModuleHoldProvider
from app.modules.traceability import profile_resolution
from app.modules.traceability._shared import TRACEABILITY_MODULE_KEY
from app.modules.traceability.enums import ProfileMode, ProfileOutcome
from app.modules.traceability.models import GovernanceProfile
from app.services.rbac import _project_organization_id


@scoped_memo
def _organization_has_enforced_profile(db: Session, organization_id: uuid.UUID) -> bool:
    """Whether the organisation has any Enforced profile at all."""
    return db.scalar(
        select(GovernanceProfile.id).where(
            GovernanceProfile.organization_id == organization_id, GovernanceProfile.mode == ProfileMode.ENFORCED.value,
        ).limit(1)
    ) is not None


def _hold(names: Iterable[str]) -> ModuleHold | None:
    """The hold of the named profiles, or `None` when there are none."""
    sources = tuple(sorted(names, key=str.casefold))
    if not sources:
        return None
    definition = registry.get_module(TRACEABILITY_MODULE_KEY)
    parts = frozenset(sub.key for sub in definition.sub_components) if definition is not None else frozenset()
    return ModuleHold(sources, parts)


def project_hold(db: Session, project_id: uuid.UUID) -> ModuleHold | None:
    """`ModuleHoldProvider.for_project`: the Enforced profiles that apply to the project."""
    organization_id = _project_organization_id(db, project_id)
    if organization_id is None or not _organization_has_enforced_profile(db, organization_id):
        return None
    return _hold(
        applied.name for applied in profile_resolution.applicable_profiles(db, project_id)
        if applied.outcome is ProfileOutcome.ENFORCED
    )


def organization_holds(db: Session, organization_id: uuid.UUID) -> dict[uuid.UUID, ModuleHold]:
    """`ModuleHoldProvider.for_organization`: every project of the organisation an Enforced profile applies to, from one
    read of the profiles and of the project tree."""
    if not _organization_has_enforced_profile(db, organization_id):
        return {}
    rows = profile_resolution.rows_for_profiles(db, organization_id)
    projects, ancestors = profile_resolution.ancestors_by_project(db, organization_id)
    enforced = [p for p in rows.profiles if p.mode == ProfileMode.ENFORCED.value]
    holds: dict[uuid.UUID, ModuleHold] = {}
    for project_id in projects:
        hold = _hold(
            p.name for p in enforced
            if profile_resolution.outcome_for(rows, p, project_id, ancestors[project_id]) is ProfileOutcome.ENFORCED
        )
        if hold is not None:
            holds[project_id] = hold
    return holds


PROVIDER = ModuleHoldProvider(
    source_label="Enforced governance profile", for_project=project_hold, for_organization=organization_holds,
)
