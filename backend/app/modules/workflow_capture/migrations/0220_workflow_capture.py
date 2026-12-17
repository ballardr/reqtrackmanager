"""Workflow Capture: workflows, their steps, lanes, areas, stages, flows, attachments, versions and settings

Revision ID: 0220
Revises: 0219
Create Date: 2026-12-07

Creates the Workflow Capture tables. A workflow and a step belong to exactly one of a project or an organisation. A
workflow owns one set of steps (a tree), its pools and lanes, areas, stages and explicit connections. A workflow has an
optional type from the organisation's list of workflow types (or a project's view of it); every existing organisation is
given the three default types. Nothing else is seeded; an existing, restricted "Addresses" link type is widened to
accept workflows and steps as sources, and an existing, restricted "Supersedes" link type to accept workflows at both
ends, since seeds only create missing link types. Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0220"
down_revision: str | None = "0219"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BASE = "id UUID PRIMARY KEY, created_at TIMESTAMPTZ NOT NULL, updated_at TIMESTAMPTZ NOT NULL"
_ONE_OWNER = "(project_id IS NULL) <> (organization_id IS NULL)"
_OWNER_COLUMNS = (
    "project_id UUID REFERENCES projects(id) ON DELETE CASCADE, "
    "organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE"
)
_TABLES = (
    "workflow_settings", "workflow_versions", "workflow_files", "workflow_flows", "workflow_steps",
    "workflow_stages", "workflow_lanes", "workflow_areas", "workflows", "project_workflow_types",
    "workflow_type_definitions",
)
#: The types every organisation starts with, and what each means.
_DEFAULT_TYPES = (
    ("Data flow", "How data moves between systems, stores and processes, from input to output."),
    ("User interaction", "How a person and a system exchange steps, such as screens, requests and responses."),
    ("People and systems", "How work passes between people and systems across roles and handoffs."),
)


def _types() -> None:
    """Creates the organisation's type list and a project's view of it, and gives every organisation the defaults."""
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS workflow_type_definitions (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            name VARCHAR(100) NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0,
            is_active BOOLEAN NOT NULL DEFAULT true,
            definition TEXT,
            CONSTRAINT uq_workflow_type_definitions_org_name UNIQUE (organization_id, name)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS project_workflow_types (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            org_type_id UUID REFERENCES workflow_type_definitions(id) ON DELETE SET NULL,
            name_override VARCHAR(100),
            display_order_override INTEGER,
            is_enabled BOOLEAN NOT NULL DEFAULT true,
            definition TEXT,
            CONSTRAINT uq_project_workflow_types_project_org_type UNIQUE (project_id, org_type_id),
            CONSTRAINT ck_project_workflow_types_local_has_name CHECK (org_type_id IS NOT NULL OR name_override IS NOT NULL)
        )
        """
    )
    for order, (name, definition) in enumerate(_DEFAULT_TYPES):
        op.execute(
            f"INSERT INTO workflow_type_definitions (organization_id, name, sort_order, definition) "
            f"SELECT id, '{name}', {order}, '{definition}' FROM organizations "
            f"ON CONFLICT (organization_id, name) DO NOTHING"
        )


