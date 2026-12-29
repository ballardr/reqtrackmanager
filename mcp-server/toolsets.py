"""
Module: toolsets

Toolsets: the groups of MCP tools a connection can ask for, so a session loads only the tool definitions it needs.

Responsibilities:
- `CORE_TOOLSETS` and `HAND_WRITTEN_TOOLSETS`: the core toolsets and the toolset of each tool written in `server.py`.
  A declared core tool names its toolset in the backend (`McpToolDefinition.toolset`); a module tool belongs to the
  toolset named by its module key.
- `PRESETS`, `PRESET_TOOL_CAP`: named sets of toolsets for a common job, each within the tool cap of the clients that
  limit the tool count; `check_cap` explains a selection that exceeds a cap the client declared.
- `resolve_selection`, `is_visible`: validating a requested selection, and deciding which tools it shows.
- `ModuleStateCache`: the short-lived cache of the modules on for a default scope.
The middleware that applies them to a connection is in `toolset_filter.py`.

Design decisions:
- Visibility only: the backend's authorisation is unchanged, so a hidden tool is never a protection, only a smaller list.
- The selection is read from each request and held in no shared state, so concurrent sessions cannot affect each other;
  the one shared cache holds module state per default scope and caller.
- A toolset marked `always` (the lookups every task needs) is included in every selection; one marked `with_modules` (the
  generic record tools) is included when a selection names a module, so a module's records stay reachable once its typed
  tools are retired, while a selection of core toolsets alone stays as small as before. A name that is not a
  toolset is an error, never ignored, so a misspelling cannot silently hide tools.
- No default selection: with no header and no option every tool the caller may use is listed.
- This module has no dependency beyond the standard library, so the backend's tests read `CORE_TOOLSETS` from this file.

External dependencies: none.
"""

from __future__ import annotations

import re
import time
from collections.abc import Collection
from dataclasses import dataclass

ALL_TOOLSETS = "all"
#: The most tools a preset lists, the cap of the strictest common client (VS Code and Copilot stop at 128). Every preset
#: is measured against it by `backend/tests/test_mcp_presets.py`, counting its toolsets plus the always-on ones.
PRESET_TOOL_CAP = 128
_KEY_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,39}")
MAX_SELECTED_TOOLSETS = 64
MODULE_STATE_TTL_SECONDS = 60.0
MODULE_STATE_MAX_ENTRIES = 256


@dataclass(frozen=True)
class Toolset:
    """One core toolset.

    Attributes:
        key: The name used in the header and the query option.
        description: What the toolset holds, for the documentation and the error that lists the available toolsets.
        always: Whether every selection includes it.
        with_modules: Whether a selection that names a module toolset includes it (the tools a module's records are
            reached through); a selection of core toolsets alone does not.
    """

    key: str
    description: str
    always: bool = False
    with_modules: bool = False


CORE_TOOLSETS: dict[str, Toolset] = {
    toolset.key: toolset
    for toolset in (
        Toolset(
            "projects",
            "Finding the organisation, project, caller and people a task needs, and reading how a project is configured. "
            "Always included.",
            always=True,
        ),
        Toolset(
            "requirements",
            "Requirements and their components, categories, types, tags, links, external references, comments and history; "
            "record search; reviews due; notifications; organisation resources.",
        ),
        Toolset("changes", "Change requests with their comments, tasks and votes."),
        Toolset("reports", "Report layouts, report packs, report snippets, and running and exporting reports."),
        Toolset("stages", "Project stages, their workflows and statuses, component statuses and the status schedule."),
        Toolset("actions", "Actions (tasks such as a review or a test), their types, and their links to requirements."),
        Toolset("access", "Permissions and custom roles."),
        Toolset(
            "records",
            "Records of every module through one set of tools that take the record type: listing the types, reading, "
            "creating, editing and moving a record, and its comments. Included whenever a module toolset is selected.",
            with_modules=True,
        ),
        Toolset(
            "record_parts",
            "The child records of any record (a workflow's lanes, an engagement's participants, a risk's reviews) through "
            "one set of tools that take the record type and the part. Included whenever a module toolset is selected.",
            with_modules=True,
        ),
        Toolset(
            "module_settings",
            "A module's settings and policies, and its vocabularies (lists of named entries such as action types or "
            "governance profiles), through two small sets of tools that take the key. Included whenever a module toolset "
            "is selected.",
            with_modules=True,
        ),
        Toolset(
            "module_reports",
            "The reports of every module through `list_reports` and `run_report`. Included whenever a module toolset is "
            "selected.",
            with_modules=True,
        ),
    )
}

