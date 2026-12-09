"""Workflow Capture: workflows, their diagrams, steps, lanes, stages, flows, attachments, versions and settings

Revision ID: 0220
Revises: 0219
Create Date: 2026-12-07

Creates the Workflow Capture tables. A workflow and a step belong to exactly one of a project or an organisation.
Nothing is seeded; an existing, restricted "Addresses" link type is widened to accept workflows and steps as sources,
since seeds only create missing link types. Guarded so a database built from the current models passes.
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
    "workflow_stages", "workflow_lanes", "workflow_diagrams", "workflows",
)


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS workflows (
            {_BASE},
            {_OWNER_COLUMNS},
            unique_code VARCHAR(64) NOT NULL,
            title VARCHAR(200) NOT NULL,
            purpose TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            perspective VARCHAR(16) NOT NULL DEFAULT 'current',
            lane_label VARCHAR(16) NOT NULL DEFAULT 'name',
            default_failure_description TEXT NOT NULL DEFAULT '',
            default_failure_step_id UUID,
            derived_from_workflow_id UUID REFERENCES workflows(id) ON DELETE SET NULL,
            published_from_workflow_id UUID REFERENCES workflows(id) ON DELETE SET NULL,
            takes_republish BOOLEAN NOT NULL DEFAULT FALSE,
            adopted_at TIMESTAMPTZ,
            status VARCHAR(16) NOT NULL DEFAULT 'draft',
            active_version_id UUID,
            owner_type VARCHAR(20),
            owner_id UUID,
            row_version INTEGER NOT NULL DEFAULT 1,
            review_editor_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
            creator_id UUID NOT NULL REFERENCES users(id),
            CONSTRAINT uq_workflows_project_unique_code UNIQUE (project_id, unique_code),
            CONSTRAINT uq_workflows_org_unique_code UNIQUE (organization_id, unique_code),
            CONSTRAINT ck_workflows_one_owner CHECK ({_ONE_OWNER}),
            CONSTRAINT ck_workflows_not_derived_from_self
                CHECK (derived_from_workflow_id IS NULL OR derived_from_workflow_id <> id),
            CONSTRAINT ck_owner_principal CHECK (
                (owner_type IS NULL OR owner_type IN ('user', 'org_group', 'project_group'))
                AND (owner_type IS NULL) = (owner_id IS NULL)
            )
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS workflow_diagrams (
            {_BASE},
            workflow_id UUID NOT NULL REFERENCES workflows(id) ON DELETE CASCADE,
            name VARCHAR(200) NOT NULL,
            kind VARCHAR(24) NOT NULL DEFAULT 'written',
            position INTEGER NOT NULL DEFAULT 0,
            is_primary BOOLEAN NOT NULL DEFAULT FALSE,
            diagram_xml TEXT,
            publish_key UUID NOT NULL DEFAULT gen_random_uuid(),
            row_version INTEGER NOT NULL DEFAULT 1,
            CONSTRAINT uq_workflow_diagrams_workflow_name UNIQUE (workflow_id, name)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS workflow_lanes (
            {_BASE},
            diagram_id UUID NOT NULL REFERENCES workflow_diagrams(id) ON DELETE CASCADE,
            name VARCHAR(200) NOT NULL,
            kind VARCHAR(16) NOT NULL DEFAULT 'lane',
            area VARCHAR(32),
            position INTEGER NOT NULL DEFAULT 0,
            diagram_element_id VARCHAR(255),
            publish_key UUID NOT NULL DEFAULT gen_random_uuid(),
            actor_type VARCHAR(40),
            actor_id UUID,
            CONSTRAINT ck_workflow_lanes_actor CHECK ((actor_type IS NULL) = (actor_id IS NULL))
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS workflow_stages (
            {_BASE},
            diagram_id UUID NOT NULL REFERENCES workflow_diagrams(id) ON DELETE CASCADE,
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
            diagram_id UUID NOT NULL REFERENCES workflow_diagrams(id) ON DELETE CASCADE,
            {_OWNER_COLUMNS},
            unique_code VARCHAR(64) NOT NULL,
            name VARCHAR(200) NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            step_type VARCHAR(32) NOT NULL DEFAULT 'task',
            position INTEGER NOT NULL DEFAULT 0,
            lane_id UUID REFERENCES workflow_lanes(id) ON DELETE SET NULL,
            stage_id UUID REFERENCES workflow_stages(id) ON DELETE SET NULL,
            diagram_element_id VARCHAR(255),
            removed_at TIMESTAMPTZ,
            called_diagram_id UUID REFERENCES workflow_diagrams(id) ON DELETE SET NULL,
            publish_key UUID NOT NULL DEFAULT gen_random_uuid(),
            row_version INTEGER NOT NULL DEFAULT 1,
            creator_id UUID NOT NULL REFERENCES users(id),
            CONSTRAINT uq_workflow_steps_project_unique_code UNIQUE (project_id, unique_code),
            CONSTRAINT uq_workflow_steps_org_unique_code UNIQUE (organization_id, unique_code),
            CONSTRAINT ck_workflow_steps_one_owner CHECK ({_ONE_OWNER})
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS workflow_flows (
            {_BASE},
            diagram_id UUID NOT NULL REFERENCES workflow_diagrams(id) ON DELETE CASCADE,
            source_step_id UUID NOT NULL REFERENCES workflow_steps(id) ON DELETE CASCADE,
            target_step_id UUID NOT NULL REFERENCES workflow_steps(id) ON DELETE CASCADE,
            flow_kind VARCHAR(16) NOT NULL DEFAULT 'sequence',
            label VARCHAR(200) NOT NULL DEFAULT '',
            diagram_element_id VARCHAR(255)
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
    op.execute("ALTER TABLE workflows DROP CONSTRAINT IF EXISTS fk_workflows_active_version")
    op.execute(
        "ALTER TABLE workflows ADD CONSTRAINT fk_workflows_active_version FOREIGN KEY (active_version_id) "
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
            value VARCHAR(32) NOT NULL,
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
        ("workflows", "project_id"), ("workflows", "organization_id"), ("workflows", "derived_from_workflow_id"),
        ("workflows", "default_failure_step_id"), ("workflows", "published_from_workflow_id"),
        ("workflow_steps", "called_diagram_id"), ("workflow_versions", "source_workflow_id"),
        ("workflow_diagrams", "workflow_id"), ("workflow_lanes", "diagram_id"), ("workflow_steps", "diagram_id"),
        ("workflow_steps", "project_id"), ("workflow_steps", "organization_id"), ("workflow_steps", "lane_id"),
        ("workflow_stages", "diagram_id"), ("workflow_steps", "stage_id"),
        ("workflow_flows", "diagram_id"), ("workflow_flows", "source_step_id"), ("workflow_flows", "target_step_id"),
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


def downgrade() -> None:
    op.execute("ALTER TABLE IF EXISTS workflows DROP CONSTRAINT IF EXISTS fk_workflows_active_version")
    op.execute("ALTER TABLE IF EXISTS workflows DROP CONSTRAINT IF EXISTS fk_workflows_default_failure_step")
    for table in _TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
