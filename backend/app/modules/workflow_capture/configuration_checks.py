"""
Module: modules.workflow_capture.configuration_checks

The project configuration check the Workflow Capture module registers (`ModuleDefinition.configuration_checks`): every
workflow has a diagram.

Responsibilities:
- `check_diagram_present`: names each of the project's workflows that has no diagram to show.

Design decisions:
- A workflow's diagrams are drawn from its steps, so a workflow has a diagram when it has at least one step and shows at
  least one of the two drawn views (the BPMN diagram and the service blueprint); a workflow that hides both shows only its
  written outline.
- Archived and withdrawn workflows are out of use and are not judged.
- One statement reads every workflow with its step count, however many there are.

Dependencies: `models`, `enums`, `constants`, `modules.seams`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.seams import ConfigurationFailure, ProjectConfigurationCheck
from app.modules.workflow_capture.constants import STEP_ARTEFACT_TYPE, WORKFLOW_ARTEFACT_TYPE, WORKFLOW_SUBCOMPONENT_KEY
from app.modules.workflow_capture.enums import ViewKind
from app.modules.workflow_capture.models import Workflow, WorkflowStep

_DIAGRAM_VIEWS = frozenset({ViewKind.BPMN.value, ViewKind.BLUEPRINT.value})


def check_diagram_present(db: Session, project_id: uuid.UUID) -> Sequence[ConfigurationFailure]:
    """Every workflow of the project that is in use and has no diagram to show.

    Args:
        db: Active session (read only).
        project_id: The project.

    Returns:
        One failure per workflow with no step, and one per workflow that hides both drawn views, ordered by code.
    """
    steps = func.count(WorkflowStep.id).filter(WorkflowStep.removed_at.is_(None))
    rows = db.execute(
        select(Workflow.id, Workflow.unique_code, Workflow.hidden_views, steps)
        .outerjoin(WorkflowStep, WorkflowStep.workflow_id == Workflow.id)
        .where(Workflow.project_id == project_id, Workflow.in_use)
        .group_by(Workflow.id).order_by(Workflow.unique_code, Workflow.id)
    ).tuples().all()
    failures: list[ConfigurationFailure] = []
    for workflow_id, code, hidden, step_count in rows:
        if step_count == 0:
            message = "The workflow has no steps, so it has no diagram."
        elif _DIAGRAM_VIEWS <= set(hidden or ()):
            message = "The workflow hides the BPMN diagram and the service blueprint, so it shows no diagram."
        else:
            continue
        failures.append(ConfigurationFailure(message, WORKFLOW_ARTEFACT_TYPE, workflow_id, code))
    return failures


CONFIGURATION_CHECKS: tuple[ProjectConfigurationCheck, ...] = (
    ProjectConfigurationCheck(
        key="diagram_present", name="Every workflow has a diagram",
        description=(
            "Passes when each workflow in use has at least one step and shows the BPMN diagram or the service blueprint."
        ),
        check=check_diagram_present, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
        artefact_types=(WORKFLOW_ARTEFACT_TYPE,), audit_entity_types=(WORKFLOW_ARTEFACT_TYPE, STEP_ARTEFACT_TYPE),
    ),
)
