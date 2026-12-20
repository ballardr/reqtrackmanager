"""Workflow Capture: Archived becomes Withdrawn or the archive flag, In review becomes Under review

Revision ID: 0243
Revises: 0242
Create Date: 2026-12-20

Adds the archive flag (`is_archived`, `archived_at`, `archived_by`). An `archived` workflow becomes `withdrawn` with the reason
Archived when an approved version exists in its history, otherwise `draft` carrying the flag. `in_review` becomes
`under_review`, in the workflows and in the lifecycle settings of the type. The downgrade turns every flagged or withdrawn
workflow back into `archived`, drops the flag and removes the overlay.
"""

from collections.abc import Sequence

from sqlalchemy import text

from alembic import op
from app.services import end_state_migration as esm

revision: str = "0243"
down_revision: str | None = "0242"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EVER_APPROVED = "EXISTS (SELECT 1 FROM workflow_versions v WHERE v.workflow_id = r.id AND v.event = 'approved')"


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(text("ALTER TABLE workflows ADD COLUMN IF NOT EXISTS is_archived boolean NOT NULL DEFAULT false"))
    conn.execute(text("ALTER TABLE workflows ADD COLUMN IF NOT EXISTS archived_at timestamptz"))
    conn.execute(text("ALTER TABLE workflows ADD COLUMN IF NOT EXISTS archived_by uuid REFERENCES users (id)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_workflows_is_archived ON workflows (is_archived)"))
    esm.insert_outcomes(
        artefact_type="workflow", from_sql="FROM workflows r", where_sql=f"r.status = 'archived' AND {_EVER_APPROVED}",
        id_expr="r.id", project_expr="r.project_id", organization_expr="r.organization_id", reason_kind="archived",
        previous_state="approved", when_expr="r.updated_at",
    )
    conn.execute(text(
        "UPDATE workflows SET is_archived = true, archived_at = updated_at WHERE status = 'archived'"
    ))
    conn.execute(text(
        "UPDATE workflows SET status = 'withdrawn' WHERE status = 'archived' "
        "AND id IN (SELECT artefact_id FROM record_outcomes WHERE artefact_type = 'workflow')"
    ))
    esm.rename_states("workflows", "status", {"archived": "draft", "in_review": "under_review"})
    esm.rename_lifecycle_config("workflow", {"in_review": "under_review"})


def downgrade() -> None:
    conn = op.get_bind()
    esm.rename_states("workflows", "status", {"under_review": "in_review"})
    esm.rename_states("workflows", "status", {"withdrawn": "archived"})
    conn.execute(text("UPDATE workflows SET status = 'archived' WHERE is_archived"))
    esm.delete_outcomes("workflow")
    esm.rename_lifecycle_config("workflow", {"under_review": "in_review"})
    conn.execute(text("DROP INDEX IF EXISTS ix_workflows_is_archived"))
    conn.execute(text("ALTER TABLE workflows DROP COLUMN IF EXISTS archived_by"))
    conn.execute(text("ALTER TABLE workflows DROP COLUMN IF EXISTS archived_at"))
    conn.execute(text("ALTER TABLE workflows DROP COLUMN IF EXISTS is_archived"))
