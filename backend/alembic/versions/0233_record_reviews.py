"""Review dates for the approved-record types: one shared `record_reviews` table

Revision ID: 0233
Revises: 0232
Create Date: 2026-12-19

Adds `record_reviews`, the review schedule of a record of any registered artefact type that has a review date
(`ModuleDefinition.review_dates`): the next review date, the reviewer (a user or a group), the last review recorded
and the two reminder stamps. Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0233"
down_revision: str | None = "0232"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS record_reviews (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            artefact_type VARCHAR(64) NOT NULL,
            artefact_id UUID NOT NULL,
            project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
            organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
            review_date DATE,
            reviewer_type VARCHAR(20),
            reviewer_id UUID,
            last_reviewed_at TIMESTAMPTZ,
            last_reviewed_by UUID REFERENCES users(id) ON DELETE SET NULL,
            last_review_note VARCHAR(500),
            due_notified_for DATE,
            overdue_notified_for DATE,
            CONSTRAINT uq_record_reviews_record UNIQUE (artefact_type, artefact_id),
            CONSTRAINT ck_record_reviews_one_owner CHECK ((project_id IS NOT NULL) <> (organization_id IS NOT NULL)),
            CONSTRAINT ck_reviewer_principal CHECK (
                (reviewer_type IS NULL OR reviewer_type IN ('user', 'org_group', 'project_group'))
                AND (reviewer_type IS NULL) = (reviewer_id IS NULL)
            )
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_record_reviews_project_due ON record_reviews (project_id, artefact_type, review_date)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_record_reviews_organization_due "
        "ON record_reviews (organization_id, artefact_type, review_date)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS record_reviews")
