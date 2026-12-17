"""Approval policies limited to one sub-type of a record type

Revision ID: 0221
Revises: 0220
Create Date: 2026-12-14

An approval policy row may name a sub-type (a requirement type, a decision type or a workflow type) so that who may approve
differs by the kind of record. A null sub-type is the whole record type, so every existing row keeps its meaning. The
single uniqueness of an owner and a type is split into two partial unique indexes (the whole-type row and the rows of a
sub-type), since a unique constraint treats nulls as distinct. Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0221"
down_revision: str | None = "0220"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "governance_approval_policies"


def upgrade() -> None:
    op.execute(f"ALTER TABLE {_TABLE} ADD COLUMN IF NOT EXISTS subtype VARCHAR(200)")
    for owner in ("profile", "project"):
        column = f"{owner}_id"
        op.execute(f"ALTER TABLE {_TABLE} DROP CONSTRAINT IF EXISTS uq_governance_approval_policies_{owner}")
        op.execute(f"DROP INDEX IF EXISTS uq_governance_approval_policies_{owner}")
        op.execute(
            f"CREATE UNIQUE INDEX IF NOT EXISTS uq_governance_approval_policies_{owner} ON {_TABLE} ({column}, artefact_type) "
            f"WHERE {column} IS NOT NULL AND subtype IS NULL"
        )
        op.execute(
            f"CREATE UNIQUE INDEX IF NOT EXISTS uq_governance_approval_policies_{owner}_subtype "
            f"ON {_TABLE} ({column}, artefact_type, subtype) WHERE {column} IS NOT NULL AND subtype IS NOT NULL"
        )


def downgrade() -> None:
    for owner in ("profile", "project"):
        column = f"{owner}_id"
        op.execute(f"DROP INDEX IF EXISTS uq_governance_approval_policies_{owner}_subtype")
        op.execute(f"DROP INDEX IF EXISTS uq_governance_approval_policies_{owner}")
        op.execute(f"DELETE FROM {_TABLE} WHERE subtype IS NOT NULL AND {column} IS NOT NULL")
        op.execute(f"ALTER TABLE {_TABLE} ADD CONSTRAINT uq_governance_approval_policies_{owner} UNIQUE ({column}, artefact_type)")
    op.execute(f"ALTER TABLE {_TABLE} DROP COLUMN IF EXISTS subtype")
