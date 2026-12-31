"""
Module: services.configuration_settings_core

The core project settings a governance profile can require, apply or lock (`ProjectConfigurationSetting`): the project's
terminology, the default model of each scoring scheme and, for checking only, whether AI approvals are allowed. A module registers its own through
`ModuleDefinition.configuration_settings`; `modules.registry.get_configuration_settings` merges both.

Responsibilities:
- Describe each setting: what it accepts, how to read the value in effect and how to write the project's own value.

Design decisions:
- Terminology and the scoring defaults are mappings. Terminology takes each noun's word from the first source; a scoring default takes each
  scheme's model from the first source, so a profile fixes one scheme without touching another.
- Writers are the ones the project routes use, so an applied value is audited and validated exactly like a person's edit.
- Whether AI approvals are allowed is check only: it decides who may approve, so a profile reports a project that allows
  them and never changes the choice on a project's behalf.
- A scoring scheme is offered only while its module is on for the organisation; it is read for a project only while the
  module is on there, so a requirement never writes to a module that is off.

Dependencies: `services.terminology`, `services.scoring`, `services.scoring_custom`, `modules.registry`, `modules.seams`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules import registry
from app.modules.seams import ProjectConfigurationSetting, SettingChoice, SettingKey
from app.schemas.project import TERMINOLOGY_KEYS
from app.services import scoring, scoring_custom
from app.services import terminology as terminology_service

CORE_MODULE_KEY = "core"

_TERMINOLOGY_LABELS = {
    "project": "Project", "stage": "Stage", "component": "Component", "category": "Category",
    "requirement": "Requirement", "change_request": "Change request",
}


def _terminology_keys(db: Session, organization_id: uuid.UUID) -> Sequence[SettingKey]:
    """The nouns a project may rename, in a fixed order."""
    return [SettingKey(key, _TERMINOLOGY_LABELS[key]) for key in _TERMINOLOGY_LABELS if key in TERMINOLOGY_KEYS]


def _read_terminology(db: Session, project: Project) -> dict[str, str]:
    """The project's terminology overrides."""
    return dict(project.terminology or {})


def _write_terminology(db: Session, project: Project, value: Any, actor_id: uuid.UUID | None) -> None:
    """Replaces the project's terminology overrides."""
    terminology_service.set_terminology(db, project, dict(value), actor_id=actor_id)


def _scoring_keys(db: Session, organization_id: uuid.UUID) -> Sequence[SettingKey]:
    """One entry per scoring scheme whose module the organisation has on, offering the scheme's models (the
    organisation's custom ones included)."""
    found: list[SettingKey] = []
    for registered in registry.get_all_registered_scoring_schemes().values():
        if not registry.is_module_enabled(db, organization_id, registered.module_key):
            continue
        scheme = scoring_custom.effective_registered(db, organization_id, registered).scheme
        found.append(SettingKey(
            scheme.key, scheme.label, tuple(SettingChoice(model.key, model.label) for model in scheme.models),
        ))
    return sorted(found, key=lambda entry: entry.label.casefold())


def _read_scoring(db: Session, project: Project) -> dict[str, str]:
    """The default model of each scheme whose module is on in the project."""
    return {
        registered.scheme.key: scoring.resolve_effective_model(db, project.organization_id, registered.scheme, project.id)[0]
        for registered in registry.get_all_registered_scoring_schemes().values()
        if registry.is_module_enabled_for_project(db, project.id, registered.module_key)
    }


def _write_scoring(db: Session, project: Project, value: Any, actor_id: uuid.UUID | None) -> None:
    """Sets the project's default model of each scheme named in `value`."""
    schemes = registry.get_all_registered_scoring_schemes()
    for scheme_key, model_key in dict(value).items():
        registered = schemes[scheme_key]
        effective = scoring_custom.effective_registered(db, project.organization_id, registered, project.id)
        scoring.set_default_model(
            db, project.organization_id, effective.scheme, model_key, project_id=project.id, actor_id=actor_id,
        )


_AI_APPROVALS_CHOICES = (SettingChoice("allowed", "Allowed"), SettingChoice("not_allowed", "Not allowed"))


def _ai_approval_choices(db: Session, organization_id: uuid.UUID) -> Sequence[SettingChoice]:
    """Whether AI approvals are allowed, from the weakest to the strictest."""
    return _AI_APPROVALS_CHOICES


def _read_ai_approvals(db: Session, project: Project) -> str:
    """Whether the project allows approvals made by an AI client."""
    return "allowed" if project.allow_ai_approvals else "not_allowed"


def _never_written(db: Session, project: Project, value: Any, actor_id: uuid.UUID | None) -> None:
    """A check-only setting is never written; reaching this is a defect, so it refuses rather than change an approval gate."""
    raise RuntimeError("AI approvals are changed by the project's own setting only.")


CORE_SETTINGS: tuple[ProjectConfigurationSetting, ...] = (
    ProjectConfigurationSetting(
        key="terminology", name="Terminology",
        description="The project's own words for its nouns, for example Stage as Horizon. Each noun takes the word of the first source.",
        value_type="mapping", read=_read_terminology, write=_write_terminology, keys=_terminology_keys,
    ),
    ProjectConfigurationSetting(
        key="scoring_default_model", name="Default scoring model",
        description="The model each scoring scheme uses by default in the project. Each scheme takes the model of the first source.",
        value_type="mapping", read=_read_scoring, write=_write_scoring, keys=_scoring_keys,
    ),
    ProjectConfigurationSetting(
        key="allow_ai_approvals", name="AI approvals",
        description="Whether an AI client may approve records in the project. A stricter project meets a requirement that they are allowed.",
        value_type="choice", ordered=True, read=_read_ai_approvals, write=_never_written, choices=_ai_approval_choices,
        check_only_reason="It decides who may approve a record, so a profile reports it and never changes it for a project.",
    ),
)
