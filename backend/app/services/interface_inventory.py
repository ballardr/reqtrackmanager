"""
Module: services.interface_inventory

The backend half of the interface coverage report: what the application offers, read from the running
application's own registries, so nothing is listed by hand.

Responsibilities:
- `operations`: every route of the OpenAPI document with its owning module (from the endpoint's package) and the
  fields of its request body.
- `declarations`: the merged `NO_SCREEN` / `INTERFACE_GAPS` tables, core and per module, and the lookup of the
  entry that covers an operation.
- `rights`, `lifecycle_moves` and `capability_rows`: the other dimensions of the report (rights and roles,
  lifecycle moves, registered record-type capabilities).

Design decisions:
- Read-only and database-free: it uses the route table and the module registry, so a docs job or a test can run it.
- A module is attributed by the endpoint function's package (`app.modules.<key>`); routes written by shared
  helpers belong to core and are declared in `interface_declarations_core`.

External dependencies: `app.main` (the route table), `app.modules.registry`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from typing import Any

from fastapi.routing import APIRoute

from app.modules.registry import get_interface_gaps, get_module_registry, get_no_screen_operations
from app.services.interface_declarations_core import INTERFACE_GAPS, NO_SCREEN

_METHODS = ("get", "post", "put", "patch", "delete")
_MODULE_OF_ENDPOINT = re.compile(r"^app\.modules\.(\w+)")


@dataclass(frozen=True)
class Operation:
    """One route of the application.

    Attributes:
        method: Upper-case HTTP verb.
        path: The route path as declared (`/api/v1/projects/{project_id}/...`).
        module: The owning module key, or `""` for core.
        endpoint: The endpoint function's dotted module path, for the report's grouping.
        body_schema: The request body schema name, or `""`.
        fields: The request body's property names.
    """

    method: str
    path: str
    module: str
    endpoint: str
    body_schema: str = ""
    fields: tuple[str, ...] = ()

    @property
    def key(self) -> str:
        """`METHOD /path`, the form declarations are written in."""
        return f"{self.method} {self.path}"


@dataclass
class Declaration:
    """A `no_screen` or `interface_gaps` entry and where it was declared."""

    pattern: str
    owner: str
    text: str
    kind: str


@dataclass
class Declarations:
    """Every declared pattern, with its owner (module key or `""` for core) and kind (`no_screen` or `gap`)."""

    entries: list[Declaration] = field(default_factory=list)

    def covering(self, key: str) -> Declaration | None:
        """The first entry whose glob matches `METHOD /path`."""
        for entry in self.entries:
            if fnmatchcase(key, entry.pattern):
                return entry
        return None


def _schema_fields(spec: dict[str, Any], schema: dict[str, Any]) -> tuple[str, tuple[str, ...]]:
    """The schema name and property names of a request body schema, following one level of `$ref` and `allOf`."""
    name = ""
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        schema = spec.get("components", {}).get("schemas", {}).get(name, {})
    properties: dict[str, Any] = dict(schema.get("properties", {}))
    for part in schema.get("allOf", []):
        if "$ref" in part:
            parent = spec.get("components", {}).get("schemas", {}).get(part["$ref"].rsplit("/", 1)[-1], {})
            properties.update(parent.get("properties", {}))
        else:
            properties.update(part.get("properties", {}))
    return name, tuple(properties)


def operations(app: Any) -> list[Operation]:
    """Every operation of the application's OpenAPI document, in path then method order."""
    spec = app.openapi()
    owners: dict[tuple[str, str], str] = {}
    for route in app.routes:
        if isinstance(route, APIRoute):
            for method in route.methods:
                owners[(method, route.path)] = route.endpoint.__module__
    found: list[Operation] = []
    for path in sorted(spec["paths"]):
        for method in _METHODS:
            operation = spec["paths"][path].get(method)
            if operation is None:
                continue
            endpoint = owners.get((method.upper(), path), "")
            match = _MODULE_OF_ENDPOINT.match(endpoint)
            body = operation.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {})
            schema_name, fields = _schema_fields(spec, body) if body else ("", ())
            found.append(Operation(method.upper(), path, match.group(1) if match else "", endpoint, schema_name, fields))
    return found


