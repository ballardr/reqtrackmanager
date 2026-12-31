#!/usr/bin/env python3
"""
Module: interface_coverage

Reports which of the application's backend features a person can reach through the frontend, from the code only.

Why: features reach the API, the MCP tools and the tests in one phase and a screen in another or none, and nothing
compared the backend as a whole with the frontend. A feature with no screen exists for API clients only.

Responsibilities:
- Read five dimensions, each from its source and never by hand: operations (every OpenAPI route against the API
  calls of a frontend file the application can load), settings fields (every writable field of a settings, policy,
  profile or configuration request body against the screen files that call its operation), rights and roles,
  lifecycle moves, and registered record-type capabilities.
- Give each item a verdict: Reachable (the screens that load the calling code and the role by address), Not for
  people (declared with a reason where the code is), Known gap (declared, with an owner) or Gap (neither).
- Write `docs/interface-coverage.md` (and `docs/interface-coverage.json`, the screens the report names), or, with
  `--check`, fail on a Gap, on a declaration that matches nothing, and on a declared operation a screen now reaches.

Design decisions:
- The frontend is read statically (`interface_scan.py`), so a match carries its tier: `exact` (the call path
  resolves fully), `dynamic` (a segment is an unresolved value) or `suffix` (the base path is unresolved). An
  undeclared Gap is split into `unreferenced` (no frontend text names the route's last segment) and `unresolved`
  (the segment is named but no call resolves to the route), so a reader knows which to confirm first.
- Declarations live with the code: `ModuleDefinition.no_screen` / `interface_gaps` for a module and
  `app.services.interface_declarations_core` for core; this script holds no list of routes.
- A Gap is resolved by building its screen, declaring it Not for people, or retiring the route with a stated reason
  in the decisions log; a route is never kept only because it exists.

External dependencies: the backend application (run with the project virtual environment) and `interface_scan.py`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "backend"))

import interface_scan as scan_module  # noqa: E402
from check_route_specs import (  # noqa: E402
    MODULES,
    SECTION_ARRAYS,
    module_constants,
    object_literals,
    registered_array,
    section_address,
)

REPORT = ROOT / "docs" / "interface-coverage.md"
SCREENS_JSON = ROOT / "docs" / "interface-coverage.json"
TIER_ORDER = {"exact": 0, "literal": 1, "catalogue": 2, "dynamic": 3, "suffix": 4}
#: Endpoint packages whose routes the server lists in a catalogue the frontend reads: the screen runs whatever address the
#: catalogue returns, so no call names the route. Value: the frontend file that follows the address.
SERVER_ADDRESSED = {
    "app.services.report_framework": "api/reports.ts",
}
#: Operations whose address a screen builds and hands to a shared control that makes the call. Value: the file naming it.
HANDED_ADDRESS = {
    "POST /api/v1/projects/{project_id}/components/{component_id}/stages/{stage_id}/transition": "components/ComponentTracksList.tsx",
}
SETTINGS_PATH = re.compile(
    r"(settings|polic(?:y|ies)|profiles?|configuration|stale-policy|lifecycle|defaults|branding|code-prefix|nav-labels"
    r"|terminology|advanced|preferences|scoring-schemes)"
)
SETTINGS_SCHEMA = re.compile(
    r"(Settings|Policy|Config|Configuration|Preferences|Profile)\w*$"
)


@dataclass
class Screen:
    """One routed screen: its address pattern, the files that render it and the role the address implies."""

    address: str
    files: set[str] = field(default_factory=set)
    module: str = ""

    @property
    def role(self) -> str:
        """The role the address implies: administration addresses name their administrator."""
        if self.address.startswith("/server/"):
            return "Server administrator"
        if "/admin" in self.address and self.address.startswith("/orgs/"):
            return "Organisation administrator"
        if "/admin" in self.address and self.address.startswith("/projects/"):
            return "Project administrator"
        if self.address.startswith("/orgs/"):
            return "Organisation member"
        return (
            "Project member"
            if self.address.startswith("/projects/")
            else "Signed-in user"
        )


@dataclass
class Verdict:
    """The verdict for one operation."""

    state: str
    tier: str = ""
    files: tuple[str, ...] = ()
    screens: tuple[str, ...] = ()
    note: str = ""
    evidence: str = ""


def component_files(
    fe: scan_module.Frontend,
    resolver: scan_module.Resolver,
    origin: str,
    names: set[str],
) -> set[str]:
    """Files that define the components `names` as imported by `origin` (static import or `lazyComponent`)."""
    found: set[str] = set()
    text = fe.files.get(origin, "")
    for name in names:
        imported = resolver.named_imports.get(origin, {}).get(name)
        if imported:
            found.add(imported[0])
            continue
        match = re.search(
            r"lazyComponent\(\s*\(\)\s*=>\s*import\(\s*[\"']([^\"']+)[\"']\s*\)\s*,\s*[\"']"
            + re.escape(name)
            + r"[\"']",
            text,
        )
        if match:
            target = scan_module._resolve_import(fe.files, origin, match.group(1))
            if target:
                found.add(target)
    return found


def routed_screens(fe: scan_module.Frontend) -> list[Screen]:
    """Core routes (`App.tsx`) and each module's routes and sections, with the component files that render them."""
    resolver = scan_module.Resolver(fe)
    screens: list[Screen] = []
    app_text = fe.files["App.tsx"]
    for match in re.finditer(
        r"<Route\s+path=\"([^\"]+)\"\s+element=\{<(\w+)", app_text
    ):
        screens.append(
            Screen(
                match.group(1),
                component_files(fe, resolver, "App.tsx", {match.group(2)}),
            )
        )
    for path in sorted(MODULES.glob("*/module.ts")):
        module = path.parent.name
        rel = f"modules/{module}/module.ts"
        source = path.read_text(encoding="utf-8")
        names = module_constants(path.parent)
        for array_name in ("routes", "globalRoutes"):
            for literal in object_literals(registered_array(source, array_name)):
                address = re.search(r"path:\s*\"(/[^\"]*)\"", literal)
                if address:
                    components = set(re.findall(r"createElement\((\w+)", literal))
                    screens.append(
                        Screen(
                            address.group(1),
                            component_files(fe, resolver, rel, components),
                            module,
                        )
                    )
        for array_name, base in SECTION_ARRAYS:
            for literal in object_literals(registered_array(source, array_name)):
                address_text = section_address(base, literal, names)
                if address_text:
                    components = set(re.findall(r"createElement\((\w+)", literal))
                    screens.append(
                        Screen(
                            address_text,
                            component_files(fe, resolver, rel, components),
                            module,
                        )
                    )
    return screens


