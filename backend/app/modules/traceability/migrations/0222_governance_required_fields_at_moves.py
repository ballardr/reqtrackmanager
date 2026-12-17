"""Required fields checked when a record moves forward, and limited to one sub-type

Revision ID: 0222
Revises: 0221
Create Date: 2026-12-15

A baseline policy may ask its checks to run when a record moves forward on its state path (`applies_to_moves`), and a
required field may name a sub-type (a requirement, decision or workflow type) so that the field is required of that kind
of record only. A null sub-type is every record of the type, so every existing row keeps its meaning. The single
uniqueness of a policy, a type and a field is split into two partial unique indexes (the whole-type row and the rows of a
sub-type), since a unique constraint treats nulls as distinct. Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0222"
down_revision: str | None = "0221"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_POLICIES = "governance_baseline_policies"
_FIELDS = "governance_baseline_required_fields"
_CHECK = "ck_governance_baseline_policies_applies"


def upgrade() -> None:
    op.execute(f"ALTER TABLE {_POLICIES} ADD COLUMN IF NOT EXISTS applies_to_moves BOOLEAN NOT NULL DEFAULT FALSE")
    op.execute(f"ALTER TABLE {_POLICIES} DROP CONSTRAINT IF EXISTS {_CHECK}")
    op.execute(
        f"ALTER TABLE {_POLICIES} ADD CONSTRAINT {_CHECK} "
        "CHECK (applies_to_stage OR applies_to_manual OR applies_to_moves OR approval_checks <> 'off')"
    )
    op.execute(f"ALTER TABLE {_FIELDS} ADD COLUMN IF NOT EXISTS subtype VARCHAR(200)")
    op.execute(f"ALTER TABLE {_FIELDS} DROP CONSTRAINT IF EXISTS uq_governance_baseline_required_fields")
    op.execute("DROP INDEX IF EXISTS uq_governance_baseline_required_fields")
    op.execute(
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_governance_baseline_required_fields ON {_FIELDS} "
        "(policy_id, artefact_type, field_key) WHERE subtype IS NULL"
    )
    op.execute(
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_governance_baseline_required_fields_subtype ON {_FIELDS} "
        "(policy_id, artefact_type, subtype, field_key) WHERE subtype IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_governance_baseline_required_fields_subtype")
    op.execute("DROP INDEX IF EXISTS uq_governance_baseline_required_fields")
    op.execute(f"DELETE FROM {_FIELDS} WHERE subtype IS NOT NULL")
    op.execute(
        f"ALTER TABLE {_FIELDS} ADD CONSTRAINT uq_governance_baseline_required_fields UNIQUE (policy_id, artefact_type, field_key)"
    )
    op.execute(f"ALTER TABLE {_FIELDS} DROP COLUMN IF EXISTS subtype")
    op.execute(f"DELETE FROM {_POLICIES} WHERE NOT (applies_to_stage OR applies_to_manual OR approval_checks <> 'off')")
    op.execute(f"ALTER TABLE {_POLICIES} DROP CONSTRAINT IF EXISTS {_CHECK}")
    op.execute(
        f"ALTER TABLE {_POLICIES} ADD CONSTRAINT {_CHECK} CHECK (applies_to_stage OR applies_to_manual OR approval_checks <> 'off')"
    )
    op.execute(f"ALTER TABLE {_POLICIES} DROP COLUMN IF EXISTS applies_to_moves")