@dataclass(frozen=True)
class Preset:
    """A named set of toolsets for one kind of work.

    Attributes:
        key: The name used in the `X-Reqtrack-Preset` header and the `preset` query option. A preset is chosen
            separately from toolsets, so its name may equal a toolset's (`requirements`).
        description: What the preset is for, for the documentation and the error that lists the presets.
        toolsets: The toolsets it selects (core keys and module keys); the always-on toolsets come with every selection.
    """

    key: str
    description: str
    toolsets: tuple[str, ...]


PRESETS: dict[str, Preset] = {
    preset.key: preset
    for preset in (
        Preset(
            "requirements", "Requirements, change requests, stages and actions.",
            ("requirements", "changes", "stages", "actions"),
        ),
        Preset("reporting", "Reading requirements and running or editing reports.", ("requirements", "reports")),
        Preset(
            "governance", "Traceability rules, matrices, profiles and baselines, with decisions and access.",
            ("traceability", "decisions", "access"),
        ),
        Preset("compliance", "Standards, assessments, evidence and compliance reviews.", ("compliance",)),
        Preset(
            "strategy", "Strategies, pain points, guiding principles, open questions and decisions.",
            ("context_strategy", "decisions"),
        ),
        Preset("risk", "Risks with their treatments and reviews, and the decisions about them.", ("risk_management", "decisions")),
        Preset("stakeholders", "Stakeholders, personas, needs, engagements and research findings.", ("stakeholders",)),
        Preset(
            "feedback", "Enhancement requests and their demand, with the requirements they become.",
            ("product_feedback", "requirements"),
        ),
        Preset(
            "architecture", "Architecture elements, connections, diagrams and state machines.", ("architecture",),
        ),
        Preset("workflows", "Workflow capture: workflows, lanes, stages and steps.", ("workflow_capture",)),
    )
}

