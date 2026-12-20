"""
Module: modules.traceability.configuration_health

The governance health figure for configuration requirements: how many of the modules and configuration checks a project is
required to have are met.

Responsibilities:
- `measure_requirements`: the count of requirements and how many are met, as a completion figure
  (`HealthProvider.kind == "completion"`).
- `PROVIDER`: the registration `module.py` lists.

Design decisions:
- The figure is a count only, never a record's code or title, so it shows to every member of the project
  (`open_to_members`). The requirement list with what is missing is read by a person who manages the project's governance
  (`project_router`), which names the records a check found.
- A requirement whose check is no longer provided by any module is left out of the count (`services.configuration_requirements`).

Dependencies: `services.configuration_requirements`, `modules.seams`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.modules.seams import HealthMeasure, HealthProvider
from app.modules.traceability._shared import BASELINE_POLICIES
from app.services import configuration_requirements

#: The audit entity type whose events change the figure (a requirement set or removed).
AUDIT_ENTITY_TYPE = "governance_configuration_requirement"


def measure_requirements(db: Session, project_id: uuid.UUID) -> HealthMeasure | None:
    """How many of the project's configuration requirements are met.

    Args:
        db: Active session (read only).
        project_id: The project.

    Returns:
        The requirements that can be judged and how many are met; `None` when the project has none.
    """
    return configuration_requirements.figure(db, project_id)


PROVIDER = HealthProvider(
    key="configuration_requirements", label="Configuration requirements", artefact_type=AUDIT_ENTITY_TYPE,
    kind="completion", measure=measure_requirements, sub_component=BASELINE_POLICIES, open_to_members=True,
)
