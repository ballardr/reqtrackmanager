"""Tests for the parameter declarations of every module's MCP tools.

A tool a client cannot call correctly is the defect these guard:
- a parameter whose description says it takes `null` (clear a field, follow an ancestor) is declared `nullable`, so the
  MCP server sends the explicit `null` instead of dropping it and leaving the backend to answer "Field required";
- every parameter carries a type the server can turn into a valid JSON Schema (`uuid`, `date` and `datetime` are
  aliases it maps to formatted strings); a tool declaring another name is excluded, and every declared tool resolves;
- the `enum`, `items` and `null` details come from the route's own request models, so they cannot drift from them.
"""

import enum
import re
import uuid as uuid_lib
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.modules import registry as module_registry
from app.modules.mcp_param_schema import apply_hints, derive_param_hints
from app.modules.registry import (
    McpToolDefinition,
    ModuleDefinition,
    build_mcp_tool_manifest,
    build_registry,
    get_module_registry,
)

_ALIASES = {"uuid", "date", "datetime"}
_JSON_SCHEMA_TYPES = {"string", "number", "integer", "boolean", "array", "object", "null"}


def test_params_that_accept_null_are_declared_nullable() -> None:
    """A scalar parameter described as taking `null` is `nullable`; an object or array may mention `null` inside its
    own shape (`"min": 1, "max": null`) without accepting it as a whole."""
    missing = [
        f"{tool.name}.{param['name']}"
        for tool in build_mcp_tool_manifest()
        for param in tool.params
        if param["type"] not in {"object", "array"}
        and re.search(r"\bnull\b", param.get("description", ""))
        and not param["nullable"]
    ]
    assert missing == []


def test_nullable_applies_to_body_params_only() -> None:
    """The server sends `null` only in a request body, so a path or query parameter is never declared nullable."""
    wrong = [
        f"{tool.name}.{param['name']}"
        for tool in build_mcp_tool_manifest()
        for param in tool.params
        if param["nullable"] and param["in"] != "body"
    ]
    assert wrong == []


def test_param_types_are_known() -> None:
    unknown = {
        param["type"]
        for tool in build_mcp_tool_manifest()
        for param in tool.params
        if param["type"] not in _JSON_SCHEMA_TYPES | _ALIASES
    }
    assert unknown == set()


# --- Details derived from the route's request models ---------------------------------------------------------------


_ITEM_KEYWORDS = {"type", "format", "enum", "items", "properties", "required"}


def _check_item_keywords(schema: dict, where: str, bad: list[str]) -> None:
    """Records every keyword of an `items` schema (recursively) outside the supported set."""
    for key in schema:
        if key not in _ITEM_KEYWORDS:
            bad.append(f"{where}: {key}")
    if isinstance(schema.get("items"), dict):
        _check_item_keywords(schema["items"], where, bad)
    for name, sub in (schema.get("properties") or {}).items():
        _check_item_keywords(sub, f"{where}.{name}", bad)


def test_every_declared_tool_resolves_into_the_manifest() -> None:
    """A declared tool that the manifest drops (a path typo, an unknown parameter type) is missing for every client
    with no other signal, so the loss fails here."""
    declared = {f"{d.key}_{t.name}" for d in get_module_registry().values() for t in d.mcp_tools}
    resolved = {t.name for t in build_mcp_tool_manifest()}
    assert sorted(declared - resolved) == []


def test_every_array_parameter_states_its_items() -> None:
    missing = [
        f"{tool.name}.{param['name']}"
        for tool in build_mcp_tool_manifest()
        for param in tool.params
        if param["type"] == "array" and not param.get("items")
    ]
    assert missing == []


def test_derived_enums_and_items_use_supported_keywords() -> None:
    bad: list[str] = []
    for tool in build_mcp_tool_manifest():
        for param in tool.params:
            if "enum" in param:
                assert isinstance(param["enum"], list) and param["enum"], f"{tool.name}.{param['name']}"
            if "items" in param:
                _check_item_keywords(param["items"], f"{tool.name}.{param['name']}", bad)
    assert bad == []