_HAND_WRITTEN_BY_TOOLSET: dict[str, tuple[str, ...]] = {
    "projects": ("list_organizations", "list_projects", "get_project", "find_tools"),
    "access": ("list_permissions", "list_custom_roles", "get_custom_role"),
    "stages": ("list_stages",),
    "records": (
        "list_record_types", "describe_record_type", "list_records", "get_record", "create_record", "update_record",
        "transition_record", "list_record_comments", "add_record_comment",
    ),
    "record_parts": (
        "list_record_parts", "get_record_part", "create_record_part", "update_record_part", "delete_record_part",
    ),
    "module_settings": (
        "list_settings", "get_setting", "update_setting", "list_vocabularies", "list_vocabulary_entries",
        "create_vocabulary_entry", "update_vocabulary_entry", "delete_vocabulary_entry",
    ),
    "module_reports": ("list_reports", "run_report"),
    "changes": (
        "list_change_requests", "get_change_request", "preview_change_request_links", "list_change_request_votes",
        "list_change_request_tasks", "list_change_request_comments", "decide_change_request",
    ),
    "requirements": (
        "list_requirements", "get_requirement", "get_requirement_history", "list_requirement_comments",
        "create_requirement", "update_requirement", "approve_requirement", "complete_requirement",
        "make_requirement_alias_independent", "promote_requirement_alias", "remove_requirement_alias",
        "list_requirement_types", "list_components", "create_component", "update_component", "move_component",
        "delete_component", "list_categories", "create_category", "update_category", "move_category",
        "move_category_to_component", "delete_category", "list_tags", "get_artefact_tags", "add_artefact_tag",
        "remove_artefact_tag", "set_artefact_tags", "find_artefacts_by_tag", "list_external_systems",
        "list_organization_external_systems", "get_artefact_external_references", "find_artefacts_by_external_reference",
        "add_artefact_external_reference", "update_artefact_external_reference", "remove_artefact_external_reference",
        "get_artefact_link_graph", "list_artefact_link_types", "search_artefact_link_candidates",
        "list_artefact_link_browse", "list_link_candidate_projects", "create_artefact_link", "delete_artefact_link",
        "confirm_artefact_link", "replace_artefact_link", "request_artefact_link_change",
        "search_records", "get_record_by_code", "copy_record", "get_record_end_state",
        "list_lifecycle_parts", "withdraw_record", "abandon_record", "archive_record",
        "reinstate_record", "restart_record", "reopen_record", "list_notifications", "list_my_reviews_due", "list_project_reviews_due",
    ),
    "reports": (
        "get_record_list_report", "list_report_layouts", "get_report_layout", "create_report_layout",
        "update_report_layout", "delete_report_layout", "save_report_layout_version", "run_custom_report",
        "get_report_layout_variables", "export_report_file", "import_report_file", "duplicate_report", "copy_reports",
        "list_report_widgets", "list_report_packs", "get_report_pack_form", "preview_report_pack", "run_report_pack",
        "get_report_run", "parse_report_layout_text", "format_report_layout_text", "list_report_snippets",
        "apply_report_snippet", "check_report_snippet", "list_saved_report_snippets", "get_saved_report_snippet",
        "save_report_snippet", "update_saved_report_snippet", "delete_saved_report_snippet",
        "copy_saved_report_snippet", "set_saved_report_snippet_visibility",
    ),
}

#: The toolset of each tool written in `server.py`; a test fails for a registered tool with none.
HAND_WRITTEN_TOOLSETS: dict[str, str] = {
    name: toolset for toolset, names in _HAND_WRITTEN_BY_TOOLSET.items() for name in names
}


#: The tools written in `server.py` that are the generic family tools: each serves every record type, part, setting,
#: vocabulary or report that a module declares, so a module needs no tool of its own for them.
GENERIC_TOOLS: frozenset[str] = frozenset(
    name
    for toolset in ("records", "record_parts", "module_settings", "module_reports")
    for name in _HAND_WRITTEN_BY_TOOLSET[toolset]
) | {"find_tools"}

