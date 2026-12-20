"""Risks: Closed becomes Completed, and an accepted risk that is archived becomes Withdrawn

Revision ID: 0238
Revises: 0237
Create Date: 2026-12-19

Every `closed` version becomes `completed`. A risk whose current version is `accepted` and which carries the archive flag
becomes `withdrawn` with the reason Archived. The downgrade maps `completed` back to `closed` and a Withdrawn version back to
the state its overlay recorded (`accepted` when none).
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
        approved_states=("accepted",), withdrawn_from={}, never_approved_to="identified", has_organization=False,
        renames={"closed": "completed"},
    )


def downgrade() -> None:
    esm.unmigrate_versioned(artefact_type="risk", version_table="risk_versions", fk="risk_id", by_kind={}, default="accepted")
    esm.rename_states("risk_versions", "status", {"completed": "closed"})
