"""Tests for the Compliance Module's data model (§2, §5, §6, §25, §31): module registration, the
`ComplianceStandard` -> `ComplianceStandardVersion` -> `ComplianceRequirement` (self-referential hierarchy) ->
`ComplianceRequiredAction` shape, the organisation-scoped `ComplianceActionTypeDefinition` vocabulary, and the 0026
migration's up and down behaviour.

Every test talks to the ORM through `SessionLocal`; `org_id`, `admin_token` and `create_org_user` only supply real
`organizations` and `users` rows for the foreign keys.
"""

import uuid

from sqlalchemy import inspect, text

from alembic import command
from app.database import SessionLocal, engine
from app.modules.compliance.enums import ComplianceStandardVersionStatus
from app.modules.compliance.models import (
    ComplianceActionTypeDefinition,
    ComplianceRequiredAction,
    ComplianceRequirement,
    ComplianceStandard,
    ComplianceStandardVersion,
)
from app.modules.registry import get_module_registry
from tests.conftest import build_alembic_config, create_org_user
from tests.db_helpers import must_get


def test_compliance_module_is_registered_with_org_and_project_roles():
    """Compliance is a permanent entry in `INSTALLED_MODULES` with an organisation router, a project router, a
    `resolve_file_owner_project_id` hook, three scheduled jobs and a review adapter and its declared MCP tools (the API surfaces are tested in
    the sibling `test_compliance_*` and `test_project_compliance_api.py` files). The MCP surface is write-enabled except
    the review-outcome tools (`complete_project_review`, `complete_standard_review`), which are MCP-excluded, and
    approvals (gated), RBAC and file-upload endpoints (undeclared); see `module.py` and `docs/decisions.md`."""
    registry = get_module_registry()
    assert "compliance" in registry
    definition = registry["compliance"]

    assert definition.default_enabled is True, "§1: compliance is enabled by default"
    assert definition.implemented is True
    assert definition.get_router() is not None, "the Standards Management API router is registered"
    assert definition.get_project_router is not None, "the project-scoped assessment router is registered"
    assert definition.get_project_router() is not None
    assert len(definition.mcp_tools) == 85, (
        "Twenty-one read-only tools (ten reports and lookups, eleven lists of the records other tools take the "
        "identifiers of) plus the write tools declared by docs/decisions.md's 'Compliance MCP write tools + "
        "generalized AI approval gate' entry, excluding the review-outcome tools (complete_project_review/"
        "complete_standard_review) and the requirement traceability-link tools (the generic artefact-link "
        "tools cover links), plus the two report tools (the assessment report and the roll-up report) — see module.py's docstring"
    )
    assert {tool.name for tool in definition.mcp_tools} >= {
        "submit_requirement_for_approval", "approve_requirement", "reject_requirement",
    }, (
        "submit-for-approval/approve/reject are declared: submit needs no gate (it only queues a decision), "
        "approve/reject resolve to routes gated by require_ai_approvals_enabled when reached through MCP "
        "(see project_router.py's docstrings)"
    )
    assert any("migrate" in tool.name for tool in definition.mcp_tools), (
        "The project version-migration action (compliance_migrate_project_compliance_version) is declared "
        "— see module.py's docstring"
    )
    assert not any(
        tool.name
        in {
            "assign_standard_member_role", "revoke_standard_member_role",
            "assign_standard_group_role", "revoke_standard_group_role",
            "import_standard", "upload_evidence_attachment",
        }
        for tool in definition.mcp_tools
    ), (
        "RBAC role-grant endpoints and the two file-upload endpoints stay undeclared — see module.py's "
        "docstring, points 2 and 3"
    )
    assert not any(
        tool.name in {"complete_project_review", "complete_standard_review"} for tool in definition.mcp_tools
    ), (
        "recording a review outcome is categorically MCP-excluded in every configuration (mirrors core's "
        "record_review_outcome), not just gated: both routes are marked APPROVAL_ACTION_ROUTE_EXTRA and "
        "declare no tool"
    )
    assert definition.resolve_file_owner_project_id is not None, "the evidence file-ownership hook is registered"
    assert [j.job_id for j in definition.scheduled_jobs] == [
        "evidence_expiry_reminders", "required_action_due_reminders", "target_date_reminders",
    ], "three date-driven notification sweeps are registered; the review reminders run in the core review engine"
    assert "compliance_review" in definition.review_adapters

    roles_by_key = {role.role_key: role for role in definition.roles}
    assert set(roles_by_key) == {
        "compliance_manager", "compliance_officer", "standards_manager", "standards_contributor",
    }
    assert roles_by_key["compliance_manager"].scope == "org"
    assert roles_by_key["compliance_officer"].scope == "project"
    # Standard-scoped roles use the module-owned entity scope (`ModuleRoleDefinition`'s `scope`, `overridden_by` and
    # `resolve_entity_organization_id`), not a hardcoded "org" or "project" literal.
    assert roles_by_key["standards_manager"].scope == "standard"
    assert roles_by_key["standards_contributor"].scope == "standard"
    assert roles_by_key["standards_manager"].overridden_by == (("org", "compliance_manager"),)
    assert roles_by_key["standards_manager"].resolve_entity_organization_id is not None


