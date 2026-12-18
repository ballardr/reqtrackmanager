"""Comments of the Context and strategy records move to the shared record comment tables

Revision ID: 0225
Revises: 0224
Create Date: 2026-12-18

The context and strategy comments and their files are copied into `record_comments` and `record_comment_files` with their ids,
authors, times and edit stamps, and the module's own comment tables are dropped. Idempotent where the own tables are
already gone.
"""

from collections.abc import Sequence

from app.services.record_comment_migration import OwnComments, move_comments_down, move_comments_up

revision: str = "0225"
down_revision: str | None = "0224"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OWN = (
    OwnComments("strategy", "strategies", "strategy_id", "strategy_comments", "strategy_comment_files", has_organization=True),
    OwnComments("future_state", "future_states", "future_state_id", "future_state_comments", "future_state_comment_files", has_organization=True),
    OwnComments("pain_point", "pain_points", "pain_point_id", "pain_point_comments", "pain_point_comment_files"),
    OwnComments(
        "guiding_principle", "guiding_principles", "guiding_principle_id", "guiding_principle_comments",
        "guiding_principle_comment_files", has_organization=True,
    ),
    OwnComments("open_question", "open_questions", "open_question_id", "open_question_comments", "open_question_comment_files"),
)


def upgrade() -> None:
    for spec in _OWN:
        move_comments_up(spec)


def downgrade() -> None:
    for spec in reversed(_OWN):
        move_comments_down(spec)
