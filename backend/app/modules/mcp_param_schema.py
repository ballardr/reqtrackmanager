"""
Module: modules.mcp_param_schema

Derives the JSON Schema details of a module MCP tool's parameters from the request models of the route the tool proxies,
so a closed vocabulary, an array's item shape and the acceptance of `null` are declared once (on the model) and never
typed a second time in a tool declaration.

Responsibilities:
- `derive_param_hints` reads a route's body model and query parameters and returns, per `(location, name)`, the
  `enum`, `items` and `nullable` details the model states.
- `apply_hints` merges those details into one resolved manifest parameter, only where they agree with the parameter's
  declared type.

Design decisions:
- The hints widen what a client is told, never what the backend accepts: the route still validates every request.
- A shape the model describes beyond the supported keywords (`type`, `format`, `enum`, `items`, `properties`,
  `required`) is reduced to those keywords; a union of several non-null branches yields no hint, so a client is never
  told something narrower than the model accepts.
- Item objects carry their properties to a bounded depth so a manifest of several hundred tools stays small.

Dependencies: `fastapi` route objects and `pydantic.TypeAdapter`.
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import TypeAdapter

logger = logging.getLogger(__name__)

#: The parameter types a module may declare: the JSON Schema primitives plus three aliases the MCP server maps to
#: formatted strings. A declaration outside this set cannot be described to a client, so its tool is excluded.
MCP_PARAM_TYPES: frozenset[str] = frozenset(
    {"string", "number", "integer", "boolean", "array", "object", "null", "uuid", "date", "datetime"}
)

#: Deepest level of nested object properties kept in an array's `items`.
_MAX_ITEM_DEPTH = 2

#: A hint is `{"enum": [...], "items": {...}, "nullable": bool}` with only the keys the model states.
ParamHints = dict[str, Any]

_SCALAR_KINDS: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "uuid": (str,),
    "date": (str,),
    "datetime": (str,),
    "integer": (int,),
    "number": (int, float),
}


def _resolve(schema: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any]:
    """Follows a `$ref` into `defs`, returning the referenced schema (or `schema` itself when it has none).

    Args:
        schema: A JSON Schema fragment.
        defs: The `$defs` table of the document the fragment came from.

    Returns:
        The referenced fragment, or `schema` unchanged when it holds no resolvable `$ref`.
    """
    seen = 0
    while "$ref" in schema and seen < 8:
        name = str(schema["$ref"]).rsplit("/", 1)[-1]
        target = defs.get(name)
        if target is None:
            return {}
        schema = target
        seen += 1
    return schema


def _simplify(schema: dict[str, Any], defs: dict[str, Any], depth: int) -> tuple[dict[str, Any], bool]:
    """Reduces a pydantic JSON Schema fragment to the keywords a client needs.

    Args:
        schema: The fragment (a property or an item schema).
        defs: The `$defs` table of the document.
        depth: How many more levels of object properties may be kept.

    Returns:
        A pair: the reduced schema (empty when nothing useful can be stated) and whether the fragment accepts `null`.
    """
    schema = _resolve(schema, defs)
    nullable = False
    for key in ("anyOf", "oneOf"):
        branches = schema.get(key)
        if isinstance(branches, list):
            non_null = [b for b in branches if _resolve(b, defs).get("type") != "null"]
            nullable = len(non_null) != len(branches)
            if len(non_null) == 1:
                inner, inner_null = _simplify(non_null[0], defs, depth)
                return inner, nullable or inner_null
            return {}, nullable

    reduced: dict[str, Any] = {}
    if "const" in schema:
        reduced["enum"] = [schema["const"]]
    if isinstance(schema.get("enum"), list):
        reduced["enum"] = list(schema["enum"])
    if isinstance(schema.get("type"), str):
        reduced["type"] = schema["type"]
    if isinstance(schema.get("format"), str):
        reduced["format"] = schema["format"]
    if reduced.get("type") == "array" and isinstance(schema.get("items"), dict):
        items, _ = _simplify(schema["items"], defs, depth)
        if items:
            reduced["items"] = items
    if reduced.get("type") == "object":
        properties = schema.get("properties")
        if depth > 0 and isinstance(properties, dict) and properties:
            reduced["properties"] = {
                name: _simplify(sub, defs, depth - 1)[0] for name, sub in properties.items()
            }
            required = schema.get("required")
            if isinstance(required, list) and required:
                reduced["required"] = [str(name) for name in required]
    return reduced, nullable


def _document(annotation: Any) -> dict[str, Any] | None:
    """Builds the validation-mode JSON Schema of `annotation`.

    Args:
        annotation: A pydantic model class or any type annotation.

    Returns:
        The schema document, or `None` when pydantic cannot describe the type.
    """
    try:
        return TypeAdapter(annotation).json_schema(mode="validation")
    except Exception:  # noqa: BLE001 - an indescribable type only means no hints for its tool
        logger.warning("MCP parameter hints: cannot describe %r; no hints derived", annotation)
        return None


def _query_params(dependant: object, depth: int = 0) -> list[Any]:
    """Collects the query parameters of a route's dependant and of every dependency it declares (a shared filter class
    contributes its own query parameters).

    Args:
        dependant: A FastAPI `Dependant`, or `None`.
        depth: The current nesting level, bounded so a malformed graph cannot recurse without end.

    Returns:
        The query parameter fields, the dependant's own first.
    """
    if dependant is None or depth > 6:
        return []
    found: list[Any] = list(getattr(dependant, "query_params", ()) or ())
    for dependency in getattr(dependant, "dependencies", ()) or ():
        found.extend(_query_params(dependency, depth + 1))
    return found


def derive_param_hints(route: object) -> dict[tuple[str, str], ParamHints]:
    """Reads the schema details the route's own models state for each body and query parameter.

    Args:
        route: A FastAPI route (`APIRoute`); anything without a `body_field` or `dependant` yields no hints.

    Returns:
        A map from `("body" | "query", parameter name)` to its hints. A parameter the models do not mention is absent.
    """
    hints: dict[tuple[str, str], ParamHints] = {}

    body_field = getattr(route, "body_field", None)
    annotation = getattr(getattr(body_field, "field_info", None), "annotation", None)
    document = _document(annotation) if annotation is not None else None
    if document is not None:
        defs = document.get("$defs", {})
        top = _resolve(document, defs)
        properties = top.get("properties")
        if top.get("type") == "object" and isinstance(properties, dict):
            for name, sub in properties.items():
                reduced, nullable = _simplify(sub, defs, _MAX_ITEM_DEPTH)
                hint: ParamHints = dict(reduced)
                if nullable:
                    hint["nullable"] = True
                hints[("body", name)] = hint

    for query_param in _query_params(getattr(route, "dependant", None)):
        query_annotation = getattr(getattr(query_param, "field_info", None), "annotation", None)
        if query_annotation is None:
            continue
        query_document = _document(query_annotation)
        if query_document is None:
            continue
        reduced, _ = _simplify(query_document, query_document.get("$defs", {}), _MAX_ITEM_DEPTH)
        hints[("query", query_param.name)] = dict(reduced)
    return hints


def apply_hints(param: dict[str, Any], hint: ParamHints | None) -> dict[str, Any]:
    """Adds the model-derived `enum`, `items` and `nullable` details to one resolved manifest parameter.

    Args:
        param: The resolved parameter (`name`, `type`, `required`, `in`, `description`, `nullable`).
        hint: The hints for this parameter from `derive_param_hints`, or `None`.

    Returns:
        `param` with the details that agree with its declared type: an `enum` whose members all have the declared
        scalar kind, `items` for an array, and `nullable` for a body parameter (a path or query value is never
        `null`). A declaration that already says `nullable` keeps it.
    """
    if not hint:
        return param
    declared = param["type"]
    enum = hint.get("enum")
    kinds = _SCALAR_KINDS.get(declared)
    if (
        isinstance(enum, list)
        and enum
        and kinds is not None
        and all(isinstance(v, kinds) and not isinstance(v, bool) for v in enum)
    ):
        param["enum"] = enum
    if declared == "array" and isinstance(hint.get("items"), dict) and hint["items"]:
        param["items"] = hint["items"]
    if param["in"] == "body" and hint.get("nullable"):
        param["nullable"] = True
    return param
