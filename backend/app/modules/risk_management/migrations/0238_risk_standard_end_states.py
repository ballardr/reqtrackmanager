"""Risks: Closed becomes Completed, and the archive flag becomes an end state

Revision ID: 0238
Revises: 0237
Create Date: 2026-12-19

Every `closed` version becomes `completed`. A risk that carries the archive flag becomes `withdrawn` (Retired) from
`accepted` and `abandoned` (Other) from a working state; the archive columns are dropped. The downgrade maps each back.
"""

from collections.abc import Sequence

from app.services import end_state_migration as esm

revision: str = "0238"
down_revision: str | None = "0237"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    esm.migrate_versioned(
        artefact_type="risk", record_table="risks", version_table="risk_versions", fk="risk_id",
        approved_states=("accepted",),
        working_states=(
            "identified", "assessed", "treatment_planned", "treatment_in_progress", "mitigated", "transferred", "avoided",
            "realised",
        ),
        has_organization=False, renames={"closed": "completed"},
    )


def downgrade() -> None:
    esm.unmigrate_versioned(
        artefact_type="risk", record_table="risks", version_table="risk_versions", fk="risk_id", by_kind={}, default="accepted",
        abandoned_to="identified", renames={"completed": "closed"},
    )
