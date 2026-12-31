"""Enhancement requests: Delivered becomes Completed, Declined and Duplicate become Rejected, archived Accepted becomes Withdrawn

Revision ID: 0240
Revises: 0239
Create Date: 2026-12-19

`delivered` becomes `completed` and `declined` becomes `rejected` in every version. A request whose current status is
`duplicate` becomes `rejected` with the canonical request of its active merge as its successor. An accepted request that
carries the archive flag becomes `withdrawn` with the reason Archived. The downgrade restores each old value from the overlay.
"""

from collections.abc import Sequence

from sqlalchemy import text

from alembic import op
from app.services import end_state_migration as esm

revision: str = "0240"
down_revision: str | None = "0239"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TYPE = "enhancement_request"


def upgrade() -> None:
    conn = op.get_bind()
    esm.insert_outcomes(
        artefact_type=_TYPE,
        from_sql="FROM enhancement_requests r JOIN enhancement_request_versions v ON v.request_id = r.id AND v.valid_to IS NULL",
        where_sql="v.status = 'duplicate'", id_expr="r.id", project_expr="r.project_id", organization_expr="r.organization_id",
        reason_kind="", previous_state="new", when_expr="v.created_at", end_kind="rejected",
    )
    conn.execute(text(
        "UPDATE record_outcomes o SET successor_type = :t, successor_id = m.canonical_id, previous_state = m.prior_status "
        "FROM enhancement_request_merges m WHERE o.artefact_type = :t AND o.end_kind = 'rejected' "
        "AND m.duplicate_id = o.artefact_id AND m.unmerged_at IS NULL"
    ), {"t": _TYPE})
    esm.migrate_versioned(
        artefact_type=_TYPE, record_table="enhancement_requests", version_table="enhancement_request_versions",
        fk="request_id", approved_states=("accepted",), working_states=("new", "under_review"),
        renames={"delivered": "completed", "declined": "rejected", "duplicate": "rejected"},
    )


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(text(
        "UPDATE enhancement_request_versions v SET status = 'duplicate' FROM record_outcomes o "
        "WHERE o.artefact_type = :t AND o.end_kind = 'rejected' AND v.request_id = o.artefact_id "
        "AND v.status = 'rejected' AND v.valid_to IS NULL"
    ), {"t": _TYPE})
    conn.execute(text(
        "DELETE FROM record_outcomes WHERE artefact_type = :t AND end_kind = 'rejected'"
    ), {"t": _TYPE})
    esm.unmigrate_versioned(
        artefact_type=_TYPE, record_table="enhancement_requests", version_table="enhancement_request_versions",
        fk="request_id", by_kind={}, default="accepted", abandoned_to="new",
    )
    esm.rename_states("enhancement_request_versions", "status", {"completed": "delivered"})
    esm.rename_states(
        "enhancement_request_versions", "status", {"rejected": "declined"},
    )
