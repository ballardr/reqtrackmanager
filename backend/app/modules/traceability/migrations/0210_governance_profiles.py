"""Governance profiles and their lifecycle, approval, review and baseline policy rows

Revision ID: 0210
Revises: 0209
Create Date: 2026-11-26

Organisation policy sets with their targets, exemptions and per-project choices, the policy tables a profile or a
project owns (including the stage workflow a profile requires), and governance health's defaults, settings and
snapshots, the cross-project counting choice, the traceability rules and matrices a profile or a project owns, and a
project's traceability exceptions with their comments and evidence files, and the groups a profile requires projects to
hold, with the organisation's choice of whether widening one needs the right to grant its roles. A profile is owned by
the organisation or by a project (`project_id`), so a project defines a policy set for its own subtree. Nothing is seeded:
with no profile every project's governance is unchanged. Guarded so a database built from the current models passes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0210"
down_revision: str | None = "0209"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_profiles (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            name VARCHAR(200) NOT NULL,
            description VARCHAR(500) NOT NULL DEFAULT '',
            mode VARCHAR(16) NOT NULL,
            target_kind VARCHAR(24) NOT NULL,
            project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_profiles_organization_id ON governance_profiles (organization_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_profiles_project_id ON governance_profiles (project_id)")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_governance_profiles_org_name ON governance_profiles (organization_id, name) "
        "WHERE project_id IS NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_governance_profiles_project_name ON governance_profiles (project_id, name) "
        "WHERE project_id IS NOT NULL"
    )
    for table, extra, unique in (
        ("governance_profile_targets", "include_children BOOLEAN NOT NULL DEFAULT FALSE", "uq_governance_profile_targets"),
        (
            "governance_profile_exemptions",
            "include_children BOOLEAN NOT NULL DEFAULT FALSE, reason VARCHAR(500) NOT NULL DEFAULT ''",
            "uq_governance_profile_exemptions",
        ),
        ("governance_profile_choices", "opted_in BOOLEAN NOT NULL", "uq_governance_profile_choices"),
    ):
        op.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {table} (
                id UUID PRIMARY KEY,
                profile_id UUID NOT NULL REFERENCES governance_profiles(id) ON DELETE CASCADE,
                project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                {extra},
                created_at TIMESTAMPTZ NOT NULL,
                updated_at TIMESTAMPTZ NOT NULL,
                CONSTRAINT {unique} UNIQUE (profile_id, project_id)
            )
            """
        )
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_profile_id ON {table} (profile_id)")
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_project_id ON {table} (project_id)")


    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_lifecycle_requirements (
            id UUID PRIMARY KEY,
            profile_id UUID NOT NULL REFERENCES governance_profiles(id) ON DELETE CASCADE,
            artefact_type VARCHAR(64) NOT NULL,
            state VARCHAR(64) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_governance_lifecycle_requirements UNIQUE (profile_id, artefact_type, state)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_lifecycle_requirements_profile_id "
        "ON governance_lifecycle_requirements (profile_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_lifecycle_skip_policies (
            id UUID PRIMARY KEY,
            profile_id UUID NOT NULL REFERENCES governance_profiles(id) ON DELETE CASCADE,
            forbidden BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_governance_lifecycle_skip_policies UNIQUE (profile_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_lifecycle_skip_policies_profile_id "
        "ON governance_lifecycle_skip_policies (profile_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_approval_policies (
            id UUID PRIMARY KEY,
            profile_id UUID REFERENCES governance_profiles(id) ON DELETE CASCADE,
            project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
            artefact_type VARCHAR(64) NOT NULL,
            only_approvers BOOLEAN NOT NULL,
            covers_change_requests BOOLEAN NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT ck_governance_approval_policies_one_owner CHECK ((profile_id IS NULL) <> (project_id IS NULL)),
            CONSTRAINT uq_governance_approval_policies_profile UNIQUE (profile_id, artefact_type),
            CONSTRAINT uq_governance_approval_policies_project UNIQUE (project_id, artefact_type)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_approval_policies_profile_id ON governance_approval_policies (profile_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_approval_policies_project_id ON governance_approval_policies (project_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_approval_policy_roles (
            id UUID PRIMARY KEY,
            policy_id UUID NOT NULL REFERENCES governance_approval_policies(id) ON DELETE CASCADE,
            role_kind VARCHAR(16) NOT NULL,
            role_key VARCHAR(200) NOT NULL,
            custom_role_id UUID REFERENCES custom_role_definitions(id) ON DELETE CASCADE,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_governance_approval_policy_roles UNIQUE (policy_id, role_kind, role_key)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_approval_policy_roles_policy_id ON governance_approval_policy_roles (policy_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_approval_policy_roles_custom_role_id "
        "ON governance_approval_policy_roles (custom_role_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_review_policies (
            id UUID PRIMARY KEY,
            profile_id UUID REFERENCES governance_profiles(id) ON DELETE CASCADE,
            project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
            artefact_type VARCHAR(64) NOT NULL,
            interval_days INTEGER,
            lead_days INTEGER,
            default_owner_type VARCHAR(20),
            default_owner_id UUID,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT ck_governance_review_policies_one_owner CHECK ((profile_id IS NULL) <> (project_id IS NULL)),
            CONSTRAINT ck_governance_review_policies_interval CHECK (interval_days IS NULL OR interval_days BETWEEN 1 AND 3650),
            CONSTRAINT ck_governance_review_policies_lead CHECK (lead_days IS NULL OR lead_days BETWEEN 0 AND 365),
            CONSTRAINT ck_default_owner_principal CHECK (
                (default_owner_type IS NULL OR default_owner_type IN ('user', 'org_group', 'project_group'))
                AND (default_owner_type IS NULL) = (default_owner_id IS NULL)
            ),
            CONSTRAINT uq_governance_review_policies_profile UNIQUE (profile_id, artefact_type),
            CONSTRAINT uq_governance_review_policies_project UNIQUE (project_id, artefact_type)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_review_policies_profile_id ON governance_review_policies (profile_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_review_policies_project_id ON governance_review_policies (project_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_stage_workflow_policies (
            id UUID PRIMARY KEY,
            profile_id UUID NOT NULL REFERENCES governance_profiles(id) ON DELETE CASCADE,
            workflow_id UUID NOT NULL REFERENCES stage_workflows(id) ON DELETE CASCADE,
            mode VARCHAR(16) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT ck_governance_stage_workflow_policies_mode CHECK (mode IN ('default', 'restrict')),
            CONSTRAINT uq_governance_stage_workflow_policies UNIQUE (profile_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_stage_workflow_policies_profile_id ON governance_stage_workflow_policies (profile_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_stage_workflow_policies_workflow_id ON governance_stage_workflow_policies (workflow_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_baseline_policies (
            id UUID PRIMARY KEY,
            profile_id UUID REFERENCES governance_profiles(id) ON DELETE CASCADE,
            project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
            applies_to_stage BOOLEAN NOT NULL,
            applies_to_manual BOOLEAN NOT NULL,
            approval_checks VARCHAR(24) NOT NULL DEFAULT 'off',
            notify_managers BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT ck_governance_baseline_policies_one_owner CHECK ((profile_id IS NULL) <> (project_id IS NULL)),
            CONSTRAINT ck_governance_baseline_policies_applies
                CHECK (applies_to_stage OR applies_to_manual OR approval_checks <> 'off'),
            CONSTRAINT uq_governance_baseline_policies_profile UNIQUE (profile_id),
            CONSTRAINT uq_governance_baseline_policies_project UNIQUE (project_id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_baseline_policies_profile_id ON governance_baseline_policies (profile_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_baseline_policies_project_id ON governance_baseline_policies (project_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_baseline_checks (
            id UUID PRIMARY KEY,
            policy_id UUID NOT NULL REFERENCES governance_baseline_policies(id) ON DELETE CASCADE,
            check_key VARCHAR(200) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_governance_baseline_checks UNIQUE (policy_id, check_key)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_baseline_checks_policy_id ON governance_baseline_checks (policy_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_baseline_required_fields (
            id UUID PRIMARY KEY,
            policy_id UUID NOT NULL REFERENCES governance_baseline_policies(id) ON DELETE CASCADE,
            artefact_type VARCHAR(64) NOT NULL,
            field_key VARCHAR(100) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_governance_baseline_required_fields UNIQUE (policy_id, artefact_type, field_key)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_baseline_required_fields_policy_id "
        "ON governance_baseline_required_fields (policy_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_traceability_rules (
            id UUID PRIMARY KEY,
            profile_id UUID REFERENCES governance_profiles(id) ON DELETE CASCADE,
            project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
            name VARCHAR(200) NOT NULL,
            description VARCHAR(500) NOT NULL DEFAULT '',
            source_type VARCHAR(64) NOT NULL,
            source_subtype VARCHAR(200),
            level VARCHAR(16) NOT NULL,
            enabled BOOLEAN NOT NULL DEFAULT TRUE,
            sort_order INTEGER NOT NULL DEFAULT 0,
            applies_when JSONB,
            requires JSONB NOT NULL,
            schema_version INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT ck_governance_traceability_rules_one_owner CHECK ((profile_id IS NULL) <> (project_id IS NULL)),
            CONSTRAINT ck_governance_traceability_rules_level CHECK (level IN ('informational', 'warning', 'required')),
            CONSTRAINT uq_governance_traceability_rules_profile UNIQUE (profile_id, name),
            CONSTRAINT uq_governance_traceability_rules_project UNIQUE (project_id, name)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_traceability_rules_profile_id ON governance_traceability_rules (profile_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_traceability_rules_project_id ON governance_traceability_rules (project_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_traceability_matrices (
            id UUID PRIMARY KEY,
            profile_id UUID REFERENCES governance_profiles(id) ON DELETE CASCADE,
            project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
            name VARCHAR(200) NOT NULL,
            description VARCHAR(500) NOT NULL DEFAULT '',
            definition JSONB NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0,
            schema_version INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT ck_governance_traceability_matrices_one_owner CHECK ((profile_id IS NULL) <> (project_id IS NULL)),
            CONSTRAINT uq_governance_traceability_matrices_profile UNIQUE (profile_id, name),
            CONSTRAINT uq_governance_traceability_matrices_project UNIQUE (project_id, name)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_traceability_matrices_profile_id ON governance_traceability_matrices (profile_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_traceability_matrices_project_id ON governance_traceability_matrices (project_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_health_defaults (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            mode VARCHAR(24) NOT NULL,
            interval_hours INTEGER NOT NULL DEFAULT 24,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_governance_health_defaults_org UNIQUE (organization_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_health_defaults_organization_id ON governance_health_defaults (organization_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_health_settings (
            id UUID PRIMARY KEY,
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            mode VARCHAR(24),
            interval_hours INTEGER,
            checks_runner_id UUID REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_governance_health_settings_project UNIQUE (project_id),
            CONSTRAINT ck_governance_health_settings_interval CHECK (interval_hours IS NULL OR interval_hours >= 1)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_health_settings_project_id ON governance_health_settings (project_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_health_snapshots (
            id UUID PRIMARY KEY,
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            computed_at TIMESTAMPTZ NOT NULL,
            payload JSONB NOT NULL,
            refreshed_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
            checks_run_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
            checks_run_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_governance_health_snapshots_project UNIQUE (project_id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_health_snapshots_project_id ON governance_health_snapshots (project_id)")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS traceability_exceptions (
            id UUID PRIMARY KEY,
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            unique_code VARCHAR(64) NOT NULL,
            creator_id UUID NOT NULL REFERENCES users(id),
            is_archived BOOLEAN NOT NULL DEFAULT FALSE,
            archived_at TIMESTAMPTZ,
            archived_by UUID REFERENCES users(id),
            title VARCHAR(300) NOT NULL,
            artefact_type VARCHAR(64) NOT NULL,
            artefact_id UUID NOT NULL,
            rule_id UUID REFERENCES governance_traceability_rules(id) ON DELETE SET NULL,
            rule_name VARCHAR(200) NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            requester_type VARCHAR(20) NOT NULL,
            requester_id UUID NOT NULL,
            approver_type VARCHAR(20),
            approver_id UUID,
            status VARCHAR(16) NOT NULL,
            expires_on DATE,
            review_date DATE,
            decided_by_id UUID REFERENCES users(id),
            decided_at TIMESTAMPTZ,
            decision_comment TEXT NOT NULL DEFAULT '',
            approved_fingerprint VARCHAR(64),
            org_approved BOOLEAN NOT NULL DEFAULT FALSE,
            review_due_notified_for DATE,
            review_overdue_notified_for DATE,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_traceability_exceptions_project_code UNIQUE (project_id, unique_code),
            CONSTRAINT ck_requester_principal CHECK (requester_type IN ('user', 'org_group', 'project_group')),
            CONSTRAINT ck_approver_principal CHECK (
                (approver_type IS NULL OR approver_type IN ('user', 'org_group', 'project_group'))
                AND (approver_type IS NULL) = (approver_id IS NULL)
            )
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_traceability_exceptions_project_id ON traceability_exceptions (project_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_traceability_exceptions_rule_id ON traceability_exceptions (rule_id)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_traceability_exceptions_record "
        "ON traceability_exceptions (project_id, artefact_type, artefact_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS traceability_exception_comments (
            id UUID PRIMARY KEY,
            exception_id UUID NOT NULL REFERENCES traceability_exceptions(id) ON DELETE CASCADE,
            author_id UUID NOT NULL REFERENCES users(id),
            body TEXT NOT NULL,
            edited_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_traceability_exception_comments_exception_id "
        "ON traceability_exception_comments (exception_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS traceability_exception_comment_files (
            id UUID PRIMARY KEY,
            comment_id UUID NOT NULL REFERENCES traceability_exception_comments(id) ON DELETE CASCADE,
            file_id UUID NOT NULL REFERENCES file_assets(id) ON DELETE CASCADE,
            uploaded_by UUID NOT NULL REFERENCES users(id),
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_traceability_exception_comment_files_comment_id "
        "ON traceability_exception_comment_files (comment_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS traceability_exception_files (
            id UUID PRIMARY KEY,
            exception_id UUID NOT NULL REFERENCES traceability_exceptions(id) ON DELETE CASCADE,
            file_id UUID NOT NULL REFERENCES file_assets(id) ON DELETE CASCADE,
            linked_by UUID NOT NULL REFERENCES users(id),
            created_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_traceability_exception_files UNIQUE (exception_id, file_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_traceability_exception_files_exception_id ON traceability_exception_files (exception_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_cross_project_settings (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            counting VARCHAR(16) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_governance_cross_project_settings_org UNIQUE (organization_id),
            CONSTRAINT ck_governance_cross_project_settings_counting CHECK (counting IN ('viewer', 'everyone'))
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_cross_project_settings_organization_id "
        "ON governance_cross_project_settings (organization_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_grant_authority_settings (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            required BOOLEAN NOT NULL,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_governance_grant_authority_settings_org UNIQUE (organization_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_governance_grant_authority_settings_organization_id "
        "ON governance_grant_authority_settings (organization_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_required_groups (
            id UUID PRIMARY KEY,
            profile_id UUID NOT NULL REFERENCES governance_profiles(id) ON DELETE CASCADE,
            org_group_id UUID REFERENCES org_groups(id) ON DELETE CASCADE,
            group_name VARCHAR(200),
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT ck_governance_required_groups_one_kind CHECK ((org_group_id IS NULL) <> (group_name IS NULL)),
            CONSTRAINT uq_governance_required_groups_org_group UNIQUE (profile_id, org_group_id),
            CONSTRAINT uq_governance_required_groups_name UNIQUE (profile_id, group_name)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_required_groups_profile_id ON governance_required_groups (profile_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_governance_required_groups_org_group_id ON governance_required_groups (org_group_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_required_group_roles (
            id UUID PRIMARY KEY,
            required_group_id UUID NOT NULL REFERENCES governance_required_groups(id) ON DELETE CASCADE,
            role_kind VARCHAR(16) NOT NULL,
            role_key VARCHAR(200) NOT NULL,
            custom_role_id UUID REFERENCES custom_role_definitions(id) ON DELETE CASCADE,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_governance_required_group_roles UNIQUE (required_group_id, role_kind, role_key)
        )
        """
    )
    for column in ("required_group_id", "custom_role_id"):
        op.execute(
            f"CREATE INDEX IF NOT EXISTS ix_governance_required_group_roles_{column} "
            f"ON governance_required_group_roles ({column})"
        )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_approval_policy_groups (
            id UUID PRIMARY KEY,
            policy_id UUID NOT NULL REFERENCES governance_approval_policies(id) ON DELETE CASCADE,
            org_group_id UUID REFERENCES org_groups(id) ON DELETE CASCADE,
            project_group_id UUID REFERENCES project_groups(id) ON DELETE CASCADE,
            required_group_id UUID REFERENCES governance_required_groups(id) ON DELETE CASCADE,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT ck_governance_approval_policy_groups_one_kind
                CHECK (num_nonnulls(org_group_id, project_group_id, required_group_id) = 1),
            CONSTRAINT uq_governance_approval_policy_groups_org_group UNIQUE (policy_id, org_group_id),
            CONSTRAINT uq_governance_approval_policy_groups_project_group UNIQUE (policy_id, project_group_id),
            CONSTRAINT uq_governance_approval_policy_groups_required_group UNIQUE (policy_id, required_group_id)
        )
        """
    )
    for column in ("policy_id", "org_group_id", "project_group_id", "required_group_id"):
        op.execute(
            f"CREATE INDEX IF NOT EXISTS ix_governance_approval_policy_groups_{column} "
            f"ON governance_approval_policy_groups ({column})"
        )


    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_definition_restrictions (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            kind VARCHAR(40) NOT NULL,
            inherit BOOLEAN NOT NULL DEFAULT false,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_governance_definition_restrictions UNIQUE (organization_id, kind)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS governance_definition_exemptions (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            allows BOOLEAN NOT NULL,
            include_children BOOLEAN NOT NULL DEFAULT false,
            inherit BOOLEAN NOT NULL DEFAULT false,
            kinds JSONB NOT NULL DEFAULT '[]'::jsonb,
            reason VARCHAR(500) NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_governance_definition_exemptions UNIQUE (organization_id, project_id, allows)
        )
        """
    )
    for table, column in (
        ("governance_definition_restrictions", "organization_id"),
        ("governance_definition_exemptions", "organization_id"),
        ("governance_definition_exemptions", "project_id"),
    ):
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_{column} ON {table} ({column})")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS governance_definition_exemptions")
    op.execute("DROP TABLE IF EXISTS governance_definition_restrictions")
    op.execute("DROP TABLE IF EXISTS governance_approval_policy_groups")
    op.execute("DROP TABLE IF EXISTS governance_required_group_roles")
    op.execute("DROP TABLE IF EXISTS governance_required_groups")
    op.execute("DROP TABLE IF EXISTS governance_grant_authority_settings")
    op.execute("DROP TABLE IF EXISTS governance_cross_project_settings")
    op.execute("DROP TABLE IF EXISTS traceability_exception_files")
    op.execute("DROP TABLE IF EXISTS traceability_exception_comment_files")
    op.execute("DROP TABLE IF EXISTS traceability_exception_comments")
    op.execute("DROP TABLE IF EXISTS traceability_exceptions")
    op.execute("DROP TABLE IF EXISTS governance_traceability_matrices")
    op.execute("DROP TABLE IF EXISTS governance_traceability_rules")
    op.execute("DROP TABLE IF EXISTS governance_health_snapshots")
    op.execute("DROP TABLE IF EXISTS governance_health_settings")
    op.execute("DROP TABLE IF EXISTS governance_health_defaults")
    op.execute("DROP TABLE IF EXISTS governance_baseline_required_fields")
    op.execute("DROP TABLE IF EXISTS governance_baseline_checks")
    op.execute("DROP TABLE IF EXISTS governance_baseline_policies")
    op.execute("DROP TABLE IF EXISTS governance_stage_workflow_policies")
    op.execute("DROP TABLE IF EXISTS governance_review_policies")
    op.execute("DROP TABLE IF EXISTS governance_approval_policy_roles")
    op.execute("DROP TABLE IF EXISTS governance_approval_policies")
    op.execute("DROP TABLE IF EXISTS governance_lifecycle_skip_policies")
    op.execute("DROP TABLE IF EXISTS governance_lifecycle_requirements")
    for table in ("governance_profile_choices", "governance_profile_exemptions", "governance_profile_targets"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
    op.execute("DROP TABLE IF EXISTS governance_profiles")