def screens_reaching(
    fe: scan_module.Frontend, screens: list[Screen], files: set[str], limit: int = 3
) -> list[Screen]:
    """The screens whose component files import `files` (directly or through other files), nearest first."""
    owners: dict[str, list[Screen]] = defaultdict(list)
    for screen in screens:
        for file in screen.files:
            owners[file].append(screen)
    seen: dict[str, int] = {}
    frontier = [(file, 0) for file in files]
    found: list[tuple[int, Screen]] = []
    while frontier:
        file, distance = frontier.pop(0)
        if file in seen:
            continue
        seen[file] = distance
        for screen in owners.get(file, ()):
            found.append((distance, screen))
        for importer in sorted(fe.importers.get(file, ())):
            if importer not in seen:
                frontier.append((importer, distance + 1))
    ordered: list[Screen] = []
    for _, screen in sorted(found, key=lambda item: (item[0], item[1].address)):
        if screen not in ordered:
            ordered.append(screen)
    return ordered[:limit]


def module_of_file(file: str) -> str:
    """The module key a frontend file belongs to, or an empty string for core."""
    match = re.match(r"modules/(\w+)/", file)
    return match.group(1) if match else ""


def verdicts(
    operations: list[Any],
    declared: Any,
    fe: scan_module.Frontend,
    screens: list[Screen],
) -> dict[str, Verdict]:
    """A verdict per operation key (`METHOD /path`)."""
    live = [call for call in fe.calls if scan_module.call_is_live(fe, call)]
    by_method: dict[str, list[scan_module.Call]] = defaultdict(list)
    for call in live:
        by_method[call.method].append(call)
    reachable_text = "\n".join(fe.files[name] for name in sorted(fe.reachable))
    result: dict[str, Verdict] = {}
    for operation in operations:
        best_tier = ""
        files: set[str] = set()
        for call in by_method.get(operation.method, ()):
            for pattern in call.patterns:
                tier = scan_module.match_tier(pattern, operation.path)
                if tier is None:
                    continue
                if call.literal_only:
                    # An address that is not read as a call may be a page's own, so it counts only when it names every
                    # fixed segment of the route (`/orgs/{}/{}` is a link, not a call of every route below an organisation).
                    if tier != "exact":
                        continue
                    tier = "literal"
                if tier == "suffix":
                    owner, caller = operation.module, module_of_file(call.file)
                    if (owner or caller) and owner != caller:
                        continue
                if not best_tier or TIER_ORDER[tier] < TIER_ORDER[best_tier]:
                    best_tier, files = tier, {call.file}
                elif tier == best_tier:
                    files.add(call.file)
        entry = declared.covering(operation.key)
        follower = SERVER_ADDRESSED.get(operation.endpoint) or (
            "api/reports.ts"
            if operation.endpoint == "app.routers.custom_reports"
            and operation.path.endswith(("/run", "/runs", "/variables"))
            else HANDED_ADDRESS.get(operation.key)
        )
        if not best_tier and follower and follower in fe.reachable:
            best_tier, files = "catalogue", {follower}
        if best_tier:
            reached = screens_reaching(fe, screens, files)
            state = "reachable"
            note = ""
            if entry is not None:
                state, note = "stale-declaration", entry.text
            result[operation.key] = Verdict(
                state,
                best_tier,
                tuple(sorted(files)),
                tuple(f"{s.address} ({s.role})" for s in reached),
                note,
            )
            continue
        if entry is not None:
            result[operation.key] = Verdict(
                "not-for-people" if entry.kind == "no_screen" else "known-gap",
                note=entry.text,
            )
            continue
        segments = [
            part
            for part in operation.path.split("/")
            if part and not part.startswith("{")
        ]
        named = (
            bool(segments)
            and re.search(r"[/`'\"]" + re.escape(segments[-1]) + r"\b", reachable_text)
            is not None
        )
        result[operation.key] = Verdict(
            "gap", evidence="unresolved" if named else "unreferenced"
        )
    return result


