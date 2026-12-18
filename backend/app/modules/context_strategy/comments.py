"""
Module: modules.context_strategy.comments

The comment kit of each Context & Strategy record type: what the shared comment operations
(`services.module_attachments`) need to serve the type's `/comments` routes in the type's own response shape.

Responsibilities: one `AttachmentKit` per type (Strategy, Future State, Pain Point, Guiding Principle, Open Question).
The comments themselves are rows of the shared `record_comments` table keyed by the type's artefact type.

Dependencies: this module's models and schemas, `services.module_attachments`.
"""

from __future__ import annotations

from app.modules.context_strategy.models import (
    FutureStateFile,
    GuidingPrincipleFile,
    OpenQuestionFile,
    PainPointFile,
    StrategyFile,
)
from app.modules.context_strategy.schemas import (
    FutureStateCommentOut,
    GuidingPrincipleCommentOut,
    OpenQuestionCommentOut,
    PainPointCommentOut,
    StrategyCommentOut,
)
from app.services.module_attachments import AttachmentKit

STRATEGY_COMMENTS = AttachmentKit(
    artefact_type="strategy", label="Strategy", file_model=StrategyFile, fk="strategy_id", comment_out=StrategyCommentOut,
)
FUTURE_STATE_COMMENTS = AttachmentKit(
    artefact_type="future_state", label="Future State", file_model=FutureStateFile, fk="future_state_id",
    comment_out=FutureStateCommentOut,
)
PAIN_POINT_COMMENTS = AttachmentKit(
    artefact_type="pain_point", label="Pain Point", file_model=PainPointFile, fk="pain_point_id",
    comment_out=PainPointCommentOut,
)
GUIDING_PRINCIPLE_COMMENTS = AttachmentKit(
    artefact_type="guiding_principle", label="Guiding Principle", file_model=GuidingPrincipleFile,
    fk="guiding_principle_id", comment_out=GuidingPrincipleCommentOut,
)
OPEN_QUESTION_COMMENTS = AttachmentKit(
    artefact_type="open_question", label="Open Question", file_model=OpenQuestionFile, fk="open_question_id",
    comment_out=OpenQuestionCommentOut,
)
