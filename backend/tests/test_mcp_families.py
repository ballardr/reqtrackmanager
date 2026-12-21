"""Tests for the generic MCP tool families beside the record tools: record parts, settings, vocabularies and reports.

Covers the verification of each declaration (`registry.resolve_mcp_families`), the classification rule (every tool of the
manifest is served by a family or kept typed with a reason), retirement of a family's typed tools, the family endpoint, and
a ceiling on the tools that stay typed so a module that adds typed tools in a generic shape fails here."""

# module-ownership-ok: the family manifest is a core mechanism; every module's declarations are its subject

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from app.modules import registry
from app.modules.registry import (
    McpPart,
    McpRecordType,
    McpSetting,
    McpVocabulary,
    ResolvedMcpTool,
    build_mcp_family_manifest,
    build_mcp_tool_manifest,
    resolve_mcp_families,
    with_mcp_parts,
)
from app.services.mcp_core_tools import (
    CORE_MCP_FAMILIES,
    build_core_mcp_family_manifest,
    build_core_mcp_tool_manifest,
)
from tests.conftest import auth_headers

#: The most tools modules and the core may keep typed. A new typed tool in a generic shape (a list, read, add, edit or
#: remove of a part, a setting, a vocabulary entry, a report) is declared into its family instead of raising this.
KEPT_TYPED_CEILING = 150


def _tool(name: str, method: str, *identifiers: str, scope: str = "project_id") -> ResolvedMcpTool:
    params = [{"name": scope, "type": "uuid", "required": True, "in": "path", "description": ""}]
    params += [{"name": i, "type": "string", "required": True, "in": "path", "description": ""} for i in identifiers]
    path = "/api/v1/projects/{project_id}/x" if scope == "project_id" else "/api/v1/orgs/{organization_id}/x"
    return ResolvedMcpTool(
        name=f"m_{name}", description="", method=method, path_template=path, mutates=method != "GET", params=params, toolset="m",
    )


@dataclass(frozen=True)
class _Owner:
    key: str = "m"
    artefact_types: tuple[str, ...] = ("thing",)
    mcp_record_types: dict = field(default_factory=dict)
    mcp_settings: dict = field(default_factory=dict)
    mcp_vocabularies: dict = field(default_factory=dict)
    mcp_kept_typed: dict = field(default_factory=dict)
    mcp_retire_report_tools: bool = False


_TOOLS = {
    tool.name: tool
    for tool in (
        _tool("list_parts", "GET", "thing_id"), _tool("add_part", "POST", "thing_id"),
        _tool("get_part", "GET", "thing_id", "part_id"), _tool("edit_part", "PATCH", "thing_id", "part_id"),
        _tool("drop_part", "DELETE", "part_id"), _tool("two_ids", "POST", "thing_id", "other_id"),
        _tool("get_policy", "GET"), _tool("set_policy", "PUT"), _tool("set_policy_for", "PUT", "kind"),
        _tool("get_policy_of", "GET", "profile_id"), _tool("set_policy_of", "PUT", "profile_id", "kind"),
        _tool("get_org_policy", "GET", scope="organization_id"),
        _tool("list_kinds", "GET"), _tool("add_kind", "POST"), _tool("rename_kind", "PATCH", "kind_id"),
        _tool("drop_kind", "DELETE", "kind_id"), _tool("list_owned", "GET", "profile_id"),
    )
}


def _part_problem(declared: McpPart) -> str | None:
    return registry._part_problem(_Owner(), declared, _TOOLS)[0]


def _setting_problem(declared: McpSetting) -> tuple[str | None, str, str]:
    problem, scope, id_param, _ = registry._setting_problem(_Owner(), declared, _TOOLS)
    return problem, scope, id_param


def _vocabulary_problem(declared: McpVocabulary) -> str | None:
    return registry._vocabulary_problem(_Owner(), declared, _TOOLS)[0]


def test_a_part_over_matching_tools_verifies_and_names_its_identifiers():
    problem, parent, id_param, named = registry._part_problem(
        _Owner(), McpPart(
            label="P", summary="", list_tool="list_parts", get_tool="get_part", create_tool="add_part",
            update_tool="edit_part", delete_tool="drop_part",
        ), _TOOLS,
    )
    assert problem is None and parent == "thing_id" and id_param == "part_id"
    assert set(named) == {"list", "get", "create", "update", "delete"}