def family(operation: Any) -> str:
    """A grouping label for triage: the module and the route path without ids."""
    path = re.sub(r"^/api/v1", "", operation.path)
    path = re.sub(
        r"/(?:orgs|projects)/\{[^}]+\}",
        lambda m: m.group(0).split("/")[1].join(["/", "/*"]),
        path,
    )
    path = re.sub(r"/\{[^}]+\}", "/{}", path)
    return f"{operation.module or 'core'}: {path}"


def settings_rows(
    operations: list[Any],
    results: dict[str, Verdict],
    fe: scan_module.Frontend,
    declared: Any,
) -> list[dict[str, Any]]:
    """Writable fields of settings-like request bodies and whether a screen near the call names them.

    A field is named when its identifier appears in a file that calls the operation, a file that imports one, or a
    file one of those imports, so a form component that builds the payload is found. `FIELD <operation>#<field>` declarations
    cover a field deliberately not edited.
    """
    rows: list[dict[str, Any]] = []
    for operation in operations:
        if operation.method not in ("PUT", "PATCH", "POST") or not operation.fields:
            continue
        if not (
            SETTINGS_PATH.search(operation.path)
            or SETTINGS_SCHEMA.search(operation.body_schema)
        ):
            continue
        verdict = results[operation.key]
        if verdict.state != "reachable":
            continue
        callers = set(verdict.files)
        importers = {
            importer
            for file in callers
            for importer in fe.importers.get(file, ())
            if importer in fe.reachable
        }
        scope = (
            callers
            | importers
            | {
                child
                for file in importers
                for child in fe.imports.get(file, ())
                if child in fe.reachable
            }
        )
        names: set[str] = set()
        for file in scope:
            names |= fe.used_names.get(file, set())
        missing = [name for name in operation.fields if name not in names]
        declared_fields = [
            name
            for name in missing
            if declared.covering(f"FIELD {operation.key}#{name}") is not None
        ]
        covered = [
            declared.covering(f"FIELD {operation.key}#{name}").pattern
            for name in declared_fields
        ]  # type: ignore[union-attr]
        stale_fields = [
            entry.pattern
            for entry in declared.entries
            if entry.pattern.startswith(f"FIELD {operation.key}#")
            and entry.pattern.split("#", 1)[1] not in missing
        ]
        rows.append(
            {
                "operation": operation.key,
                "schema": operation.body_schema,
                "fields": len(operation.fields),
                "missing": [name for name in missing if name not in declared_fields],
                "declared": declared_fields,
                "declared_patterns": covered,
                "stale_patterns": stale_fields,
            }
        )
    return rows


