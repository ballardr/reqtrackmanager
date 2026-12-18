"""Comments of the Traceability exception records move to the shared record comment tables

Revision ID: 0229
Revises: 0228
Create Date: 2026-12-18

The traceability exception comments and their files are copied into `record_comments` and `record_comment_files` with their ids,
authors, times and edit stamps, and the module's own comment tables are dropped. Idempotent where the own tables are
already gone.
"""

from collections.abc import Sequence

from app.services.record_comment_migration import OwnComments, move_comments_down, move_comments_up

revision: str = "0229"
down_revision: str | None = "0228"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OWN = (
    OwnComments(
        "traceability_exception", "traceability_exceptions", "exception_id", "traceability_exception_comments",
        "traceability_exception_comment_files",
    ),
)


def upgrade() -> None:
    for spec in _OWN:
        move_comments_up(spec)


def downgrade() -> None:
    for spec in reversed(_OWN):
        move_comments_down(spec)
