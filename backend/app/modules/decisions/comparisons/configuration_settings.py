"""
Module: modules.decisions.comparisons.configuration_settings

The options comparison settings a governance profile can require, apply or lock
(`ModuleDefinition.configuration_settings`), and what a project reads through its configuration.

Responsibilities:
- `CONFIGURATION_SETTINGS`: which comparisons count as approved where a rule asks for an approved record, and who moderates
  independent scores.
- `CONFIGURATION_SECTIONS`: the comparison types in effect in the project.

Design decisions:
- The values are ordered from the weakest to the strictest, so a project that accepts only approved comparisons meets a
  profile that allows both, and of two profiles the one asking for approval wins. Moderation by the moderator only is stricter
  than by everyone who may edit.

Dependencies: `service`, `modules.seams`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.decisions.comparisons import service
from app.modules.decisions.comparisons.enums import ModerationBy
from app.modules.decisions.comparisons.schemas import ComparisonTypeEffectiveOut
from app.modules.decisions.service import COMPARISON_SUBCOMPONENT_KEY, DECISIONS_MODULE_KEY
from app.modules.seams import ConfigurationScope, ConfigurationSection, ProjectConfigurationSetting, SettingChoice

_SETTING = "comparisons_counted_as_approved"

_CONCLUDED = "concluded_or_approved"
_APPROVED = "approved_only"


_MODERATION = "comparison_moderation_by"
#: The registry keys of the settings, by the name each has in the settings API, for the check of a lock.
SETTING_KEYS = {
    "concluded_counts_as_approved": f"{DECISIONS_MODULE_KEY}:{_SETTING}",
    "moderation_by": f"{DECISIONS_MODULE_KEY}:{_MODERATION}",
}


def _choices(db: Session, organization_id: uuid.UUID) -> Sequence[SettingChoice]:
    return [SettingChoice(_CONCLUDED, "Concluded or Approved"), SettingChoice(_APPROVED, "Approved only")]


def _read(db: Session, project: Project) -> str:
    return _CONCLUDED if service.concluded_counts(db, project.id) else _APPROVED


def _write(db: Session, project: Project, value: Any, actor_id: uuid.UUID | None) -> None:
    service.set_settings(db, project, {"concluded_counts_as_approved": value == _CONCLUDED}, actor_id=actor_id)


def _moderation_choices(db: Session, organization_id: uuid.UUID) -> Sequence[SettingChoice]:
    return [
        SettingChoice(ModerationBy.EDITORS.value, "Moderator, owner and Comparison Leads"),
        SettingChoice(ModerationBy.MODERATOR.value, "Moderator only"),
    ]


def _read_moderation(db: Session, project: Project) -> str:
    return service.resolve_settings(db, project.id).moderation_by.value.value


def _write_moderation(db: Session, project: Project, value: Any, actor_id: uuid.UUID | None) -> None:
    service.set_settings(db, project, {"moderation_by": ModerationBy(value)}, actor_id=actor_id)


CONFIGURATION_SETTINGS: tuple[ProjectConfigurationSetting, ...] = (
    ProjectConfigurationSetting(
        key=_SETTING, name="Options comparisons counted as approved",
        description=(
            "Which options comparisons meet a rule that asks for an approved record: only Approved ones, or Concluded ones as well."
        ),
        value_type="choice", ordered=True, read=_read, write=_write, choices=_choices, sub_component=COMPARISON_SUBCOMPONENT_KEY,
    ),
    ProjectConfigurationSetting(
        key=_MODERATION, name="Moderation of options comparisons",
        description=(
            "Who may open the evaluators' scores of an options comparison and record the agreed scores: everyone who may edit it, "
            "or its moderator only. Where no moderator is named, the owner is the moderator."
        ),
        value_type="choice", ordered=True, read=_read_moderation, write=_write_moderation, choices=_moderation_choices,
        sub_component=COMPARISON_SUBCOMPONENT_KEY,
    ),
)


def _comparison_types(scope: ConfigurationScope) -> list[Any]:
    """The comparison types in effect in the project, each with its template."""
    rows = service.COMPARISON_TYPES.resolve_effective(scope.db, scope.project.id, scope.project.organization_id)
    return [
        ComparisonTypeEffectiveOut(
            id=e.id, name=e.name, display_order=e.display_order, is_enabled=e.is_enabled, source=e.source, template=e.extras["template"],
        )
        for e in rows
    ]


CONFIGURATION_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        key="comparison_types", name="Comparison types",
        description="The types an options comparison can take, as in effect in the project, and what each copies into a new one.",
        access="view", read=_comparison_types, sub_component=COMPARISON_SUBCOMPONENT_KEY,
    ),
)
