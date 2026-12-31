"""
Module: perf.lib.catalog

The scenario catalogue: which scenarios exist, how long and how widely each runs in quick and full mode, and which
data volumes they apply to.

Responsibilities:
- Name every scenario the load generator defines (`perf/loadgen/scenarios.py::SCENARIOS` has the same names; a test
  keeps the two in step) with its kind, user levels, durations and limits.
- Choose the scenarios and parameters for a mode (`quick` or `full`) at a dataset tier.

Design decisions:
- The runner never imports Locust; this file is the host side's whole knowledge of the scenarios.
- Quick mode is T0 and T1, one repeat, no soak, for a fast check that a change moved nothing. Full mode runs every
  tier with repeats and the soak: the published figures.
- Heavy scenarios (reports, bundles, imports, attachments, unpaged lists at large tiers, soak) are opt-in on a
  shared host (`--allow-heavy`), where they can hurt production.
- A slow closed-loop scenario runs until `min_requests` complete (bounded by `max_seconds`), so it still yields samples.

Dependencies: standard library only (Python 3.9+).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

TIER_ORDER = ("T0", "T1", "T2", "T3", "T4")
QUICK_TIERS = ("T0", "T1")
CAPACITY_REQUESTS_PER_SECOND = 1.0
"""Requests per second one simulated connection makes in the `capacity` scenario (`perf/loadgen/scenarios.py::Capacity`
paces itself the same). A real person makes one every 5-10 seconds, so N connections stand for 5-10 times N active people."""
CAPACITY_USERS_QUICK = (16, 64)
CAPACITY_USERS_FULL = (16, 32, 64, 128, 256)
CAPACITY_TIER = "T2"
CAPACITY_MAX_FAILURE_RATE = 0.05
"""The capacity steps stop once more than this share of requests fail: the stack is past what it can serve."""
CAPACITY_MIN_DELIVERED = 0.5
"""...or once it delivers less than this share of the offered request rate."""
IMPORT_ROW_LIMIT = 5000
"""The CSV import endpoint refuses more rows than this (HTTP 413), so a larger project is not a valid import test."""


@dataclass(frozen=True)
class ScenarioSpec:
    """One scenario's parameters.

    Attributes:
        name: Scenario name (a key of the load generator's `SCENARIOS`).
        kind: `read`, `write`, `heavy`, `soak` or `capacity`.
        description: What it exercises, for the plan output.
        users_quick / users_full: Simulated-user levels run in each mode.
        measure_seconds: Measured period (after warm-up) in quick and full mode.
        min_requests: Keep going until this many requests finished (heavy, slow scenarios).
        max_seconds: Longest the scenario may run in total, whatever `min_requests` says.
        heavy: Opt-in on a shared host.
        needs_nested: Only meaningful with a nested breadth profile.
        needs_policy: Only meaningful with a governance policy in force (`--policy`).
        needs_tenants: Only meaningful with a breadth profile of two organisations or more.
        max_requirements: Skipped above this many requirements in the project.
        tiers: Run only at these tiers (None for every tier).
        repeats: Fixed number of repeats whatever the mode says (None for the mode's).
    """

    name: str
    kind: str
    description: str
    users_quick: tuple = (4,)
    users_full: tuple = (1, 4, 16)
    measure_seconds: tuple = (20, 60)
    min_requests: int = 0
    max_seconds: int = 900
    heavy: bool = False
    needs_nested: bool = False
    needs_policy: bool = False
    needs_tenants: bool = False
    max_requirements: Optional[int] = None
    tiers: Optional[tuple] = None
    repeats: Optional[int] = None


CATALOG: dict = {
    spec.name: spec
    for spec in (
        ScenarioSpec("browse", "read", "projects, a page of requirements, a record, its links, comments, activity, the dashboard"),
        ScenarioSpec("list_unpaged", "read", "the default requirement list, which returns every requirement", users_quick=(1,), users_full=(1, 4), measure_seconds=(30, 90), min_requests=3),
        ScenarioSpec("list_filtered", "read", "status, tag and text filters with sorting, one page"),
        ScenarioSpec("search", "read", "global search within a project and across projects", users_quick=(2,), users_full=(1, 4, 8)),
        ScenarioSpec("links", "read", "link graph and links of a hub record, link candidates"),
        ScenarioSpec("edit", "write", "create, edit (new version + audit), comment and add an action", users_quick=(2,), users_full=(1, 4, 8)),
        ScenarioSpec("write_steps", "write", "records through their write steps: a decision created, tagged, proposed for review and approved; a requirement created, edited, tagged, approved and completed; a change request created, submitted and decided", users_quick=(1,), users_full=(1, 4), measure_seconds=(30, 60)),
        ScenarioSpec("export_csv", "heavy", "the list as a CSV", users_quick=(1,), users_full=(1,), min_requests=3, heavy=True),
        ScenarioSpec("import_preview", "heavy", "preview of a CSV import of the project's own export", users_quick=(1,), users_full=(1,), min_requests=2, heavy=True, max_requirements=IMPORT_ROW_LIMIT),
        ScenarioSpec("report_pdf", "heavy", "a PDF report of the project (peak memory)", users_quick=(1,), users_full=(1,), min_requests=2, heavy=True),
        ScenarioSpec("report_docx", "heavy", "a Word report of the project (peak memory)", users_quick=(1,), users_full=(1,), min_requests=2, heavy=True),
        ScenarioSpec("bundle_export", "heavy", "the full project export bundle", users_quick=(1,), users_full=(1,), min_requests=3, heavy=True),
        ScenarioSpec("bundle_import", "heavy", "importing a project bundle into a new project", users_quick=(1,), users_full=(1,), min_requests=2, heavy=True),
        ScenarioSpec("attachment", "heavy", "uploading a 256 KB file to a requirement", users_quick=(2,), users_full=(1, 4), heavy=True),
        ScenarioSpec("lists_by_type", "read", "every other record type's list, a record and its comments", users_quick=(2,), users_full=(1, 4, 8)),
        ScenarioSpec("links_mixed", "write", "the link graph at depth 1-3 from hubs of every type, link candidates, browse and activity, and creating and removing a link", users_quick=(2,), users_full=(1, 4, 8)),
        ScenarioSpec("search_all_types", "read", "global search across every record type: all, one and three types, and every project", users_quick=(2,), users_full=(1, 4, 8)),
        ScenarioSpec("export_by_type", "heavy", "each other record type's list as a CSV", users_quick=(1,), users_full=(1,), min_requests=3, heavy=True),
        ScenarioSpec("import_preview_by_type", "heavy", "preview of a CSV import of each other importable type's own export", users_quick=(1,), users_full=(1,), min_requests=2, heavy=True, max_requirements=IMPORT_ROW_LIMIT),
        ScenarioSpec("org_bundle_export", "heavy", "the whole organisation's export bundle (every project, with the links)", users_quick=(1,), users_full=(1,), min_requests=1, max_seconds=1800, heavy=True),
        ScenarioSpec("governance_health", "read", "a project's governance health computed on demand, and its settings", users_quick=(2,), users_full=(1, 4)),
        ScenarioSpec("traceability_status", "read", "a list page's traceability statuses and link columns, a record's results, the orphan filter and a whole type's status", users_quick=(2,), users_full=(1, 4)),
        ScenarioSpec("traceability_matrix", "read", "matrix views at depth and across types, a grid and the coverage view", users_quick=(1,), users_full=(1, 4), min_requests=10),
        ScenarioSpec("traceability_matrix_export", "heavy", "matrix files, which enumerate every row", users_quick=(1,), users_full=(1,), min_requests=3, heavy=True),
        ScenarioSpec("traceability_changes", "write", "link then status, an exception request and a checked approval", users_quick=(2,), users_full=(1, 4)),
        ScenarioSpec("traceability_baseline", "heavy", "baseline check previews and refused manual and stage baselines", users_quick=(1,), users_full=(1,), min_requests=4, heavy=True),
        ScenarioSpec("governance_health_checks", "read", "on-demand governance health with every baseline check enabled", users_quick=(1,), users_full=(1, 4), min_requests=3),
        ScenarioSpec("governance_health_snapshot", "read", "reading and recomputing a stored governance health snapshot", users_quick=(2,), users_full=(1, 4)),
        ScenarioSpec("traceability_cross_project", "read", "a parent's traceability over its descendants", users_quick=(1,), users_full=(1, 4), min_requests=8, needs_nested=True),
        ScenarioSpec("policy_moves", "write", "changes of status a governance rule checks: an Architecture decision approved once it names a requirement and an engagement, one refused, and an open question completed by a decision", users_quick=(1,), users_full=(1, 4), measure_seconds=(30, 60)),
        ScenarioSpec("policy_reads", "read", "the rules in force and the editor's options (the policy diagram), the governance overview, and each governed type's page statuses, link columns and record results", users_quick=(2,), users_full=(1, 4)),
        ScenarioSpec("policy_files", "heavy", "a whole policy exported as a file, previewed unchanged, and imported as a new profile", users_quick=(1,), users_full=(1,), min_requests=12, heavy=True, needs_policy=True),
        ScenarioSpec("page_reads", "read", "the combined reads a page makes when it opens: the shell, a project's shell and a record's panels", users_quick=(2,), users_full=(1, 4, 8)),
        ScenarioSpec("tenant_alone", "write", "one organisation's people at work while the other organisation on the server is idle", users_quick=(4,), users_full=(8, 32), needs_tenants=True),
        ScenarioSpec("tenant_beside_busy", "write", "the same work with as many people of a second organisation doing the same", users_quick=(4,), users_full=(8, 32), needs_tenants=True),
        ScenarioSpec("tenant_beside_heavy", "heavy", "the same work with people of a second organisation exporting without pause", users_quick=(4,), users_full=(8,), heavy=True, needs_tenants=True),
        ScenarioSpec("project_scope", "read", "a parent's widened list and dashboard over its descendants", users_quick=(2,), users_full=(1, 4), needs_nested=True),
        ScenarioSpec(
            "capacity", "capacity", "steps the number of simulated connections up until the stack saturates or fails (one tier)",
            users_quick=CAPACITY_USERS_QUICK, users_full=CAPACITY_USERS_FULL, measure_seconds=(20, 45), heavy=True,
            tiers=(CAPACITY_TIER,), repeats=1,
        ),
        ScenarioSpec(
            "capacity_mixed", "capacity", "capacity with the other record types and the link system in the mix (one tier)",
            users_quick=CAPACITY_USERS_QUICK, users_full=CAPACITY_USERS_FULL, measure_seconds=(20, 45), heavy=True,
            tiers=(CAPACITY_TIER,), repeats=1,
        ),
        ScenarioSpec("soak", "soak", "a steady mix at a fixed rate to see whether memory keeps growing", users_quick=(4,), users_full=(4,), heavy=True),
    )
}

QUICK_SCENARIOS = ("browse", "list_unpaged", "list_filtered", "search", "links", "edit", "write_steps", "lists_by_type", "links_mixed", "search_all_types")
FULL_SCENARIOS = tuple(name for name in CATALOG if name != "soak")


def is_capacity(name: str) -> bool:
    """Whether the scenario steps simulated connections up (`capacity` and `capacity_mixed`): the runner ends the climb
    when the stack saturates, and the analysis turns the levels into a usable capacity."""
    return CATALOG[name].kind == "capacity"


def scenarios_for(mode: str, *, allow_heavy: bool, nested: bool, soak: bool, policy: bool = False, tenants: bool = False) -> list:
    """The scenario names a run executes.

    Args:
        mode: `quick` or `full`.
        allow_heavy: Whether heavy scenarios may run (always true on a dedicated host).
        nested: Whether the breadth profile nests projects (enables `project_scope`).
        soak: Whether to add the soak (full mode only).
        policy: Whether the run puts a governance policy in force.
        tenants: Whether the breadth profile has two organisations or more.

    Returns:
        Scenario names in catalogue order.
    """
    names = QUICK_SCENARIOS if mode == "quick" else FULL_SCENARIOS
    chosen = []
    for name in names:
        spec = CATALOG[name]
        if spec.heavy and not allow_heavy:
            continue
        if (spec.needs_nested and not nested) or (spec.needs_policy and not policy) or (spec.needs_tenants and not tenants):
            continue
        chosen.append(name)
    if mode == "full" and soak and allow_heavy:
        chosen.append("soak")
    if mode == "quick" and nested:
        chosen.extend(n for n in ("project_scope", "traceability_cross_project") if n not in chosen)
    return chosen


def parameters(
    name: str, mode: str, requirements_per_project: int, tier: Optional[str] = None, users: Optional[tuple] = None,
    capacity_tier: Optional[str] = None,
) -> list:
    """The runs of one scenario at one data volume.

    Args:
        name: Scenario name.
        mode: `quick` or `full`.
        requirements_per_project: Requirements in each project at this tier.
        tier: The tier (a scenario limited to some tiers is skipped at the others).
        users: Replaces the scenario's user levels (the operator's `--capacity-users`).
        capacity_tier: The one tier the `capacity` scenario runs at, replacing `CAPACITY_TIER` (the operator's `--capacity-tier`).

    Returns:
        A list of `{"users", "measure_seconds", "warmup_seconds", "min_requests", "max_seconds"}`, empty when the
        scenario does not apply at this size.
    """
    spec = CATALOG[name]
    if spec.max_requirements is not None and requirements_per_project > spec.max_requirements:
        return []
    allowed = (capacity_tier,) if is_capacity(name) and capacity_tier else spec.tiers
    if allowed is not None and tier is not None and tier not in allowed:
        return []
    index = 0 if mode == "quick" else 1
    levels = users or (spec.users_quick if mode == "quick" else spec.users_full)
    return [
        {"users": users, "measure_seconds": spec.measure_seconds[index], "warmup_seconds": 5 if mode == "quick" else 10,
         "min_requests": spec.min_requests, "max_seconds": spec.max_seconds}
        for users in levels
    ]
