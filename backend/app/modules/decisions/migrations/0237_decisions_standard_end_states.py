"""Decisions: Superseded becomes Withdrawn with the reason Superseded and the successor

Revision ID: 0237
Revises: 0236
Create Date: 2026-12-19

A Decision whose status is `superseded` becomes `withdrawn` with the reason Superseded; the successor is the Decision that
holds the `Supersedes` link to it. An approved Decision that carries the archive flag becomes `withdrawn` with the reason
Archived. The downgrade maps a Withdrawn Decision with the reason Superseded back to `superseded` and every other back to
`approved`.
"""

from collections.abc import Sequence

from app.services import end_state_migration as esm

revision: str = "0237"
down_revision: str | None = "0236"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SUCCESSOR = (
    "'decision'",
    "(SELECT l.source_id FROM artefact_links l JOIN requirement_link_type_definitions t ON t.id = l.link_type_id "
    "WHERE l.target_type = 'decision' AND l.target_id = r.id AND l.source_type = 'decision' "
    "AND t.forward_name = 'Supersedes' ORDER BY l.created_at, l.id LIMIT 1)",
)


def upgrade() -> None:
    esm.insert_outcomes(
        artefact_type="decision", from_sql="FROM decisions r", where_sql="r.status = 'superseded'", id_expr="r.id",
        project_expr="r.project_id", organization_expr="NULL", reason_kind="superseded", previous_state="approved",
        when_expr="r.updated_at", successor_sql=_SUCCESSOR,
    )
    esm.insert_outcomes(
        artefact_type="decision", from_sql="FROM decisions r", where_sql="r.status = 'approved' AND r.is_archived",
        id_expr="r.id", project_expr="r.project_id", organization_expr="NULL", reason_kind="archived",
        previous_state="approved", when_expr="COALESCE(r.archived_at, r.updated_at)",
    )
    esm.rename_states("decisions", "status", {"superseded": "withdrawn"})
    esm.rename_states("decisions", "status", {"approved": "withdrawn"}, where="is_archived")


def downgrade() -> None:
    esm.restore_outcomes(
        artefact_type="decision", table="decisions", column="status", by_kind={"superseded": "superseded"},
        withdrawn_default="approved",
    )
    esm.delete_outcomes("decision")
