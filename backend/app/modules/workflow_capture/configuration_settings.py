"""
Module: modules.workflow_capture.configuration_settings

The Workflow Capture project settings a governance profile can require, apply or lock
(`ModuleDefinition.configuration_settings`): what steps a workflow needs, whether it needs a type, whether a change made
during a review is guarded and which step types the type chooser lists first.

Responsibilities:
- Describe each setting: what it accepts, its value in effect in a project and how to store the project's own choice.

Design decisions:
- A setting reads the value in effect (the project's own, else its ancestor's, else the organisation's, else the module's
  default), so a requirement is judged against what the module actually does.
- Rules are ordered from the weakest to the strictest, so a project that already asks for more meets a requirement and a
  second profile asking for more wins; the common step types form a set, so sources add to it.
- Writing goes through `settings.set_project`, the writer the project's own routes use, so the organisation's locked value
  still refuses it and the change is audited as any other.

Dependencies: `settings`, `validation`, `enums`, `workflow_types`, `modules.seams`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.seams import ProjectConfigurationSetting, SettingChoice
from app.modules.workflow_capture import settings, validation
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import WORKFLOW_SUBCOMPONENT_KEY
from app.modules.workflow_capture.enums import STEP_TYPE_LABEL, ContentRule, StepType, TypeRule

_CONTENT_LABEL = {ContentRule.OPTIONAL.value: "Steps optional", ContentRule.STEPS_REQUIRED.value: "Steps required"}
_TYPE_LABEL = {
    TypeRule.OPTIONAL.value: "Type optional",
    TypeRule.REQUIRED_TO_APPROVE.value: "Type required to approve",
    TypeRule.REQUIRED_ON_CREATE.value: "Type required on creation",
}
_GUARD_LABEL = {"false": "Not guarded", "true": "Guarded"}


def _choices(labels: dict[str, str]) -> Sequence[SettingChoice]:
    """The values of a rule from the weakest to the strictest, in the order of its enumeration."""
    return [SettingChoice(value, label) for value, label in labels.items()]


def _content_choices(db: Session, organization_id: uuid.UUID) -> Sequence[SettingChoice]:
    return _choices(_CONTENT_LABEL)


def _type_choices(db: Session, organization_id: uuid.UUID) -> Sequence[SettingChoice]:
    return _choices(_TYPE_LABEL)


def _guard_choices(db: Session, organization_id: uuid.UUID) -> Sequence[SettingChoice]:
    return _choices(_GUARD_LABEL)


def _step_choices(db: Session, organization_id: uuid.UUID) -> Sequence[SettingChoice]:
    return [SettingChoice(kind.value, STEP_TYPE_LABEL[kind.value]) for kind in StepType]


def _read_content(db: Session, project: Project) -> str:
    return validation.content_rule_for(db, RecordOwner.of_project(project))


def _read_type(db: Session, project: Project) -> str:
    return validation.type_rule_for(db, RecordOwner.of_project(project))


def _read_guard(db: Session, project: Project) -> str:
    found = settings.resolve(db, RecordOwner.of_project(project), settings.REVIEW_GUARD).value
    return "true" if found == "true" else "false"


def _read_steps(db: Session, project: Project) -> list[str]:
    return settings.common_step_types(db, RecordOwner.of_project(project))


def _writer(key: str) -> Any:
    """A writer that stores the project's own choice for `key`; a list is stored in the module's canonical form."""

    def write(db: Session, project: Project, value: Any, actor_id: uuid.UUID | None) -> None:
        stored = settings.joined(key, list(value)) if key in settings.LIST_SETTINGS else str(value)
        settings.set_project(db, project, key, stored, actor_id=actor_id)

    return write


CONFIGURATION_SETTINGS: tuple[ProjectConfigurationSetting, ...] = (
    ProjectConfigurationSetting(
        key=settings.CONTENT_RULE, name="Workflow flow check",
        description="What steps a workflow needs before it may be submitted or approved.",
        value_type="choice", ordered=True, read=_read_content, write=_writer(settings.CONTENT_RULE),
        choices=_content_choices, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
    ProjectConfigurationSetting(
        key=settings.TYPE_RULE, name="Workflow type rule",
        description="Whether a workflow needs a type, before it is submitted or approved or from when it is created.",
        value_type="choice", ordered=True, read=_read_type, write=_writer(settings.TYPE_RULE),
        choices=_type_choices, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
    ProjectConfigurationSetting(
        key=settings.REVIEW_GUARD, name="Workflow review guard",
        description="Whether a change made during a review is flagged and stops its editor approving it.",
        value_type="choice", ordered=True, read=_read_guard, write=_writer(settings.REVIEW_GUARD),
        choices=_guard_choices, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
    ProjectConfigurationSetting(
        key=settings.COMMON_STEP_TYPES, name="Workflow common step types",
        description="The step types the type chooser lists first; the others are listed under More types.",
        value_type="set", read=_read_steps, write=_writer(settings.COMMON_STEP_TYPES),
        choices=_step_choices, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
)