@pytest.mark.parametrize(
    ("declared", "expected"),
    [
        (McpPart(label="P", summary=""), "names no tool"),
        (McpPart(label="P", summary="", list_tool="missing"), "not a resolved tool"),
        (McpPart(label="P", summary="", list_tool="add_part"), "list uses POST"),
        (McpPart(label="P", summary="", create_tool="two_ids"), "takes 2 identifiers"),
        (McpPart(label="P", summary="", list_tool="list_parts", get_tool="list_parts"), "more than one operation"),
        (McpPart(label="P", summary="", get_tool="two_ids"), "uses POST"),
        (McpPart(label="P", summary="", list_tool="list_parts", get_tool="drop_part", update_tool="edit_part"), "uses DELETE"),
    ],
)
def test_a_part_declaration_that_does_not_fit_its_tools_is_refused_with_the_reason(declared, expected):
    assert expected in (_part_problem(declared) or "")


def test_a_setting_shares_at_most_one_identifier_and_the_other_path_values_become_fields():
    assert _setting_problem(McpSetting(label="S", summary="", get_tool="get_policy", update_tool="set_policy")) == (None, "project", "")
    problem, _, id_param = _setting_problem(McpSetting(label="S", summary="", get_tool="get_policy", update_tool="set_policy_for"))
    assert problem is None and id_param == ""
    problem, _, id_param = _setting_problem(McpSetting(label="S", summary="", get_tool="get_policy_of", update_tool="set_policy_of"))
    assert problem is None and id_param == "profile_id"
    assert _setting_problem(McpSetting(label="S", summary="", get_tool="get_org_policy"))[1] == "organization"


def test_a_setting_that_mixes_scopes_or_uses_the_wrong_method_is_refused():
    assert "differ in scope" in (_setting_problem(McpSetting(label="S", summary="", get_tool="get_org_policy", update_tool="set_policy"))[0] or "")
    assert "get uses PUT" in (_setting_problem(McpSetting(label="S", summary="", get_tool="set_policy"))[0] or "")


def test_a_vocabulary_names_an_owner_for_list_and_create_and_an_entry_for_the_rest():
    declared = McpVocabulary(
        label="V", summary="", list_tool="list_kinds", create_tool="add_kind", changes={"rename": "rename_kind"},
        delete_tool="drop_kind",
    )
    problem, scope, owner, entry, named, changes = registry._vocabulary_problem(_Owner(), declared, _TOOLS)
    assert (problem, scope, owner, entry) == (None, "project", "", "kind_id")
    assert set(named) == {"list", "create", "delete"} and changes == {"rename": "m_rename_kind"}
    owned = registry._vocabulary_problem(_Owner(), McpVocabulary(label="V", summary="", list_tool="list_owned"), _TOOLS)
    assert owned[0] is None and owned[2] == "profile_id"


@pytest.mark.parametrize(
    ("declared", "expected"),
    [
        (McpVocabulary(label="V", summary=""), "names no tool"),
        (McpVocabulary(label="V", summary="", list_tool="add_kind"), "list uses POST"),
        (McpVocabulary(label="V", summary="", delete_tool="list_kinds"), "delete uses GET"),
        (McpVocabulary(label="V", summary="", changes={"x": "get_policy"}), "takes 0 identifier"),
    ],
)
def test_a_vocabulary_declaration_that_does_not_fit_its_tools_is_refused_with_the_reason(declared, expected):
    problem = _vocabulary_problem(declared) or ""
    assert expected in problem or "must name exactly one identifier" in problem or "uses" in problem


def test_a_family_that_retires_its_typed_tools_unlists_them_and_a_second_family_cannot_claim_a_tool():
    owner = _Owner(
        mcp_record_types=with_mcp_parts(
            {},
            {"thing": {"part": McpPart(
                label="P", summary="", list_tool="list_parts", create_tool="add_part", retire_typed_tools=True,
            )}},
        ),
        mcp_kept_typed={"Own meaning.": ("get_part", "list_parts")},
    )
    tools, _types, families = resolve_mcp_families(owner, list(_TOOLS.values()))
    by_name = {tool.name: tool for tool in tools}
    assert not by_name["m_list_parts"].listed and not by_name["m_add_part"].listed
    assert by_name["m_list_parts"].family == "part" and by_name["m_list_parts"].family_key == "thing.part"
    assert by_name["m_get_part"].family == "kept_typed" and by_name["m_get_part"].kept_reason == "Own meaning."
    assert by_name["m_get_policy"].family == "" and by_name["m_edit_part"].listed
    assert [item.part for item in families.parts] == ["part"]


