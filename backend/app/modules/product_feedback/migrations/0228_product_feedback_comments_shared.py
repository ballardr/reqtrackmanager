"""Comments of the Enhancement request records move to the shared record comment tables

Revision ID: 0228
Revises: 0227
Create Date: 2026-12-18

The enhancement request comments and their files are copied into `record_comments` and `record_comment_files` with their ids,
authors, times and edit stamps, and the module's own comment tables are dropped. Idempotent where the own tables are
already gone.
"""

from collections.abc import Sequence

from app.services.record_comment_migration import OwnComments, move_comments_down, move_comments_up

revision: str = "0228"
down_revision: str | None = "0227"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OWN = (
    OwnComments(
        "enhancement_request", "enhancement_requests", "request_id", "enhancement_request_comments",
        "enhancement_request_comment_files", has_organization=True,
    ),
)


def upgrade() -> None:
    for spec in _OWN:
        move_comments_up(spec)


def downgrade() -> None:
    for spec in reversed(_OWN):
        move_comments_down(spec)