def lifecycle_rows(fe: scan_module.Frontend, declared: Any) -> list[dict[str, Any]]:
    """Per lifecycle type: the move kinds and whether the type's record page offers each control."""
    from app.services import interface_inventory

    pages: list[tuple[str, str]] = []
    for name in sorted(fe.reachable):
        text = fe.files[name]
        if "<RecordHeader" in text and name.endswith("Page.tsx"):
            pages.append((name, text))
    rows: list[dict[str, Any]] = []
    for row in interface_inventory.lifecycle_moves():
        module = row["module"]
        camel = "".join(part.capitalize() for part in row["type"].split("_"))
        candidates = [
            (name, text)
            for name, text in pages
            if (
                module_of_file(name) == module
                or module == ""
                and not module_of_file(name)
            )
        ]
        tokens = {
            camel,
            camel.replace(module.title().replace("_", ""), ""),
            *[part.capitalize() for part in row["type"].split("_")],
        }
        matched = [
            item
            for item in candidates
            if any(token and token in item[0] for token in tokens)
        ]
        page = (
            matched[0] if matched else (candidates[0] if len(candidates) == 1 else None)
        )
        controls = {
            "track": bool(
                page and ("lifecycle=" in page[1] or "lifecycle:" in page[1])
            ),
            "end_state": bool(page and "endState" in page[1]),
        }
        needs_end = any(
            move in row["moves"] for move in ("abandoned", "withdrawn", "rejected")
        )
        exemption = declared.covering(f"LIFECYCLE {row['type']}")
        natural = (
            bool(page)
            and (controls["track"] or not row["moves"])
            and (controls["end_state"] or not needs_end)
        )
        rows.append(
            {
                **row,
                "page": page[0] if page else "",
                "controls": controls,
                "ok": exemption is not None or natural,
                "natural": natural,
                "declared": exemption.text if exemption is not None else "",
                "declared_pattern": exemption.pattern if exemption is not None else "",
            }
        )
    return rows


def rights_rows(
    results: dict[str, Verdict], fe: scan_module.Frontend, operations: list[Any]
) -> dict[str, Any]:
    """Rights and roles: the generic grant and holder screens, and the frontend files that name each key."""
    from app.services import interface_inventory

    keys = interface_inventory.rights()

    def state(pattern: str, method: str) -> str:
        found = [
            op
            for op in operations
            if op.method == method and re.fullmatch(pattern, op.path)
        ]
        return (
            "reachable"
            if found and all(results[op.key].state == "reachable" for op in found)
            else "gap"
        )

    generic = {
        "Grant a custom role to a user": state(
            r"/api/v1/orgs/\{organization_id\}/custom-roles/\{role_id\}/users/\{user_id\}",
            "POST",
        ),
        "Grant a module role to a user (organisation)": state(
            r"/api/v1/orgs/\{organization_id\}/users/\{user_id\}/module-roles", "POST"
        ),
        "Grant a module role to a member (project)": state(
            r"/api/v1/projects/\{project_id\}/members/\{user_id\}/module-roles", "POST"
        ),
        "List who holds a project role": state(
            r"/api/v1/projects/\{project_id\}/effective-members", "GET"
        ),
        "List the permission atoms a role may hold": state(
            r"/api/v1/orgs/\{organization_id\}/permissions", "GET"
        ),
        "List the module roles of an organisation": state(
            r"/api/v1/orgs/\{organization_id\}/module-roles", "GET"
        ),
    }
    text = "\n".join(fe.files[name] for name in sorted(fe.reachable))
    rights = [
        (key, owner, len(re.findall(r"\b" + re.escape(key) + r"\b", text)))
        for key, owner in keys["administrative"]
    ]
    roles = [
        (key, owner, len(re.findall(r"\b" + re.escape(key) + r"\b", text)))
        for key, owner in keys["module_role"]
    ]
    return {"generic": generic, "rights": rights, "roles": roles}