#: `{reason: tool names}` for the tools written in `server.py` that stay typed. A tool is typed only for a stated reason;
#: a test fails for a hand-written tool that is neither generic nor listed here.
HAND_WRITTEN_KEPT_TYPED: dict[str, tuple[str, ...]] = {
    "A lookup every task starts with (the organisation, the project, the caller): always listed so no task needs a "
    "family first.": ("list_organizations", "list_projects", "get_project"),
    "Read-only reference data of the access-control model (the permission vocabulary, custom roles).": (
        "list_permissions", "list_custom_roles", "get_custom_role",
    ),
    "A stage list, the read that the create and edit of a requirement's target stage names.": ("list_stages",),
    "Change requests: each tool shapes its request (votes, tasks, proposed links, a decision) with the change request's own "
    "approval workflow, and is hand-written, not a declared route.": (
        "list_change_requests", "get_change_request", "preview_change_request_links", "list_change_request_votes",
        "list_change_request_tasks", "list_change_request_comments", "decide_change_request",
    ),
    "Requirements: hand-written tools that check principals, resolve defaults and handle aliases before the route, with a "
    "workflow of their own (approve, complete, aliases, history).": (
        "list_requirements", "get_requirement", "get_requirement_history", "list_requirement_comments",
        "create_requirement", "update_requirement", "approve_requirement", "complete_requirement",
        "make_requirement_alias_independent", "promote_requirement_alias", "remove_requirement_alias",
        "list_requirement_types",
    ),
    "The project's component and category structure: hand-written tools with their own placement and move rules.": (
        "list_components", "create_component", "update_component", "move_component", "delete_component",
        "list_categories", "create_category", "update_category", "move_category", "move_category_to_component",
        "delete_category",
    ),
    "A verb that already serves every record type, naming the type as an argument (tags, outside references, links, "
    "search, copy and the end states).": (
        "list_tags", "get_artefact_tags", "add_artefact_tag", "remove_artefact_tag", "set_artefact_tags",
        "find_artefacts_by_tag", "list_external_systems", "list_organization_external_systems",
        "get_artefact_external_references", "find_artefacts_by_external_reference", "add_artefact_external_reference",
        "update_artefact_external_reference", "remove_artefact_external_reference", "get_artefact_link_graph",
        "list_artefact_link_types", "search_artefact_link_candidates", "list_artefact_link_browse",
        "list_link_candidate_projects", "create_artefact_link", "delete_artefact_link", "confirm_artefact_link",
        "replace_artefact_link", "request_artefact_link_change", "search_records",
        "get_record_by_code", "copy_record", "get_record_end_state", "list_lifecycle_parts", "withdraw_record", "abandon_record", "archive_record",
        "reinstate_record", "restart_record", "reopen_record",
    ),
    "The caller's own feeds across projects (notifications, reviews that are due).": (
        "list_notifications", "list_my_reviews_due", "list_project_reviews_due",
    ),
    "The report designer: layouts, packs and snippets are documents with their own tree, versions, variables and text "
    "form, and the record list report and custom report runs take the designer's own parameters.": (
        "get_record_list_report", "list_report_layouts", "get_report_layout", "create_report_layout",
        "update_report_layout", "delete_report_layout", "save_report_layout_version", "run_custom_report",
        "get_report_layout_variables", "export_report_file", "import_report_file", "duplicate_report", "copy_reports",
        "list_report_widgets", "list_report_packs", "get_report_pack_form", "preview_report_pack", "run_report_pack",
        "get_report_run", "parse_report_layout_text", "format_report_layout_text", "list_report_snippets",
        "apply_report_snippet", "check_report_snippet", "list_saved_report_snippets", "get_saved_report_snippet",
        "save_report_snippet", "update_saved_report_snippet", "delete_saved_report_snippet",
        "copy_saved_report_snippet", "set_saved_report_snippet_visibility",
    ),
}


class UnknownToolsetError(ValueError):
    """The request named a toolset that does not exist."""


def resolve_selection(
    raw: str | None, module_toolsets: Collection[str] | None, preset: str | None = None,
) -> frozenset[str] | None:
    """Parses and validates a requested selection.

    Args:
        raw: The comma-separated names; case and surrounding space are ignored.
        module_toolsets: The module toolsets the server has published, or `None` when it has not loaded them yet (a name
            that is not a core toolset is then accepted unchecked, since it cannot be judged).
        preset: The name of a preset, whose toolsets are added to `raw`; case and surrounding space are ignored.

    Returns:
        `None` for every toolset (nothing requested, or `all`); otherwise the requested names.

    Raises:
        UnknownToolsetError: A name is not a toolset or is not a valid name, more than `MAX_SELECTED_TOOLSETS` are named,
            or the preset does not exist.
    """
    preset_toolsets: frozenset[str] = frozenset()
    if preset is not None and preset.strip():
        found = PRESETS.get(preset.strip().lower())
        if found is None:
            raise UnknownToolsetError(
                f"Unknown preset {preset.strip()[:40]!r}; the available presets are: {', '.join(sorted(PRESETS))}."
            )
        preset_toolsets = frozenset(found.toolsets)
    if raw is None and not preset_toolsets:
        return None
    names = {part.strip().lower() for part in (raw or "").split(",") if part.strip()}
    if ALL_TOOLSETS in names or (raw is not None and not names and not preset_toolsets):
        return None
    if len(names) > MAX_SELECTED_TOOLSETS:
        raise UnknownToolsetError(f"At most {MAX_SELECTED_TOOLSETS} toolsets can be named.")
    unknown = sorted(
        name for name in names
        if not _KEY_PATTERN.fullmatch(name)
        or (name not in CORE_TOOLSETS and module_toolsets is not None and name not in module_toolsets)
    )
    if unknown:
        available = sorted({ALL_TOOLSETS, *CORE_TOOLSETS, *(module_toolsets or ())})
        raise UnknownToolsetError(
            f"Unknown toolset(s) {', '.join(repr(name[:40]) for name in unknown)}; the available toolsets are: {', '.join(available)}."
        )
    return frozenset(names) | preset_toolsets


