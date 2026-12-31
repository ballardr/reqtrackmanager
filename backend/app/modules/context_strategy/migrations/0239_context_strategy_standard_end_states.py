"""Context & Strategy: standard end states for Strategy, Future State, Guiding Principle, Pain Point and Open Question

Revision ID: 0239
Revises: 0238
Create Date: 2026-12-19

Strategy, Future State and Guiding Principle: `superseded` and `retired` become `withdrawn` with the reason Superseded or
Retired (the successor is the record holding the `Supersedes` link to it); `proposed` becomes `under_review` and `approved`
becomes `active`; a record carrying the archive flag becomes `withdrawn` (Retired) from an in-force state and `abandoned`
(Other) from a working one. Pain Point: `submitted` and `triaged` become `under_review`, `addressed` and `closed` become
`completed`; `duplicate` becomes `rejected` and names the record it duplicates as its successor; the archive flag becomes
an end state. Open Question: `resolved` becomes `completed`, `ready_for_decision` becomes `investigating`, `withdrawn` and
`cancelled` become `abandoned`. The archive columns are dropped; the downgrade restores each old value.

Table names, column names and conditions formatted into a statement are literals of this file (the reason for every
`nosemgrep`); values that come from rows are bound.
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
            approved_states=("approved", "active"), working_states=("draft", "proposed", "under_review"),
            withdrawn_from={"superseded": "superseded", "retired": "retired"},
            renames={"proposed": "under_review", "approved": "active"},
        )
        esm.rename_lifecycle_config(artefact_type, {"proposed": "under_review", "approved": "active"})
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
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
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(
        "UPDATE record_outcomes o SET successor_type = 'pain_point', successor_id = "
        + _link_successor("pain_point", "Duplicate of", "source", "target")
        + " WHERE o.artefact_type = 'pain_point' AND o.end_kind = 'rejected'"  # noqa: S608
    ))
    esm.migrate_flat(
        artefact_type="pain_point", table="pain_points", approved_states=("accepted",), working_states=("submitted", "triaged"),
        renames={
            "submitted": "under_review", "triaged": "under_review", "addressed": "completed", "closed": "completed",
            "duplicate": "rejected",
        },
    )
    esm.rename_lifecycle_config("pain_point", {"submitted": "under_review", "triaged": "under_review", "addressed": "completed"})
    esm.migrate_flat(
        artefact_type="open_question", table="open_questions", approved_states=(),
        working_states=("open", "investigating", "ready_for_decision"),
        abandoned_from={"withdrawn": "not_needed", "cancelled": "not_needed"},
        renames={"resolved": "completed", "ready_for_decision": "investigating"},
    )
    esm.rename_lifecycle_config("open_question", {"ready_for_decision": "investigating"})


def downgrade() -> None:
    conn = op.get_bind()
    for artefact_type, record_table, version_table, fk in _VERSIONED:
        esm.unmigrate_versioned(
            artefact_type=artefact_type, record_table=record_table, version_table=version_table, fk=fk,
            by_kind={"superseded": "superseded", "retired": "retired"}, default="retired", abandoned_to="draft",
            renames={"under_review": "proposed", "active": "approved"},
        )
        esm.rename_lifecycle_config(artefact_type, {"under_review": "proposed", "active": "approved"})
    esm.unmigrate_flat(
        artefact_type="open_question", table="open_questions", by_kind={}, default="completed", abandoned_to="withdrawn",
        renames={"completed": "resolved"},
    )
    conn.execute(text(
        "UPDATE pain_points r SET status = 'duplicate' FROM record_outcomes o "
        "WHERE o.artefact_type = 'pain_point' AND o.artefact_id = r.id AND o.end_kind = 'rejected' AND r.status = 'rejected'"
    ))
    esm.unmigrate_flat(
        artefact_type="pain_point", table="pain_points", by_kind={"retired": "accepted"}, default="accepted",
        abandoned_to="submitted", renames={"under_review": "submitted", "completed": "closed"},
    )
