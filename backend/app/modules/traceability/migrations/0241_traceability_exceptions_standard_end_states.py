"""Traceability exceptions: Revoked becomes Withdrawn with a reason, Withdrawn becomes Cancelled

Revision ID: 0241
Revises: 0240
Create Date: 2026-12-19

A `withdrawn` exception (a request its requester ended before a decision) becomes `cancelled`. A `revoked` exception (an
approved one that lost its cover) becomes `withdrawn` with the reason Revoked and its decision comment as the note. The
downgrade maps `withdrawn` back to `revoked` and `cancelled` back to `withdrawn`.
"""

from collections.abc import Sequence

from sqlalchemy import text

from alembic import op
from app.services import end_state_migration as esm

revision: str = "0241"
down_revision: str | None = "0240"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TYPE = "traceability_exception"


def upgrade() -> None:
    esm.insert_outcomes(
        artefact_type=_TYPE, from_sql="FROM traceability_exceptions r", where_sql="r.status = 'revoked'", id_expr="r.id",
        project_expr="r.project_id", organization_expr="NULL", reason_kind="revoked", previous_state="approved",
        when_expr="COALESCE(r.decided_at, r.updated_at)",
    )
    op.get_bind().execute(text(
        "UPDATE record_outcomes o SET note = NULLIF(r.decision_comment, '') FROM traceability_exceptions r "
        "WHERE o.artefact_type = :t AND o.artefact_id = r.id"
    ), {"t": _TYPE})
    esm.rename_states("traceability_exceptions", "status", {"withdrawn": "cancelled", "revoked": "withdrawn"})


def downgrade() -> None:
    esm.rename_states("traceability_exceptions", "status", {"withdrawn": "revoked", "cancelled": "withdrawn"})
    esm.delete_outcomes(_TYPE)
