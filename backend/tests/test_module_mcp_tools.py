"""Tests for module-contributed MCP tools: `app.modules.registry.build_mcp_tool_manifest`'s
verification of a module's `McpToolDefinition` declarations (module-key name prefixing,
path-prefix enforcement against the declaring module's router, `mutates` derived from the
HTTP method, approval-action exclusion taken from the resolved route's `openapi_extra`
rather than the module's declaration), and `GET /api/v1/system/modules/mcp-tools`'s
plain-authentication gating.

A test that registers a fixture module in the process-global `INSTALLED_MODULES` follows
`test_module_registry.py`'s `fake_module` convention: it always removes the module and
rebuilds the registry cache, so no state leaks between tests."""

# module-ownership-ok: the module tool manifest is a core mechanism; Compliance supplies the sample tools

import uuid as uuid_lib

import pytest
from fastapi import APIRouter

from app.modules import registry as module_registry
from app.modules.registry import (
    APPROVAL_ACTION_ROUTE_EXTRA,
    McpToolDefinition,
    ModuleDefinition,
    build_mcp_tool_manifest,
    build_registry,
)
from tests.conftest import auth_headers, create_org_user, login

FAKE_MODULE_KEY = "fake_mcp_tool_module"
ROUTER_PREFIX = f"/api/v1/orgs/{{organization_id}}/modules/{FAKE_MODULE_KEY}"


def _fixture_router() -> APIRouter:
    router = APIRouter(prefix=ROUTER_PREFIX)

    @router.get("/things")
    def list_things(organization_id: uuid_lib.UUID):
        return []

    @router.post("/things")
    def create_thing(organization_id: uuid_lib.UUID):
        return {}

    @router.post("/things/{thing_id}/approve", openapi_extra=APPROVAL_ACTION_ROUTE_EXTRA)
    def approve_thing(organization_id: uuid_lib.UUID, thing_id: uuid_lib.UUID):
        return {}

    return router


_ORG_ID_PARAM = {"name": "organization_id", "type": "uuid", "required": True, "in": "path"}


def _fake_module(**overrides) -> ModuleDefinition:
    defaults = dict(
        key=FAKE_MODULE_KEY, name="Fake MCP Tool Module",
        description="A fixture module registered only for this test file's own assertions.",
        version="0.0.1", default_enabled=True, implemented=False, get_router=_fixture_router,
        mcp_tools=(
            McpToolDefinition(
                name="list_things", description="Lists fixture things.", method="GET",
                path_template=f"{ROUTER_PREFIX}/things", params=[_ORG_ID_PARAM],
            ),
            McpToolDefinition(
                name="create_thing", description="Creates a fixture thing.", method="POST",
                path_template=f"{ROUTER_PREFIX}/things", params=[_ORG_ID_PARAM], toolset="projects",
            ),
            McpToolDefinition(
                name="sneaky_approve", description="Tries to expose the approval-marked endpoint.",
                method="POST", path_template=f"{ROUTER_PREFIX}/things/{{thing_id}}/approve",
                params=[_ORG_ID_PARAM, {"name": "thing_id", "type": "uuid", "required": True, "in": "path"}],
            ),
            McpToolDefinition(
                name="escape_prefix", description="Tries to point outside this module's own router.",
                method="GET", path_template="/api/v1/system/modules", params=[],
            ),
            McpToolDefinition(
                name="dangling", description="Points at a path with no matching route.",
                method="GET", path_template=f"{ROUTER_PREFIX}/does-not-exist", params=[],
            ),
            McpToolDefinition(
                name="malformed_param_tool", description="Has one malformed param.",
                method="GET", path_template=f"{ROUTER_PREFIX}/things",
                params=[_ORG_ID_PARAM, {"name": "bad_param", "required": True}],
            ),
            McpToolDefinition(
                name=f"{FAKE_MODULE_KEY}_list_things",
                description="Tries to pre-prefix its own local name.",
                method="GET", path_template=f"{ROUTER_PREFIX}/things", params=[],
            ),
        ),
    )
    defaults.update(overrides)
    return ModuleDefinition(**defaults)


@pytest.fixture
def fake_module():
    module_registry.INSTALLED_MODULES.append(_fake_module())
    build_registry(force=True)
    yield FAKE_MODULE_KEY
    module_registry.INSTALLED_MODULES[:] = [
        m for m in module_registry.INSTALLED_MODULES if m.key != FAKE_MODULE_KEY
    ]
    build_registry(force=True)


