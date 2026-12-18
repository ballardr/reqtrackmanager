"""Record comment files and reactions: `record_comment_files`, `record_comment_reactions`

Revision ID: 0223
Revises: 0222
Create Date: 2026-12-18

Files attached to a comment of the shared `record_comments` table, and one user's reaction to a comment, so every
record type's comments can carry attachments and reactions through the shared tables. Each module that kept its own
comment tables moves its rows in its own migration (0224 onwards). Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0223"
down_revision: str | None = "0222"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS record_comment_files (
            id UUID PRIMARY KEY,
            comment_id UUID NOT NULL REFERENCES record_comments(id) ON DELETE CASCADE,
            file_id UUID NOT NULL REFERENCES file_assets(id) ON DELETE CASCADE,
            uploaded_by UUID REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_record_comment_files_comment_id ON record_comment_files (comment_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS record_comment_reactions (
            id UUID PRIMARY KEY,
            comment_id UUID NOT NULL REFERENCES record_comments(id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_record_comment_reactions_comment_user UNIQUE (comment_id, user_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_record_comment_reactions_comment_id ON record_comment_reactions (comment_id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS record_comment_reactions")
    op.execute("DROP TABLE IF EXISTS record_comment_files")
