"""Comments of the Stakeholders records move to the shared record comment tables

Revision ID: 0226
Revises: 0225
Create Date: 2026-12-18

The stakeholders comments and their files are copied into `record_comments` and `record_comment_files` with their ids,
authors, times and edit stamps, and the module's own comment tables are dropped. Idempotent where the own tables are
already gone.
"""

from collections.abc import Sequence

from app.services.record_comment_migration import OwnComments, move_comments_down, move_comments_up

revision: str = "0226"
down_revision: str | None = "0225"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OWN = (
    OwnComments("persona", "personas", "persona_id", "persona_comments", "persona_comment_files", has_organization=True),
    OwnComments("stakeholder", "stakeholders", "stakeholder_id", "stakeholder_comments", "stakeholder_comment_files", has_organization=True),
    OwnComments("stakeholder_need", "stakeholder_needs", "need_id", "stakeholder_need_comments", "stakeholder_need_comment_files"),
    OwnComments("engagement", "engagements", "engagement_id", "engagement_comments", "engagement_comment_files"),
)


def upgrade() -> None:
    for spec in _OWN:
        move_comments_up(spec)


def downgrade() -> None:
    for spec in reversed(_OWN):
        move_comments_down(spec)
