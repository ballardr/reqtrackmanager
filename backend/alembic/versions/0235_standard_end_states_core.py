"""Standard end states: the shared overlay, the reason vocabulary, the reinstate windows, and the core types

Revision ID: 0235
Revises: 0234
Create Date: 2026-12-19

Adds `record_outcomes` (the reason, note, successor and previous state of a Withdrawn record), the two-tier withdrawal
reason vocabulary (`end_reason_definitions`, `project_end_reasons`), the reinstate window settings of an
organisation and of a project, and `requirement_action_results` (an action's Passed or Failed result per requirement it
serves). Every organisation receives one reason name per kind.

Data of the core types: a requirement whose status is `archived` becomes Withdrawn (reason Retired) when an approved
version exists in its history, otherwise Abandoned; a requirement that carries the archive flag becomes Withdrawn (Retired)
from `approved` and Abandoned from a working state; `reviewed` becomes `under_review`; a change request `submitted` or
`in_review` becomes `under_review` and a pulled-back `withdrawn` one becomes `abandoned`. An action takes a status (`active`
or `withdrawn`) in place of its archive flag. An action's outcome moves to its results: Completed becomes Passed and Failed becomes Failed on every
requirement the action serves (one row with no requirement for an action that serves none), then the outcome columns are
dropped. Guarded so a database built from the current models passes. The downgrade maps each back.
"""

from collections.abc import Sequence

from sqlalchemy import text

from alembic import op
from app.services import end_state_migration as esm