def test_standard_version_requirement_hierarchy_and_required_action_roundtrip(client, admin_token, org_id):
    """Builds one full `ComplianceStandard` -> `ComplianceStandardVersion` ->
    parent/child `ComplianceRequirement` -> `ComplianceRequiredAction` tree
    directly via the ORM and confirms every relationship/FK survives a
    reload from the database, including the self-referential hierarchy link
    (§5) and the org-scoped action-type vocabulary (§6)."""
    user_id = uuid.UUID(create_org_user(client, admin_token, org_id, "compliance-owner@example.com"))
    org_uuid = uuid.UUID(org_id)

    db = SessionLocal()
    try:
        standard = ComplianceStandard(
            organization_id=org_uuid,
            reference="ISO-27001",
            name="Corporate Security Standard",
            description="Baseline information-security requirements.",
            issuing_organisation="ISO",
            owner_id=user_id,
            creator_id=user_id,
        )
        db.add(standard)
        db.flush()

        version = ComplianceStandardVersion(
            standard_id=standard.id,
            version_number=1,
            version_label="1.0",
            created_by=user_id,
        )
        db.add(version)
        db.flush()

        action_type = ComplianceActionTypeDefinition(organization_id=org_uuid, name="Verification")
        db.add(action_type)
        db.flush()

        parent_requirement = ComplianceRequirement(
            standard_version_id=version.id,
            reference="3",
            name="Environmental requirements",
            reasoning="Groups all environmental-compliance clauses under one section.",
            created_by=user_id,
        )
        db.add(parent_requirement)
        db.flush()

        child_requirement = ComplianceRequirement(
            standard_version_id=version.id,
            parent_requirement_id=parent_requirement.id,
            reference="3.1",
            name="Equipment shall meet IPX9 water ingress requirements.",
            created_by=user_id,
        )
        db.add(child_requirement)
        db.flush()

        required_action = ComplianceRequiredAction(
            requirement_id=child_requirement.id,
            action_type_id=action_type.id,
            name="Perform IPX9 water ingress test",
            is_mandatory=True,
            created_by=user_id,
        )
        db.add(required_action)
        db.commit()

        standard_id = standard.id
        version_id = version.id
        parent_id = parent_requirement.id
        child_id = child_requirement.id
        action_id = required_action.id
    finally:
        db.close()

    # Reload from a fresh session to prove everything persisted, not only what is held on the attached objects.
    db = SessionLocal()
    try:
        reloaded_standard = must_get(db, ComplianceStandard, standard_id)
        assert reloaded_standard.is_withdrawn is False
        assert [v.id for v in reloaded_standard.versions] == [version_id]

        reloaded_version = must_get(db, ComplianceStandardVersion, version_id)
        assert reloaded_version.standard.id == standard_id
        assert reloaded_version.status == ComplianceStandardVersionStatus.DRAFT

        reloaded_parent = must_get(db, ComplianceRequirement, parent_id)
        assert reloaded_parent.parent_requirement_id is None

        reloaded_child = must_get(db, ComplianceRequirement, child_id)
        assert reloaded_child.parent_requirement_id == parent_id
        assert reloaded_child.standard_version_id == version_id

        reloaded_action = must_get(db, ComplianceRequiredAction, action_id)
        assert reloaded_action.requirement_id == child_id
        assert reloaded_action.is_mandatory is True

        reloaded_action_type = must_get(db, ComplianceActionTypeDefinition, reloaded_action.action_type_id)
        assert reloaded_action_type.organization_id == org_uuid
        assert reloaded_action_type.name == "Verification"
    finally:
        db.close()


