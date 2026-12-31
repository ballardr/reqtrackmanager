"""Decision types gain an organisation tier

Revision ID: 0232
Revises: 0231
Create Date: 2026-12-19

`decision_type_definitions` held one project's own types. It becomes the organisation's list (`organization_id`,
`name`, `sort_order`, `is_active`) and the project rows move to `project_decision_types` (a passthrough of an
organisation type, with an optional rename, reorder or disable, or a type of the project's own), which Decisions keep
referencing by the same ids.

Existing data keeps the list each project sees: every organisation receives the five default types; a project row
whose name is one of them becomes a passthrough of it (keeping its order when that differs); every other row becomes
a project-local type; a default a project did not have is hidden there (`project_definition_suppressions`), so no
project gains or loses a type on upgrade. Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from sqlalchemy import text

from alembic import op

revision: str = "0232"
down_revision: str | None = "0231"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DEFAULT_NAMES = ("Architecture", "Design", "Engineering", "Strategy", "Operational")
_KIND = "decision_type"


def _table_exists(name: str) -> bool:
    return bool(op.get_bind().execute(text("SELECT to_regclass(:n) IS NOT NULL"), {"n": name}).scalar())


def upgrade() -> None:
    if _table_exists("project_decision_types") or not _table_exists("decision_type_definitions"):
        return
    op.execute("ALTER TABLE decision_type_definitions RENAME TO project_decision_types")
    op.execute("ALTER TABLE project_decision_types DROP CONSTRAINT IF EXISTS decision_type_definitions_project_id_name_key")
    op.execute(
        """
        CREATE TABLE decision_type_definitions (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            name VARCHAR(100) NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0,
            is_active BOOLEAN NOT NULL DEFAULT true,
            CONSTRAINT uq_decision_type_definitions_org_name UNIQUE (organization_id, name)
        )
        """
    )
    for order, name in enumerate(_DEFAULT_NAMES):
        op.get_bind().execute(
            text(
                "INSERT INTO decision_type_definitions (organization_id, name, sort_order) "
                "SELECT id, :name, :order FROM organizations"
            ),
            {"name": name, "order": order},
        )
    op.execute("ALTER TABLE project_decision_types ADD COLUMN org_type_id UUID")
    op.execute("ALTER TABLE project_decision_types ADD COLUMN name_override VARCHAR(100)")
    op.execute("ALTER TABLE project_decision_types ADD COLUMN display_order_override INTEGER")
    op.execute("ALTER TABLE project_decision_types ADD COLUMN is_enabled BOOLEAN NOT NULL DEFAULT true")
    # A row named like a default of its organisation stands for it; the order is kept only where it differs.
    op.execute(
        """
        UPDATE project_decision_types p
        SET org_type_id = o.id,
            display_order_override = CASE WHEN p.sort_order = o.sort_order THEN NULL ELSE p.sort_order END
        FROM decision_type_definitions o, projects pr
        WHERE pr.id = p.project_id AND o.organization_id = pr.organization_id AND o.name = p.name
        """
    )
    op.execute(
        "UPDATE project_decision_types SET name_override = name, display_order_override = sort_order "
        "WHERE org_type_id IS NULL"
    )
    # A project that configured its list hides the defaults it did not have, so its list is unchanged.
    op.get_bind().execute(
        text(
            """
            INSERT INTO project_definition_suppressions (project_id, definition_kind, org_definition_id)
            SELECT pr.id, :kind, o.id
            FROM projects pr
            JOIN decision_type_definitions o ON o.organization_id = pr.organization_id
            WHERE EXISTS (SELECT 1 FROM project_decision_types x WHERE x.project_id = pr.id)
              AND NOT EXISTS (
                  SELECT 1 FROM project_decision_types x WHERE x.project_id = pr.id AND x.org_type_id = o.id
              )
            ON CONFLICT DO NOTHING
            """
        ),
        {"kind": _KIND},
    )
    op.execute("ALTER TABLE project_decision_types DROP COLUMN name")
    op.execute("ALTER TABLE project_decision_types DROP COLUMN sort_order")
    op.execute(
        "ALTER TABLE project_decision_types ADD CONSTRAINT project_decision_types_org_type_id_fkey "
        "FOREIGN KEY (org_type_id) REFERENCES decision_type_definitions(id) ON DELETE SET NULL"
    )
    op.execute(
        "ALTER TABLE project_decision_types ADD CONSTRAINT uq_project_decision_types_project_org_type "
        "UNIQUE (project_id, org_type_id)"
    )
    op.execute(
        "ALTER TABLE project_decision_types ADD CONSTRAINT ck_project_decision_types_local_has_name "
        "CHECK (org_type_id IS NOT NULL OR name_override IS NOT NULL)"
    )


def downgrade() -> None:
    if not _table_exists("project_decision_types") or not _table_exists("decision_type_definitions"):
        return
    op.execute("ALTER TABLE project_decision_types ADD COLUMN name VARCHAR(100)")
    op.execute("ALTER TABLE project_decision_types ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")
    op.execute(
        """
        UPDATE project_decision_types p
        SET name = COALESCE(p.name_override, o.name), sort_order = COALESCE(p.display_order_override, o.sort_order, 0)
        FROM project_decision_types q LEFT JOIN decision_type_definitions o ON o.id = q.org_type_id
        WHERE q.id = p.id
        """
    )
    # A name two rows now share keeps one row per project; the others are renamed apart.
    op.execute(
        """
        UPDATE project_decision_types p SET name = p.name || ' (' || left(p.id::text, 8) || ')'
        WHERE p.id IN (
            SELECT id FROM (
                SELECT id, row_number() OVER (PARTITION BY project_id, name ORDER BY created_at, id) AS n
                FROM project_decision_types
            ) d WHERE d.n > 1
        )
        """
    )
    op.execute("ALTER TABLE project_decision_types ALTER COLUMN name SET NOT NULL")
    op.execute("ALTER TABLE project_decision_types DROP CONSTRAINT IF EXISTS ck_project_decision_types_local_has_name")
    op.execute("ALTER TABLE project_decision_types DROP CONSTRAINT IF EXISTS uq_project_decision_types_project_org_type")
    op.execute("ALTER TABLE project_decision_types DROP CONSTRAINT IF EXISTS project_decision_types_org_type_id_fkey")
    for column in ("org_type_id", "name_override", "display_order_override", "is_enabled"):
        op.execute(f"ALTER TABLE project_decision_types DROP COLUMN {column}")
    op.get_bind().execute(text("DELETE FROM project_definition_suppressions WHERE definition_kind = :kind"), {"kind": _KIND})
    op.execute("DROP TABLE decision_type_definitions")
    op.execute("ALTER TABLE project_decision_types RENAME TO decision_type_definitions")
    op.execute(
        "ALTER TABLE decision_type_definitions ADD CONSTRAINT decision_type_definitions_project_id_name_key "
        "UNIQUE (project_id, name)"
    )