revision: str = "0235"
down_revision: str | None = "0234"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _create_tables() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS record_outcomes (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            artefact_type VARCHAR(64) NOT NULL,
            artefact_id UUID NOT NULL,
            project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
            organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
            end_kind VARCHAR(16) NOT NULL,
            reason_definition_id UUID,
            reason_kind VARCHAR(16),
            reason_name VARCHAR(100),
            note VARCHAR(1000),
            successor_type VARCHAR(64),
            successor_id UUID,
            previous_state VARCHAR(40),
            previous_version_id UUID,
            acted_by UUID REFERENCES users(id) ON DELETE SET NULL,
            CONSTRAINT uq_record_outcomes_record UNIQUE (artefact_type, artefact_id),
            CONSTRAINT ck_record_outcomes_one_owner CHECK ((project_id IS NOT NULL) <> (organization_id IS NOT NULL))
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_record_outcomes_project_id ON record_outcomes (project_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_record_outcomes_organization_id ON record_outcomes (organization_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS end_reason_definitions (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            name VARCHAR(100) NOT NULL,
            kind VARCHAR(16) NOT NULL,
            end_kind VARCHAR(16),
            sort_order INTEGER NOT NULL DEFAULT 0,
            is_active BOOLEAN NOT NULL DEFAULT true,
            CONSTRAINT uq_end_reason_definitions_org_name UNIQUE (organization_id, name)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS project_end_reasons (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            org_type_id UUID REFERENCES end_reason_definitions(id) ON DELETE SET NULL,
            name_override VARCHAR(100),
            display_order_override INTEGER,
            is_enabled BOOLEAN NOT NULL DEFAULT true,
            kind VARCHAR(16),
            end_kind VARCHAR(16),
            CONSTRAINT uq_project_end_reasons_project_org UNIQUE (project_id, org_type_id),
            CONSTRAINT ck_project_end_reasons_local_has_name_and_kind CHECK (
                org_type_id IS NOT NULL OR (name_override IS NOT NULL AND kind IS NOT NULL)
            )
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS project_reinstate_windows (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            days INTEGER,
            CONSTRAINT uq_project_reinstate_windows_project UNIQUE (project_id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS organization_reinstate_windows (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            days INTEGER,
            CONSTRAINT uq_organization_reinstate_windows_org UNIQUE (organization_id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS requirement_action_results (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            action_id UUID NOT NULL REFERENCES requirement_actions(id) ON DELETE CASCADE,
            requirement_id UUID REFERENCES requirements(id) ON DELETE CASCADE,
            result VARCHAR(10) NOT NULL,
            note VARCHAR(1000),
            recorded_by UUID REFERENCES users(id) ON DELETE SET NULL,
            recorded_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_requirement_action_results_use UNIQUE (action_id, requirement_id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_requirement_action_results_action_id ON requirement_action_results (action_id)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_requirement_action_results_requirement_id ON requirement_action_results (requirement_id)"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_requirement_action_results_unlinked "
        "ON requirement_action_results (action_id) WHERE requirement_id IS NULL"
    )


def _move_requirements() -> None:
    """Requirement states and the archive flag onto the standard end states (see `migrate_versioned`)."""
    esm.migrate_versioned(
        artefact_type="requirement", record_table="requirements", version_table="requirement_versions",
        fk="requirement_id", approved_states=("approved",), working_states=("draft", "reviewed"),
        withdrawn_from={"archived": "retired"}, renames={"reviewed": "under_review"}, has_organization=False,
    )
    esm.rename_lifecycle_config("requirement", {"reviewed": "under_review"})


def _move_change_requests() -> None:
    """`submitted` and `in_review` merge into `under_review`; a pulled-back request (`withdrawn`) is Abandoned."""
    esm.migrate_flat(
        artefact_type="change_request", table="change_requests", approved_states=("approved",),
        working_states=("draft", "submitted", "in_review"), abandoned_from={"withdrawn": "not_needed"},
        renames={"submitted": "under_review", "in_review": "under_review"}, flag_column=None,
    )
    esm.rename_lifecycle_config("change_request", {"submitted": "under_review", "in_review": "under_review"})


def _move_actions_status() -> None:
    """An action takes a status (Active, Withdrawn) in place of its archive flag."""
    op.execute("ALTER TABLE requirement_actions ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'active'")
    if esm.column_exists("requirement_actions", "is_archived"):
        conn = op.get_bind()
        esm.insert_outcomes(
            artefact_type="requirement_action", from_sql="FROM requirement_actions r", where_sql="r.is_archived",
            id_expr="r.id", project_expr="r.project_id", organization_expr="NULL", reason_kind="retired",
            previous_state="active", when_expr="COALESCE(r.archived_at, r.updated_at)",
        )
        conn.execute(text("UPDATE requirement_actions SET status = 'withdrawn' WHERE is_archived"))
        for column in ("is_archived", "archived_at", "archived_by"):
            op.execute(f"ALTER TABLE requirement_actions DROP COLUMN IF EXISTS {column}")


def _move_actions_up() -> None:
    """Moves each action's outcome to one result per requirement it serves, then drops the outcome columns."""
    if not esm.column_exists("requirement_actions", "outcome_status"):
        return
    conn = op.get_bind()
    conn.execute(text(
        """
        INSERT INTO requirement_action_results (id, created_at, updated_at, action_id, requirement_id, result, recorded_by, recorded_at)
        SELECT gen_random_uuid(), now(), now(), a.id, l.target_id,
               CASE a.outcome_status WHEN 'failed' THEN 'failed' ELSE 'passed' END, a.completed_by,
               COALESCE(a.completed_at, a.updated_at)
        FROM requirement_actions a
        JOIN artefact_links l ON l.source_type = 'requirement_action' AND l.source_id = a.id AND l.target_type = 'requirement'
        WHERE a.outcome_status IN ('completed', 'failed')
        ON CONFLICT DO NOTHING
        """
    ))
    conn.execute(text(
        """
        INSERT INTO requirement_action_results (id, created_at, updated_at, action_id, requirement_id, result, recorded_by, recorded_at)
        SELECT gen_random_uuid(), now(), now(), a.id, NULL,
               CASE a.outcome_status WHEN 'failed' THEN 'failed' ELSE 'passed' END, a.completed_by,
               COALESCE(a.completed_at, a.updated_at)
        FROM requirement_actions a
        WHERE a.outcome_status IN ('completed', 'failed')
          AND NOT EXISTS (
              SELECT 1 FROM artefact_links l
              WHERE l.source_type = 'requirement_action' AND l.source_id = a.id AND l.target_type = 'requirement'
          )
        ON CONFLICT DO NOTHING
        """
    ))
    op.execute("ALTER TABLE requirement_actions DROP COLUMN IF EXISTS outcome_status")
    op.execute("ALTER TABLE requirement_actions DROP COLUMN IF EXISTS completed_at")
    op.execute("ALTER TABLE requirement_actions DROP COLUMN IF EXISTS completed_by")


def upgrade() -> None:
    _create_tables()
    esm.seed_reasons()
    _move_requirements()
    _move_change_requests()
    _move_actions_up()
    _move_actions_status()


def downgrade() -> None:
    conn = op.get_bind()
    op.execute("ALTER TABLE requirement_actions ADD COLUMN IF NOT EXISTS outcome_status VARCHAR(20) NOT NULL DEFAULT 'pending'")
    op.execute("ALTER TABLE requirement_actions ADD COLUMN IF NOT EXISTS completed_at TIMESTAMPTZ")
    op.execute("ALTER TABLE requirement_actions ADD COLUMN IF NOT EXISTS completed_by UUID REFERENCES users(id)")
    conn.execute(text(
        """
        UPDATE requirement_actions a SET
            outcome_status = CASE WHEN EXISTS (SELECT 1 FROM requirement_action_results r WHERE r.action_id = a.id AND r.result = 'failed')
                                  THEN 'failed' ELSE 'completed' END,
            completed_at = (SELECT max(r.recorded_at) FROM requirement_action_results r WHERE r.action_id = a.id),
            completed_by = (SELECT r.recorded_by FROM requirement_action_results r WHERE r.action_id = a.id
                            ORDER BY r.recorded_at DESC, r.id LIMIT 1)
        WHERE EXISTS (SELECT 1 FROM requirement_action_results r WHERE r.action_id = a.id)
        """
    ))
    esm.unmigrate_flat(
        artefact_type="change_request", table="change_requests", by_kind={}, default="approved", abandoned_to="withdrawn",
        renames={"under_review": "in_review"}, flagged=False,
    )
    esm.rename_lifecycle_config("change_request", {"under_review": "in_review"})
    esm.unmigrate_versioned(
        artefact_type="requirement", record_table="requirements", version_table="requirement_versions",
        fk="requirement_id", by_kind={"retired": "archived"}, default="archived", abandoned_to="draft",
        renames={"under_review": "reviewed"},
    )
    esm.rename_lifecycle_config("requirement", {"under_review": "reviewed"})
    esm.restore_flag("requirement_actions")
    conn.execute(text("UPDATE requirement_actions SET is_archived = true WHERE status = 'withdrawn'"))
    op.execute("ALTER TABLE requirement_actions DROP COLUMN IF EXISTS status")
    esm.delete_outcomes("requirement_action")
    op.execute("DROP TABLE IF EXISTS requirement_action_results")
    op.execute("DROP TABLE IF EXISTS organization_reinstate_windows")
    op.execute("DROP TABLE IF EXISTS project_reinstate_windows")
    op.execute("DROP TABLE IF EXISTS project_end_reasons")
    op.execute("DROP TABLE IF EXISTS end_reason_definitions")
    op.execute("DROP TABLE IF EXISTS record_outcomes")