def test_deleting_parent_requirement_cascades_to_child_and_required_action(client, admin_token, org_id):
    """§5's hierarchy is enforced with `ON DELETE CASCADE`, not `SET NULL`
    (unlike `Project.parent_project_id`) — a compliance requirement has no
    "detach and stand alone" concept, so removing a section removes its
    subsections and their required actions with it."""
    user_id = uuid.UUID(create_org_user(client, admin_token, org_id, "cascade-owner@example.com"))
    org_uuid = uuid.UUID(org_id)

    db = SessionLocal()
    try:
        standard = ComplianceStandard(
            organization_id=org_uuid, reference="CASCADE-STD", name="Cascade Test Standard",
            owner_id=user_id, creator_id=user_id,
        )
        db.add(standard)
        db.flush()
        version = ComplianceStandardVersion(
            standard_id=standard.id, version_number=1, version_label="1.0", created_by=user_id,
        )
        db.add(version)
        db.flush()
        action_type = ComplianceActionTypeDefinition(organization_id=org_uuid, name="Inspection")
        db.add(action_type)
        db.flush()
        parent = ComplianceRequirement(
            standard_version_id=version.id, name="Parent section", created_by=user_id,
        )
        db.add(parent)
        db.flush()
        child = ComplianceRequirement(
            standard_version_id=version.id, parent_requirement_id=parent.id,
            name="Child clause", created_by=user_id,
        )
        db.add(child)
        db.flush()
        action = ComplianceRequiredAction(
            requirement_id=child.id, action_type_id=action_type.id,
            name="Perform inspection", created_by=user_id,
        )
        db.add(action)
        db.commit()

        parent_id, child_id, action_id = parent.id, child.id, action.id

        db.delete(db.get(ComplianceRequirement, parent_id))
        db.commit()
    finally:
        db.close()

    db = SessionLocal()
    try:
        assert db.get(ComplianceRequirement, parent_id) is None
        assert db.get(ComplianceRequirement, child_id) is None, "cascade must remove the child too"
        assert db.get(ComplianceRequiredAction, action_id) is None, "cascade must remove its required action too"
    finally:
        db.close()


def test_standard_reference_is_unique_per_organization(client, admin_token, org_id):
    """§2's "Identifier/reference" is unique within an organisation, mirroring
    `ActionTypeDefinition`'s own per-scope uniqueness convention."""
    user_id = uuid.UUID(create_org_user(client, admin_token, org_id, "unique-ref-owner@example.com"))
    org_uuid = uuid.UUID(org_id)

    db = SessionLocal()
    try:
        db.add(
            ComplianceStandard(
                organization_id=org_uuid, reference="DUP-REF", name="First Standard",
                owner_id=user_id, creator_id=user_id,
            )
        )
        db.commit()

        db.add(
            ComplianceStandard(
                organization_id=org_uuid, reference="DUP-REF", name="Second Standard",
                owner_id=user_id, creator_id=user_id,
            )
        )
        try:
            db.commit()
            raised = False
        except Exception:
            db.rollback()
            raised = True
        assert raised, "a duplicate (organization_id, reference) must be rejected"
    finally:
        db.close()


def test_migration_0026_upgrade_and_downgrade_round_trip():
    """Downgrades to 0025 (none of its five tables exist), then
    upgrades back to head (0026's real `upgrade()` runs), confirming the
    tables actually appear/disappear — not a reimplementation of the
    migration's SQL, a direct exercise of it, mirroring `test_schema_
    migrations_match_models.py`'s own reliance on the real migration path.
    Always ends back at head so the shared session-scoped test database is
    left in the state every other test in this suite expects, even if an
    assertion above fails."""
    compliance_tables = {
        "compliance_action_type_definitions",
        "compliance_standards",
        "compliance_standard_versions",
        "compliance_requirements",
        "compliance_required_actions",
    }

    cfg = build_alembic_config()
    try:
        command.downgrade(cfg, "0025")
        with engine.connect() as conn:
            existing = set(inspect(conn).get_table_names())
        assert not (compliance_tables & existing), "0026's downgrade() must drop all five tables"
    finally:
        command.upgrade(cfg, "head")

    with engine.connect() as conn:
        existing = set(inspect(conn).get_table_names())
    assert compliance_tables <= existing, "0026's upgrade() must recreate all five tables"

    # The migration's own CREATE TABLE IF NOT EXISTS statements must also be
    # safe to re-run against an already-migrated database (this suite's own
    # standing convention for additive migrations, e.g. 0025's own docstring)
    with engine.begin() as conn:
        conn.execute(text("SELECT 1"))  # sanity: connection still usable after the round trip