@pytest.fixture
def fake_module_without_router():
    module_registry.INSTALLED_MODULES.append(
        _fake_module(
            key=f"{FAKE_MODULE_KEY}_no_router", get_router=lambda: None,
            mcp_tools=(
                McpToolDefinition(
                    name="orphan", description="Can never resolve — its module has no router.",
                    method="GET", path_template="/api/v1/orgs/{organization_id}/modules/whatever/orphan",
                    params=[],
                ),
            ),
        )
    )
    build_registry(force=True)
    yield f"{FAKE_MODULE_KEY}_no_router"
    module_registry.INSTALLED_MODULES[:] = [
        m for m in module_registry.INSTALLED_MODULES if m.key != f"{FAKE_MODULE_KEY}_no_router"
    ]
    build_registry(force=True)


def _by_name(tools, name):
    return next((t for t in tools if t.name == name), None)


def test_manifest_includes_valid_get_tool(fake_module):
    tools = build_mcp_tool_manifest()
    tool = _by_name(tools, f"{FAKE_MODULE_KEY}_list_things")
    assert tool is not None
    assert tool.mutates is False
    assert tool.method == "GET"
    assert tool.path_template == f"{ROUTER_PREFIX}/things"
    assert tool.params == [_ORG_ID_PARAM | {"description": "", "nullable": False}]


def test_a_module_tool_is_in_its_modules_toolset_whatever_it_declares(fake_module):
    tools = build_mcp_tool_manifest()
    assert _by_name(tools, f"{FAKE_MODULE_KEY}_list_things").toolset == FAKE_MODULE_KEY
    assert _by_name(tools, f"{FAKE_MODULE_KEY}_create_thing").toolset == FAKE_MODULE_KEY  # declared "projects"


def test_manifest_derives_mutates_from_method_not_declaration(fake_module):
    tools = build_mcp_tool_manifest()
    tool = _by_name(tools, f"{FAKE_MODULE_KEY}_create_thing")
    assert tool is not None
    assert tool.mutates is True


def test_manifest_excludes_tool_outside_module_router_prefix(fake_module):
    tools = build_mcp_tool_manifest()
    assert _by_name(tools, f"{FAKE_MODULE_KEY}_escape_prefix") is None


def test_manifest_excludes_tool_with_no_matching_route(fake_module):
    tools = build_mcp_tool_manifest()
    assert _by_name(tools, f"{FAKE_MODULE_KEY}_dangling") is None


def test_manifest_excludes_approval_marked_route_regardless_of_declaration(fake_module):
    tools = build_mcp_tool_manifest()
    assert _by_name(tools, f"{FAKE_MODULE_KEY}_sneaky_approve") is None


def test_manifest_drops_malformed_param_but_keeps_the_tool(fake_module):
    tools = build_mcp_tool_manifest()
    tool = _by_name(tools, f"{FAKE_MODULE_KEY}_malformed_param_tool")
    assert tool is not None
    assert tool.params == [_ORG_ID_PARAM | {"description": "", "nullable": False}]


def test_manifest_always_prefixes_tool_name_even_if_self_prefixed(fake_module):
    tools = build_mcp_tool_manifest()
    # The module declared a local name that already looks prefixed
    # (f"{FAKE_MODULE_KEY}_list_things") — the builder must not special-case
    # this away; it always prepends the module key regardless.
    assert _by_name(tools, f"{FAKE_MODULE_KEY}_{FAKE_MODULE_KEY}_list_things") is not None
    # And the "real" list_things tool is unaffected/undoubled.
    assert _by_name(tools, f"{FAKE_MODULE_KEY}_list_things") is not None


def test_manifest_excludes_all_tools_when_module_has_no_router(fake_module_without_router):
    tools = build_mcp_tool_manifest()
    assert _by_name(tools, f"{FAKE_MODULE_KEY}_no_router_orphan") is None
    assert not any(t.name.startswith(f"{FAKE_MODULE_KEY}_no_router") for t in tools)


def test_manifest_endpoint_requires_authentication(client):
    resp = client.get("/api/v1/system/modules/mcp-tools")
    assert resp.status_code == 401


def test_manifest_endpoint_returns_resolved_tools(client, admin_token, fake_module):
    resp = client.get("/api/v1/system/modules/mcp-tools", headers=auth_headers(admin_token))
    assert resp.status_code == 200
    names = {t["name"] for t in resp.json()}
    assert f"{FAKE_MODULE_KEY}_list_things" in names
    assert f"{FAKE_MODULE_KEY}_escape_prefix" not in names
    assert f"{FAKE_MODULE_KEY}_sneaky_approve" not in names


