"""
Module: modules.decisions.comparisons.configuration_settings

The options comparison settings a governance profile can require, apply or lock
(`ModuleDefinition.configuration_settings`), and what a project reads through its configuration.

Responsibilities:
- `CONFIGURATION_SETTINGS`: which comparisons count as approved where a rule asks for an approved record.
- `CONFIGURATION_SECTIONS`: the comparison types in effect in the project.

Design decisions:
- The values are ordered from the weakest to the strictest, so a project that accepts only approved comparisons meets a
  profile that allows both, and of two profiles the one asking for approval wins.

Dependencies: `service`, `modules.seams`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from pydantic import TypeAdapter
from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.decisions.comparisons import service
from app.modules.decisions.service import COMPARISON_SUBCOMPONENT_KEY, DECISIONS_MODULE_KEY
from app.modules.seams import ConfigurationScope, ConfigurationSection, ProjectConfigurationSetting, SettingChoice
from app.schemas.type_vocabulary import EffectiveTypeOut

_SETTING = "comparisons_counted_as_approved"
#: The setting's key in the registry, which the settings route names when it checks a lock.
CONCLUDED_COUNTS_KEY = f"{DECISIONS_MODULE_KEY}:{_SETTING}"

_CONCLUDED = "concluded_or_approved"
_APPROVED = "approved_only"


def _choices(db: Session, organization_id: uuid.UUID) -> Sequence[SettingChoice]:
    return [SettingChoice(_CONCLUDED, "Concluded or Approved"), SettingChoice(_APPROVED, "Approved only")]


def _read(db: Session, project: Project) -> str:
    return _CONCLUDED if service.concluded_counts(db, project.id) else _APPROVED


def _write(db: Session, project: Project, value: Any, actor_id: uuid.UUID | None) -> None:
    service.set_concluded_counts(db, project, value == _CONCLUDED, actor_id=actor_id)


CONFIGURATION_SETTINGS: tuple[ProjectConfigurationSetting, ...] = (
    ProjectConfigurationSetting(
        key=_SETTING, name="Options comparisons counted as approved",
        description=(
            "Which options comparisons meet a rule that asks for an approved record: only Approved ones, or Concluded ones as well."
        ),
        value_type="choice", ordered=True, read=_read, write=_write, choices=_choices, sub_component=COMPARISON_SUBCOMPONENT_KEY,
    ),
)


def _comparison_types(scope: ConfigurationScope) -> list[Any]:
    """The comparison types in effect in the project."""
    rows = service.COMPARISON_TYPES.resolve_effective(scope.db, scope.project.id, scope.project.organization_id)
    return TypeAdapter(list[EffectiveTypeOut]).validate_python(rows, from_attributes=True)


CONFIGURATION_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        key="comparison_types", name="Comparison types",
        description="The types an options comparison can take, as in effect in the project.",
        access="view", read=_comparison_types, sub_component=COMPARISON_SUBCOMPONENT_KEY,
    ),
)
