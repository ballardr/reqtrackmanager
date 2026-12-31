"""Compliance: evidence takes a status, the standard and mapping flags are renamed Withdrawn, versions and assessments take standard states

Revision ID: 0243
Revises: 0242
Create Date: 2026-12-21

Evidence gains `status` (`active` or `withdrawn`): an archived row becomes `withdrawn` with the reason Retired, and the archive
columns are dropped. A standard and a requirement mapping keep their flag under the name `is_withdrawn` (with `withdrawn_at` and
`withdrawn_by`). A standard version's `published` becomes `active` and `retired` becomes `withdrawn`. An assessment's
`not_assessed` and `requires_reassessment` both become `needs_assessment`. The downgrade maps each back (a merged assessment
state returns as `not_assessed`).

Table names, column names and conditions formatted into a statement are literals of this file (the reason for every
`nosemgrep`); values that come from rows are bound.
"""

from collections.abc import Sequence

from sqlalchemy import text

from alembic import op
from app.services import end_state_migration as esm

revision: str = "0243"
down_revision: str | None = "0242"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EVIDENCE = "compliance_evidence"
_RENAMED_FLAGS = (("compliance_standards", "is_archived"), ("compliance_requirement_mappings", "is_archived"))


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(text("ALTER TABLE compliance_evidence ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'active'"))
    if esm.column_exists(_EVIDENCE, "is_archived"):
        esm.insert_outcomes(
            artefact_type=_EVIDENCE, from_sql="FROM compliance_evidence r", where_sql="r.is_archived", id_expr="r.id",
            project_expr="r.project_id", organization_expr="NULL", reason_kind="retired", previous_state="active",
            when_expr="COALESCE(r.archived_at, r.updated_at)",
        )
        conn.execute(text("UPDATE compliance_evidence SET status = 'withdrawn' WHERE is_archived"))
        for column in ("is_archived", "archived_at", "archived_by"):
            # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
            conn.execute(text(f"ALTER TABLE compliance_evidence DROP COLUMN IF EXISTS {column}"))  # noqa: S608
    for table, _ in _RENAMED_FLAGS:
        for old, new in (("is_archived", "is_withdrawn"), ("archived_at", "withdrawn_at"), ("archived_by", "withdrawn_by")):
            if esm.column_exists(table, old):
                # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
                conn.execute(text(f"ALTER TABLE {table} RENAME COLUMN {old} TO {new}"))  # noqa: S608
    esm.rename_states("compliance_standard_versions", "status", {"published": "active", "retired": "withdrawn"})
    esm.rename_states(
        "project_compliance_requirements", "approval_state",
        {"not_assessed": "needs_assessment", "requires_reassessment": "needs_assessment"},
    )
    esm.rename_lifecycle_config(
        "project_compliance_requirement", {"not_assessed": "needs_assessment", "requires_reassessment": "needs_assessment"},
    )


def downgrade() -> None:
    conn = op.get_bind()
    esm.rename_lifecycle_config("project_compliance_requirement", {"needs_assessment": "not_assessed"})
    esm.rename_states("project_compliance_requirements", "approval_state", {"needs_assessment": "not_assessed"})
    esm.rename_states("compliance_standard_versions", "status", {"active": "published", "withdrawn": "retired"})
    for table, _ in _RENAMED_FLAGS:
        for old, new in (("is_withdrawn", "is_archived"), ("withdrawn_at", "archived_at"), ("withdrawn_by", "archived_by")):
            if esm.column_exists(table, old):
                # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
                conn.execute(text(f"ALTER TABLE {table} RENAME COLUMN {old} TO {new}"))  # noqa: S608
    esm.restore_flag(_EVIDENCE)
    conn.execute(text("UPDATE compliance_evidence SET is_archived = true WHERE status = 'withdrawn'"))
    conn.execute(text("ALTER TABLE compliance_evidence DROP COLUMN IF EXISTS status"))
    esm.delete_outcomes(_EVIDENCE)
