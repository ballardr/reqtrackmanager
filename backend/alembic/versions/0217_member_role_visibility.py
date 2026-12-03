"""Member role visibility: who may see members' effective roles in a project

Revision ID: 0217
Revises: 0216
Create Date: 2026-12-03

Adds `organizations.member_role_visibility` (default `managers`), `organizations.member_role_visibility_enforced` (default
false) and the nullable `projects.member_role_visibility` (null follows the nearest ancestor, then the organisation). Every
existing organisation and project resolves to managers only, so nothing is widened on upgrade. Guarded so a database built
from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0217"
down_revision: str | None = "0216"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE organizations ADD COLUMN IF NOT EXISTS member_role_visibility VARCHAR(10) NOT NULL DEFAULT 'managers'")
    op.execute(
        "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS member_role_visibility_enforced BOOLEAN NOT NULL DEFAULT false"
    )
    op.execute("ALTER TABLE projects ADD COLUMN IF NOT EXISTS member_role_visibility VARCHAR(10)")


def downgrade() -> None:
    op.execute("ALTER TABLE projects DROP COLUMN IF EXISTS member_role_visibility")
    op.execute("ALTER TABLE organizations DROP COLUMN IF EXISTS member_role_visibility_enforced")
    op.execute("ALTER TABLE organizations DROP COLUMN IF EXISTS member_role_visibility")
