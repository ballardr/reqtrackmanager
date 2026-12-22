"""Decisions: Superseded becomes Withdrawn with the reason Superseded and the successor

Revision ID: 0237
Revises: 0236
Create Date: 2026-12-19

A Decision whose status is `superseded` becomes `withdrawn` with the reason Superseded; the successor is the Decision that
holds the `Supersedes` link to it. `proposed` becomes `under_review`. A Decision that carries the archive flag becomes
`withdrawn` (Retired) from `approved` and `abandoned` (Other) from a working state; the archive columns are dropped. The
downgrade maps each back.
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
    esm.migrate_flat(
        artefact_type="decision", table="decisions", approved_states=("approved",), working_states=("draft", "proposed", "under_review"),
        withdrawn_from={"superseded": "superseded"}, renames={"proposed": "under_review"},
        successors={"superseded": _SUCCESSOR},
    )
    esm.rename_lifecycle_config("decision", {"proposed": "under_review"})


def downgrade() -> None:
    esm.unmigrate_flat(
        artefact_type="decision", table="decisions", by_kind={"superseded": "superseded"}, default="approved",
        abandoned_to="draft", renames={"under_review": "proposed"},
    )
    esm.rename_lifecycle_config("decision", {"under_review": "proposed"})