def build(write_inventory_only: bool = False) -> dict[str, Any]:
    """Run every dimension and return the data the report and the checks read."""
    from app.main import app
    from app.services import interface_inventory

    fe = scan_module.scan()
    screens = routed_screens(fe)
    operations = interface_inventory.operations(app)
    declared = interface_inventory.declarations()
    results = verdicts(operations, declared, fe, screens)
    return {
        "frontend": fe,
        "screens": screens,
        "operations": operations,
        "declared": declared,
        "results": results,
        "settings": settings_rows(operations, results, fe, declared),
        "lifecycles": lifecycle_rows(fe, declared),
        "rights": rights_rows(results, fe, operations),
        "capabilities": interface_inventory.capability_rows(),
    }


def findings(data: dict[str, Any]) -> list[str]:
    """The problems `--check` reports: undeclared gaps, declarations that match nothing, declarations a screen overtook."""
    problems: list[str] = []
    operations = data["operations"]
    results: dict[str, Verdict] = data["results"]
    for operation in operations:
        verdict = results[operation.key]
        if verdict.state == "gap":
            problems.append(
                f"{operation.key}: no screen reaches it and it is not declared ({verdict.evidence})"
            )
        elif verdict.state == "stale-declaration":
            problems.append(
                f"{operation.key}: a screen reaches it, remove its declaration ({verdict.note})"
            )
    matched: set[str] = set()
    for operation in operations:
        entry = data["declared"].covering(operation.key)
        if entry is not None and results[operation.key].state in (
            "not-for-people",
            "known-gap",
            "stale-declaration",
        ):
            matched.add(entry.pattern)
    for row in data["settings"]:
        matched.update(row["declared_patterns"])
        problems.extend(
            f"declaration '{pattern}' names a field a screen now sends"
            for pattern in row["stale_patterns"]
        )
    for row in data["lifecycles"]:
        if row["declared_pattern"]:
            if row["natural"]:
                problems.append(
                    f"declaration '{row['declared_pattern']}' covers a lifecycle a record page now offers"
                )
            else:
                matched.add(row["declared_pattern"])
    for entry in data["declared"].entries:
        if entry.pattern not in matched:
            problems.append(
                f"declaration '{entry.pattern}' ({entry.kind}) matches no operation, field or lifecycle"
            )
    for title, state in data["rights"]["generic"].items():
        if state != "reachable":
            problems.append(f"rights: '{title}' has no reachable screen")
    for row in data["lifecycles"]:
        if not row["ok"]:
            problems.append(
                f"lifecycle {row['type']}: no record page offers its moves ({row['page'] or 'no page'})"
            )
    for row in data["capabilities"]:
        for column in ("search", "export", "import", "copy", "placement"):
            if row[column] == "none":
                problems.append(
                    f"capability {column} of {row['type']}: neither provided nor declared with a reason"
                )
    return problems