def test_enum_values_follow_the_request_model() -> None:
    """A closed vocabulary on the model is the tool's `enum`, so the two cannot drift apart."""
    by_name = {t.name: t for t in build_mcp_tool_manifest()}
    tool = by_name["compliance_update_requirement_applicability"]
    (param,) = (p for p in tool.params if p["name"] == "applicability")
    assert param["enum"] == ["applicable", "not_applicable"]


def _route(router: APIRouter, path: str) -> object:
    return next(r for r in router.routes if getattr(r, "path", None) == path)


class _Colour(str, enum.Enum):
    RED = "red"
    BLUE = "blue"


class _Row(BaseModel):
    kind: Literal["a", "b"]
    note: str | None = None


class _Body(BaseModel):
    colour: _Colour
    size: Literal["s", "m"] | None = None
    ids: list[uuid_lib.UUID] = []
    rows: list[_Row] = []
    label: str | None = None
    either: int | str = 0


def test_derive_param_hints_reads_enum_items_and_null_from_models() -> None:
    router = APIRouter()

    @router.post("/things")
    def create(body: _Body, mode: Literal["x", "y"] = "x", names: list[str] = Query([])) -> dict:
        return {}

    hints = derive_param_hints(_route(router, "/things"))
    assert hints[("body", "colour")] == {"type": "string", "enum": ["red", "blue"]}
    assert hints[("body", "size")] == {"type": "string", "enum": ["s", "m"], "nullable": True}
    assert hints[("body", "ids")] == {"type": "array", "items": {"type": "string", "format": "uuid"}}
    assert hints[("body", "rows")]["items"]["properties"]["kind"] == {"type": "string", "enum": ["a", "b"]}
    assert hints[("body", "rows")]["items"]["required"] == ["kind"]
    assert hints[("body", "label")]["nullable"] is True
    # A union of several non-null branches states nothing a client could be wrong about.
    assert "enum" not in hints[("body", "either")] and "type" not in hints[("body", "either")]
    assert hints[("query", "mode")]["enum"] == ["x", "y"]
    assert hints[("query", "names")] == {"type": "array", "items": {"type": "string"}}


def test_apply_hints_only_applies_what_agrees_with_the_declared_type() -> None:
    param = {"name": "n", "type": "string", "required": False, "in": "query", "description": "", "nullable": False}
    assert apply_hints(dict(param), {"enum": [1, 2]}) == param  # an integer enum on a string parameter is ignored
    assert apply_hints(dict(param), {"enum": ["a"]})["enum"] == ["a"]
    assert apply_hints(dict(param), {"nullable": True})["nullable"] is False  # a query value is never null
    body = param | {"in": "body"}
    assert apply_hints(dict(body), {"nullable": True})["nullable"] is True
    assert "items" not in apply_hints(dict(param), {"items": {"type": "string"}})  # only an array takes items


def test_a_tool_with_an_unknown_parameter_type_is_excluded() -> None:
    module = ModuleDefinition(
        key="fake_unknown_type", name="Fake", description="Fixture.", version="0.0.1", default_enabled=True,
        implemented=False,
        get_router=lambda: _unknown_type_router(),
        mcp_tools=(
            McpToolDefinition(
                name="bad", description="Declares a type the server cannot describe.", method="GET",
                path_template="/api/v1/orgs/{organization_id}/modules/fake_unknown_type/things",
                params=[{"name": "organization_id", "type": "mystery", "required": True, "in": "path"}],
            ),
        ),
    )
    module_registry.INSTALLED_MODULES.append(module)
    try:
        build_registry(force=True)
        assert not [t for t in build_mcp_tool_manifest() if t.name == "fake_unknown_type_bad"]
    finally:
        module_registry.INSTALLED_MODULES[:] = [m for m in module_registry.INSTALLED_MODULES if m.key != module.key]
        build_registry(force=True)


def _unknown_type_router() -> APIRouter:
    router = APIRouter(prefix="/api/v1/orgs/{organization_id}/modules/fake_unknown_type")

    @router.get("/things")
    def things(organization_id: uuid_lib.UUID) -> list:
        return []

    return router