def test_two_declarations_claiming_one_tool_leave_the_second_out():
    owner = _Owner(
        mcp_record_types=with_mcp_parts({}, {"thing": {
            "a": McpPart(label="A", summary="", list_tool="list_parts"),
            "b": McpPart(label="B", summary="", list_tool="list_parts"),
        }}),
    )
    _tools, _types, families = resolve_mcp_families(owner, list(_TOOLS.values()))
    assert [item.part for item in families.parts] == ["a"]


def test_with_mcp_parts_adds_a_record_type_that_has_only_parts():
    merged = with_mcp_parts({"a": McpRecordType(label="A", summary="s")}, {"a": {"p": McpPart(label="P", summary="")}, "b": {}})
    assert set(merged["a"].parts) == {"p"} and merged["a"].summary == "s"
    assert merged["b"].label == "B" and merged["b"].parts == {}


def test_every_tool_of_the_manifest_is_served_by_a_family_or_kept_typed_with_a_reason():
    unclassified = [tool.name for tool in [*build_core_mcp_tool_manifest(), *build_mcp_tool_manifest()] if not tool.family]
    assert not unclassified, f"Declare these tools into a family or give each a reason in mcp_kept_typed: {unclassified}"
    for tool in [*build_core_mcp_tool_manifest(), *build_mcp_tool_manifest()]:
        assert (tool.family == "kept_typed") == bool(tool.kept_reason), tool.name


def test_every_declared_family_member_resolves_and_every_kept_typed_tool_exists():
    resolved = build_mcp_family_manifest()
    core = build_core_mcp_family_manifest()
    parts = {(item.record_type, item.part) for item in (*resolved.parts, *core.parts)}
    settings = {item.setting for item in (*resolved.settings, *core.settings)}
    vocabularies = {item.vocabulary for item in (*resolved.vocabularies, *core.vocabularies)}
    names = {tool.name for tool in [*build_core_mcp_tool_manifest(), *build_mcp_tool_manifest()]}
    for key, definition in registry.get_module_registry().items():
        for record_type, record in definition.mcp_record_types.items():
            for part in record.parts:
                assert (record_type, part) in parts, f"{key}: part {record_type}.{part} did not resolve (see the log)"
        for setting in definition.mcp_settings:
            assert f"{key}.{setting}" in settings, f"{key}: setting {setting!r} did not resolve"
        for vocabulary in definition.mcp_vocabularies:
            assert f"{key}.{vocabulary}" in vocabularies, f"{key}: vocabulary {vocabulary!r} did not resolve"
        for reason, local_names in definition.mcp_kept_typed.items():
            assert reason.strip(), key
            for local in local_names:
                assert f"{key}_{local}" in names, f"{key}: mcp_kept_typed names {local!r}, which is not a tool"
    for reason, local_names in CORE_MCP_FAMILIES.mcp_kept_typed.items():
        assert reason.strip()
        assert set(local_names) <= names
    for record_type, record in CORE_MCP_FAMILIES.mcp_record_types.items():
        for part in record.parts:
            assert (record_type, part) in parts, f"core part {record_type}.{part} did not resolve"
    for key in CORE_MCP_FAMILIES.mcp_vocabularies:
        assert key in {item.vocabulary.removeprefix("core.") for item in core.vocabularies}


def test_a_tool_has_one_reason_and_no_tool_is_kept_typed_twice():
    for definition in registry.get_module_registry().values():
        seen: dict[str, str] = {}
        for reason, local_names in definition.mcp_kept_typed.items():
            for local in local_names:
                assert local not in seen, f"{definition.key}: {local!r} is kept typed for two reasons"
                seen[local] = reason


def test_every_report_definition_with_a_tool_is_a_report_of_the_generic_tools():
    reports = {item.report for item in build_mcp_family_manifest().reports}
    for key, definition in registry.get_module_registry().items():
        valid = registry.get_module_reports(key)
        if not definition.mcp_tools:
            continue
        for report in valid:
            assert f"{key}.{report.slug}" in reports, f"{key}: report {report.slug!r} has no generic report entry"


