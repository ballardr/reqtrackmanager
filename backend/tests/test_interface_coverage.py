"""
Pins scripts/interface_coverage.py and scripts/interface_scan.py: every backend operation is reachable from a screen, is
declared as not for people, or is declared a known gap with a reason.

The repository check runs the real scan against the real application; the verdict rules run on a small frontend built in
memory (one reachable operation, one exempt, one undeclared gap, one stale declaration) so each rule is pinned on its own.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _load(name: str):
    """Imports a script as a module; returns None if the repository root is unavailable."""
    script = SCRIPTS / f"{name}.py"
    if not script.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=script.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(name, script)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


scan = _load("interface_scan")
coverage = _load("interface_coverage")
pytestmark = pytest.mark.skipif(coverage is None, reason="repository root not available")


def _operation(method: str, path: str):
    """A backend operation in the shape the inventory produces."""
    from app.services.interface_inventory import Operation

    return Operation(method=method, path=path, module="", endpoint="app.routers.example")


def _declarations(*entries: tuple[str, str, str]):
    """Declarations from `(pattern, text, kind)` triples."""
    from app.services.interface_inventory import Declaration, Declarations

    return Declarations([Declaration(pattern, "", text, kind) for pattern, text, kind in entries])


def _frontend():
    """A frontend with one routed screen that calls `GET /api/v1/things`."""
    fe = scan.Frontend()
    fe.files = {"pages/ThingsPage.tsx": "api.get('/things')", "api/things.ts": "api.get('/things')"}
    fe.reachable = {"pages/ThingsPage.tsx"}
    fe.calls = [scan.Call("pages/ThingsPage.tsx", "GET", ("/things",), None)]
    fe.importers = {}
    return fe


def test_each_verdict_state_is_reached():
    """A called route is reachable, a declared one is exempt or a known gap, an unlisted one is a gap."""
    fe = _frontend()
    screens = [coverage.Screen("/things", {"pages/ThingsPage.tsx"})]
    operations = [
        _operation("GET", "/api/v1/things"),
        _operation("GET", "/api/v1/probe"),
        _operation("POST", "/api/v1/queued"),
        _operation("DELETE", "/api/v1/orphans/{orphan_id}"),
    ]
    declared = _declarations(
        ("GET /api/v1/probe", "A health probe for the platform.", "no_screen"),
        ("POST /api/v1/queued", "Built in a later change.", "gap"),
    )
    results = coverage.verdicts(operations, declared, fe, screens)
    assert results["GET /api/v1/things"].state == "reachable"
    assert results["GET /api/v1/things"].screens == ("/things (Signed-in user)",)
    assert results["GET /api/v1/probe"].state == "not-for-people"
    assert results["POST /api/v1/queued"].state == "known-gap"
    assert results["DELETE /api/v1/orphans/{orphan_id}"].state == "gap"
    assert results["DELETE /api/v1/orphans/{orphan_id}"].evidence == "unreferenced"


def test_a_page_address_is_not_taken_for_a_call():
    """An address that is not read as a call counts only when it names every fixed segment of the route."""
    fe = _frontend()
    fe.calls = [scan.Call("pages/ThingsPage.tsx", "GET", ("/orgs/{}/{}", "/orgs/{}/things"), None, True)]
    operations = [_operation("GET", "/api/v1/orgs/{org_id}/things"), _operation("GET", "/api/v1/orgs/{org_id}/others")]
    results = coverage.verdicts(operations, _declarations(), fe, [])
    assert results["GET /api/v1/orgs/{org_id}/things"].state == "reachable"
    assert results["GET /api/v1/orgs/{org_id}/others"].state == "gap"


def test_a_declaration_on_a_reachable_route_is_stale():
    """A screen that now calls a declared route makes the declaration an error to remove."""
    fe = _frontend()
    operations = [_operation("GET", "/api/v1/things")]
    declared = _declarations(("GET /api/v1/things", "Declared before a screen existed.", "gap"))
    results = coverage.verdicts(operations, declared, fe, [])
    assert results["GET /api/v1/things"].state == "stale-declaration"


def test_a_call_in_an_unreachable_file_does_not_count():
    """A file the application never loads gives its calls no credit."""
    fe = _frontend()
    fe.reachable = set()
    results = coverage.verdicts([_operation("GET", "/api/v1/things")], _declarations(), fe, [])
    assert results["GET /api/v1/things"].state == "gap"


def test_a_declaration_that_matches_nothing_is_reported():
    """`--check` names a declaration with no operation, field or lifecycle behind it."""
    data = {
        "operations": [_operation("GET", "/api/v1/things")],
        "results": coverage.verdicts([_operation("GET", "/api/v1/things")], _declarations(), _frontend(), []),
        "declared": _declarations(("GET /api/v1/gone", "A route removed since.", "no_screen")),
        "settings": [],
        "lifecycles": [],
        "rights": {"generic": {}},
        "capabilities": [],
    }
    assert coverage.findings(data) == ["declaration 'GET /api/v1/gone' (no_screen) matches no operation, field or lifecycle"]


def test_an_undeclared_gap_is_reported():
    """`--check` fails an operation with neither a screen nor a declaration."""
    operations = [_operation("DELETE", "/api/v1/orphans/{orphan_id}")]
    data = {
        "operations": operations,
        "results": coverage.verdicts(operations, _declarations(), _frontend(), []),
        "declared": _declarations(),
        "settings": [],
        "lifecycles": [],
        "rights": {"generic": {}},
        "capabilities": [],
    }
    problems = coverage.findings(data)
    assert len(problems) == 1 and problems[0].startswith("DELETE /api/v1/orphans/{orphan_id}: no screen reaches it")


FACTORY_API = """
const projectBase = (id: string) => `/api/v1/projects/${id}/modules/things`;
const orgBase = (id: string) => `/api/v1/orgs/${id}/modules/things`;
function buildRecordApi(base: (id: string) => string, segment: string) {
  const url = (id: string, recordId: string) => `${base(id)}/${segment}/${recordId}`;
  return { listVersions: (id: string, recordId: string) => api.get(`${url(id, recordId)}/versions`) };
}
function buildThingApi(base: (id: string) => string) {
  return { ...buildRecordApi(base, "things") };
}
function buildOtherApi(base: (id: string) => string) {
  return { ...buildThingApi(base) };
}
export const orgThingApi = buildThingApi(orgBase);
export const projectThingApi = { ...buildThingApi(projectBase) };
export const orgOtherApi = buildOtherApi(orgBase);
export const projectOtherApi = buildOtherApi(projectBase);
"""


def test_a_client_built_by_a_factory_resolves_every_scope_that_builds_it():
    """A call inside a shared client factory resolves to the path of each base its callers pass, however deep the chain."""
    fe = scan.Frontend()
    fe.files = {"api.ts": FACTORY_API}
    resolver = scan.Resolver(fe)
    position = FACTORY_API.index("api.get(")
    body = "${url(id, recordId)}/versions"
    # A call whose template is itself nested reaches the factory's base parameter with less depth left. What that
    # resolution found must not stand in for the full one a shallower call asks for afterwards.
    resolver.candidates("api.ts", body, 3, position)
    patterns = {scan._normalise(candidate) for candidate in resolver.candidates("api.ts", body, 0, position)}
    assert "/orgs/{}/modules/things/{}/{}/versions" in patterns
    assert "/projects/{}/modules/things/{}/{}/versions" in patterns


@pytest.mark.parametrize(
    ("pattern", "backend", "tier"),
    [
        ("/projects/{}/things", "/api/v1/projects/{project_id}/things", "exact"),
        ("/projects/{}/things/{}", "/api/v1/projects/{project_id}/things/{thing_id}", "exact"),
        ("/things/{}/archive", "/api/v1/things/{thing_id}/archive", "exact"),
        ("/things/{}", "/api/v1/things/export", "dynamic"),
        ("{}/things", "/api/v1/projects/{project_id}/things", "suffix"),
        ("/things", "/api/v1/other", None),
        ("/things/{}/a", "/api/v1/things/{id}", None),
        ("/things/{}/comments/{}/reaction", "/api/v1/things/{id}/options/{option_id}/{file_id}", None),
        ("{}/{}/metrics", "/api/v1/things/{id}/comments/{comment_id}", None),
    ],
)
def test_match_tier(pattern, backend, tier):
    """A call path matches a route exactly, through an unknown segment, through an unknown prefix, or not at all."""
    assert scan.match_tier(pattern, backend) == tier


def test_an_apostrophe_in_displayed_text_hides_no_address():
    """A quoted string ends on its own line, so an address after an unmatched apostrophe is still read."""
    assert scan._literals_in("<p>It's shown</p>\n<a href={'/things/export'} />") == ["/things/export"]


def test_repository_has_no_findings():
    """Every operation of the application has a screen or a declared reason, and no declaration is stale."""
    data = coverage.build()
    assert coverage.findings(data) == []
