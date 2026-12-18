"""Notifications about an organisation-owned record carry the organisation; subscriptions serve every record type

Revision ID: 0231
Revises: 0230
Create Date: 2026-12-18

Adds `notifications.organization_id`, set for a notification about a record the organisation owns (it has no
project), so the notification opens the organisation page of the record. Existing rows keep it empty.

Subscriptions serve every registered record type: `subscriptions.entity_type` is widened from 20 to 64 characters
(a module's type names are longer), and `project_id` / `organization_id` (exactly one) record the owner of the
subscribed record so a subscription is removed with its owner and when a person loses access to it. Existing rows
(requirements and change requests only) take their record's project; a row whose record no longer exists is deleted.
Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0231"
down_revision: str | None = "0230"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE notifications ADD COLUMN IF NOT EXISTS organization_id UUID "
        "REFERENCES organizations(id) ON DELETE CASCADE"
    )
    op.execute("ALTER TABLE subscriptions ALTER COLUMN entity_type TYPE VARCHAR(64)")
    op.execute(
        "ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS project_id UUID REFERENCES projects(id) ON DELETE CASCADE"
    )
    op.execute(
        "ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS organization_id UUID "
        "REFERENCES organizations(id) ON DELETE CASCADE"
    )
    op.execute(
        "UPDATE subscriptions s SET project_id = r.project_id FROM requirements r "
        "WHERE s.project_id IS NULL AND s.organization_id IS NULL AND s.entity_type = 'requirement' AND s.entity_id = r.id"
    )
    op.execute(
        "UPDATE subscriptions s SET project_id = c.project_id FROM change_requests c "
        "WHERE s.project_id IS NULL AND s.organization_id IS NULL AND s.entity_type = 'change_request' "
        "AND s.entity_id = c.id"
    )
    op.execute("DELETE FROM subscriptions WHERE project_id IS NULL AND organization_id IS NULL")
    op.execute(
        "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_subscriptions_one_owner') THEN "
        "ALTER TABLE subscriptions ADD CONSTRAINT ck_subscriptions_one_owner "
        "CHECK ((project_id IS NOT NULL) <> (organization_id IS NOT NULL)); END IF; END $$"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_subscriptions_project_id ON subscriptions (project_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_subscriptions_organization_id ON subscriptions (organization_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_subscriptions_entity ON subscriptions (entity_type, entity_id)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_subscriptions_entity")
    op.execute("DROP INDEX IF EXISTS ix_subscriptions_organization_id")
    op.execute("DROP INDEX IF EXISTS ix_subscriptions_project_id")
    op.execute("ALTER TABLE subscriptions DROP CONSTRAINT IF EXISTS ck_subscriptions_one_owner")
    op.execute("ALTER TABLE subscriptions DROP COLUMN IF EXISTS organization_id")
    op.execute("ALTER TABLE subscriptions DROP COLUMN IF EXISTS project_id")
    op.execute("ALTER TABLE notifications DROP COLUMN IF EXISTS organization_id")