def check_cap(count: int, cap: int | None) -> str | None:
    """Says why a tool list is too long for the cap the client declared.

    Args:
        count: The number of tools the connection would list.
        cap: The most tools the client accepts, or `None` when it declared none.

    Returns:
        A message naming the cap and the ways to shorten the list, or `None` when the list fits.
    """
    if cap is None or count <= cap:
        return None
    presets = ", ".join(sorted(PRESETS))
    return (
        f"This connection would list {count} tools, more than the {cap} the client accepts. Choose the tools it needs: "
        f"set the `X-Reqtrack-Preset` header (or the `preset` option on the address, for example `/mcp?preset=governance`) "
        f"to one of {presets}, and add toolsets with `X-Reqtrack-Toolsets` (or `toolsets`). Each preset lists at most "
        f"{PRESET_TOOL_CAP} tools."
    )


def is_visible(
    toolset: str | None, selection: frozenset[str] | None, enabled_modules: Collection[str] | None,
) -> bool:
    """Whether a tool is listed and callable for a connection.

    Args:
        toolset: The tool's toolset, or `None` when it has none (such a tool is listed only when nothing is selected).
        selection: The requested toolsets, `None` for all.
        enabled_modules: The module keys on for the connection's default scope, `None` when there is no default scope or
            it could not be read (no module is then hidden for being off).

    Returns:
        `True` when the tool is in a selected toolset, an `always` toolset, a `with_modules` toolset while a module is
        selected, or no selection was made, and its module (if any) is not off for the default scope.
    """
    if toolset is None:
        return selection is None
    core = CORE_TOOLSETS.get(toolset)
    if core is None and enabled_modules is not None and toolset not in enabled_modules:
        return False
    if selection is None:
        return True
    if toolset in selection:
        return True
    if core is None:
        return False
    return core.always or (core.with_modules and any(name not in CORE_TOOLSETS for name in selection))


class ModuleStateCache:
    """A short-lived cache of the modules on for a default scope, per caller.

    The key holds a digest of the caller's credentials, never the credentials, so one caller's read is never served to
    another. Entries expire after `MODULE_STATE_TTL_SECONDS`; a failed read is not cached.
    """

    def __init__(self) -> None:
        """Creates an empty cache."""
        self._entries: dict[tuple[str, str, str], tuple[float, frozenset[str]]] = {}

    def get(self, key: tuple[str, str, str]) -> frozenset[str] | None:
        """Returns the cached modules for `key`, or `None` when absent or expired."""
        entry = self._entries.get(key)
        if entry is None or time.monotonic() - entry[0] > MODULE_STATE_TTL_SECONDS:
            return None
        return entry[1]

    def put(self, key: tuple[str, str, str], value: frozenset[str]) -> None:
        """Stores `value`, dropping expired entries (and the oldest when still full) to bound the cache."""
        now = time.monotonic()
        self._entries = {k: v for k, v in self._entries.items() if now - v[0] <= MODULE_STATE_TTL_SECONDS}
        if len(self._entries) >= MODULE_STATE_MAX_ENTRIES:
            del self._entries[min(self._entries, key=lambda k: self._entries[k][0])]
        self._entries[key] = (now, value)
