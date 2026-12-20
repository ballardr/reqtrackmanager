"""
Module: toolsets

Toolsets: the groups of MCP tools a connection can ask for, so a session loads only the tool definitions it needs.

Responsibilities:
- `CORE_TOOLSETS` and `HAND_WRITTEN_TOOLSETS`: the core toolsets and the toolset of each tool written in `server.py`.
  A declared core tool names its toolset in the backend (`McpToolDefinition.toolset`); a module tool belongs to the
  toolset named by its module key.
- `resolve_selection`, `is_visible`: validating a requested selection, and deciding which tools it shows.
- `ModuleStateCache`: the short-lived cache of the modules on for a default scope.
The middleware that applies them to a connection is in `toolset_filter.py`.

Design decisions:
- Visibility only: the backend's authorisation is unchanged, so a hidden tool is never a protection, only a smaller list.
- The selection is read from each request and held in no shared state, so concurrent sessions cannot affect each other;
  the one shared cache holds module state per default scope and caller.
- A toolset marked `always` (the lookups every task needs) is included in every selection. A name that is not a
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
    """

    key: str
    description: str
    always: bool = False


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
    )
}

_HAND_WRITTEN_BY_TOOLSET: dict[str, tuple[str, ...]] = {
    "projects": ("list_organizations", "list_projects", "get_project"),
    "access": ("list_permissions", "list_custom_roles", "get_custom_role"),
    "stages": ("list_stages",),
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
        "search_records", "get_record_by_code", "copy_record", "get_record_end_state", "withdraw_record", "archive_record",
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


class UnknownToolsetError(ValueError):
    """The request named a toolset that does not exist."""


def resolve_selection(raw: str | None, module_toolsets: Collection[str] | None) -> frozenset[str] | None:
    """Parses and validates a requested selection.

    Args:
        raw: The comma-separated names; case and surrounding space are ignored.
        module_toolsets: The module toolsets the server has published, or `None` when it has not loaded them yet (a name
            that is not a core toolset is then accepted unchecked, since it cannot be judged).

    Returns:
        `None` for every toolset (nothing requested, or `all`); otherwise the requested names.

    Raises:
        UnknownToolsetError: A name is not a toolset or is not a valid name, or more than `MAX_SELECTED_TOOLSETS` are named.
    """
    if raw is None:
        return None
    names = {part.strip().lower() for part in raw.split(",") if part.strip()}
    if not names or ALL_TOOLSETS in names:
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
    return frozenset(names)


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
        `True` when the tool is in a selected toolset, an `always` toolset or no selection was made, and its module (if
        any) is not off for the default scope.
    """
    if toolset is None:
        return selection is None
    core = CORE_TOOLSETS.get(toolset)
    if core is None and enabled_modules is not None and toolset not in enabled_modules:
        return False
    if selection is None:
        return True
    return toolset in selection or (core is not None and core.always)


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
