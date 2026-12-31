"""Governance profiles may set stale record thresholds

Revision ID: 0251
Revises: 0250
Create Date: 2026-12-22

Creates `governance_stale_policies`, one row per profile and record type (or every type). No row is seeded: a profile asks for
nothing until an administrator sets it. Guarded so a database built from the current models passes. The downgrade drops the
table.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0251"
down_revision: str | None = "0250"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_stale_policies (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            profile_id UUID NOT NULL REFERENCES governance_profiles(id) ON DELETE CASCADE,
            artefact_type VARCHAR(64) NOT NULL,
            remind_after_days INTEGER NOT NULL,
            abandon_after_days INTEGER,
            post_comment BOOLEAN NOT NULL DEFAULT false,
            abandon_reason_id UUID REFERENCES end_reason_definitions(id) ON DELETE SET NULL,
            CONSTRAINT uq_governance_stale_policies_profile_type UNIQUE (profile_id, artefact_type),
            CONSTRAINT ck_governance_stale_policies_remind CHECK (remind_after_days >= 1),
            CONSTRAINT ck_governance_stale_policies_abandon CHECK (
                abandon_after_days IS NULL OR (abandon_after_days >= 2 AND abandon_after_days > remind_after_days)
            )
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_stale_policies_profile_id ON governance_stale_policies (profile_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS governance_stale_policies")
