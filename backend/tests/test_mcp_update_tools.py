"""
Guards what an omitted argument does in every module `PUT` and `PATCH` MCP tool.

An MCP caller leaves out an argument to mean "no change". A route that replaces every field of its request model
would reset it, so each such tool either:
- merges (`McpToolDefinition.merge`): the MCP server reads the record, carries over the fields the caller left out and
  sends the whole body, or
- already treats an omitted field as unchanged (its request model defaults every field to `None`), or
- is declared `replaces=True`, which tells the caller.

These tests fail for a new update tool that is none of the three, and check that a merging tool's carried fields have
the same shape in the request and the record it is read from, so the body the MCP server builds is accepted.
"""

from __future__ import annotations

import inspect
import types
import typing
import uuid
from enum import Enum

import pytest
from fastapi import APIRouter
from pydantic import BaseModel

from app.main import app
from app.modules import registry as module_registry
from app.modules.registry import (
    MERGE_DESCRIPTION,
    REPLACE_DESCRIPTION,
    McpToolDefinition,
    ModuleDefinition,
    ResolvedMcpTool,
    build_mcp_tool_manifest,
    build_registry,
)

_ROUTES = {
    (route.path, method): route for route in app.routes for method in (getattr(route, "methods", None) or ())
}


def _update_tools() -> list[ResolvedMcpTool]:
    return [tool for tool in build_mcp_tool_manifest() if tool.method in ("PUT", "PATCH")]


def _request_model(tool: ResolvedMcpTool) -> type[BaseModel]:
    route = _ROUTES[(tool.path_template, tool.method)]
    model = getattr(getattr(getattr(route, "body_field", None), "field_info", None), "annotation", None)
    assert inspect.isclass(model) and issubclass(model, BaseModel), tool.name
    return model


def _is_partial(model: type[BaseModel]) -> bool:
    """Whether every field but the optimistic-lock `version` or `row_version` and the version `change_note` defaults to
    `None`, which the routes read as "not sent, so unchanged"."""
    return all(
        name in ("version", "row_version", "change_note") or (not field.is_required() and field.default is None)
        for name, field in model.model_fields.items()
    )


def _optional_body_params(tool: ResolvedMcpTool) -> list[str]:
    return [p["name"] for p in tool.params if p["in"] == "body" and not p["required"]]


def _kind(annotation: object) -> str:
    """The JSON kind of a model field's annotation: `Optional` and `Annotated` wrappers removed."""
    origin = typing.get_origin(annotation)
    if origin is typing.Annotated:
        return _kind(typing.get_args(annotation)[0])
    if origin in (typing.Union, types.UnionType):
        kinds = {_kind(arg) for arg in typing.get_args(annotation) if arg is not type(None)}
        assert len(kinds) == 1, f"a union of several kinds: {annotation}"
        return kinds.pop()
    if origin in (list, set, tuple, frozenset):
        return "array"
    if origin is dict or annotation is dict:
        return "object"
    if inspect.isclass(annotation):
        if issubclass(annotation, BaseModel):
            return "object"
        if issubclass(annotation, bool):
            return "boolean"
        if issubclass(annotation, int | float):
            return "number"
        if issubclass(annotation, str | Enum) or annotation.__name__ in ("UUID", "date", "datetime"):
            return "string"
    return "unknown"


def _model_of(annotation: object) -> type[BaseModel] | None:
    origin = typing.get_origin(annotation)
    if origin is typing.Annotated:
        return _model_of(typing.get_args(annotation)[0])
    if origin in (typing.Union, types.UnionType):
        for arg in typing.get_args(annotation):
            found = _model_of(arg)
            if found is not None:
                return found
        return None
    return annotation if inspect.isclass(annotation) and issubclass(annotation, BaseModel) else None


def test_there_are_merging_tools():
    assert {t.name for t in _update_tools() if t.merge_fields} >= {
        "context_strategy_update_pain_point", "compliance_update_standard",
    }


@pytest.mark.parametrize("tool", _update_tools(), ids=lambda tool: tool.name)
def test_an_update_tool_says_what_an_omitted_argument_does(tool: ResolvedMcpTool):
    model = _request_model(tool)
    local_name = tool.name.split("_", 1)[1] if "_" in tool.name else tool.name
    if tool.merge_fields:
        assert tool.description.endswith(MERGE_DESCRIPTION), tool.name
        assert tool.merge_path, tool.name
        required = {p["name"] for p in tool.params if p["required"]}
        assert not (required & (set(tool.merge_fields) - {"version"})), (
            f"{tool.name}: a carried field must be optional, since the record supplies it"
        )
        return
    optional = _optional_body_params(tool)
    resets_a_field = bool(optional) and (not _is_partial(model) or "set_" in local_name)
    if resets_a_field:
        assert tool.description.endswith(REPLACE_DESCRIPTION), (
            f"{tool.name} resets {optional} when they are left out: declare `merge=True` (the record supplies them) or "
            "`replaces=True` (the caller is told)"
        )


