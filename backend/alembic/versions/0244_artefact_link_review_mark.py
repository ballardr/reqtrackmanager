"""Link review marks: a link to a record that left force carries a mark until a person handles it

Revision ID: 0244
Revises: 0243
Create Date: 2026-12-20

Adds `review_end`, `review_kind`, `review_state` and `review_marked_at` to `artefact_links`, set together or all null.
Existing links get no mark: a mark records an event (a record leaving force) that has not been seen for them, and a
person would have no way to tell a stale mark from a current one. The downgrade drops the columns.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0244"
down_revision: str | None = "0243"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE artefact_links ADD COLUMN IF NOT EXISTS review_end VARCHAR(6)")
    op.execute("ALTER TABLE artefact_links ADD COLUMN IF NOT EXISTS review_kind VARCHAR(16)")
    op.execute("ALTER TABLE artefact_links ADD COLUMN IF NOT EXISTS review_state VARCHAR(64)")
    op.execute("ALTER TABLE artefact_links ADD COLUMN IF NOT EXISTS review_marked_at TIMESTAMPTZ")
    op.execute("ALTER TABLE artefact_links DROP CONSTRAINT IF EXISTS ck_artefact_links_review_mark_together")
    op.execute(
        "ALTER TABLE artefact_links ADD CONSTRAINT ck_artefact_links_review_mark_together CHECK ("
        "(review_end IS NULL) = (review_kind IS NULL) AND (review_end IS NULL) = (review_state IS NULL) "
        "AND (review_end IS NULL) = (review_marked_at IS NULL))"
    )
    op.execute("ALTER TABLE artefact_links DROP CONSTRAINT IF EXISTS ck_artefact_links_review_end")
    op.execute(
        "ALTER TABLE artefact_links ADD CONSTRAINT ck_artefact_links_review_end "
        "CHECK (review_end IS NULL OR review_end IN ('source', 'target'))"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_artefact_links_review ON artefact_links (source_type, source_id, target_type, target_id) "
        "WHERE review_end IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_artefact_links_review")
    op.execute("ALTER TABLE artefact_links DROP CONSTRAINT IF EXISTS ck_artefact_links_review_end")
    op.execute("ALTER TABLE artefact_links DROP CONSTRAINT IF EXISTS ck_artefact_links_review_mark_together")
    for column in ("review_marked_at", "review_state", "review_kind", "review_end"):
        op.execute(f"ALTER TABLE artefact_links DROP COLUMN IF EXISTS {column}")