def test_the_tools_that_stay_typed_do_not_exceed_the_ceiling():
    kept = [tool.name for tool in [*build_core_mcp_tool_manifest(), *build_mcp_tool_manifest()] if tool.family == "kept_typed"]
    assert len(kept) <= KEPT_TYPED_CEILING, (
        f"{len(kept)} tools are kept typed (ceiling {KEPT_TYPED_CEILING}); declare a list, read, add, edit or remove of a "
        "part, a setting, a vocabulary entry or a report into its family instead of keeping it typed"
    )


def test_the_family_endpoint_lists_the_resolved_members_and_needs_a_signed_in_caller(client, admin_token):
    assert client.get("/api/v1/system/modules/mcp-families").status_code == 401
    response = client.get("/api/v1/system/modules/mcp-families", headers=auth_headers(admin_token))
    assert response.status_code == 200
    body = response.json()
    module, core = build_mcp_family_manifest(), build_core_mcp_family_manifest()
    assert len(body["parts"]) == len(module.parts) + len(core.parts)
    assert len(body["reports"]) == len(module.reports)
    by_key = {item["vocabulary"]: item for item in body["vocabularies"]}
    assert by_key["compliance.action_types"]["changes"] == {
        "rename": "compliance_rename_action_type", "move": "compliance_move_action_type",
    }
    assert by_key["compliance.action_types"]["scope"] == "organization"
    settings = {item["setting"]: item for item in body["settings"]}
    assert settings["traceability.profile_approval"]["id_param"] == "profile_id"
    step = next(item for item in body["parts"] if (item["record_type"], item["part"]) == ("workflow", "lane"))
    assert step["parent_param"] == "workflow_id" and step["id_param"] == "lane_id"
    assert step["operations"]["delete"] == "workflow_capture_delete_lane"


def test_the_tool_endpoint_carries_each_tools_family(client, admin_token):
    response = client.get("/api/v1/system/modules/mcp-tools", headers=auth_headers(admin_token))
    by_name = {entry["name"]: entry for entry in response.json()}
    lane = by_name["workflow_capture_add_lane"]
    assert (lane["family"], lane["family_key"], lane["family_operation"]) == ("part", "workflow.lane", "create")
    report = by_name["risk_management_get_risk_register_report"]
    assert report["family"] == "report" and report["family_key"] == "risk_management.risk-register"
    assert by_name["compliance_approve_requirement"]["family"] == "kept_typed"
    assert by_name["compliance_approve_requirement"]["kept_reason"]
    assert by_name["list_actions"]["family"] == "record" and by_name["list_actions"]["record_type"] == "requirement_action"


def test_no_tool_text_and_no_generated_reference_names_a_retired_typed_tool():
    tools = [*build_core_mcp_tool_manifest(), *build_mcp_tool_manifest()]
    retired = {tool.name for tool in tools if not tool.listed}
    assert retired, "the families retire no typed tool"
    pattern = re.compile("|".join(f"`{re.escape(name)}`" for name in sorted(retired, key=len, reverse=True)))
    for tool in registry.point_to_generic_tools(tools):
        texts = [tool.description, *(param.get("description", "") for param in tool.params)]
        for text in texts:
            assert not pattern.search(text), f"{tool.name} points to a retired tool: {pattern.search(text).group(0)}"
    reference = (Path(__file__).resolve().parent.parent / "mcp_skill_reference" / "module-tools.md").read_text()
    assert not pattern.search(reference), pattern.search(reference).group(0)


def test_a_reference_to_a_retired_tool_becomes_the_generic_call_that_replaces_it():
    tools = [
        replace(tool, listed=False) if tool.name == "risk_management_get_risk_scoring_scheme" else tool
        for tool in build_mcp_tool_manifest()
    ]
    rewrite = registry.generic_reference_rewriter(tools)
    assert rewrite("read `risk_management_get_risk_scoring_scheme`.") == (
        "read `get_setting` for setting `risk_management.scoring_scheme`."
    )
    kept = next(tool.name for tool in tools if tool.listed)
    assert rewrite(f"read `{kept}`.") == f"read `{kept}`."
