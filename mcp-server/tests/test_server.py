"""
Module: tests.test_server

Integration tests for the MCP server, run against a running backend. They pin that authentication is pass-through:
no auth header fails cleanly, a bad token fails with the backend's own rejection surfaced, and a valid token succeeds
and returns real data.

Run via (from tests/container):
    docker compose exec mcp-server python -m pytest -q

Requires REQTRACK_ADMIN_EMAIL/REQTRACK_ADMIN_PASSWORD (defaults match the
bootstrap admin every stack creates on first boot) and MCP_SERVER_URL
(default http://localhost:8100/mcp, correct when run from inside the
mcp-server container itself).
"""

from __future__ import annotations

import os
import uuid

import httpx
import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import ToolError

MCP_SERVER_URL = os.environ.get("MCP_SERVER_URL", "http://localhost:8100/mcp")
REQTRACK_API_URL = os.environ.get("REQTRACK_API_URL", "http://backend:8000")
ADMIN_EMAIL = os.environ.get("REQTRACK_ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("REQTRACK_ADMIN_PASSWORD", "ChangeMe123!")

# Mirrors server.py's MCP_WRITES_ENABLED parsing: this process is separate from the mcp-server container, so it reads
# the env var itself to decide which tool set to expect from the server running at MCP_SERVER_URL.
MCP_WRITES_ENABLED = os.environ.get("MCP_WRITES_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}

READ_ONLY_TOOLS = {
    "list_organizations", "list_projects", "get_project",
    "list_requirements", "get_requirement", "get_requirement_history", "get_artefact_link_graph",
    "list_artefact_link_types", "list_link_candidate_projects",
    "search_artefact_link_candidates", "list_artefact_link_browse",
    "list_change_requests", "get_change_request", "preview_change_request_links", "list_change_request_votes",
    "list_change_request_tasks", "list_change_request_comments",
    "list_requirement_comments", "list_notifications",
    "list_my_reviews_due", "list_project_reviews_due",
    # Fine-Grained Access Control — read-only permission-vocabulary and
    # custom-role-definition tools; no grant-roster tool exists (see docs/decisions.md).
    "list_permissions", "list_custom_roles", "get_custom_role",
    "list_components", "list_categories", "list_stages",
    "list_tags", "get_artefact_tags", "find_artefacts_by_tag", "list_external_systems", "list_organization_external_systems",
    "list_requirement_types",
    "get_artefact_external_references", "find_artefacts_by_external_reference", "get_record_by_code", "search_records",
    "get_record_list_report",
    # Generic record tools: the record types and their fields, and listing and reading records of any type.
    "list_record_types", "describe_record_type", "list_records", "get_record", "list_record_comments",
    # Generic parts, settings, vocabularies and reports of the modules, and the search over the tools themselves.
    "list_record_parts", "get_record_part", "list_settings", "get_setting", "list_vocabularies", "list_vocabulary_entries",
    "list_reports", "run_report", "find_tools",
    # The end state of a record of any type: the moves it offers and the reasons the organisation allows.
    "get_record_end_state", "list_lifecycle_parts",
    # Custom report layouts: listing, reading, running, and the two text-view converters (which store nothing).
    "list_report_layouts", "get_report_layout", "run_custom_report", "get_report_layout_variables",
    "parse_report_layout_text", "format_report_layout_text", "list_report_widgets",
    # Report snippets: listing and applying one to a tree you hold (nothing is stored).
    "list_report_snippets", "apply_report_snippet",
    # Saved report snippets: listing and reading them, and checking a selection (nothing is stored).
    "list_saved_report_snippets", "get_saved_report_snippet", "check_report_snippet",
    # Report packs: listing, the run form, the counts preview (stores nothing) and a background run's status.
    "export_report_file", "list_report_packs", "get_report_pack_form", "preview_report_pack", "get_report_run",
}
WRITE_TOOLS = {
    "create_record", "update_record", "transition_record", "add_record_comment", "restart_record", "reopen_record",
    "create_record_part", "update_record_part", "delete_record_part", "update_setting", "create_vocabulary_entry",
    "update_vocabulary_entry", "delete_vocabulary_entry",
    "create_requirement", "update_requirement", "create_artefact_link", "delete_artefact_link", "copy_record", "abandon_record",
    "confirm_artefact_link", "replace_artefact_link", "request_artefact_link_change",
    "create_component", "update_component", "move_component", "delete_component",
    "create_category", "update_category", "move_category", "move_category_to_component", "delete_category",
    "remove_requirement_alias", "promote_requirement_alias", "make_requirement_alias_independent",
    "set_artefact_tags", "add_artefact_tag", "remove_artefact_tag",
    "add_artefact_external_reference", "update_artefact_external_reference", "remove_artefact_external_reference",
    "create_report_layout", "save_report_layout_version", "update_report_layout", "delete_report_layout",
    "run_report_pack", "copy_reports", "duplicate_report", "import_report_file",
    "save_report_snippet", "update_saved_report_snippet", "delete_saved_report_snippet",
    "set_saved_report_snippet_visibility", "copy_saved_report_snippet",
}
# AI approval via MCP (docs/decisions.md): approval-type tools, always
# present when write mode is on (each additionally gated at call time on a
# live org+project allow_ai_approvals setting — see the tests below).
APPROVAL_TOOLS = {
    "approve_requirement", "decide_change_request", "complete_requirement", "withdraw_record", "archive_record", "reinstate_record",
}

requires_write_mode = pytest.mark.skipif(
    not MCP_WRITES_ENABLED, reason="MCP_WRITES_ENABLED is not set on the server under test"
)


@pytest.fixture(scope="session")
def admin_token() -> str:
    """Logs in as the bootstrap admin once per test session."""
    response = httpx.post(
        f"{REQTRACK_API_URL}/api/v1/auth/login",
        json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()["access_token"]


def _client(token: str | None) -> Client:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return Client(StreamableHttpTransport(url=MCP_SERVER_URL, headers=headers))


def test_health_check_is_reachable_without_auth():
    """The plain liveness check must never require a token — an
    orchestrator's health probe has no ReqTrackManager account."""
    response = httpx.get(MCP_SERVER_URL.replace("/mcp", "/health"), timeout=10)
    assert response.status_code == 200
    assert response.text == "ok"


@pytest.mark.asyncio
async def test_tools_are_discoverable(admin_token):
    """The core tool set is exactly the expected one. Module-contributed tools are registered
    lazily from the backend's manifest (and stay registered once any earlier request has loaded
    them), so they are subtracted first: whether they are present depends on what ran before,
    which is not what this test is about (their own contract is in `test_module_tools.py`)."""
    manifest = httpx.get(
        f"{REQTRACK_API_URL}/api/v1/system/modules/mcp-tools", headers={"Authorization": f"Bearer {admin_token}"},
        timeout=30,
    )
    manifest.raise_for_status()
    module_tools = {entry["name"] for entry in manifest.json()}
    async with _client(None) as client:
        tools = {t.name for t in await client.list_tools()}
    expected = READ_ONLY_TOOLS | (WRITE_TOOLS | APPROVAL_TOOLS if MCP_WRITES_ENABLED else set())
    assert tools - module_tools == expected


@pytest.mark.asyncio
async def test_only_the_explicitly_allowed_approval_tools_exist():
    """Regression guard, updated for docs/decisions.md's "AI approval via
    MCP" entry, which deliberately reopened the original blanket exclusion
    (this same test's previous form, `test_no_tool_can_ever_approve_or_
    decide_anything`) for exactly three tools. Voting and recording a
    review outcome remain excluded in every configuration; guards against a
    *fourth* approval-type tool appearing without deliberately revisiting
    this decision again."""
    async with _client(None) as client:
        tools = {t.name for t in await client.list_tools()}
    # Checked as a *leading* verb, not a substring — a read tool like
    # "list_change_request_votes" legitimately contains "vote" (listing the
    # advisory tally, not casting one) and must not trip this guard.
    forbidden_leading_verbs = {"approve", "decide", "complete", "vote", "reject"}
    for name in tools:
        if name in APPROVAL_TOOLS:
            continue
        leading_verb = name.lower().split("_", 1)[0]
        assert leading_verb not in forbidden_leading_verbs, f"{name!r} looks like an approval-type tool"
        assert "review_outcome" not in name.lower(), f"{name!r} looks like an approval-type tool"
    if MCP_WRITES_ENABLED:
        assert APPROVAL_TOOLS <= tools


@pytest.mark.asyncio
async def test_tool_call_without_auth_header_fails_clearly():
    async with _client(None) as client:
        with pytest.raises(ToolError, match="No Authorization header"):
            await client.call_tool("list_organizations", {})


@pytest.mark.asyncio
async def test_tool_call_with_invalid_token_surfaces_backend_rejection():
    async with _client("not-a-real-token") as client:
        with pytest.raises(ToolError, match="rejected the presented access token"):
            await client.call_tool("list_organizations", {})


@pytest.mark.asyncio
async def test_tool_call_with_malformed_uuid_is_rejected_before_calling_the_backend(admin_token):
    async with _client(admin_token) as client:
        with pytest.raises(ToolError, match="must be a valid UUID"):
            await client.call_tool("get_project", {"project_id": "not-a-uuid"})


@pytest.mark.asyncio
async def test_valid_token_lists_real_organizations(admin_token):
    async with _client(admin_token) as client:
        result = await client.call_tool("list_organizations", {})
    orgs = result.data
    assert isinstance(orgs, list)
    assert all("id" in o and "name" in o for o in orgs)


@pytest.mark.asyncio
async def test_full_tool_chain_returns_consistent_real_data(admin_token):
    """Exercises list_projects -> list_requirements -> get_requirement ->
    get_requirement_history end to end against whatever real data the
    backend currently has (this project's seed scripts, if run), confirming
    the whole chain of forwarded calls stays internally consistent rather
    than just individually returning *something*."""
    async with _client(admin_token) as client:
        projects = (await client.call_tool("list_projects", {})).data
        if not projects:
            pytest.skip("No projects visible to the admin account — seed data (E2E or demo) hasn't been loaded.")
        project = projects[0]

        requirements = (await client.call_tool("list_requirements", {"project_id": project["id"]})).data["requirements"]
        if not requirements:
            pytest.skip(f"Project {project['name']!r} has no requirements to fetch.")
        requirement = requirements[0]

        detail = await client.call_tool(
            "get_requirement", {"project_id": project["id"], "requirement_id": requirement["id"]}
        )
        assert detail.data["unique_code"] == requirement["unique_code"]

        history = await client.call_tool(
            "get_requirement_history", {"project_id": project["id"], "requirement_id": requirement["id"]}
        )
        assert len(history.data) >= 1
        assert history.data[0]["version_number"] == 1


@pytest.mark.asyncio
async def test_get_artefact_link_graph_returns_the_root_and_validates_arguments(admin_token):
    """The link graph of a real requirement contains that requirement as its
    root, and bad arguments are rejected before any backend call."""
    async with _client(admin_token) as client:
        projects = (await client.call_tool("list_projects", {})).data
        if not projects:
            pytest.skip("No projects visible to the admin account — seed data hasn't been loaded.")
        project = projects[0]
        requirements = (await client.call_tool("list_requirements", {"project_id": project["id"]})).data["requirements"]
        if not requirements:
            pytest.skip(f"Project {project['name']!r} has no requirements to fetch.")
        requirement = requirements[0]
        args = {"project_id": project["id"], "artefact_type": "requirement", "artefact_id": requirement["id"]}

        graph = (await client.call_tool("get_artefact_link_graph", args)).data

        assert graph["root"]["id"] == requirement["id"] and graph["root"]["type"] == "requirement"
        assert {"nodes", "edges", "truncated", "hidden_count", "unavailable_count"} <= set(graph)
        for bad in ({"depth": 4}, {"direction": "sideways"}, {"artefact_type": "../x"}, {"artefact_id": "not-a-uuid"}):
            with pytest.raises(ToolError):
                await client.call_tool("get_artefact_link_graph", {**args, **bad})


@pytest.mark.asyncio
async def test_change_request_tool_chain_returns_consistent_real_data(admin_token):
    """Exercises list_change_requests -> get_change_request -> votes/tasks/comments
    end to end against whatever real change requests the backend currently has,
    skipping gracefully (rather than failing) if none exist in any visible project."""
    async with _client(admin_token) as client:
        projects = (await client.call_tool("list_projects", {})).data
        if not projects:
            pytest.skip("No projects visible to the admin account — seed data hasn't been loaded.")

        project = None
        change_request = None
        for candidate in projects:
            crs = (await client.call_tool("list_change_requests", {"project_id": candidate["id"]})).data
            if crs:
                project, change_request = candidate, crs[0]
                break
        if change_request is None:
            pytest.skip("No change requests found in any visible project — seed data hasn't been loaded.")

        detail = await client.call_tool(
            "get_change_request", {"project_id": project["id"], "change_request_id": change_request["id"]}
        )
        assert detail.data["id"] == change_request["id"]

        votes = await client.call_tool(
            "list_change_request_votes", {"project_id": project["id"], "change_request_id": change_request["id"]}
        )
        assert "votes" in votes.data and "approve_count" in votes.data

        tasks = await client.call_tool(
            "list_change_request_tasks", {"project_id": project["id"], "change_request_id": change_request["id"]}
        )
        assert isinstance(tasks.data, list)

        comments = await client.call_tool(
            "list_change_request_comments", {"project_id": project["id"], "change_request_id": change_request["id"]}
        )
        assert isinstance(comments.data, list)


@pytest.mark.asyncio
async def test_requirement_comments_tool_returns_a_list(admin_token):
    async with _client(admin_token) as client:
        projects = (await client.call_tool("list_projects", {})).data
        if not projects:
            pytest.skip("No projects visible to the admin account — seed data hasn't been loaded.")
        project = projects[0]

        requirements = (await client.call_tool("list_requirements", {"project_id": project["id"]})).data["requirements"]
        if not requirements:
            pytest.skip(f"Project {project['name']!r} has no requirements to fetch comments for.")
        requirement = requirements[0]

        comments = await client.call_tool(
            "list_requirement_comments", {"project_id": project["id"], "requirement_id": requirement["id"]}
        )
        assert isinstance(comments.data, list)


@pytest.mark.asyncio
async def test_notifications_and_reviews_due_tools_return_lists(admin_token):
    async with _client(admin_token) as client:
        notifications = await client.call_tool("list_notifications", {})
        assert isinstance(notifications.data, list)

        my_reviews = await client.call_tool("list_my_reviews_due", {})
        assert isinstance(my_reviews.data, list)

        projects = (await client.call_tool("list_projects", {})).data
        if not projects:
            pytest.skip("No projects visible to the admin account — seed data hasn't been loaded.")
        project_reviews = await client.call_tool("list_project_reviews_due", {"project_id": projects[0]["id"]})
        assert isinstance(project_reviews.data, list)


@pytest.mark.asyncio
async def test_list_permissions_returns_the_vocabulary(admin_token):
    """Fine-Grained Access Control: `list_permissions` returns at least the
    fixed administrative permissions (they exist for every organisation,
    with no artefact-type registry dependency), each with the expected
    shape."""
    headers = {"Authorization": f"Bearer {admin_token}"}
    org_id = httpx.get(
        f"{REQTRACK_API_URL}/api/v1/orgs", params={"mine": "true"}, headers=headers, timeout=10
    ).json()[0]["id"]

    async with _client(admin_token) as client:
        permissions = (await client.call_tool("list_permissions", {"organization_id": org_id})).data

    assert isinstance(permissions, list)
    keys = {p["key"] for p in permissions}
    assert "grant_roles" in keys
    grant_roles_entry = next(p for p in permissions if p["key"] == "grant_roles")
    assert grant_roles_entry["artefact_type"] is None
    assert grant_roles_entry["level"] is None
    assert grant_roles_entry["subtype"] is None
    for p in permissions:
        assert set(p.keys()) >= {"key", "label", "artefact_type", "level", "subtype"}


@pytest.mark.asyncio
async def test_list_and_get_custom_role_round_trip(admin_token):
    """Creates a real custom role via the backend API (this server has no
    write tool for it — see the module docstring's "not exposed" section),
    then confirms `list_custom_roles`/`get_custom_role` surface it with its
    own definition (name/description/scope/permissions), never a grant
    roster — there is no tool that could even ask for one."""
    headers = {"Authorization": f"Bearer {admin_token}"}
    org_id = httpx.get(
        f"{REQTRACK_API_URL}/api/v1/orgs", params={"mine": "true"}, headers=headers, timeout=10
    ).json()[0]["id"]
    suffix = uuid.uuid4().hex[:8]
    created = httpx.post(
        f"{REQTRACK_API_URL}/api/v1/orgs/{org_id}/custom-roles",
        json={"name": f"MCP Test Role {suffix}", "description": "", "scope": "org", "permissions": ["grant_roles"]},
        headers=headers, timeout=10,
    )
    created.raise_for_status()
    role = created.json()

    async with _client(admin_token) as client:
        roles = (await client.call_tool("list_custom_roles", {"organization_id": org_id})).data
        assert any(r["id"] == role["id"] for r in roles)

        detail = (
            await client.call_tool("get_custom_role", {"organization_id": org_id, "role_id": role["id"]})
        ).data
        assert detail["id"] == role["id"]
        assert detail["name"] == role["name"]
        assert detail["scope"] == "org"
        assert "grant_roles" in detail["permissions"]
        # No grant-roster field of any kind is present on this shape.
        assert "granted_users" not in detail and "grants" not in detail


@pytest.mark.asyncio
async def test_get_custom_role_unknown_id_fails_clearly(admin_token):
    headers = {"Authorization": f"Bearer {admin_token}"}
    org_id = httpx.get(
        f"{REQTRACK_API_URL}/api/v1/orgs", params={"mine": "true"}, headers=headers, timeout=10
    ).json()[0]["id"]

    async with _client(admin_token) as client:
        with pytest.raises(ToolError):
            await client.call_tool("get_custom_role", {"organization_id": org_id, "role_id": str(uuid.uuid4())})


def _create_test_project(admin_token: str) -> tuple[str, str, str]:
    """Creates a throwaway project, with one component and one category,
    via the real backend API — so write-mode tests have deterministic ids
    to exercise rather than depending on whatever seed data (E2E/demo, or
    none at all) happens to be loaded. `admin_token`'s bootstrap account
    always has its own organisation (I-M-08) to create it in, and becomes
    this project's manager on creation (C-U-10), the same as a real user
    creating a project through the UI would."""
    headers = {"Authorization": f"Bearer {admin_token}"}
    org_id = httpx.get(f"{REQTRACK_API_URL}/api/v1/orgs", params={"mine": "true"}, headers=headers, timeout=10).json()[0]["id"]
    suffix = uuid.uuid4().hex[:8]
    project = httpx.post(
        f"{REQTRACK_API_URL}/api/v1/projects",
        json={"organization_id": org_id, "name": f"MCP Write Test {suffix}", "summary": ""},
        headers=headers, timeout=10,
    )
    project.raise_for_status()
    project_id = project.json()["id"]
    component = httpx.post(
        f"{REQTRACK_API_URL}/api/v1/projects/{project_id}/components",
        json={"name": "Software", "prefix": f"SW{suffix[:4]}"}, headers=headers, timeout=10,
    )
    component.raise_for_status()
    component_id = component.json()["id"]
    category = httpx.post(
        f"{REQTRACK_API_URL}/api/v1/projects/{project_id}/categories",
        json={"name": "Performance", "prefix": f"PF{suffix[:4]}", "component_id": component_id},
        headers=headers, timeout=10,
    )
    category.raise_for_status()
    return project_id, component_id, category.json()["id"]


@pytest.mark.asyncio
@requires_write_mode
async def test_create_requirement_creates_a_real_draft_requirement(admin_token):
    project_id, component_id, category_id = _create_test_project(admin_token)
    async with _client(admin_token) as client:
        created = await client.call_tool(
            "create_requirement",
            {
                "project_id": project_id, "name": "AI-authored requirement",
                "component_id": component_id, "category_id": category_id,
                "reasoning": "Written by a test.",
            },
        )
    assert created.data["name"] == "AI-authored requirement"
    assert created.data["reasoning"] == "Written by a test."
    # Always starts in draft — no way to create pre-approved (see this
    # tool's own docstring).
    assert created.data["status"] == "draft"


@pytest.mark.asyncio
@requires_write_mode
async def test_copy_record_makes_a_new_draft_and_refuses_what_cannot_be_copied(admin_token):
    """A copy has a code and title of its own and the source's content; bad arguments and a type with no copy fail clearly."""
    project_id, component_id, category_id = _create_test_project(admin_token)
    async with _client(admin_token) as client:
        source = (await client.call_tool(
            "create_requirement",
            {"project_id": project_id, "name": "Source", "component_id": component_id, "category_id": category_id, "reasoning": "Why."},
        )).data
        copied = (await client.call_tool(
            "copy_record", {"project_id": project_id, "record_type": "requirement", "code": source["unique_code"]},
        )).data
        assert copied["artefact_type"] == "requirement" and copied["code"] != source["unique_code"]
        renamed = (await client.call_tool(
            "copy_record",
            {"project_id": project_id, "record_type": "requirement", "code": source["unique_code"], "title": "Renamed copy"},
        )).data
        assert renamed["id"] != copied["id"]
        with pytest.raises(ToolError, match="code must not be empty"):
            await client.call_tool("copy_record", {"project_id": project_id, "record_type": "requirement", "code": " "})
        with pytest.raises(ToolError, match="cannot change"):
            await client.call_tool(
                "copy_record",
                {"project_id": project_id, "record_type": "requirement", "code": source["unique_code"], "overrides": {"no_such_column": "x"}},
            )
        with pytest.raises(ToolError):
            await client.call_tool("copy_record", {"project_id": project_id, "record_type": "requirement", "code": "NOPE-999"})


def _create_empty_test_project(admin_token: str) -> str:
    """Creates a throwaway project with no components or categories (a project is not something the MCP
    server creates)."""
    headers = {"Authorization": f"Bearer {admin_token}"}
    org_id = httpx.get(f"{REQTRACK_API_URL}/api/v1/orgs", params={"mine": "true"}, headers=headers, timeout=10).json()[0]["id"]
    project = httpx.post(
        f"{REQTRACK_API_URL}/api/v1/projects",
        json={"organization_id": org_id, "name": f"MCP Structure Test {uuid.uuid4().hex[:8]}", "summary": ""},
        headers=headers, timeout=10,
    )
    project.raise_for_status()
    return project.json()["id"]


@pytest.mark.asyncio
@requires_write_mode
async def test_a_new_project_is_structured_and_a_requirement_created_using_only_mcp_tools(admin_token):
    """Components, categories and a requirement through the tools alone; reorder, rename, and the delete rules
    (an empty item only, and the only category once it is empty)."""
    project_id = _create_empty_test_project(admin_token)
    base = {"project_id": project_id}
    async with _client(admin_token) as client:
        assert (await client.call_tool("list_components", base)).data == []

        software = (await client.call_tool("create_component", {**base, "name": "Software", "prefix": "sw"})).data
        hardware = (await client.call_tool("create_component", {**base, "name": "Hardware", "prefix": "HW"})).data
        assert software["prefix"] == "SW"
        with pytest.raises(ToolError, match="prefix already exists"):
            await client.call_tool("create_component", {**base, "name": "Again", "prefix": "SW"})

        perf = (await client.call_tool("create_category", {**base, "component_id": software["id"], "name": "Performance", "prefix": "perf"})).data
        safe = (await client.call_tool("create_category", {**base, "component_id": software["id"], "name": "Safety", "prefix": "SAF"})).data
        assert perf["component_id"] == software["id"]
        with pytest.raises(ToolError, match="prefix already exists"):
            await client.call_tool("create_category", {**base, "component_id": software["id"], "name": "Dup", "prefix": "PERF"})
        with pytest.raises(ToolError):
            await client.call_tool("create_category", {**base, "component_id": str(uuid.uuid4()), "name": "Orphan", "prefix": "ORP"})

        await client.call_tool("move_component", {**base, "component_id": hardware["id"], "direction": "up"})
        assert [c["name"] for c in (await client.call_tool("list_components", base)).data] == ["Hardware", "Software"]
        await client.call_tool("move_category", {**base, "category_id": safe["id"], "direction": "up"})
        assert [c["name"] for c in (await client.call_tool("list_categories", {**base, "component_id": software["id"]})).data] == [
            "Safety", "Performance",
        ]
        assert (await client.call_tool("list_categories", {**base, "component_id": hardware["id"]})).data == []
        renamed = (await client.call_tool("update_category", {**base, "category_id": perf["id"], "name": "Perf", "prefix": "prf"})).data
        assert (renamed["name"], renamed["prefix"]) == ("Perf", "PRF")
        assert (await client.call_tool("list_stages", base)).data

        requirement = (
            await client.call_tool(
                "create_requirement",
                {**base, "name": "Boots quickly", "component_id": software["id"], "category_id": perf["id"]},
            )
        ).data
        assert requirement["unique_code"].startswith("SW-PRF-")

        # A category or component that is in use is refused, and nothing is lost.
        with pytest.raises(ToolError, match="requirements: 1"):
            await client.call_tool("delete_category", {**base, "category_id": perf["id"]})
        with pytest.raises(ToolError):
            await client.call_tool("delete_component", {**base, "component_id": software["id"]})
        await client.call_tool("update_requirement", {**base, "requirement_id": requirement["id"], "category_id": safe["id"]})
        assert (await client.call_tool("delete_category", {**base, "category_id": perf["id"]})).data == {
            "deleted": True, "category_id": perf["id"],
        }
        assert (await client.call_tool("delete_component", {**base, "component_id": hardware["id"]})).data["deleted"] is True
        assert [c["name"] for c in (await client.call_tool("list_categories", base)).data] == ["Safety"]


@pytest.mark.asyncio
@requires_write_mode
async def test_artefact_link_tools_round_trip_and_validate_arguments(admin_token):
    """List the usable link types of a requirement, link it to another, see it in the link graph, then
    remove the link; bad arguments are rejected before any backend call."""
    project_id, component_id, category_id = _create_test_project(admin_token)
    async with _client(admin_token) as client:
        ids = []
        for name in ("Link source", "Link target"):
            created = await client.call_tool(
                "create_requirement",
                {"project_id": project_id, "name": name, "component_id": component_id, "category_id": category_id},
            )
            ids.append(created.data["id"])
        base = {"project_id": project_id, "artefact_type": "requirement", "artefact_id": ids[0]}

        listed = (await client.call_tool("list_artefact_link_types", base)).data
        related = next(o for o in listed["options"] if o["phrase"] == "Related to")
        assert related["direction"] == "outgoing"
        assert {"requirement", "requirement_action"} <= set(related["other_types"])
        assert len({t["type"] for t in listed["record_types"]}) == len(listed["record_types"])
        narrowed = (await client.call_tool("list_artefact_link_types", {**base, "other_type": "requirement"})).data
        assert any(o["phrase"] == "Related to" for o in narrowed["options"])

        # Finding the other record: a global search by text, one type narrowed by its browse levels.
        found = (await client.call_tool("search_artefact_link_candidates", {**base, "q": "Link target"})).data
        assert [(i["type"], i["id"]) for i in found["items"]] == [("requirement", ids[1])]
        assert (await client.call_tool("search_artefact_link_candidates", {**base, "q": "L"})).data["items"] == []
        level = (await client.call_tool("list_artefact_link_browse", {**base, "other_type": "requirement"})).data
        assert level["key"] == "component" and level["options"]
        narrowed_search = (await client.call_tool("search_artefact_link_candidates", {
            **base, "other_type": "requirement", "selected": f"component:{level['options'][0]['id']}",
        })).data
        assert [i["id"] for i in narrowed_search["items"]] == [ids[1]]
        for bad_call, bad_args in (
            ("search_artefact_link_candidates", {"other_type": "Bad Type"}),
            ("list_artefact_link_browse", {"other_type": "../x"}),
            ("list_artefact_link_browse", {"other_type": "requirement", "selected": "component:not-an-option"}),
        ):
            with pytest.raises(ToolError):
                await client.call_tool(bad_call, {**base, **bad_args})

        created = (await client.call_tool("create_artefact_link", {
            **base, "link_type_id": related["link_type_id"], "direction": related["direction"],
            "other_type": "requirement", "other_id": ids[1],
        })).data
        assert created["phrase"] == "Related to" and created["other"]["id"] == ids[1]

        graph = (await client.call_tool("get_artefact_link_graph", base)).data
        assert {n["id"] for n in graph["nodes"]} == set(ids)

        deleted = (await client.call_tool("delete_artefact_link", {**base, "link_id": created["id"]})).data
        assert deleted == {"deleted": True, "link_id": created["id"]}
        assert len((await client.call_tool("get_artefact_link_graph", base)).data["nodes"]) == 1

        valid = {**base, "link_type_id": related["link_type_id"], "direction": "outgoing", "other_type": "requirement", "other_id": ids[1]}
        for bad in ({"direction": "sideways"}, {"other_type": "../x"}, {"link_type_id": "not-a-uuid"}, {"artefact_id": "nope"}):
            with pytest.raises(ToolError):
                await client.call_tool("create_artefact_link", {**valid, **bad})
        with pytest.raises(ToolError):
            await client.call_tool("list_artefact_link_types", {**base, "other_type": "Bad Type"})

        # Nested-project linking: the candidate list always offers the project itself, and a malformed
        # or unrelated `other_project_id` is rejected.
        candidates = (await client.call_tool("list_link_candidate_projects", {"project_id": project_id})).data
        assert [(i["id"], i["relation"]) for i in candidates["items"]] == [(project_id, "same")]
        with pytest.raises(ToolError):
            await client.call_tool("list_artefact_link_types", {**base, "other_project_id": "nope"})
        with pytest.raises(ToolError):
            await client.call_tool("list_artefact_link_types", {**base, "other_project_id": str(uuid.uuid4())})


@pytest.mark.asyncio
@requires_write_mode
async def test_update_requirement_partial_edit_preserves_untouched_fields(admin_token):
    project_id, component_id, category_id = _create_test_project(admin_token)
    async with _client(admin_token) as client:
        created = await client.call_tool(
            "create_requirement",
            {
                "project_id": project_id, "name": "Original name",
                "component_id": component_id, "category_id": category_id,
                "reasoning": "Original reasoning.", "clarification": "Original clarification.",
            },
        )
        requirement_id = created.data["id"]

        updated = await client.call_tool(
            "update_requirement",
            {"project_id": project_id, "requirement_id": requirement_id, "reasoning": "Updated reasoning."},
        )
    assert updated.data["reasoning"] == "Updated reasoning."
    # Fields the call didn't mention survive the partial update unchanged.
    assert updated.data["name"] == "Original name"
    assert updated.data["clarification"] == "Original clarification."
    assert updated.data["status"] == "draft"


@pytest.mark.asyncio
@requires_write_mode
async def test_update_requirement_cannot_change_status_even_if_explicitly_requested(admin_token):
    """update_requirement has no `status` parameter at all — calling it
    with one anyway must fail before it can ever reach the backend as an
    approval/completion attempt, regardless of the calling account's own role."""
    project_id, component_id, category_id = _create_test_project(admin_token)
    async with _client(admin_token) as client:
        created = await client.call_tool(
            "create_requirement",
            {
                "project_id": project_id, "name": "Cannot self-approve",
                "component_id": component_id, "category_id": category_id,
            },
        )
        with pytest.raises(ToolError):
            await client.call_tool(
                "update_requirement",
                {"project_id": project_id, "requirement_id": created.data["id"], "status": "approved"},
            )


@pytest.mark.asyncio
@requires_write_mode
async def test_update_requirement_rejects_edits_to_a_locked_requirement(admin_token):
    """Approves a requirement directly via the real REST API first (no MCP
    tool can do this — see the guardrail tests above), then confirms
    update_requirement surfaces a clear conflict rather than a raw 409."""
    project_id, component_id, category_id = _create_test_project(admin_token)
    headers = {"Authorization": f"Bearer {admin_token}"}
    async with _client(admin_token) as client:
        created = await client.call_tool(
            "create_requirement",
            {
                "project_id": project_id, "name": "Will be approved",
                "component_id": component_id, "category_id": category_id,
            },
        )
        requirement_id = created.data["id"]

        current = httpx.get(
            f"{REQTRACK_API_URL}/api/v1/projects/{project_id}/requirements/{requirement_id}",
            headers=headers, timeout=10,
        ).json()
        approve = httpx.put(
            f"{REQTRACK_API_URL}/api/v1/projects/{project_id}/requirements/{requirement_id}",
            json={
                "name": current["name"], "reasoning": current["reasoning"], "clarification": current["clarification"],
                "description": current["description"], "component_id": current["component_id"],
                "category_id": current["category_id"], "owner": current["owner"], "status": "approved",
                "level": current["level"], "keywords": current["keywords"], "custom_fields": current["custom_fields"],
            },
            headers=headers, timeout=10,
        )
        assert approve.status_code == 200, approve.text

        with pytest.raises(ToolError, match="approved"):
            await client.call_tool(
                "update_requirement",
                {"project_id": project_id, "requirement_id": requirement_id, "reasoning": "Should not be allowed."},
            )


def _own_org_id(admin_token: str) -> str:
    headers = {"Authorization": f"Bearer {admin_token}"}
    return httpx.get(f"{REQTRACK_API_URL}/api/v1/orgs", params={"mine": "true"}, headers=headers, timeout=10).json()[0]["id"]


def _set_ai_approvals(admin_token: str, org_id: str, project_id: str, *, org_enabled: bool, project_enabled: bool) -> None:
    headers = {"Authorization": f"Bearer {admin_token}"}
    org_resp = httpx.put(
        f"{REQTRACK_API_URL}/api/v1/orgs/{org_id}/advanced-settings",
        json={"allow_ai_approvals": org_enabled}, headers=headers, timeout=10,
    )
    org_resp.raise_for_status()
    project_resp = httpx.patch(
        f"{REQTRACK_API_URL}/api/v1/projects/{project_id}",
        json={"allow_ai_approvals": project_enabled}, headers=headers, timeout=10,
    )
    project_resp.raise_for_status()


@pytest.mark.asyncio
@requires_write_mode
async def test_approve_requirement_blocked_until_ai_approval_enabled_for_both_org_and_project(admin_token):
    """AI approval via MCP (docs/decisions.md): approve_requirement fails
    with a clear error while either flag is off, even for this admin
    account's own full project-manager rights, and succeeds once both are
    explicitly enabled — recording "Approved via MCP." in the requirement's
    history so it's distinguishable from a human approving directly."""
    project_id, component_id, category_id = _create_test_project(admin_token)
    org_id = _own_org_id(admin_token)
    headers = {"Authorization": f"Bearer {admin_token}"}
    async with _client(admin_token) as client:
        created = await client.call_tool(
            "create_requirement",
            {"project_id": project_id, "name": "Needs AI approval", "component_id": component_id, "category_id": category_id},
        )
        requirement_id = created.data["id"]

        with pytest.raises(ToolError, match="AI approval is not enabled"):
            await client.call_tool("approve_requirement", {"project_id": project_id, "requirement_id": requirement_id})

        _set_ai_approvals(admin_token, org_id, project_id, org_enabled=True, project_enabled=False)
        with pytest.raises(ToolError, match="AI approval is not enabled"):
            await client.call_tool("approve_requirement", {"project_id": project_id, "requirement_id": requirement_id})

        _set_ai_approvals(admin_token, org_id, project_id, org_enabled=True, project_enabled=True)
        approved = await client.call_tool(
            "approve_requirement", {"project_id": project_id, "requirement_id": requirement_id}
        )
    assert approved.data["status"] == "approved"

    history = httpx.get(
        f"{REQTRACK_API_URL}/api/v1/projects/{project_id}/requirements/{requirement_id}/history",
        headers=headers, timeout=10,
    ).json()
    assert history[-1]["change_note"] == "Approved via MCP."


@pytest.mark.asyncio
@requires_write_mode
async def test_approve_requirement_comment_is_recorded_in_the_history(admin_token):
    """The optional `comment` is appended to the "Approved via MCP" change note."""
    project_id, component_id, category_id = _create_test_project(admin_token)
    org_id = _own_org_id(admin_token)
    _set_ai_approvals(admin_token, org_id, project_id, org_enabled=True, project_enabled=True)
    async with _client(admin_token) as client:
        created = await client.call_tool(
            "create_requirement",
            {"project_id": project_id, "name": "Approved with a note", "component_id": component_id, "category_id": category_id},
        )
        requirement_id = created.data["id"]
        await client.call_tool(
            "approve_requirement",
            {"project_id": project_id, "requirement_id": requirement_id, "comment": "Checked the acceptance criteria"},
        )
    history = httpx.get(
        f"{REQTRACK_API_URL}/api/v1/projects/{project_id}/requirements/{requirement_id}/history",
        headers={"Authorization": f"Bearer {admin_token}"}, timeout=10,
    ).json()
    assert history[-1]["change_note"] == "Approved via MCP: Checked the acceptance criteria"


@pytest.mark.asyncio
@requires_write_mode
async def test_a_plain_api_call_to_approve_is_unaffected_by_ai_approval_flags(admin_token):
    """Regression guard: the new gate must only ever apply to an MCP-
    originated call — a plain REST call (no X-Reqtrack-Client header, which
    is exactly what a browser/curl call looks like) must keep working via
    ordinary RBAC alone, with both flags left at their default (off)."""
    project_id, component_id, category_id = _create_test_project(admin_token)
    headers = {"Authorization": f"Bearer {admin_token}"}
    created = httpx.post(
        f"{REQTRACK_API_URL}/api/v1/projects/{project_id}/requirements",
        json={"name": "Direct approval", "component_id": component_id, "category_id": category_id},
        headers=headers, timeout=10,
    ).json()
    approve = httpx.post(
        f"{REQTRACK_API_URL}/api/v1/projects/{project_id}/requirements/{created['id']}/approve",
        headers=headers, timeout=10,
    )
    assert approve.status_code == 200, approve.text


@pytest.mark.asyncio
@requires_write_mode
async def test_complete_and_decide_change_request_are_also_gated(admin_token):
    project_id, component_id, category_id = _create_test_project(admin_token)
    org_id = _own_org_id(admin_token)
    headers = {"Authorization": f"Bearer {admin_token}"}
    async with _client(admin_token) as client:
        created = await client.call_tool(
            "create_requirement",
            {"project_id": project_id, "name": "For completion", "component_id": component_id, "category_id": category_id},
        )
        requirement_id = created.data["id"]
        approve = httpx.post(
            f"{REQTRACK_API_URL}/api/v1/projects/{project_id}/requirements/{requirement_id}/approve",
            headers=headers, timeout=10,
        )
        assert approve.status_code == 200

        with pytest.raises(ToolError, match="AI approval is not enabled"):
            await client.call_tool("complete_requirement", {"project_id": project_id, "requirement_id": requirement_id})

        _set_ai_approvals(admin_token, org_id, project_id, org_enabled=True, project_enabled=True)
        completed = await client.call_tool(
            "complete_requirement", {"project_id": project_id, "requirement_id": requirement_id}
        )
    assert completed.data["is_completed"] is True


@pytest.mark.asyncio
@requires_write_mode
async def test_default_scope_headers_let_project_id_be_omitted(admin_token):
    """AI approval via MCP work also added optional X-Default-Organization-Id/
    X-Default-Project-Id connection headers as a convenience — a client
    configured with one can omit project_id from a tool call entirely."""
    project_id, component_id, category_id = _create_test_project(admin_token)
    headers = {"Authorization": f"Bearer {admin_token}", "X-Default-Project-Id": project_id}
    async with Client(StreamableHttpTransport(url=MCP_SERVER_URL, headers=headers)) as client:
        created = await client.call_tool(
            "create_requirement", {"name": "Defaulted scope", "component_id": component_id, "category_id": category_id}
        )
        assert created.data["name"] == "Defaulted scope"

        requirements = await client.call_tool("list_requirements", {})
        assert any(r["id"] == created.data["id"] for r in requirements.data["requirements"])


@pytest.mark.asyncio
async def test_missing_project_id_and_no_default_scope_fails_clearly(admin_token):
    async with _client(admin_token) as client:
        with pytest.raises(ToolError, match="X-Default-Project-Id"):
            await client.call_tool("get_project", {})


LOGIN_PAGE_URL = MCP_SERVER_URL.replace("/mcp", "/login")


def test_login_page_renders_form():
    """`GET /login` must work with no Authorization header at all — it's
    the thing a user visits precisely because they don't have a token yet."""
    response = httpx.get(LOGIN_PAGE_URL, timeout=10)
    assert response.status_code == 200
    assert "Sign in" in response.text
    assert "no-store" in response.headers.get("cache-control", "")


def test_login_with_invalid_credentials_shows_generic_error_without_echoing_input():
    response = httpx.post(LOGIN_PAGE_URL, data={"email": "nobody@example.com", "password": "wrong"}, timeout=10)
    assert response.status_code == 200
    assert "Invalid email or password" in response.text
    assert "nobody@example.com" not in response.text


def test_login_with_valid_credentials_returns_a_usable_token():
    response = httpx.post(LOGIN_PAGE_URL, data={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}, timeout=10)
    assert response.status_code == 200
    assert "Signed in" in response.text
    assert "/mcp" in response.text
    assert "no-store" in response.headers.get("cache-control", "")
    # What the page shows is a personal access token, never the session token: it cannot manage the account.
    assert "rtm_pat_" in response.text
    assert "personal access token" in response.text


def test_login_2fa_with_bad_challenge_token_shows_generic_error():
    """Exercises the error path of the second-step route without needing a
    real 2FA-enabled seeded account (none exists in this project's seed
    data) — a malformed/garbage challenge token is rejected by the backend
    the same way an expired one would be, which is exactly what this route
    needs to surface cleanly."""
    response = httpx.post(
        MCP_SERVER_URL.replace("/mcp", "/login/2fa"),
        data={"challenge_token": "not-a-real-challenge-token", "code": "000000"},
        timeout=10,
    )
    assert response.status_code == 200
    assert "Invalid or expired code" in response.text


def _create_test_org(admin_token: str, *, sso_enabled: bool) -> str:
    """Creates a throwaway org (via the real backend API, server-admin
    only) with a unique slug, to test /login's SSO-branch rendering
    without touching any seeded org. Returns the slug.

    The full SSO *login* round trip (Keycloak redirect, callback,
    provisioning) is proven end to end by
    tests/playwright/tests/e2e-workflows/sso.spec.ts, which has a real
    identity provider to drive a browser through — not reproducible here
    with httpx alone. What's testable at this level, and what these tests
    cover, is /login's org-lookup and conditional rendering.

    A server admin has no role of its own in a brand-new org (I-M-05: the
    server admin role doesn't grant org-internal access) — the one
    documented carve-out is creating that org's *initial* user directly
    with a role, which is what's used here to get a caller who can then
    configure SSO, mirroring how a real org would actually be set up.
    """
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    slug = f"mcp-test-{uuid.uuid4().hex[:10]}"
    org = httpx.post(f"{REQTRACK_API_URL}/api/v1/orgs", json={"name": slug}, headers=admin_headers, timeout=10).json()

    owner_email = f"{slug}@example.com"
    owner_password = "TestOrgOwner123!"
    create_owner = httpx.post(
        f"{REQTRACK_API_URL}/api/v1/orgs/{org['id']}/users",
        json={"email": owner_email, "display_name": "Test Org Owner", "password": owner_password, "role": "org_admin"},
        headers=admin_headers, timeout=10,
    )
    create_owner.raise_for_status()

    login = httpx.post(
        f"{REQTRACK_API_URL}/api/v1/auth/login", json={"email": owner_email, "password": owner_password}, timeout=10,
    )
    login.raise_for_status()
    owner_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    sso_resp = httpx.put(
        f"{REQTRACK_API_URL}/api/v1/orgs/{org['id']}/sso-config",
        json={
            "slug": slug, "sso_enabled": sso_enabled, "sso_only": False,
            "oidc_issuer_url": "https://example-idp.invalid/realm" if sso_enabled else None,
            "oidc_client_id": "test-client" if sso_enabled else None,
        },
        headers=owner_headers, timeout=10,
    )
    sso_resp.raise_for_status()
    return slug


def test_login_page_without_org_param_has_no_sso_button():
    response = httpx.get(LOGIN_PAGE_URL, timeout=10)
    assert "sso-btn" not in response.text


def test_login_page_with_unknown_org_shows_error_and_no_sso_button():
    response = httpx.get(LOGIN_PAGE_URL, params={"org": "no-such-org-slug"}, timeout=10)
    assert response.status_code == 200
    assert "No organisation found" in response.text
    assert "sso-btn" not in response.text


def test_login_page_with_non_sso_org_shows_error_and_no_sso_button(admin_token):
    slug = _create_test_org(admin_token, sso_enabled=False)
    response = httpx.get(LOGIN_PAGE_URL, params={"org": slug}, timeout=10)
    assert response.status_code == 200
    assert "does not have SSO enabled" in response.text
    assert "sso-btn" not in response.text


def test_login_page_with_sso_enabled_org_shows_sso_button_and_native_form(admin_token):
    slug = _create_test_org(admin_token, sso_enabled=True)
    response = httpx.get(LOGIN_PAGE_URL, params={"org": slug}, timeout=10)
    assert response.status_code == 200
    assert 'id="sso-btn"' in response.text
    assert f'data-org-slug="{slug}"' in response.text
    assert 'name="password"' in response.text  # sso_only=False: native form still offered


def test_login_oidc_complete_page_renders_without_a_token():
    """The landing page itself is entirely client-rendered (see
    _OIDC_COMPLETE_BODY) — without a token in the URL fragment (which a
    plain GET never has, since fragments never reach the server), it must
    still return a normal page rather than erroring, and never require
    auth to view."""
    response = httpx.get(LOGIN_PAGE_URL.replace("/login", "/login/oidc/complete"), timeout=10)
    assert response.status_code == 200
    assert "Completing sign-in" in response.text
    assert "no-store" in response.headers.get("cache-control", "")


@pytest.mark.asyncio
async def test_search_records_validates_arguments_and_finds_a_real_project(admin_token):
    """Bad arguments are rejected before any backend call; a real search returns the documented shape."""
    async with _client(admin_token) as client:
        for arguments, message in (
            ({"query": "a"}, "between 2 and 200"),
            ({"query": "ok", "match": "regex"}, "'match' must be"),
            ({"query": "ok", "limit": 0}, "'limit' must be"),
            ({"query": "ok", "scope": "nonsense"}, "'scope' must be"),
            ({"query": "ok", "types": ["Bad Type"]}, "lowercase artefact type"),
            ({"query": "ok", "fields": ["Bad Field"]}, "search field keys"),
            ({"query": "ok", "organization_ids": ["nope"]}, "valid UUID"),
        ):
            with pytest.raises(ToolError, match=message):
                await client.call_tool("search_records", arguments)

        projects = (await client.call_tool("list_projects", {})).data
        if not projects:
            pytest.skip("No projects visible to the admin account — seed data (E2E or demo) hasn't been loaded.")
        result = (await client.call_tool("search_records", {"query": projects[0]["name"][:12], "types": ["project"]})).data
        assert {"hits", "total", "type_counts", "fields_used"} <= set(result)
        assert any(hit["id"] == projects[0]["id"] for hit in result["hits"])
        assert all("qualified_code" in hit for hit in result["hits"])


@pytest.mark.asyncio
async def test_get_record_list_report_validates_arguments_and_returns_the_table(admin_token):
    """Bad arguments are rejected before any backend call; a real run returns the report's table, code first."""
    async with _client(admin_token) as client:
        for arguments, message in (
            ({"record_type": "requirement", "project_scope": "everywhere"}, "project_scope must be"),
            ({"record_type": "requirement", "tag_mode": "some"}, "'tag_mode' must be"),
        ):
            with pytest.raises(ToolError, match=message):
                await client.call_tool("get_record_list_report", {"project_id": str(uuid.uuid4()), **arguments})

        projects = (await client.call_tool("list_projects", {})).data
        if not projects:
            pytest.skip("No projects visible to the admin account — seed data (E2E or demo) hasn't been loaded.")
        report = (
            await client.call_tool("get_record_list_report", {"project_id": projects[0]["id"], "record_type": "requirement"})
        ).data
        assert report["title"] == "Requirements"
        section = report["sections"][0]
        assert section["columns"][0] == "Code" and "Name" in section["columns"]
        assert report["metrics"][0]["value"] == len(section["rows"])
        with pytest.raises(ToolError):
            await client.call_tool("get_record_list_report", {"project_id": projects[0]["id"], "record_type": "no_such_type"})


@pytest.mark.asyncio
async def test_custom_report_tools_validate_arguments_and_run_a_layout(admin_token):
    """Scope and id arguments are checked before any backend call; a project's layouts list and, when it has
    one the caller can run, run to the report shape the other reports return."""
    async with _client(admin_token) as client:
        both = {"project_id": str(uuid.uuid4()), "organization_id": str(uuid.uuid4())}
        with pytest.raises(ToolError, match="either project_id or organization_id"):
            await client.call_tool("list_report_layouts", both)
        with pytest.raises(ToolError, match="either project_id or organization_id"):
            await client.call_tool("run_custom_report", {"layout_id": str(uuid.uuid4()), **both})
        with pytest.raises(ToolError, match="'layout_id' must be a valid UUID"):
            await client.call_tool("get_report_layout", {"layout_id": "not-a-uuid", "project_id": str(uuid.uuid4())})
        with pytest.raises(ToolError, match="'project_ids' must be a valid UUID"):
            await client.call_tool(
                "run_custom_report",
                {"layout_id": str(uuid.uuid4()), "organization_id": str(uuid.uuid4()), "project_ids": ["x"]},
            )

        with pytest.raises(ToolError, match="either project_id or organization_id"):
            await client.call_tool("list_report_widgets", both)
        with pytest.raises(ToolError, match="either project_id or organization_id"):
            await client.call_tool("list_report_snippets", both)
        with pytest.raises(ToolError, match="snippet keys look like"):
            await client.call_tool(
                "apply_report_snippet", {"key": "../x", "tree": {}, "project_id": str(uuid.uuid4())},
            )
        with pytest.raises(ToolError, match="either project_id or organization_id"):
            await client.call_tool("list_saved_report_snippets", both)
        with pytest.raises(ToolError, match="'snippet_id' must be a valid UUID"):
            await client.call_tool("get_saved_report_snippet", {"snippet_id": "../x", "project_id": str(uuid.uuid4())})

        projects = (await client.call_tool("list_projects", {})).data
        if not projects:
            pytest.skip("No projects visible to the admin account — seed data (E2E or demo) hasn't been loaded.")
        listed = (await client.call_tool("list_report_layouts", {"project_id": projects[0]["id"]})).data
        assert isinstance(listed, list)
        if not listed:
            pytest.skip("The first project has no report layouts to run.")
        report = (
            await client.call_tool("run_custom_report", {"layout_id": listed[0]["id"], "project_id": projects[0]["id"]})
        ).data
        assert report["title"] == listed[0]["name"] and "sections" in report and "notes" in report


@pytest.mark.asyncio
async def test_report_pack_tools_validate_arguments_before_any_backend_call(admin_token):
    """Scope and id arguments are checked client-side; listing a project's packs answers a list."""
    async with _client(admin_token) as client:
        both = {"project_id": str(uuid.uuid4()), "organization_id": str(uuid.uuid4())}
        with pytest.raises(ToolError, match="either project_id or organization_id"):
            await client.call_tool("list_report_packs", both)
        with pytest.raises(ToolError, match="'pack_id' must be a valid UUID"):
            await client.call_tool("get_report_pack_form", {"pack_id": "nope", "project_id": str(uuid.uuid4())})
        with pytest.raises(ToolError, match="'project_ids' must be a valid UUID"):
            await client.call_tool(
                "preview_report_pack", {"pack_id": str(uuid.uuid4()), "organization_id": str(uuid.uuid4()), "project_ids": ["x"]},
            )
        with pytest.raises(ToolError, match="'run_id' must be a valid UUID"):
            await client.call_tool("get_report_run", {"run_id": "nope"})
        projects = (await client.call_tool("list_projects", {})).data
        if not projects:
            pytest.skip("No projects visible to the admin account — seed data (E2E or demo) hasn't been loaded.")
        listed = (await client.call_tool("list_report_packs", {"project_id": projects[0]["id"]})).data
        assert isinstance(listed, list)
