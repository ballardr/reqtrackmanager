"""Architecture: Retired becomes Withdrawn, Proposed becomes Under review, archived records take an end state

Revision ID: 0242
Revises: 0241
Create Date: 2026-12-19

For an element, a connection, a diagram and a state machine diagram: `retired` becomes `withdrawn` with the reason Retired,
`proposed` becomes `under_review`, and a record carrying the archive flag becomes `withdrawn` (Retired) from `active` and
`abandoned` (Other) from a working state; the archive columns are dropped. The downgrade maps each back.
"""

from collections.abc import Sequence

from app.services import end_state_migration as esm

revision: str = "0242"
down_revision: str | None = "0241"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = (
    ("architecture_element", "architecture_elements", True),
    ("architecture_connection", "architecture_connections", False),
    ("architecture_diagram", "architecture_diagrams", False),
    ("architecture_state_machine_diagram", "architecture_state_machine_diagrams", False),
)


def upgrade() -> None:
    for artefact_type, table, has_organization in _TABLES:
        esm.migrate_flat(
            artefact_type=artefact_type, table=table, approved_states=("active",), working_states=("draft", "proposed"),
            withdrawn_from={"retired": "retired"}, renames={"proposed": "under_review"}, has_organization=has_organization,
        )
        esm.rename_lifecycle_config(artefact_type, {"proposed": "under_review"})


def downgrade() -> None:
    for artefact_type, table, _has_organization in _TABLES:
        esm.unmigrate_flat(
            artefact_type=artefact_type, table=table, by_kind={"retired": "retired"}, default="active", abandoned_to="draft",
            renames={"under_review": "proposed"},
        )
        esm.rename_lifecycle_config(artefact_type, {"under_review": "proposed"})
