"""Personas, stakeholders and stakeholder needs: Retired becomes Withdrawn with a reason

Revision ID: 0236
Revises: 0235
Create Date: 2026-12-19

A record whose current version is `retired` becomes `withdrawn` with the reason Retired when it was ever active, else it
becomes `abandoned` (reason Other). A record that carries the archive flag becomes `withdrawn` (Retired) from `active` and
`abandoned` (Other) from `draft`; the archive columns are dropped. The downgrade maps each back by the reason kind and
restores the flag.
"""

from collections.abc import Sequence

from app.services import end_state_migration as esm

revision: str = "0236"
down_revision: str | None = "0235"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TYPES = (
    ("persona", "personas", "persona_versions", "persona_id", True),
    ("stakeholder", "stakeholders", "stakeholder_versions", "stakeholder_id", True),
    ("stakeholder_need", "stakeholder_needs", "stakeholder_need_versions", "need_id", False),
)


def upgrade() -> None:
    for artefact_type, record_table, version_table, fk, has_org in _TYPES:
        esm.migrate_versioned(
            artefact_type=artefact_type, record_table=record_table, version_table=version_table, fk=fk,
            approved_states=("active",), working_states=("draft",), withdrawn_from={"retired": "retired"},
            has_organization=has_org,
        )


def downgrade() -> None:
    for artefact_type, record_table, version_table, fk, _has_org in _TYPES:
        esm.unmigrate_versioned(
            artefact_type=artefact_type, record_table=record_table, version_table=version_table, fk=fk,
            by_kind={"retired": "retired"}, default="retired", abandoned_to="draft",
        )