def declarations() -> Declarations:
    """The core and module `no_screen` and `interface_gaps` tables merged."""
    merged = Declarations()
    for pattern, reason in NO_SCREEN.items():
        merged.entries.append(Declaration(pattern, "", reason, "no_screen"))
    for pattern, note in INTERFACE_GAPS.items():
        merged.entries.append(Declaration(pattern, "", note, "gap"))
    for pattern, (owner, reason) in get_no_screen_operations().items():
        merged.entries.append(Declaration(pattern, owner, reason, "no_screen"))
    for pattern, (owner, note) in get_interface_gaps().items():
        merged.entries.append(Declaration(pattern, owner, note, "gap"))
    return merged


def rights() -> dict[str, list[tuple[str, str]]]:
    """Administrative permission atoms and module roles: `{"administrative": [(key, owner)], "module_role": [...]}`."""
    from app.services.permissions import ADMINISTRATIVE_PERMISSIONS

    atoms = [(key, "") for key in ADMINISTRATIVE_PERMISSIONS]
    roles: list[tuple[str, str]] = []
    for module_key, definition in sorted(get_module_registry().items()):
        atoms.extend((atom.key, module_key) for atom in definition.administrative_permissions)
        roles.extend((role.role_key, module_key) for role in definition.roles)
    return {"administrative": atoms, "module_role": roles}


def lifecycle_moves() -> list[dict[str, Any]]:
    """One row per registered lifecycle: the type, owner and the kinds of move its transitions allow."""
    from app.modules.registry import get_lifecycles

    rows: list[dict[str, Any]] = []
    for artefact_type, (module_key, definition) in sorted(get_lifecycles().items()):
        kinds = dict(definition.state_kinds)
        moves: set[str] = set()
        for source, targets in definition.transitions.items():
            for target in targets:
                moves.add(kinds.get(target, "state"))
                if source == target:
                    moves.add("stay")
        rows.append(
            {
                "type": artefact_type,
                "module": module_key,
                "states": sorted(definition.transitions),
                "moves": sorted(moves),
            }
        )
    return rows


def capability_rows() -> list[dict[str, Any]]:
    """One row per registered artefact type: which registered capabilities it has, or the reason it declares none."""
    from app.modules.registry import (
        get_all_registered_artefact_types,
        get_not_copyable_types,
        get_not_importable_types,
        get_not_placeable_types,
        get_not_searchable_types,
        get_record_copiers,
        get_record_table_providers,
        get_search_providers,
    )

    searchable = get_search_providers()
    not_searchable = get_not_searchable_types()
    tables = get_record_table_providers()
    not_importable = get_not_importable_types()
    copiers = get_record_copiers()
    not_copyable = get_not_copyable_types()
    not_placeable = get_not_placeable_types()
    reviews: set[str] = set()
    comments: set[str] = set()
    for definition in get_module_registry().values():
        reviews.update(definition.review_dates)
        comments.update(definition.record_comments)
    rows: list[dict[str, Any]] = []
    for artefact_type in sorted(get_all_registered_artefact_types()):
        rows.append(
            {
                "type": artefact_type,
                "search": "yes" if artefact_type in searchable else not_searchable.get(artefact_type, "none"),
                "export": "yes" if artefact_type in tables else "none",
                "import": "yes" if artefact_type in tables and artefact_type not in not_importable else not_importable.get(artefact_type, "none"),
                "copy": "yes" if artefact_type in copiers or artefact_type not in not_copyable else not_copyable[artefact_type],
                "placement": "yes" if artefact_type not in not_placeable else not_placeable[artefact_type],
                "review_date": "yes" if artefact_type in reviews else "none",
                "comments": "yes" if artefact_type in comments else "none",
            }
        )
    return rows