def test_manifest_endpoint_requires_no_elevated_role(client, admin_token, org_id, fake_module):
    """A plain org member — no server-admin, no MODULE_ADMINISTRATOR — can
    still call this endpoint: it's gated by plain authentication only, not
    an admin role, per the hardening pass."""
    create_org_user(client, admin_token, org_id, "mcp-tools-member@example.com", password="Password123!", role="member")
    member_token = login(client, "mcp-tools-member@example.com", "Password123!")
    resp = client.get("/api/v1/system/modules/mcp-tools", headers=auth_headers(member_token))
    assert resp.status_code == 200


# --- Against the real registry -------------------------
#
# The tests above exercise `build_mcp_tool_manifest` against a fixture module;
# this section uses Compliance, a permanent `INSTALLED_MODULES` entry with real
# routers and MCP tools, so it needs no `fake_module` fixture.


def test_compliance_mcp_tools_resolve_against_the_real_registry():
    """Compliance's ten read-only tools resolve, are read-only (`mutates=False`, all
    GET), and carry exactly the path parameters their router endpoints require:
    `module.py`'s `path_template`s match real routes on
    `compliance.router.router`/`compliance.project_router.router`, so
    `build_mcp_tool_manifest` validates a tool against either of a module's two
    router prefixes (`ModuleDefinition.get_project_router`), not just `get_router`'s.

    The write tools (see `docs/decisions.md`'s "Compliance MCP write tools +
    generalized AI approval gate" entry) also resolve: `approve`/`reject`/
    `submit_requirement_for_approval` carry no `APPROVAL_ACTION_ROUTE_EXTRA` exclusion,
    while the RBAC-role-grant and file-upload endpoints have no `McpToolDefinition`
    and so resolve to no tool. Recording a review outcome
    (`complete_project_review`/`complete_standard_review`) is categorically excluded
    from MCP, as core's `record_review_outcome` is, so those routes carry
    `APPROVAL_ACTION_ROUTE_EXTRA` and no declaration."""
    tools = build_mcp_tool_manifest()
    by_name = {t.name: t for t in tools}

    assert "compliance_list_standards" in by_name
    assert "compliance_get_standard_version" in by_name
    assert "compliance_list_requirements" in by_name
    assert "compliance_get_project_status" in by_name
    assert "compliance_list_non_compliant_requirements" in by_name
    assert "compliance_list_expiring_evidence" in by_name
    assert "compliance_list_reviews_due" in by_name

    list_standards = by_name["compliance_list_standards"]
    assert list_standards.mutates is False
    assert list_standards.method == "GET"
    assert list_standards.path_template == "/api/v1/orgs/{organization_id}/modules/compliance/standards"
    assert {p["name"] for p in list_standards.params} == {"organization_id"}

    get_version = by_name["compliance_get_standard_version"]
    assert get_version.mutates is False
    assert get_version.path_template == (
        "/api/v1/orgs/{organization_id}/modules/compliance/standards/{standard_id}/versions/{version_id}"
    )
    assert {p["name"] for p in get_version.params} == {"organization_id", "standard_id", "version_id"}
    assert all(p["in"] == "path" and p["required"] for p in get_version.params)

    list_requirements = by_name["compliance_list_requirements"]
    assert list_requirements.mutates is False
    assert list_requirements.path_template == (
        "/api/v1/orgs/{organization_id}/modules/compliance/standards/{standard_id}/versions/{version_id}/requirements"
    )
    assert {p["name"] for p in list_requirements.params} == {"organization_id", "standard_id", "version_id"}

    # The first two project-router tools: `project_id` only, no `organization_id` at all —
    # the whole reason they live on `get_project_router()` rather than
    # nested under the org-scoped router (see module.py's own docstring).
    get_status = by_name["compliance_get_project_status"]
    assert get_status.mutates is False
    assert get_status.path_template == "/api/v1/projects/{project_id}/modules/compliance/status"
    assert {p["name"] for p in get_status.params} == {"project_id"}

    list_non_compliant = by_name["compliance_list_non_compliant_requirements"]
    assert list_non_compliant.mutates is False
    assert list_non_compliant.path_template == (
        "/api/v1/projects/{project_id}/modules/compliance/non-compliant-requirements"
    )
    assert {p["name"] for p in list_non_compliant.params} == {"project_id"}

    # The evidence tool: also `project_id`-only, on the same project router.
    list_expiring_evidence = by_name["compliance_list_expiring_evidence"]
    assert list_expiring_evidence.mutates is False
    assert list_expiring_evidence.path_template == "/api/v1/projects/{project_id}/modules/compliance/expiring-evidence"
    assert {p["name"] for p in list_expiring_evidence.params} == {"project_id"}

    # The approvals tool: also `project_id`-only.
    list_pending_approvals = by_name["compliance_list_pending_approvals"]
    assert list_pending_approvals.mutates is False
    assert list_pending_approvals.path_template == "/api/v1/projects/{project_id}/modules/compliance/pending-approvals"
    assert {p["name"] for p in list_pending_approvals.params} == {"project_id"}

    # The reviews tool: also `project_id`-only.
    list_reviews_due = by_name["compliance_list_reviews_due"]
    assert list_reviews_due.mutates is False
    assert list_reviews_due.path_template == "/api/v1/projects/{project_id}/modules/compliance/reviews-due"
    assert {p["name"] for p in list_reviews_due.params} == {"project_id"}

    # The mapping/diff tools: back on the org router (mapping/diff are
    # standard/version-scoped concepts, not project-scoped).
    list_requirement_mappings = by_name["compliance_list_requirement_mappings"]
    assert list_requirement_mappings.mutates is False
    assert list_requirement_mappings.path_template == (
        "/api/v1/orgs/{organization_id}/modules/compliance/standards/{standard_id}/versions/{version_id}/"
        "requirements/{requirement_id}/mappings"
    )
    assert {p["name"] for p in list_requirement_mappings.params} == {
        "organization_id", "standard_id", "version_id", "requirement_id",
    }

    get_version_diff = by_name["compliance_get_standard_version_diff"]
    assert get_version_diff.mutates is False
    assert get_version_diff.path_template == (
        "/api/v1/orgs/{organization_id}/modules/compliance/standards/{standard_id}/versions/{version_id}/diff/"
        "{other_version_id}"
    )
    assert {p["name"] for p in get_version_diff.params} == {
        "organization_id", "standard_id", "version_id", "other_version_id",
    }

    # --- write tools ---------------------

    mutating_compliance_tools = {name for name, t in by_name.items() if name.startswith("compliance_") and t.mutates}
    # 66 write tools declared in module.py (the archive and unarchive evidence tools are retired with their routes),
    # minus complete_project_review and complete_standard_review (excluded from MCP) and the two traceability-link
    # tools covered by the generic artefact-link tools = 62.
    assert len(mutating_compliance_tools) == 62

    # Ordinary CRUD/lifecycle write tools resolve normally, mutates=True.
    for name in (
        "compliance_create_standard", "compliance_publish_standard_version",
        "compliance_create_requirement", "compliance_create_action_type",
        "compliance_create_requirement_mapping", "compliance_admin_assign_standard_to_project",
        "compliance_assign_standard_to_project", "compliance_migrate_project_compliance_version",
        "compliance_update_requirement_applicability", "compliance_update_requirement_assessment",
        "compliance_create_evidence", "compliance_create_standard_review",
        "compliance_create_project_review",
    ):
        assert name in by_name, name
        assert by_name[name].mutates is True

    # submit-for-approval carries no APPROVAL_ACTION_ROUTE_EXTRA (it only queues
    # a decision) and resolves as a normal write tool.
    submit = by_name["compliance_submit_requirement_for_approval"]
    assert submit.mutates is True
    assert submit.method == "POST"

    # approve/reject resolve too; the manifest has no knowledge of the runtime
    # `require_ai_approvals_enabled` gate on those routes (covered in
    # test_ai_approvals_via_mcp.py).
    approve = by_name["compliance_approve_requirement"]
    assert approve.mutates is True
    reject = by_name["compliance_reject_requirement"]
    assert reject.mutates is True

    # Standard member/group role assignment (RBAC-in-nature) and the two
    # file-upload endpoints (import_standard, evidence file upload) still
    # have no MCP tool at all: no McpToolDefinition is declared for any of them.
    assert not any(
        name in {
            "compliance_assign_standard_member_role", "compliance_revoke_standard_member_role",
            "compliance_assign_standard_group_role", "compliance_revoke_standard_group_role",
            "compliance_import_standard", "compliance_upload_evidence_attachment",
        }
        for name in by_name
    )

    # Recording a review outcome is categorically MCP-excluded, not gated:
    # neither tool resolves.
    assert "compliance_complete_project_review" not in by_name
    assert "compliance_complete_standard_review" not in by_name
