"""Context & Strategy: standard end states for Strategy, Future State, Guiding Principle, Pain Point and Open Question

Revision ID: 0239
Revises: 0238
Create Date: 2026-12-19

Strategy, Future State and Guiding Principle: `superseded` and `retired` become `withdrawn` with the reason Superseded or
Retired (the successor is the record holding the `Supersedes` link to it); an approved or active record carrying the archive
flag becomes `withdrawn` with the reason Archived. Pain Point: `closed` becomes `completed`; `duplicate` becomes `rejected`
and names the record it duplicates as its successor; an Accepted or Addressed archived one becomes `withdrawn`. Open
Question: `resolved` becomes `completed` and `withdrawn` becomes `cancelled`. The downgrade restores each old value from the
overlay.
"""

from collections.abc import Sequence

from sqlalchemy import text

from alembic import op
from app.services import end_state_migration as esm

revision: str = "0239"
down_revision: str | None = "0238"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_VERSIONED = (
    ("strategy", "strategies", "strategy_versions", "strategy_id"),
    ("future_state", "future_states", "future_state_versions", "future_state_id"),
    ("guiding_principle", "guiding_principles", "guiding_principle_versions", "guiding_principle_id"),
)


def _link_successor(artefact_type: str, forward_name: str, record_side: str, successor_side: str) -> str:
    """SQL expression for the id at the other end of the first link of `forward_name` touching `o.artefact_id`."""
    return (
        "(SELECT l." + successor_side + "_id FROM artefact_links l JOIN requirement_link_type_definitions t "  # noqa: S608
        "ON t.id = l.link_type_id WHERE l." + record_side + "_type = '" + artefact_type + "' AND l." + record_side +
        "_id = o.artefact_id AND l." + successor_side + "_type = '" + artefact_type + "' AND t.forward_name = '" +
        forward_name + "' ORDER BY l.created_at, l.id LIMIT 1)"
    )


def upgrade() -> None:
    conn = op.get_bind()
    for artefact_type, record_table, version_table, fk in _VERSIONED:
        esm.migrate_versioned(
            artefact_type=artefact_type, record_table=record_table, version_table=version_table, fk=fk,
            approved_states=("approved", "active"), withdrawn_from={"superseded": "superseded", "retired": "retired"},
            never_approved_to="draft",
        )
        conn.execute(text(
            "UPDATE record_outcomes o SET successor_type = :t, successor_id = "
            + _link_successor(artefact_type, "Supersedes", "target", "source")
            + " WHERE o.artefact_type = :t AND o.reason_kind = 'superseded'"  # noqa: S608
        ), {"t": artefact_type})

    esm.insert_outcomes(
        artefact_type="pain_point", from_sql="FROM pain_points r", where_sql="r.status = 'duplicate'", id_expr="r.id",
        project_expr="r.project_id", organization_expr="NULL", reason_kind="", previous_state="triaged",
        when_expr="r.updated_at", end_kind="rejected",
    )
    conn.execute(text(
        "UPDATE record_outcomes o SET successor_type = 'pain_point', successor_id = "
        + _link_successor("pain_point", "Duplicate of", "source", "target")
        + " WHERE o.artefact_type = 'pain_point' AND o.end_kind = 'rejected'"  # noqa: S608
    ))
    esm.insert_outcomes(
        artefact_type="pain_point", from_sql="FROM pain_points r",
        where_sql="r.status IN ('accepted', 'addressed') AND r.is_archived", id_expr="r.id", project_expr="r.project_id",
        organization_expr="NULL", reason_kind="archived", previous_state="accepted",
        when_expr="COALESCE(r.archived_at, r.updated_at)",
    )
    conn.execute(text(
        "UPDATE record_outcomes o SET previous_state = r.status FROM pain_points r "
        "WHERE o.artefact_type = 'pain_point' AND o.artefact_id = r.id AND o.reason_kind = 'archived'"
    ))
    esm.rename_states("pain_points", "status", {"accepted": "withdrawn", "addressed": "withdrawn"}, where="is_archived")
    esm.rename_states("pain_points", "status", {"closed": "completed", "duplicate": "rejected"})
    esm.rename_states("open_questions", "status", {"resolved": "completed", "withdrawn": "cancelled"})


def downgrade() -> None:
    conn = op.get_bind()
    for artefact_type, _record_table, version_table, fk in _VERSIONED:
        esm.unmigrate_versioned(
            artefact_type=artefact_type, version_table=version_table, fk=fk,
            by_kind={"superseded": "superseded", "retired": "retired"}, default="retired",
        )
    esm.rename_states("open_questions", "status", {"cancelled": "withdrawn", "completed": "resolved"})
    conn.execute(text(
        "UPDATE pain_points r SET status = 'duplicate' FROM record_outcomes o "
        "WHERE o.artefact_type = 'pain_point' AND o.artefact_id = r.id AND o.end_kind = 'rejected' AND r.status = 'rejected'"
    ))
    conn.execute(text(
        "UPDATE pain_points r SET status = COALESCE(o.previous_state, 'accepted') FROM record_outcomes o "
        "WHERE o.artefact_type = 'pain_point' AND o.artefact_id = r.id AND r.status = 'withdrawn'"
    ))
    conn.execute(text("UPDATE pain_points SET status = 'accepted' WHERE status = 'withdrawn'"))
    esm.rename_states("pain_points", "status", {"completed": "closed"})
    esm.delete_outcomes("pain_point")
