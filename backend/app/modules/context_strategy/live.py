"""
Module: modules.context_strategy.live

The one query condition that leaves out the Context & Strategy records that were withdrawn or abandoned.

Responsibilities:
- `live`: the condition for a Strategy or Guiding Principle (read from the current version) and for a Pain Point or Open
  Question (read from the record's own status).

Design decisions:
- The dropped states come from the registered lifecycles (`services.ended_filter`), so a state added to a lifecycle is left
  out here without an edit.

Dependencies: `services.ended_filter`, `service` and `models`.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import ColumnElement
from sqlalchemy.orm import Session

from app.modules.context_strategy.models import (
    GuidingPrinciple,
    GuidingPrincipleVersion,
    OpenQuestion,
    PainPoint,
    Strategy,
    StrategyVersion,
)
from app.modules.context_strategy.service import get_current_guiding_principle_version, get_current_version
from app.modules.context_strategy.strategy_types import STRATEGY_ARTEFACT_TYPE
from app.modules.registry import dropped_states
from app.services.ended_filter import live_flat, live_versioned

GUIDING_PRINCIPLE_TYPE = "guiding_principle"
PAIN_POINT_TYPE = "pain_point"
OPEN_QUESTION_TYPE = "open_question"


def live(model: Any) -> ColumnElement[bool]:
    """Keeps the records of `model` that are not withdrawn or abandoned.

    Args:
        model: `Strategy`, `GuidingPrinciple`, `PainPoint` or `OpenQuestion`.

    Returns:
        The condition to add to a query over `model`.

    Raises:
        KeyError: For any other model.
    """
    if model is Strategy:
        return live_versioned(STRATEGY_ARTEFACT_TYPE, Strategy, StrategyVersion, StrategyVersion.strategy_id)
    if model is GuidingPrinciple:
        return live_versioned(
            GUIDING_PRINCIPLE_TYPE, GuidingPrinciple, GuidingPrincipleVersion, GuidingPrincipleVersion.guiding_principle_id,
        )
    if model is PainPoint:
        return live_flat(PAIN_POINT_TYPE, PainPoint.status)
    if model is OpenQuestion:
        return live_flat(OPEN_QUESTION_TYPE, OpenQuestion.status)
    raise KeyError(model)


def is_ended(db: Session, record: Any) -> bool:
    """Whether a Strategy, Guiding Principle, Pain Point or Open Question has been withdrawn or abandoned.

    Args:
        db: Active session (read only).
        record: The record.

    Returns:
        `True` when its (current) status is one of the type's dropped states.
    """
    status: Any
    if isinstance(record, Strategy):
        status = get_current_version(db, record.id).status
        artefact_type = STRATEGY_ARTEFACT_TYPE
    elif isinstance(record, GuidingPrinciple):
        status = get_current_guiding_principle_version(db, record.id).status
        artefact_type = GUIDING_PRINCIPLE_TYPE
    else:
        status = record.status
        artefact_type = PAIN_POINT_TYPE if isinstance(record, PainPoint) else OPEN_QUESTION_TYPE
    return bool(status.value in dropped_states(artefact_type))
