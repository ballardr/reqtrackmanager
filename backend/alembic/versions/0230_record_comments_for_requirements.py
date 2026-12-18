"""Requirement, change request and action comments move to the shared comment tables

Revision ID: 0230
Revises: 0229
Create Date: 2026-12-18

Copies `review_comments`, `comment_files` and `comment_reactions` into `record_comments`, `record_comment_files` and
`record_comment_reactions` (types `requirement`, `change_request` and `requirement_action`), keeping every id, author,
time and edit stamp, then drops the three own tables. A comment whose record no longer exists has no owner and is not
copied. The downgrade recreates the tables and copies the ordinary comments back.
"""

from collections.abc import Sequence

from alembic import op
from app.services.record_comment_migration import OwnComments, move_comments_up

revision: str = "0230"
down_revision: str | None = "0229"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: (comment table value, artefact type, record table) of each commentable core record.
_TARGETS = (
    ("requirement", "requirement", "requirements"),
    ("change_request", "change_request", "change_requests"),
    ("action", "requirement_action", "requirement_actions"),
)


def upgrade() -> None:
    for index, (target, artefact_type, record_table) in enumerate(_TARGETS):
        move_comments_up(OwnComments(
            artefact_type=artefact_type, record_table=record_table, fk="target_id", comment_table="review_comments",
            file_table="comment_files", reaction_table="comment_reactions",
            row_filter=f"c.target_type = '{target}'", drop=index == len(_TARGETS) - 1,
        ))


def downgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS review_comments (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            target_type VARCHAR(20) NOT NULL,
            target_id UUID NOT NULL,
            author_id UUID NOT NULL REFERENCES users(id),
            body TEXT NOT NULL,
            edited_at TIMESTAMPTZ
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_review_comments_target ON review_comments (target_type, target_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS comment_files (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            comment_id UUID NOT NULL REFERENCES review_comments(id) ON DELETE CASCADE,
            file_id UUID NOT NULL REFERENCES file_assets(id) ON DELETE CASCADE,
            uploaded_by UUID NOT NULL REFERENCES users(id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_comment_files_comment_id ON comment_files (comment_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS comment_reactions (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            comment_id UUID NOT NULL REFERENCES review_comments(id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(id),
            CONSTRAINT comment_reactions_comment_id_user_id_key UNIQUE (comment_id, user_id)
        )
        """
    )
    for target, artefact_type, _ in _TARGETS:
        op.execute(
            f"""
            INSERT INTO review_comments (id, created_at, updated_at, target_type, target_id, author_id, body, edited_at)
            SELECT id, created_at, updated_at, '{target}', record_id, author_id, body, edited_at FROM record_comments
            WHERE artefact_type = '{artefact_type}' AND pin_id IS NULL AND author_id IS NOT NULL
            ON CONFLICT (id) DO NOTHING
            """
        )
    ids = "SELECT id FROM review_comments"
    op.execute(
        f"""
        INSERT INTO comment_files (id, created_at, updated_at, comment_id, file_id, uploaded_by)
        SELECT id, created_at, updated_at, comment_id, file_id, uploaded_by FROM record_comment_files
        WHERE comment_id IN ({ids}) AND uploaded_by IS NOT NULL ON CONFLICT (id) DO NOTHING
        """
    )
    op.execute(
        f"""
        INSERT INTO comment_reactions (id, created_at, updated_at, comment_id, user_id)
        SELECT id, created_at, updated_at, comment_id, user_id FROM record_comment_reactions
        WHERE comment_id IN ({ids}) ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        "DELETE FROM record_comments WHERE artefact_type IN ('requirement', 'change_request', 'requirement_action')"
    )