def upgrade() -> None:
    _types()
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS workflows (
            {_BASE},
            {_OWNER_COLUMNS},
            unique_code VARCHAR(64) NOT NULL,
            title VARCHAR(200) NOT NULL,
            purpose TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            lane_label VARCHAR(16) NOT NULL DEFAULT 'name',
            line_names VARCHAR(16) NOT NULL DEFAULT 'header',
            connection_routing VARCHAR(16) NOT NULL DEFAULT 'merge',
            boundary_symbol VARCHAR(16) NOT NULL DEFAULT 'cross',
            boundary_position VARCHAR(16) NOT NULL DEFAULT 'on_edge',
            hidden_views JSONB NOT NULL DEFAULT '[]'::jsonb,
            drawing_places JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            default_failure_description TEXT NOT NULL DEFAULT '',
            default_failure_step_id UUID,
            published_from_workflow_id UUID REFERENCES workflows(id) ON DELETE SET NULL,
            takes_republish BOOLEAN NOT NULL DEFAULT FALSE,
            project_type_id UUID REFERENCES project_workflow_types(id) ON DELETE SET NULL,
            org_type_id UUID REFERENCES workflow_type_definitions(id) ON DELETE SET NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'draft',
            approved_version_id UUID,
            owner_type VARCHAR(20),
            owner_id UUID,
            row_version INTEGER NOT NULL DEFAULT 1,
            review_editor_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
            creator_id UUID NOT NULL REFERENCES users(id),
            CONSTRAINT uq_workflows_project_unique_code UNIQUE (project_id, unique_code),
            CONSTRAINT uq_workflows_org_unique_code UNIQUE (organization_id, unique_code),
            CONSTRAINT ck_workflows_one_owner CHECK ({_ONE_OWNER}),
            CONSTRAINT ck_workflows_type_of_owner CHECK (
                (project_id IS NULL OR org_type_id IS NULL) AND (organization_id IS NULL OR project_type_id IS NULL)
            ),
            CONSTRAINT ck_owner_principal CHECK (
                (owner_type IS NULL OR owner_type IN ('user', 'org_group', 'project_group'))
                AND (owner_type IS NULL) = (owner_id IS NULL)
            )
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS workflow_areas (
            {_BASE},
            workflow_id UUID NOT NULL REFERENCES workflows(id) ON DELETE CASCADE,
            name VARCHAR(200) NOT NULL,
            position INTEGER NOT NULL DEFAULT 0,
            line_above BOOLEAN NOT NULL DEFAULT FALSE,
            line_label VARCHAR(200) NOT NULL DEFAULT '',
            publish_key UUID NOT NULL DEFAULT gen_random_uuid()
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_workflow_areas_workflow_name ON workflow_areas (workflow_id, lower(name))"
    )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS workflow_lanes (
            {_BASE},
            workflow_id UUID NOT NULL REFERENCES workflows(id) ON DELETE CASCADE,
            name VARCHAR(200) NOT NULL,
            kind VARCHAR(16) NOT NULL DEFAULT 'lane',
            pool_id UUID REFERENCES workflow_lanes(id) ON DELETE CASCADE,
            area_id UUID REFERENCES workflow_areas(id) ON DELETE SET NULL,
            position INTEGER NOT NULL DEFAULT 0,
            publish_key UUID NOT NULL DEFAULT gen_random_uuid(),
            actor_type VARCHAR(40),
            actor_id UUID,
            CONSTRAINT ck_workflow_lanes_actor CHECK ((actor_type IS NULL) = (actor_id IS NULL)),
            CONSTRAINT ck_workflow_lanes_pool_is_plain CHECK (kind = 'lane' OR (pool_id IS NULL AND area_id IS NULL))
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS workflow_stages (
            {_BASE},
            workflow_id UUID NOT NULL REFERENCES workflows(id) ON DELETE CASCADE,
            name VARCHAR(200) NOT NULL,
            position INTEGER NOT NULL DEFAULT 0,
            publish_key UUID NOT NULL DEFAULT gen_random_uuid()
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS workflow_steps (
            {_BASE},
            workflow_id UUID NOT NULL REFERENCES workflows(id) ON DELETE CASCADE,
            {_OWNER_COLUMNS},
            unique_code VARCHAR(64) NOT NULL,
            name VARCHAR(200) NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            step_type VARCHAR(32) NOT NULL DEFAULT 'task',
            flow_role VARCHAR(16) NOT NULL DEFAULT 'automatic',
            trigger VARCHAR(16) NOT NULL DEFAULT 'none',
            trigger_detail VARCHAR(200) NOT NULL DEFAULT '',
            parent_step_id UUID REFERENCES workflow_steps(id) ON DELETE SET NULL,
            position INTEGER NOT NULL DEFAULT 0,
            lane_id UUID REFERENCES workflow_lanes(id) ON DELETE SET NULL,
            stage_id UUID REFERENCES workflow_stages(id) ON DELETE SET NULL,
            bpmn_x INTEGER,
            bpmn_y INTEGER,
            removed_at TIMESTAMPTZ,
            called_workflow_id UUID REFERENCES workflows(id) ON DELETE SET NULL,
            publish_key UUID NOT NULL DEFAULT gen_random_uuid(),
            row_version INTEGER NOT NULL DEFAULT 1,
            creator_id UUID NOT NULL REFERENCES users(id),
            CONSTRAINT uq_workflow_steps_project_unique_code UNIQUE (project_id, unique_code),
            CONSTRAINT uq_workflow_steps_org_unique_code UNIQUE (organization_id, unique_code),
            CONSTRAINT ck_workflow_steps_one_owner CHECK ({_ONE_OWNER}),
            CONSTRAINT ck_workflow_steps_not_own_parent CHECK (parent_step_id IS NULL OR parent_step_id <> id),
            CONSTRAINT ck_workflow_steps_position_pair CHECK ((bpmn_x IS NULL) = (bpmn_y IS NULL))
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS workflow_flows (
            {_BASE},
            workflow_id UUID NOT NULL REFERENCES workflows(id) ON DELETE CASCADE,
            source_step_id UUID NOT NULL REFERENCES workflow_steps(id) ON DELETE CASCADE,
            target_step_id UUID NOT NULL REFERENCES workflow_steps(id) ON DELETE CASCADE,
            flow_kind VARCHAR(16) NOT NULL DEFAULT 'sequence',
            label VARCHAR(200) NOT NULL DEFAULT ''
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS workflow_files (
            id UUID PRIMARY KEY,
            workflow_id UUID NOT NULL REFERENCES workflows(id) ON DELETE CASCADE,
            file_id UUID NOT NULL REFERENCES file_assets(id) ON DELETE CASCADE,
            linked_by UUID NOT NULL REFERENCES users(id),
            created_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_workflow_files_workflow_file UNIQUE (workflow_id, file_id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS workflow_versions (
            id UUID PRIMARY KEY,
            workflow_id UUID NOT NULL REFERENCES workflows(id) ON DELETE CASCADE,
            version_no INTEGER NOT NULL,
            event VARCHAR(24) NOT NULL,
            comment TEXT NOT NULL DEFAULT '',
            content JSONB NOT NULL,
            source_workflow_id UUID REFERENCES workflows(id) ON DELETE SET NULL,
            source_version_no INTEGER,
            created_by UUID NOT NULL REFERENCES users(id),
            created_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_workflow_versions_workflow_number UNIQUE (workflow_id, version_no)
        )
        """
    )
    op.execute("ALTER TABLE workflows DROP CONSTRAINT IF EXISTS fk_workflows_approved_version")
    op.execute(
        "ALTER TABLE workflows ADD CONSTRAINT fk_workflows_approved_version FOREIGN KEY (approved_version_id) "
        "REFERENCES workflow_versions(id) ON DELETE SET NULL"
    )
    op.execute("ALTER TABLE workflows DROP CONSTRAINT IF EXISTS fk_workflows_default_failure_step")
    op.execute(
        "ALTER TABLE workflows ADD CONSTRAINT fk_workflows_default_failure_step FOREIGN KEY (default_failure_step_id) "
        "REFERENCES workflow_steps(id) ON DELETE SET NULL"
    )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS workflow_settings (
            {_BASE},
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
            key VARCHAR(32) NOT NULL,
            value VARCHAR(512) NOT NULL,
            locked BOOLEAN NOT NULL DEFAULT FALSE,
            CONSTRAINT ck_workflow_settings_lock_is_org CHECK (project_id IS NULL OR NOT locked)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_workflow_settings_org "
        "ON workflow_settings (organization_id, key) WHERE project_id IS NULL"
    )
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_workflow_settings_project ON workflow_settings (project_id, key)")
    for table, column in (
        ("workflow_versions", "workflow_id"), ("workflow_settings", "organization_id"),
        ("workflows", "project_id"), ("workflows", "organization_id"),
        ("workflows", "default_failure_step_id"), ("workflows", "published_from_workflow_id"),
        ("workflows", "project_type_id"), ("workflows", "org_type_id"),
        ("workflow_steps", "called_workflow_id"), ("workflow_versions", "source_workflow_id"),
        ("workflow_areas", "workflow_id"), ("workflow_lanes", "workflow_id"), ("workflow_lanes", "pool_id"),
        ("workflow_lanes", "area_id"), ("workflow_steps", "workflow_id"), ("workflow_steps", "parent_step_id"),
        ("workflow_steps", "project_id"), ("workflow_steps", "organization_id"), ("workflow_steps", "lane_id"),
        ("workflow_stages", "workflow_id"), ("workflow_steps", "stage_id"),
        ("workflow_flows", "workflow_id"), ("workflow_flows", "source_step_id"), ("workflow_flows", "target_step_id"),
        ("workflow_files", "workflow_id"), ("workflow_files", "file_id"),
    ):
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_{column} ON {table} ({column})")
    for source_type in ("workflow", "workflow_step"):
        op.execute(
            f"""
            UPDATE requirement_link_type_definitions
            SET allowed_source_types = allowed_source_types || '["{source_type}"]'::jsonb
            WHERE forward_name = 'Addresses'
              AND allowed_source_types IS NOT NULL
              AND NOT (allowed_source_types @> '["{source_type}"]'::jsonb)
            """
        )
    for column in ("allowed_source_types", "allowed_target_types"):
        op.execute(
            f"""
            UPDATE requirement_link_type_definitions
            SET {column} = {column} || '["workflow"]'::jsonb
            WHERE forward_name = 'Supersedes'
              AND {column} IS NOT NULL
              AND NOT ({column} @> '["workflow"]'::jsonb)
            """
        )


def downgrade() -> None:
    op.execute("ALTER TABLE IF EXISTS workflows DROP CONSTRAINT IF EXISTS fk_workflows_approved_version")
    op.execute("ALTER TABLE IF EXISTS workflows DROP CONSTRAINT IF EXISTS fk_workflows_default_failure_step")
    for table in _TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