@pytest.mark.parametrize("tool", [t for t in _update_tools() if t.merge_fields], ids=lambda tool: tool.name)
def test_a_merging_tool_reads_a_record_whose_fields_match_the_request(tool: ResolvedMcpTool):
    request = _request_model(tool)
    read = _ROUTES[(tool.merge_path, "GET")]
    record = read.response_model
    assert record is not None and hasattr(record, "model_fields"), tool.name
    assert set(tool.merge_fields) <= set(request.model_fields) & set(record.model_fields)
    for name in tool.merge_fields:
        sent, held = request.model_fields[name].annotation, record.model_fields[name].annotation
        assert _kind(sent) == _kind(held) != "unknown", f"{tool.name}.{name}: {sent} is read as {held}"
        sent_model, held_model = _model_of(sent), _model_of(held)
        if sent_model is not None and held_model is not None:
            assert set(sent_model.model_fields) <= set(held_model.model_fields), f"{tool.name}.{name}"


class _Item(BaseModel):
    name: str
    note: str = ""
    version: int = 0


class _ItemOut(BaseModel):
    id: uuid.UUID
    name: str
    note: str
    version: int
    extra: str = ""


def _merge_fixture_router() -> APIRouter:
    router = APIRouter(prefix="/api/v1/orgs/{organization_id}/modules/fake_merge")

    @router.get("/things/{thing_id}", response_model=_ItemOut)
    def read(organization_id: uuid.UUID, thing_id: uuid.UUID) -> dict:
        return {}

    @router.put("/things/{thing_id}")
    def replace(organization_id: uuid.UUID, thing_id: uuid.UUID, body: _Item) -> dict:
        return {}

    @router.put("/lone/{thing_id}")
    def lone(organization_id: uuid.UUID, thing_id: uuid.UUID, body: _Item) -> dict:
        return {}

    return router


_PATH_PARAMS = [
    {"name": "organization_id", "type": "uuid", "required": True, "in": "path"},
    {"name": "thing_id", "type": "uuid", "required": True, "in": "path"},
]
_BODY_PARAMS = [
    {"name": "name", "type": "string", "required": True, "in": "body"},
    {"name": "note", "type": "string", "required": False, "in": "body"},
    {"name": "version", "type": "integer", "required": True, "in": "body"},
]


def test_a_merging_tool_needs_a_read_route_and_carries_what_the_record_holds() -> None:
    prefix = "/api/v1/orgs/{organization_id}/modules/fake_merge"
    module = ModuleDefinition(
        key="fake_merge", name="Fake", description="Fixture.", version="0.0.1", default_enabled=True,
        implemented=False, get_router=_merge_fixture_router,
        mcp_tools=(
            McpToolDefinition(
                name="edit", description="Edits a thing.", method="PUT", path_template=f"{prefix}/things/{{thing_id}}",
                params=[*_PATH_PARAMS, *_BODY_PARAMS], merge=True,
            ),
            McpToolDefinition(
                name="edit_lone", description="Edits a thing with no read route.", method="PUT",
                path_template=f"{prefix}/lone/{{thing_id}}", params=[*_PATH_PARAMS, *_BODY_PARAMS], merge=True,
            ),
            McpToolDefinition(
                name="edit_far", description="Reads a path with a parameter it does not have.", method="PUT",
                path_template=f"{prefix}/things/{{thing_id}}", params=[*_PATH_PARAMS, *_BODY_PARAMS], merge=True,
                merge_path=f"{prefix}/things/{{thing_id}}/{{other_id}}",
            ),
        ),
    )
    module_registry.INSTALLED_MODULES.append(module)
    try:
        build_registry(force=True)
        tools = {t.name: t for t in build_mcp_tool_manifest() if t.name.startswith("fake_merge_")}
    finally:
        module_registry.INSTALLED_MODULES[:] = [m for m in module_registry.INSTALLED_MODULES if m.key != module.key]
        build_registry(force=True)
    assert set(tools) == {"fake_merge_edit"}
    edit = tools["fake_merge_edit"]
    assert edit.merge_path == "/api/v1/orgs/{organization_id}/modules/fake_merge/things/{thing_id}"
    assert edit.merge_fields == ("name", "note", "version")
    assert edit.description.endswith(MERGE_DESCRIPTION)
    required = {p["name"] for p in edit.params if p["required"]}
    assert required == {"organization_id", "thing_id", "version"}  # the lock stays the caller's; the record supplies the rest
