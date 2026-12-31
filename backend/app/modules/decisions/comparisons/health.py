"""
Module: modules.decisions.comparisons.health

Reports the progress of options comparisons to the governance health view (`modules.seams.HealthProvider`): the share of
live comparisons that are finished.

Design decisions:
- A comparison is finished once it is concluded, because approval is not compulsory. Withdrawn and abandoned ones are left
  out of the total.

Dependencies: this package's models, `services.health_core`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.modules.decisions.comparisons.edits import WORKING_STATUSES
from app.modules.decisions.comparisons.enums import ComparisonStatus
from app.modules.decisions.comparisons.models import OptionsComparison
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE, COMPARISON_SUBCOMPONENT_KEY
from app.modules.seams import HealthMeasure, HealthProvider
from app.services.health_core import measure_from_counts, status_counts

_DONE = {ComparisonStatus.CONCLUDED.value, ComparisonStatus.APPROVED.value}


def measure_comparisons(db: Session, project_id: uuid.UUID) -> HealthMeasure:
    """The project's live comparisons, of which the concluded and approved ones are done.

    Args:
        db: Active session (read only).
        project_id: The project.
    """
    counts = status_counts(db, OptionsComparison.status, OptionsComparison.project_id == project_id)
    return measure_from_counts(counts, _DONE | {s.value for s in WORKING_STATUSES}, _DONE)


COMPARISON_HEALTH = HealthProvider(
    key="options_comparison", label="Options comparisons", artefact_type=COMPARISON_ARTEFACT_TYPE, kind="completion",
    measure=measure_comparisons, sub_component=COMPARISON_SUBCOMPONENT_KEY,
)