def render(data: dict[str, Any]) -> str:
    """The report as Markdown."""
    operations = data["operations"]
    results: dict[str, Verdict] = data["results"]
    fe: scan_module.Frontend = data["frontend"]
    states = Counter(results[op.key].state for op in operations)
    tiers = Counter(
        results[op.key].tier
        for op in operations
        if results[op.key].state == "reachable"
    )
    lines = [
        "# Interface coverage",
        "",
        "Generated by `scripts/interface_coverage.py`; do not edit. It compares what the backend offers with what a person",
        "can reach in the frontend, from the code only (`docs/website` documents the product, this file measures it).",
        "",
        "```mermaid",
        "flowchart LR",
        "    B[Backend: OpenAPI routes, registries] --> R[interface_coverage.py]",
        "    F[Frontend source: import graph, API calls, routes] --> R",
        "    D[Declarations: no_screen, interface_gaps] --> R",
        "    R --> V{Verdict}",
        "    V --> A[Reachable: screen and role]",
        "    V --> N[Not for people: reason]",
        "    V --> K[Known gap: owner]",
        "    V --> G[Gap: fails the guard test]",
        "```",
        "",
        "## Summary",
        "",
        "| Dimension | Items | Reachable or provided | Not for people | Known gap | Gap |",
        "| --- | --- | --- | --- | --- | --- |",
        f"| Operations | {len(operations)} | {states['reachable']} | {states['not-for-people']} | {states['known-gap']} | {states['gap']} |",
    ]
    settings = data["settings"]
    missing_fields = sum(len(row["missing"]) for row in settings)
    total_fields = sum(row["fields"] for row in settings)
    lines.append(
        f"| Settings fields | {total_fields} | {total_fields - missing_fields} | 0 | 0 | {missing_fields} |"
    )
    rights = data["rights"]
    generic_ok = all(state == "reachable" for state in rights["generic"].values())
    missing_generic = 0 if generic_ok else 1
    lines.append(
        f"| Administrative rights | {len(rights['rights'])} | {len(rights['rights']) * (1 - missing_generic)} | 0 | 0 | {len(rights['rights']) * missing_generic} |"
    )
    lines.append(
        f"| Module roles | {len(rights['roles'])} | {len(rights['roles']) * (1 - missing_generic)} | 0 | 0 | {len(rights['roles']) * missing_generic} |"
    )
    moves = data["lifecycles"]
    bad_moves = [row for row in moves if not row["ok"]]
    lines.append(
        f"| Lifecycle types | {len(moves)} | {len(moves) - len(bad_moves)} | 0 | 0 | {len(bad_moves)} |"
    )
    caps = data["capabilities"]
    cap_cells = [
        (row["type"], column)
        for row in caps
        for column in ("search", "export", "import", "copy", "placement")
    ]
    cap_none = [
        cell
        for cell in cap_cells
        if next(r for r in caps if r["type"] == cell[0])[cell[1]] == "none"
    ]
    lines.append(
        f"| Record-type capabilities | {len(cap_cells)} | {len(cap_cells) - len(cap_none)} | 0 | 0 | {len(cap_none)} |"
    )
    lines += [
        "",
        f"Match tiers of the {states['reachable']} reachable operations: exact {tiers['exact']}, literal {tiers['literal']}, "
        f"catalogue {tiers['catalogue']}, dynamic {tiers['dynamic']}, suffix {tiers['suffix']}. {len(fe.reachable)} of {len(fe.files)} frontend files are loadable from `main.tsx`; "
        f"{sum(1 for c in fe.calls if scan_module.call_is_live(fe, c))} of {len(fe.calls)} API calls are live.",
        "",
        "How to read the tiers: `exact` resolves the whole request path of a call; `literal` is a full path named in a file",
        "that makes calls of that verb, without the call itself being read (an address held in an object); `dynamic` has a",
        "segment taken from a value the",
        "script cannot see (a record type, a vocabulary segment); `catalogue` is a route whose address the server lists in a",
        "catalogue the screen follows (the report catalogue); `suffix` knows only the tail of the path and is accepted",
        "only inside the owning module's own files. A `dynamic` or `suffix` match is the first thing to confirm in a review.",
        "",
        "## Operations by module",
        "",
        "| Module | Operations | Reachable | Not for people | Known gap | Gap |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    by_module: dict[str, Counter[str]] = defaultdict(Counter)
    for op in operations:
        by_module[op.module or "core"][results[op.key].state] += 1
    for module in sorted(by_module):
        counter = by_module[module]
        lines.append(
            f"| {module} | {sum(counter.values())} | {counter['reachable']} | {counter['not-for-people']} | "
            f"{counter['known-gap']} | {counter['gap']} |"
        )
    for state, title in (
        ("gap", "Gaps (undeclared)"),
        ("known-gap", "Known gaps"),
        ("not-for-people", "Not for people"),
    ):
        grouped: dict[str, list[Any]] = defaultdict(list)
        for op in operations:
            if results[op.key].state == state:
                grouped[family(op)].append(op)
        lines += ["", f"## {title}", ""]
        if not grouped:
            lines.append("None.")
            continue
        lines += ["| Family | Operations | Verdict detail |", "| --- | --- | --- |"]
        for key in sorted(grouped):
            ops = grouped[key]
            sample = results[ops[0].key]
            detail = sample.note or ", ".join(
                sorted({results[op.key].evidence for op in ops})
            )
            verbs = ", ".join(sorted({op.method for op in ops}))
            lines.append(f"| `{key}` ({verbs}) | {len(ops)} | {detail} |")
    lines += ["", "## Settings fields with no screen naming them", ""]
    missing_rows = [row for row in settings if row["missing"]]
    if not missing_rows:
        lines.append("None.")
    else:
        lines += [
            "| Operation | Request body | Fields not named by a calling screen |",
            "| --- | --- | --- |",
        ]
        for row in sorted(missing_rows, key=lambda item: item["operation"]):
            lines.append(
                f"| `{row['operation']}` | {row['schema']} | {', '.join(row['missing'])} |"
            )
    lines += [
        "",
        "## Rights and roles",
        "",
        "Every permission atom and module role is listed by the role editor and granted through the controls below, which read",
        "one registry (`services/permissions.py`, each module's `roles` and `administrative_permissions`), so a right is",
        "reachable when those controls are. The last column is how many frontend files name the key (a check or a label).",
        "",
        "| Generic control | Reachable |",
        "| --- | --- |",
    ]
    for title, state in rights["generic"].items():
        lines.append(f"| {title} | {'Yes' if state == 'reachable' else 'No'} |")
    lines += [
        "",
        "| Administrative right | Owner | Frontend files naming it |",
        "| --- | --- | --- |",
    ]
    for key, owner, count in rights["rights"]:
        lines.append(f"| `{key}` | {owner or 'core'} | {count} |")
    lines += [
        "",
        "## Lifecycle moves",
        "",
        "| Type | Module | Move kinds | Record page | Track | End-state actions |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in moves:
        lines.append(
            f"| `{row['type']}` | {row['module'] or 'core'} | {', '.join(row['moves'])} | {row['page'] or 'none'} | "
            f"{'Yes' if row['controls']['track'] else 'No'} | {'Yes' if row['controls']['end_state'] else 'No'} |"
        )
    lines += [
        "",
        "## Registered capabilities",
        "",
        "| Type | Search | Export | Import | Copy | Placement | Review date | Comments |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in caps:
        cells = " | ".join(
            str(row[column])[:48]
            for column in (
                "search",
                "export",
                "import",
                "copy",
                "placement",
                "review_date",
                "comments",
            )
        )
        lines.append(f"| `{row['type']}` | {cells} |")
    lines += [
        "",
        "Each capability is exposed by one shared control and enforced by an existing guard: Search (`tests/test_search.py`),",
        "Export and Import (`tests/test_record_tables.py`, `scripts/check_list_sort.py`), Copy (`scripts/check_record_copy.py`),",
        "Placement (`tests/test_placements.py`), Review date (`RecordReviewChip`) and Comments (`DetailLayout`).",
        "",
    ]
    return "\n".join(lines)


def screens_json(data: dict[str, Any]) -> str:
    """The routed screens the report names, with the role by address, for the browser walk."""
    named: dict[str, dict[str, Any]] = {}
    for operation in data["operations"]:
        verdict: Verdict = data["results"][operation.key]
        for entry in verdict.screens:
            address, _, role = entry.rpartition(" (")
            item = named.setdefault(
                address, {"address": address, "role": role.rstrip(")"), "operations": 0}
            )
            item["operations"] += 1
    return (
        json.dumps(sorted(named.values(), key=lambda item: item["address"]), indent=2)
        + "\n"
    )


def main(argv: list[str] | None = None) -> int:
    """CLI: `--write` regenerates the report, `--check` fails on findings, `--families` prints gap families as JSON."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--write",
        action="store_true",
        help="regenerate docs/interface-coverage.md and .json",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail when a gap is undeclared or a declaration is stale",
    )
    parser.add_argument(
        "--families",
        action="store_true",
        help="print the undeclared gap families as JSON",
    )
    args = parser.parse_args(argv)
    data = build()
    if args.families:
        grouped: dict[str, list[str]] = defaultdict(list)
        for op in data["operations"]:
            if data["results"][op.key].state == "gap":
                grouped[family(op)].append(
                    f"{op.key} [{data['results'][op.key].evidence}]"
                )
        print(json.dumps(grouped, indent=1))
        return 0
    if args.write:
        REPORT.write_text(render(data), encoding="utf-8")
        SCREENS_JSON.write_text(screens_json(data), encoding="utf-8")
        print(f"wrote {REPORT.relative_to(ROOT)}")
    if args.check:
        problems = findings(data)
        for problem in problems:
            print(problem)
        print(f"{len(problems)} finding(s)")
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
