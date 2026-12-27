"""
Module: services.configuration_requirements

Evaluates what a project is required to have configured: modules (or parts of them) switched on, the project
configuration checks modules register (`ModuleDefinition.configuration_checks`), the values of the project settings
modules register (`ModuleDefinition.configuration_settings`) and the sub-types offered (`record_subtypes`), as the policy of
`GovernanceSeam.CONFIGURATION_REQUIREMENTS` states.

Responsibilities:
- `evaluate`: one result per requirement that applies to the project, with the failures a check found.
- `baseline_failures`: the failures of the requirements at the `required` level, in the shape a refused baseline lists.
- `figure`: how many requirements are met, for the governance health view.

Design decisions:
- A requirement on a module that is off, or a check of a module (or part) that is off, reports that the module is not
  enabled; it is never skipped, so a policy cannot appear to hold while its module is off.
- A check or setting key no registered module provides is reported as unavailable and neither counts nor refuses: the
  module that provided it is no longer installed.
- A setting is judged by the rule of its value type (`configuration_setting_values.satisfies`): a stricter value, a
  superset or a mapping holding the required entries meets a requirement, so a project that does more is not reported.
- Writing a value or locking it is `configuration_enforcement`'s concern; here a setting is only read.
- Checks only read. The caller decides what a failure blocks: only a baseline at the `required` level refuses.
- Core names no module: the policy comes from the seam and the checks from the registry.

Dependencies: `modules.registry`, `modules.seams`, `services.governance_seams`, `services.configuration_setting_values`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules import registry
from app.modules.seams import (
    CONFIGURATION_LEVELS,
    ConfigurationFailure,
    ConfigurationRequirement,
    ConfigurationRequirementPolicy,
    GovernanceSeam,
    HealthMeasure,
)
from app.services import configuration_setting_values as setting_values
from app.services import governance_seams, record_subtypes

RequirementState = Literal["met", "not_met", "module_off", "unavailable"]


@dataclass(frozen=True)
class RequirementResult:
    """How one requirement stands in a project.

    Attributes:
        requirement: The requirement.
        name: Formal display name of what is required.
        state: `met`, `not_met` (a check found failures), `module_off` (the module or part it needs is not on) or
            `unavailable` (no registered check has the key).
        failures: What a check found; for `module_off` one failure naming the module.
    """

    requirement: ConfigurationRequirement
    name: str
    state: RequirementState
    failures: tuple[ConfigurationFailure, ...] = ()

    @property
    def met(self) -> bool:
        """Whether the requirement holds."""
        return self.state == "met"


def level_rank(level: str) -> int:
    """The position of `level` from the weakest (0); an unknown level ranks as the weakest."""
    return CONFIGURATION_LEVELS.index(level) if level in CONFIGURATION_LEVELS else 0


def module_on(db: Session, project_id: uuid.UUID, module_key: str, sub_component: str | None) -> bool:
    """Whether the module, or its part, is in effect in the project."""
    if sub_component is None:
        return registry.is_module_enabled_for_project(db, project_id, module_key)
    return registry.is_module_subcomponent_enabled(db, project_id, module_key, sub_component)


def _off_failure(name: str) -> ConfigurationFailure:
    """The failure of a requirement whose module is not on."""
    return ConfigurationFailure(f"{name} is not enabled in this project.")


def _module_result(db: Session, project_id: uuid.UUID, requirement: ConfigurationRequirement) -> RequirementResult:
    """Judges a requirement that a module, or a part of it, is on."""
    definition = registry.get_module(requirement.key)
    if definition is None:
        return RequirementResult(requirement, requirement.key, "unavailable")
    part = next((s for s in definition.sub_components if s.key == requirement.sub_component), None)
    if requirement.sub_component is not None and part is None:
        return RequirementResult(requirement, requirement.key, "unavailable")
    name = definition.name if part is None else f"{definition.name}: {part.name}"
    if module_on(db, project_id, requirement.key, requirement.sub_component):
        return RequirementResult(requirement, name, "met")
    return RequirementResult(requirement, name, "module_off", (_off_failure(name),))


def _check_result(db: Session, project_id: uuid.UUID, requirement: ConfigurationRequirement) -> RequirementResult:
    """Judges a requirement that a configuration check passes."""
    entry = registry.get_configuration_checks().get(requirement.key)
    if entry is None:
        return RequirementResult(requirement, requirement.key, "unavailable")
    module_key, check = entry
    if not module_on(db, project_id, module_key, check.sub_component):
        definition = registry.get_module(module_key)
        return RequirementResult(requirement, check.name, "module_off", (_off_failure(definition.name if definition else module_key),))
    failures = tuple(check.check(db, project_id))
    return RequirementResult(requirement, check.name, "not_met" if failures else "met", failures)


def _setting_result(db: Session, project_id: uuid.UUID, requirement: ConfigurationRequirement) -> RequirementResult:
    """Judges a requirement that a setting holds a value."""
    from app.services.configuration_enforcement import setting_context

    entry = registry.get_configuration_settings().get(requirement.key)
    project = db.get(Project, project_id)
    if entry is None or project is None:
        return RequirementResult(requirement, requirement.key, "unavailable")
    module_key, setting = entry
    if module_key != "core" and not module_on(db, project_id, module_key, setting.sub_component):
        definition = registry.get_module(module_key)
        return RequirementResult(requirement, setting.name, "module_off", (_off_failure(definition.name if definition else module_key),))
    order, labels = setting_context(db, project.organization_id, setting)
    current = setting.read(db, project)
    if setting_values.satisfies(setting, current, requirement.value, order):
        return RequirementResult(requirement, setting.name, "met")
    message = (
        f"{setting.name} is {setting_values.describe(setting, current, labels)}; "
        f"{setting_values.describe(setting, requirement.value, labels)} is required."
    )
    return RequirementResult(requirement, setting.name, "not_met", (ConfigurationFailure(message),))


def type_home(artefact_type: str) -> tuple[str, str | None] | None:
    """The module that owns a record type and the part of it that serves the type; `None` for a core type, which every
    project has."""
    definition = registry.artefact_type_module(artefact_type)
    if definition is None:
        return None
    serving = registry.subcomponent_serving(definition, artefact_type)
    return definition.key, None if serving is None else serving.key


def _type_result(db: Session, project_id: uuid.UUID, requirement: ConfigurationRequirement) -> RequirementResult:
    """Judges a requirement that the project offers a sub-type."""
    project = db.get(Project, project_id)
    wanted = requirement.sub_component or ""
    if project is None or not record_subtypes.has_list(requirement.key):
        return RequirementResult(requirement, wanted, "unavailable")
    name = f"{registry.get_artefact_type_label(requirement.key)}: {wanted}"
    home = type_home(requirement.key)
    if home is not None and not module_on(db, project_id, *home):
        definition = registry.get_module(home[0])
        return RequirementResult(requirement, name, "module_off", (_off_failure(definition.name if definition else home[0]),))
    if any(record_subtypes.same_name(wanted, each) for each in record_subtypes.offered(db, project, requirement.key)):
        return RequirementResult(requirement, name, "met")
    return RequirementResult(requirement, name, "not_met", (ConfigurationFailure(f"The project does not offer the type {name}."),))


def evaluate(db: Session, project_id: uuid.UUID) -> list[RequirementResult]:
    """Judges every requirement that applies to the project.

    Args:
        db: An active database session (read only).
        project_id: The project.

    Returns:
        One result per requirement, modules first and then checks, each in the policy's order; empty when the policy
        states none (or no module resolves one).
    """
    policy = governance_seams.resolve_project_policy(db, project_id, GovernanceSeam.CONFIGURATION_REQUIREMENTS)
    if not isinstance(policy, ConfigurationRequirementPolicy):
        return []
    judges = {"module": _module_result, "check": _check_result, "setting": _setting_result, "type": _type_result}
    return [judges[requirement.kind](db, project_id, requirement) for requirement in policy.requirements]


def baseline_failures(db: Session, project_id: uuid.UUID) -> list[RequirementResult]:
    """The results that refuse a baseline: a `required` requirement that is not met (not one that is unavailable).

    Args:
        db: An active database session (read only).
        project_id: The project.
    """
    return [
        result for result in evaluate(db, project_id)
        if result.requirement.level == "required" and result.state in ("not_met", "module_off")
    ]


def figure(db: Session, project_id: uuid.UUID) -> HealthMeasure | None:
    """How many of the project's requirements are met, for the governance health view.

    Args:
        db: An active database session (read only).
        project_id: The project.

    Returns:
        The count of requirements that can be judged and how many are met; `None` when the project has none.
    """
    results = [result for result in evaluate(db, project_id) if result.state != "unavailable"]
    if not results:
        return None
    return HealthMeasure(total=len(results), done=sum(1 for result in results if result.met))
