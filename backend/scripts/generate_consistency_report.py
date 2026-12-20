"""
Module: generate_consistency_report

Writes the generated matrices of `docs/consistency-report.md`: every module and every registered record type read against
the same dimensions, so a difference between two modules is visible in one table.

Responsibilities:
- Read each dimension from the live module registry (lifecycles, code prefixes, roles, navigation, configuration, tools,
  search, export and import, placement, seed and bundle coverage) and from the module directories (shared interface
  components used, tests, stories, browser specifications, documentation pages).
- Replace only the text between the `BEGIN GENERATED` and `END GENERATED` markers of the report, so the findings written
  around it stay; `--check` fails when the committed matrices are stale.

Design decisions:
- Output is deterministic (registry order, sorted names, no timestamps), so a diff means a real change.
- A count is only reported where it can be read mechanically; a judgement (is this difference intended?) is a finding
  written by hand in the report, never a generated cell.
- The shared-component counts are text searches of non-story source files, so they show adoption, not correctness.

External dependencies: the module registry (`app.modules.registry`), the core lifecycle table
(`app.services.lifecycles_core`) and the repository's directory layout.

Usage (from `backend/`): `python scripts/generate_consistency_report.py [--check]`
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))  # make `app` importable when run as a script

from app.modules.registry import LifecycleDefinition, ModuleDefinition, get_module_registry  # noqa: E402  (after the path change)

ROOT = BACKEND.parent
REPORT = ROOT / "docs" / "consistency-report.md"
BEGIN = "<!-- BEGIN GENERATED: python scripts/generate_consistency_report.py (from backend/) -->"
END = "<!-- END GENERATED -->"

FRONTEND_MODULES = ROOT / "frontend" / "src" / "modules"
PLAYWRIGHT_MODULES = ROOT / "tests" / "playwright" / "tests" / "modules"
DOCS_MODULES = ROOT / "docs" / "website" / "docs" / "modules"

#: Shared interface pieces each record's pages are expected to use, with the text that shows a use.
SHARED_COMPONENTS: tuple[tuple[str, str], ...] = (
    ("RecordHeader", "RecordHeader"),
    ("LifecycleTrack", "lifecycle={"),
    ("DetailLayout", "DetailLayout"),
    ("ListPageLayout", "ListPageLayout"),
    ("Column chooser", "useOptionalColumns"),
    ("Sort by", "useListSort"),
    ("TagField", "TagField"),
    ("Quick links", "QuickLinkField"),
    ("Record tags", "RecordTags"),
    ("Tag filter", "useTagFilter"),
    ("Save and activate", "onSaveAndActivate"),
    ("Comments", "CommentThread"),
    ("Created toast", "useCreatedToast"),
    ("Project scope", "ProjectScopeFilter"),
    ("Help text", "helpNotNeeded"),
)

#: Words that start an MCP tool name after the module key, grouped as the verb the tool performs.
VERBS = ("list", "get", "create", "update", "delete", "archive", "approve", "transition", "export", "import", "set", "add", "remove")


def _cell(value: object) -> str:
    """Formats a value as one table cell (empty as a dash, pipes escaped)."""
    text = "" if value is None else str(value)
    return (text or "-").replace("|", "\\|").replace("\n", " ")


def _table(header: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    """Renders a Markdown table.

    Args:
        header: Column titles.
        rows: One sequence of cell values per row.

    Returns:
        The table text with no trailing newline.
    """
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    lines.extend("| " + " | ".join(_cell(c) for c in row) + " |" for row in rows)
    return "\n".join(lines)


def _source_files(directory: Path, suffixes: tuple[str, ...]) -> list[Path]:
    """The non-story source files under a directory with one of the suffixes, in name order."""
    if not directory.exists():
        return []
    return sorted(p for p in directory.rglob("*") if p.suffix in suffixes and ".stories." not in p.name and ".test." not in p.name)


def _count_files(directory: Path, pattern: str) -> int:
    """How many files under a directory match a glob pattern."""
    return len(list(directory.rglob(pattern))) if directory.exists() else 0


def _modules() -> dict[str, ModuleDefinition]:
    """The module registry, in registration order."""
    return dict(get_module_registry())


def _owner_of_types() -> dict[str, str]:
    """`{artefact type: module key}`; a core type maps to `core`."""
    owners: dict[str, str] = {}
    from app.modules.registry import get_all_registered_artefact_types

    for key, module in _modules().items():
        for artefact_type in module.artefact_types:
            owners[artefact_type] = key
    for artefact_type in get_all_registered_artefact_types():
        owners.setdefault(artefact_type, "core")
    return owners


def _end_states(definition: LifecycleDefinition) -> list[str]:
    """States of a lifecycle a record cannot leave, in alphabetical order."""
    transitions = definition.transitions
    return sorted(state for state, targets in transitions.items() if not targets)


def lifecycle_matrix() -> str:
    """The state vocabulary of every governed record type, core and modules."""
    from app.modules.registry import get_lifecycles

    rows = [(key or "core", artefact_type, definition) for artefact_type, (key, definition) in get_lifecycles().items()]
    out = []
    for key, artefact_type, definition in sorted(rows, key=lambda r: (r[0] != "core", r[0], r[1])):
        labels = definition.labels
        out.append(
            (
                key,
                artefact_type,
                " > ".join(definition.path),
                ", ".join(definition.gated),
                ", ".join(definition.optional),
                ", ".join(s for s in labels if s not in definition.path),
                ", ".join(_end_states(definition)),
            )
        )
    return _table(
        ("Module", "Type", "Forward path", "Approval gate", "Optional states", "Other states", "States with no way out"),
        out,
    )


def lifecycle_reasons() -> str:
    """The types that declare no lifecycle, with the reason they give."""
    from app.modules.registry import get_no_lifecycle_types
    from app.services.lifecycles_core import CORE_NO_LIFECYCLE

    owners = _owner_of_types()
    reasons = {**CORE_NO_LIFECYCLE, **get_no_lifecycle_types()}
    return _table(
        ("Module", "Type", "Reason"),
        ((owners.get(t, "core"), t, r) for t, r in sorted(reasons.items(), key=lambda i: (owners.get(i[0], "core"), i[0]))),
    )


def module_matrix() -> str:
    """One row per module: how it presents and configures itself."""
    from app.modules.registry import get_all_reports

    reports: dict[str, int] = {}
    for key, _definition in get_all_reports():
        reports[key] = reports.get(key, 0) + 1
    rows = []
    for key, module in _modules().items():
        manifest = module.frontend_manifest
        rail = len({e.group.key if e.group else e.nav_path for e in manifest.all_nav_entries()}) if manifest else 0
        roles = module.roles
        rows.append(
            (
                key,
                module.name,
                "on" if module.default_enabled else "off",
                f"{manifest.nav_label} ({rail})" if manifest else "-",
                len(module.sub_components),
                f"{sum(1 for r in roles if r.scope != 'org')} / {sum(1 for r in roles if r.scope == 'org')}",
                len(module.configuration_sections),
                len(module.mcp_tools),
                reports.get(key, 0),
                len(module.notification_types),
                len(module.artefact_types),
            )
        )
    return _table(
        (
            "Key",
            "Name",
            "Default",
            "Rail entry (entries)",
            "Sub-components",
            "Roles project / other",
            "Configuration sections",
            "MCP tools",
            "Reports",
            "Notification types",
            "Record types",
        ),
        rows,
    )


def type_matrix() -> str:
    """One row per registered record type: identity and coverage of the shared services."""
    from app.modules.registry import (
        get_all_registered_artefact_types,
        get_not_importable_types,
        get_not_placeable_types,
        get_not_searchable_types,
        get_record_attachment_providers,
        get_record_comment_providers,
        get_record_table_providers,
        get_search_providers,
        get_types_without_code_prefix,
    )
    from app.services.code_prefixes import default_prefixes

    owners = _owner_of_types()
    prefixes = default_prefixes()
    no_prefix = get_types_without_code_prefix()
    searchable = get_search_providers()
    not_searchable = get_not_searchable_types()
    tables = get_record_table_providers()
    not_importable = get_not_importable_types()
    not_placeable = get_not_placeable_types()
    attachments = get_record_attachment_providers()
    comments = get_record_comment_providers()
    rows = []
    for artefact_type in sorted(get_all_registered_artefact_types(), key=lambda t: (owners.get(t, "core") != "core", owners.get(t, "core"), t)):
        table = tables.get(artefact_type)
        rows.append(
            (
                owners.get(artefact_type, "core"),
                artefact_type,
                prefixes.get(artefact_type, "none" if artefact_type in no_prefix or artefact_type == "requirement" else "-"),
                "yes" if artefact_type in searchable else "no" if artefact_type in not_searchable else "-",
                "yes" if table else "no",
                "no" if artefact_type in not_importable else ("yes" if table and (table.create or table.update) else "-"),
                "no" if artefact_type in not_placeable else "yes",
                "yes" if artefact_type in attachments else "no",
                "yes" if artefact_type in comments else "-",
            )
        )
    return _table(
        ("Module", "Type", "Code prefix", "Searchable", "Export", "Import", "Placeable", "Report attachments", "Shared comments"),
        rows,
    )


def roles_matrix() -> str:
    """Every module role with its scope, in module order."""
    rows = []
    for key, module in _modules().items():
        for role in module.roles:
            rows.append((key, role.role_key, role.scope, role.name))
    return _table(("Module", "Role key", "Scope", "Name"), rows)


def navigation_matrix() -> str:
    """The rail entries and administration sections of each module as the backend declares them."""
    rows = []
    for key, module in _modules().items():
        manifest = module.frontend_manifest
        entries = []
        if manifest:
            entries = [e.nav_label + (f" ({e.group.label} group)" if e.group else "") for e in manifest.all_nav_entries()]
        sections = [s.name for s in module.configuration_sections]
        subs = [s.name for s in module.sub_components]
        rows.append((key, "; ".join(entries), "; ".join(sections), "; ".join(subs)))
    return _table(("Module", "Rail entries", "Configuration sections", "Sub-components"), rows)


#: Registration fields of `TierAModuleDefinition` that list a module's settings and resource sections.
SECTION_FIELDS = (
    ("projectAdminSections", "Project administration"),
    ("orgAdminSections", "Organisation administration"),
    ("orgResourceSections", "Organisation resources"),
)


def _array_after(text: str, field: str) -> str:
    """The bracketed array that follows `field:` in a source text, or an empty string when absent."""
    match = re.search(rf"\b{field}\??:\s*\[", text)
    if not match:
        return ""
    depth = 0
    for index in range(match.end() - 1, len(text)):
        depth += {"[": 1, "]": -1}.get(text[index], 0)
        if depth == 0:
            return text[match.end() : index]
    return ""


def frontend_sections_matrix() -> str:
    """The settings and resource sections each module registers on the frontend, with the group they sit in."""
    rows = []
    for key in _modules():
        text = "\n".join(p.read_text(errors="ignore") for p in (FRONTEND_MODULES / key).glob("module.ts*"))
        cells = []
        for field, _title in SECTION_FIELDS:
            labels = re.findall(r"label:\s*\"([^\"]+)\"", _array_after(text, field))
            cells.append("; ".join(dict.fromkeys(labels)) or "-")
        groups = re.findall(r"const \w+_ADMIN_GROUP = \{ key: \"[^\"]+\", label: \"([^\"]+)\" \}", text)
        routes = re.findall(r"path:\s*\"(/projects/:projectId/modules/[^\"]+)\"", text)
        rows.append((key, groups[0] if groups else "none", *cells, len(routes)))
    return _table(("Module", "Settings group", *(title for _f, title in SECTION_FIELDS), "Project routes"), rows)


def storage_matrix() -> str:
    """How many tables each module keeps for a concern the platform also offers as one shared table."""
    from app.modules.registry import get_record_comment_providers

    shared_comment_types = get_record_comment_providers()
    owners = _owner_of_types()
    rows = []
    for key in _modules():
        text = "\n".join(p.read_text(errors="ignore") for p in (BACKEND / "app" / "modules" / key).glob("models*.py"))
        classes = re.findall(r"^class (\w+)\(", text, re.M)
        comment_tables = [c for c in classes if re.search(r"Comment$", c)]
        file_links = [c for c in classes if re.search(r"(?<!Comment)File$", c)]
        versions = [c for c in classes if re.search(r"Version$", c)]
        archive_flags = len(re.findall(r"^\s+is_archived\s*:\s*Mapped", text, re.M))
        rows.append(
            (
                key,
                len(comment_tables),
                sum(1 for t, owner in owners.items() if owner == key and t in shared_comment_types),
                len(file_links),
                len(versions),
                archive_flags,
            )
        )
    return _table(
        ("Module", "Own comment tables", "Types on shared comments", "Own file-link tables", "Own version tables", "Archive flags"),
        rows,
    )


def vocabulary_matrix() -> str:
    """The definition tables of each module (vocabularies) with the owners they can have."""
    rows = []
    for key in _modules():
        text = "\n".join(p.read_text(errors="ignore") for p in (BACKEND / "app" / "modules" / key).glob("models*.py"))
        for match in re.finditer(r"^class (\w+Definition)\(.*?(?=^class |\Z)", text, re.M | re.S):
            body = match.group(0)
            owners = [o for o in ("organization_id", "project_id") if re.search(rf"^\s+{o}\s*:\s*Mapped", body, re.M)]
            rows.append((key, match.group(1), " and ".join(o.removesuffix("_id") for o in owners) or "-"))
    return _table(("Module", "Definition table", "Owner columns"), rows)


def governance_matrix() -> str:
    """Which governance mechanisms each module plugs into."""
    from app.modules.registry import (
        get_baseline_check_providers,
        get_health_providers,
        get_module_approval_gates,
        get_review_adapters,
    )

    owners = _owner_of_types()
    reviews = get_review_adapters()
    gates = get_module_approval_gates()
    health = get_health_providers()
    baseline_checks = get_baseline_check_providers()
    rows = []
    for key, module in _modules().items():
        types = set(module.artefact_types)
        lifecycle_types = sorted(module.lifecycles)
        rows.append(
            (
                key,
                ", ".join(lifecycle_types),
                ", ".join(t for t in reviews if owners.get(t) == key) or "-",
                ", ".join(t for t in gates if t in types) or "-",
                sum(1 for k, _p in health if k == key),
                sum(1 for k, _p in baseline_checks if k == key),
                ", ".join(module.baseline_snapshots) or "-",
                len(module.profile_contributors),
                len(module.record_subtypes) if hasattr(module, "record_subtypes") else 0,
            )
        )
    return _table(
        (
            "Module",
            "Lifecycles",
            "Review adapters",
            "Approval gates",
            "Health providers",
            "Baseline checks",
            "Baseline snapshots",
            "Profile contributors",
            "Sub-type sources",
        ),
        rows,
    )


def bundle_and_seed_matrix() -> str:
    """Bundle, seed and performance-tooling coverage of each module."""
    rows = []
    for key, module in _modules().items():
        hooks = module.seed_hooks
        rows.append(
            (
                key,
                "hooks" if module.project_bundle_hooks else f"none ({module.no_project_bundle})",
                "hooks" if module.org_bundle_hooks else f"none ({module.no_org_bundle})",
                ", ".join(sorted({h.target for h in hooks})) or f"none ({module.no_seed})",
                len(module.scaling_probes),
                len(module.perf_generators),
                len(module.markdown_fields),
                len(module.plain_text_fields),
            )
        )
    return _table(
        (
            "Module",
            "Project bundle",
            "Organisation bundle",
            "Seed targets",
            "Scaling probes",
            "Perf generators",
            "Markdown fields",
            "Plain-text fields",
        ),
        rows,
    )


def mcp_matrix() -> str:
    """MCP tools of each module by verb and by whether the tool writes."""
    from app.modules.registry import build_mcp_tool_manifest

    manifest = build_mcp_tool_manifest()
    rows = []
    for key in _modules():
        tools = [t for t in manifest if t.name.startswith(f"{key}_")]
        counts = {v: 0 for v in VERBS}
        other = 0
        for tool in tools:
            verb = tool.name[len(key) + 1 :].split("_")[0]
            if verb in counts:
                counts[verb] += 1
            else:
                other += 1
        rows.append(
            (
                key,
                len(tools),
                sum(1 for t in tools if t.mutates),
                counts["list"],
                counts["get"],
                counts["create"],
                counts["update"],
                counts["delete"] + counts["archive"],
                other,
                "yes" if _modules()[key].mcp_guidance.strip() else "no",
            )
        )
    return _table(("Module", "Tools", "Write tools", "list", "get", "create", "update", "delete / archive", "Other verbs", "Guidance"), rows)


def frontend_matrix() -> str:
    """How many non-story source files of each module use each shared interface piece."""
    modules = list(_modules())
    rows = []
    cache: dict[str, str] = {}
    for key in modules:
        for path in _source_files(FRONTEND_MODULES / key, (".ts", ".tsx")):
            cache[str(path)] = path.read_text(errors="ignore")
    for label, needle in SHARED_COMPONENTS:
        counts = []
        for key in modules:
            directory = str(FRONTEND_MODULES / key) + "/"
            counts.append(sum(1 for p, text in cache.items() if p.startswith(directory) and needle in text))
        rows.append((label, *counts))
    return _table(("Shared piece (files using it)", *modules), rows)


def coverage_matrix() -> str:
    """Tests, stories, specifications and documentation of each module."""
    doc_dirs = {
        "compliance": "compliance-module",
        "decisions": "decision-management-module",
        "context_strategy": "context-strategy-module",
        "stakeholders": "stakeholders-personas-module",
        "risk_management": "risk-management-module",
        "product_feedback": "product-feedback-module",
        "architecture": "system-architecture-module",
        "traceability": "traceability-governance-module",
        "workflow_capture": "workflow-capture-module",
    }
    rows = []
    for key in _modules():
        backend_dir = BACKEND / "app" / "modules" / key
        frontend_dir = FRONTEND_MODULES / key
        doc_dir = DOCS_MODULES / doc_dirs.get(key, key)
        doc_pages = sorted(p.name for p in doc_dir.glob("*.md")) if doc_dir.exists() else []
        doc_text = "\n".join(p.read_text(errors="ignore") for p in doc_dir.glob("*.md")) if doc_dir.exists() else ""
        rows.append(
            (
                key,
                _count_files(backend_dir / "tests", "test_*.py"),
                _count_files(frontend_dir, "*.stories.tsx"),
                _count_files(PLAYWRIGHT_MODULES / key, "*.spec.ts"),
                len(doc_pages),
                len(set(re.findall(r"img/screenshots/[^)\s\"']+", doc_text))),
                doc_text.count("```mermaid"),
                "yes" if "known-limitations.md" in doc_pages else "no",
                "yes" if any("mcp" in p for p in doc_pages) else "no",
                "yes" if any("report" in p for p in doc_pages) else "no",
            )
        )
    return _table(
        (
            "Module",
            "Backend tests",
            "Stories",
            "Browser specs",
            "Docs pages",
            "Docs screenshots",
            "Docs diagrams",
            "Known limitations page",
            "MCP page",
            "Reports page",
        ),
        rows,
    )


def render() -> str:
    """The generated matrices as the text placed between the report's markers."""
    sections = (
        ("Modules", "Registered modules and how each presents and configures itself.", module_matrix),
        ("Navigation and settings", "Rail entries, configuration sections and sub-components as the backend declares them.", navigation_matrix),
        ("Administration sections", "Sections each module registers on the frontend, with the settings group they share.", frontend_sections_matrix),
        (
            "Record types",
            "Identity and shared-service coverage of every registered record type (a dash means neither a provider nor a reason is declared).",
            type_matrix,
        ),
        (
            "Lifecycle vocabulary",
            "The states of every governed record type. States outside the forward path are branch or end states.",
            lifecycle_matrix,
        ),
        ("Types with no lifecycle", "The reason each type gives for having no status path.", lifecycle_reasons),
        ("Governance mechanisms", "Which mechanisms of the governance engine each module uses.", governance_matrix),
        (
            "Vocabularies",
            "Definition tables each module owns and who owns a row (an organisation-owned vocabulary reaches projects as hideable defaults).",
            vocabulary_matrix,
        ),
        (
            "Own tables for shared concerns",
            "Tables a module keeps for comments, attachments, versions and archiving, counted from its models.",
            storage_matrix,
        ),
        ("Roles", "Every module role.", roles_matrix),
        ("MCP tools", "Tools of each module by verb.", mcp_matrix),
        (
            "Bundles, seeds and profiling",
            "Registrations a module makes to travel in a bundle, seed demonstration data and be profiled.",
            bundle_and_seed_matrix,
        ),
        ("Shared interface pieces", "Non-story source files of each module that use a shared piece of the interface.", frontend_matrix),
        ("Tests and documentation", "Tests, stories, browser specifications and documentation pages of each module.", coverage_matrix),
    )
    parts = [BEGIN, ""]
    for title, intro, build in sections:
        parts.extend([f"### {title}", "", intro, "", build(), ""])
    parts.append(END)
    return "\n".join(parts)


def merged(current: str, generated: str) -> str:
    """Replaces the generated region of the report text.

    Args:
        current: The report as it is on disk.
        generated: The text from `render`, including both markers.

    Returns:
        The report with the region between the markers replaced.

    Raises:
        RuntimeError: When the report has no pair of markers.
    """
    start = current.find(BEGIN)
    end = current.find(END)
    if start < 0 or end < start:
        raise RuntimeError(f"{REPORT} has no generated region; add the BEGIN and END marker lines")
    return current[:start] + generated + current[end + len(END) :]


def main(argv: list[str]) -> int:
    """CLI entry point: rewrites the generated region, or with `--check` verifies it.

    Args:
        argv: Command-line arguments after the program name.

    Returns:
        Process exit code (1 when `--check` finds stale matrices).
    """
    current = REPORT.read_text()
    updated = merged(current, render())
    if "--check" in argv:
        if updated != current:
            print(f"{REPORT} has stale matrices; run: python scripts/generate_consistency_report.py")
            return 1
        return 0
    REPORT.write_text(updated)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
