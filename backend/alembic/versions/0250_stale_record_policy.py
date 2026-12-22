"""Stale record handling: thresholds, reminders and the organisation system user

Revision ID: 0250
Revises: 0249
Create Date: 2026-12-22

Creates `organization_stale_policies`, `project_stale_policies` and `record_stale_reminders`, and adds
`service_user_profiles.is_system`. No policy row is seeded: a policy is off until an administrator sets one. Guarded so a
database built from the current models passes. The downgrade drops the tables and the column; a system user account
already created stays as an ordinary archived-looking service user without its flag, so the downgrade archives it.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0250"
down_revision: str | None = "0249"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _policy_table(name: str, owner_column: str, owner_table: str, constraint_prefix: str) -> str:
    return f"""
        CREATE TABLE IF NOT EXISTS {name} (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            {owner_column} UUID NOT NULL REFERENCES {owner_table}(id) ON DELETE CASCADE,
            artefact_type VARCHAR(64) NOT NULL,
            remind_after_days INTEGER,
            abandon_after_days INTEGER,
            post_comment BOOLEAN NOT NULL DEFAULT false,
            abandon_reason_id UUID REFERENCES end_reason_definitions(id) ON DELETE SET NULL,
            CONSTRAINT uq_{constraint_prefix}_owner_type UNIQUE ({owner_column}, artefact_type),
            CONSTRAINT ck_{constraint_prefix}_remind CHECK (remind_after_days IS NULL OR remind_after_days >= 1),
            CONSTRAINT ck_{constraint_prefix}_abandon CHECK (
                abandon_after_days IS NULL OR (abandon_after_days >= 2 AND
                (remind_after_days IS NULL OR abandon_after_days > remind_after_days))
            )
        )
    """


def upgrade() -> None:
    op.execute(_policy_table("organization_stale_policies", "organization_id", "organizations", "organization_stale_policies"))
    op.execute("CREATE INDEX IF NOT EXISTS ix_organization_stale_policies_organization_id ON organization_stale_policies (organization_id)")
    op.execute(_policy_table("project_stale_policies", "project_id", "projects", "project_stale_policies"))
    op.execute("CREATE INDEX IF NOT EXISTS ix_project_stale_policies_project_id ON project_stale_policies (project_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS record_stale_reminders (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            artefact_type VARCHAR(64) NOT NULL,
            artefact_id UUID NOT NULL,
            project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
            organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
            activity_at TIMESTAMPTZ NOT NULL,
            reminded_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_record_stale_reminders_record UNIQUE (artefact_type, artefact_id),
            CONSTRAINT ck_record_stale_reminders_one_owner CHECK ((project_id IS NOT NULL) <> (organization_id IS NOT NULL))
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_record_stale_reminders_project_id ON record_stale_reminders (project_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_record_stale_reminders_organization_id ON record_stale_reminders (organization_id)")
    op.execute("ALTER TABLE service_user_profiles ADD COLUMN IF NOT EXISTS is_system BOOLEAN NOT NULL DEFAULT false")


def downgrade() -> None:
    op.execute(
        "UPDATE users SET is_active = false, is_archived = true WHERE id IN "
        "(SELECT user_id FROM service_user_profiles WHERE is_system)"
    )
    op.execute("ALTER TABLE service_user_profiles DROP COLUMN IF EXISTS is_system")
    op.execute("DROP TABLE IF EXISTS record_stale_reminders")
    op.execute("DROP TABLE IF EXISTS project_stale_policies")
    op.execute("DROP TABLE IF EXISTS organization_stale_policies")
