"""Traceability exceptions: Revoked becomes Withdrawn with a reason, Cancelled and Withdrawn become Abandoned

Revision ID: 0241
Revises: 0240
Create Date: 2026-12-19

A `withdrawn` exception (a request its requester ended before a decision) and a `cancelled` one become `abandoned`. A
`revoked` exception (an approved one that lost its cover) becomes `withdrawn` with the reason Revoked and its decision
comment as the note. `requested` becomes `under_review`. A record that carries the archive flag becomes `withdrawn`
(Retired) from `approved` and `abandoned` (Other) from `requested`; the archive columns are dropped. The downgrade maps
each back.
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
    esm.migrate_flat(
        artefact_type=_TYPE, table="traceability_exceptions", approved_states=("approved",), working_states=("requested",),
        withdrawn_from={"revoked": "revoked"}, abandoned_from={"withdrawn": "not_needed", "cancelled": "not_needed"},
        renames={"requested": "under_review"},
    )
    op.get_bind().execute(text(
        "UPDATE record_outcomes o SET note = NULLIF(r.decision_comment, '') FROM traceability_exceptions r "
        "WHERE o.artefact_type = :t AND o.artefact_id = r.id AND o.reason_kind = 'revoked'"
    ), {"t": _TYPE})
    esm.rename_lifecycle_config(_TYPE, {"requested": "under_review"})


def downgrade() -> None:
    esm.unmigrate_flat(
        artefact_type=_TYPE, table="traceability_exceptions", by_kind={"revoked": "revoked"}, default="revoked",
        abandoned_to="withdrawn", renames={"under_review": "requested"},
    )
    esm.rename_lifecycle_config(_TYPE, {"under_review": "requested"})
