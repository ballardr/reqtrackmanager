"""Architecture: Retired becomes Withdrawn with a reason

Revision ID: 0242
Revises: 0241
Create Date: 2026-12-19

For an element, a connection, a diagram and a state machine diagram: `retired` becomes `withdrawn` with the reason Retired,
and an `active` record carrying the archive flag becomes `withdrawn` with the reason Archived. The downgrade maps `withdrawn`
back to `retired` (an Archived one back to `active`, keeping the flag).
"""

from collections.abc import Sequence

from sqlalchemy import text

from alembic import op
from app.services import end_state_migration as esm

revision: str = "0242"
down_revision: str | None = "0241"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = (
    ("architecture_element", "architecture_elements", "r.organization_id"),
    ("architecture_connection", "architecture_connections", "NULL"),
    ("architecture_diagram", "architecture_diagrams", "NULL"),
    ("architecture_state_machine_diagram", "architecture_state_machine_diagrams", "NULL"),
)


def upgrade() -> None:
    for artefact_type, table, organization in _TABLES:
        for old, kind, where in (
            ("retired", "retired", "r.status = 'retired'"), ("active", "archived", "r.status = 'active' AND r.is_archived"),
        ):
            esm.insert_outcomes(
                artefact_type=artefact_type, from_sql=f"FROM {table} r", where_sql=where, id_expr="r.id",
                project_expr="r.project_id", organization_expr=organization, reason_kind=kind,
                previous_state="active", when_expr="COALESCE(r.archived_at, r.updated_at)" if old == "active" else "r.updated_at",
            )
        esm.rename_states(table, "status", {"retired": "withdrawn"})
        archived = (
            "is_archived AND id IN (SELECT artefact_id FROM record_outcomes "
            f"WHERE artefact_type = '{artefact_type}' AND reason_kind = 'archived')"
        )
        esm.rename_states(table, "status", {"active": "withdrawn"}, where=archived)


def downgrade() -> None:
    conn = op.get_bind()
    for artefact_type, table, _organization in _TABLES:
        conn.execute(text(
            f"UPDATE {table} r SET status = 'active' FROM record_outcomes o "  # noqa: S608
            "WHERE o.artefact_type = :t AND o.artefact_id = r.id AND o.reason_kind = 'archived' AND r.status = 'withdrawn'"
        ), {"t": artefact_type})
        esm.rename_states(table, "status", {"withdrawn": "retired"})
        esm.delete_outcomes(artefact_type)
