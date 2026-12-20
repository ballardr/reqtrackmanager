"""Link review policies: what a profile or a project does with a link whose other record left force

Revision ID: 0245
Revises: 0244
Create Date: 2026-12-20

Creates `governance_link_review_policies`, one row per owner (a profile or a project), dependant record type and link type
(a null type or link type covers every one). Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0245"
down_revision: str | None = "0244"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_link_review_policies (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            profile_id UUID REFERENCES governance_profiles(id) ON DELETE CASCADE,
            project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
            artefact_type VARCHAR(64),
            link_type_id UUID REFERENCES requirement_link_type_definitions(id) ON DELETE CASCADE,
            review_required BOOLEAN NOT NULL DEFAULT false,
            not_valid BOOLEAN NOT NULL DEFAULT false,
            notify BOOLEAN,
            CONSTRAINT ck_governance_link_review_policies_one_owner CHECK ((profile_id IS NULL) <> (project_id IS NULL))
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_link_review_policies_profile_id ON governance_link_review_policies (profile_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_link_review_policies_project_id ON governance_link_review_policies (project_id)")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_governance_link_review_policies_profile ON governance_link_review_policies "
        "(profile_id, artefact_type, link_type_id) NULLS NOT DISTINCT WHERE profile_id IS NOT NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_governance_link_review_policies_project ON governance_link_review_policies "
        "(project_id, artefact_type, link_type_id) NULLS NOT DISTINCT WHERE project_id IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS governance_link_review_policies")
