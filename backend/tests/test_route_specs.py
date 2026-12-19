"""
Pins scripts/check_route_specs.py: every screen a module registers (a route, an administration section, an organisation
resource section) is opened by a browser specification.

The repository check runs against the real `module.ts` files and specifications; the matching rules run on small inputs so
each one is pinned: a static segment is never stood in for by an interpolation, optional trailing parameters, the tail
match of a prefix held outside the literal, the `route-spec:` comment and the section addresses.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_route_specs.py"


def _load_checker():
    """Imports the checker script as a module; returns None if the repository root is unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_route_specs", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    # The script declares dataclasses, which look their module up by name while the class is built.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None, reason="repository root not available")

LIST = "/projects/:projectId/modules/demo/items"
DETAIL = "/projects/:projectId/modules/demo/items/:itemId"
COMPARE = "/projects/:projectId/modules/demo/items/compare"


def _scan(*visits, annotations=()):
    """A scan whose visits are `(literal, module)` pairs, read the way the specifications are read."""
    scan = checker.Scan(annotations=list(annotations))
    for literal, module in visits:
        segments = checker.literal_segments(literal, {})
        assert segments, literal
        scan.visits.append(checker.Visit(segments, module, f"spec-{len(scan.visits)}.spec.ts"))
    return scan


def _screens(*addresses, module="demo"):
    return [checker.Screen(module, address, "module.ts:1") for address in addresses]


def test_every_registered_screen_is_opened_by_a_specification():
    """The baseline is empty: a new screen ships with its visit."""
    assert checker.findings() == []


def test_an_interpolated_segment_opens_a_parameter_and_never_a_static_segment():
    scan = _scan(("/projects/${project.id}/modules/demo/items/${item.id}", None))
    assert checker.findings(_screens(DETAIL), scan) == []
    problems = checker.findings(_screens(LIST, COMPARE), scan)
    assert len(problems) == 2


def test_a_static_segment_must_be_equal():
    scan = _scan(("/projects/${project.id}/modules/demo/items/compare", None))
    assert checker.findings(_screens(COMPARE), scan) == []


def test_the_query_and_a_trailing_regular_expression_are_not_part_of_the_address():
    assert checker.literal_segments("/projects/${id}/modules/demo/items?tab=a", {}) == ["projects", checker.WILD, "modules", "demo", "items"]
    assert checker.literal_segments("/projects/${id}/modules/demo/items(?:\\?.*)?$", {}) == ["projects", checker.WILD, "modules", "demo", "items"]
    assert checker.literal_segments("/projects/[0-9a-f-]+/modules/demo/items", {}) == ["projects", checker.WILD, "modules", "demo", "items"]


def test_an_api_address_is_not_a_screen_visit():
    assert checker.literal_segments("/api/v1/projects/${id}/modules/demo/items", {}) is None
    assert checker.literal_segments("${BASE}/api/v1/projects/${id}", {}) is None


def test_a_host_in_front_of_the_address_is_dropped():
    assert checker.literal_segments("${BASE_URL}/projects/${id}/admin", {}) == ["projects", checker.WILD, "admin"]
    assert checker.literal_segments("http://localhost:3000/orgs/${id}/admin", {}) == ["orgs", checker.WILD, "admin"]


def test_a_constant_of_the_file_is_expanded():
    known = {"base": "/projects/${project.id}/modules/demo"}
    assert checker.literal_segments("${base}/items", known) == ["projects", checker.WILD, "modules", "demo", "items"]


def test_optional_trailing_parameters_may_be_absent_or_given():
    screen = _screens("/standards/:standardId/:section?/:versionId?")
    for literal in ("/standards/${id}", "/standards/${id}/${section}", "/standards/${id}/${section}/${version}"):
        assert checker.findings(screen, _scan((literal, None))) == [], literal
    assert checker.findings(screen, _scan(("/standards", None)))


def test_a_prefix_held_outside_the_literal_opens_a_screen_only_for_a_specification_of_the_same_module():
    own = _scan(("${world.base}/items/compare", "demo"))
    other = _scan(("${world.base}/items/compare", "elsewhere"))
    shared = _scan(("${world.base}/items/compare", None))
    assert checker.findings(_screens(COMPARE), own) == []
    assert checker.findings(_screens(COMPARE), other)
    assert checker.findings(_screens(COMPARE), shared)


def test_a_route_spec_comment_opens_a_screen_and_a_stale_one_is_reported():
    scan = _scan(annotations=[("spec.spec.ts", DETAIL), ("spec.spec.ts", "/gone")])
    problems = checker.findings(_screens(DETAIL), scan)
    assert len(problems) == 1
    assert "/gone" in problems[0]


def test_section_addresses_use_the_group_and_resolve_a_constant_key():
    names = {"SECTION_KEY": "org-things", "GROUP": "governance"}
    plain = '{ key: "decision-types", label: "Decision types", render: () => null }'
    grouped = '{ key: SECTION_KEY, label: "Things", group: { key: "area", label: "Area" }, render: () => null }'
    by_constant = '{ key: "profiles", label: "Profiles", group: GROUP, render: () => null }'
    assert checker.section_address("/orgs/:orgId/admin", plain, names) == "/orgs/:orgId/admin/decision-types"
    assert checker.section_address("/orgs/:orgId/admin", grouped, names) == "/orgs/:orgId/admin/area/org-things"
    assert checker.section_address("/orgs/:orgId/admin", by_constant, names) == "/orgs/:orgId/admin/governance/profiles"


def test_the_screen_helper_counts_as_a_navigation_call():
    source = "await expectScreenOpens(page, `/orgs/${org.id}/admin/decision-types`, 'Decision types');"
    assert checker.navigation_literals(source, {}) == ["/orgs/${org.id}/admin/decision-types", "Decision types"]
