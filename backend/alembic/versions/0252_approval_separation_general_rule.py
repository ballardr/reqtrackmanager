"""
Module: alembic.versions.0252_approval_separation_general_rule

Adds `required` to the organisation's approval separation rules, so a record type can be excepted from the general rule
that covers every type. Every existing row states a requirement.
"""
from alembic import op

revision = "0252"
down_revision = "0251"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Adds the column; existing rows require a separate approver."""
    # The baseline migration creates the current models, so a new database already has the column.
    op.execute(
        "ALTER TABLE organization_approval_separation_requirements "
        "ADD COLUMN IF NOT EXISTS required BOOLEAN NOT NULL DEFAULT true"
    )


def downgrade() -> None:
    """Removes the rows that except a type, then the column."""
    op.execute("DELETE FROM organization_approval_separation_requirements WHERE required = false")
    op.drop_column("organization_approval_separation_requirements", "required")
