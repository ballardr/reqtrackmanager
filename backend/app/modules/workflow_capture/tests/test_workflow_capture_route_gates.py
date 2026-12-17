"""Every Workflow Capture route refuses a caller who holds no right over it.

Walks each route of the module (project and organisation level) and calls it as: nobody signed in, an administrator
of another organisation, a plain member of the project, and the organisation's own administrator while the module is
switched off. A second walk calls every route of one organisation with the identifiers of records that belong to
another organisation and project, so an identifier in the address never reaches a record the address does not own.
The refusal is read from the status, so a route whose gate sits after request validation (a 422 for the empty body)
or that answers a caller it should not fails the walk."""

from __future__ import annotations

import uuid as uuid_lib
from typing import Any

import pytest
from fastapi.routing import APIRoute
from pydantic import TypeAdapter

from app.main import app
from app.modules.workflow_capture.constants import WORKFLOW_CAPTURE_MODULE_KEY
from app.modules.workflow_capture.tests._helpers import add_member, built_workflow, org_base, project_base, setup
from tests.conftest import auth_headers, create_org_admin_in, create_project

KEY = WORKFLOW_CAPTURE_MODULE_KEY
ORG_PREFIX = f"/api/v1/orgs/{{organization_id}}/modules/{KEY}"
PROJECT_PREFIX = f"/api/v1/projects/{{project_id}}/modules/{KEY}"
MUTATING = {"POST", "PUT", "PATCH", "DELETE"}
REFUSED = {401, 403, 404}

# Mutating routes a plain member of a project may call, each with the reason. Every other mutating route refuses them.
MEMBER_MAY_MUTATE: dict[tuple[str, str], str] = {
    ("POST", f"{PROJECT_PREFIX}/workflows/{{record_id}}/comments"): "Any member who can see a workflow may comment on it.",
    ("POST", f"{PROJECT_PREFIX}/steps/{{record_id}}/comments"): "Any member who can see a step may comment on it.",
}


def _routes() -> list[tuple[str, str]]:
    found = []
    for route in app.routes:
        if isinstance(route, APIRoute) and route.path.startswith((ORG_PREFIX, PROJECT_PREFIX)):
            for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
                found.append((method, route.path))
    return found


def _route(method: str, path: str) -> APIRoute:
    return next(r for r in app.routes if isinstance(r, APIRoute) and r.path == path and method in r.methods)


def _sample(schema: dict, defs: dict):
    """A value that satisfies `schema`: the first choice of an enum or union, the shortest string, the smallest number."""
    if "$ref" in schema:
        return _sample(defs[schema["$ref"].rsplit("/", 1)[1]], defs)
    if "enum" in schema:
        return schema["enum"][0]
    for key in ("anyOf", "oneOf"):
        if key in schema:
            choices = [c for c in schema[key] if c.get("type") != "null"]
            return _sample(choices[0], defs)
    kind = schema.get("type")
    if kind == "object":
        required = schema.get("required", [])
        return {name: _sample(sub, defs) for name, sub in schema.get("properties", {}).items() if name in required}
    if kind == "array":
        return []
    if kind == "integer":
        return int(schema.get("minimum", 1))
    if kind == "number":
        return float(schema.get("minimum", 1))
    if kind == "boolean":
        return False
    if schema.get("format") == "uuid":
        return str(uuid_lib.uuid4())
    if schema.get("format") == "date":
        return "2030-01-01"
    return "x" * max(1, schema.get("minLength", 1))


def _body(method: str, path: str) -> dict:
    """The smallest body the route's request model accepts, so the route's own gate runs, not the validation before it."""
    params = _route(method, path).dependant.body_params
    if len(params) != 1 or params[0].field_info.annotation is None:
        return {}
    schema = TypeAdapter(params[0].field_info.annotation).json_schema()
    return _sample(schema, schema.get("$defs", {}))


def _url(path: str, ids: dict[str, str]) -> str:
    """The path with each `{name}` taken from `ids`, and a random identifier for one that is not there."""
    url = path.replace("/steps/{record_id}", "/steps/{step_id}")
    while "{" in url:
        start, end = url.index("{"), url.index("}")
        name = url[start + 1:end]
        url = url[:start] + ids.get(name, str(uuid_lib.uuid4())) + url[end + 1:]
    return url


def _call(client, method: str, path: str, ids: dict[str, str], headers: dict | None):
    kwargs: dict = {"headers": headers or {}}
    if method in {"POST", "PUT", "PATCH"}:
        if any(p.name == "file" for p in _route(method, path).dependant.body_params):
            kwargs["files"] = {"file": ("note.txt", b"x", "text/plain")}
        else:
            kwargs["json"] = _body(method, path)
    return client.request(method, _url(path, ids), **kwargs)


def _token_of(headers: dict) -> str:
    return headers["Authorization"].removeprefix("Bearer ")


@pytest.fixture
def world(client, admin_token):
    org, project, token = setup(client, admin_token, f"Gates {uuid_lib.uuid4().hex[:8]}")
    _other, other_token = create_org_admin_in(client, admin_token, f"Gates Other {uuid_lib.uuid4().hex[:8]}")
    _user, member_token = add_member(client, token, org["id"], project["id"], f"gate_{uuid_lib.uuid4().hex[:8]}@example.com")
    return {
        "ids": {"organization_id": org["id"], "project_id": project["id"]},
        "admin": auth_headers(token), "outsider": auth_headers(other_token), "member": auth_headers(member_token),
    }


@pytest.fixture
def foreign(client, admin_token):
    """Records of another organisation's project and of the organisation itself: a workflow with a step, a lane, an
    area, a stage, a flow and a saved version at each level, as the identifiers a walk puts in an address."""
    org, project, token = setup(client, admin_token, f"Gates Foreign {uuid_lib.uuid4().hex[:8]}")
    headers = auth_headers(token)
    found: dict[str, Any] = {"owner": {"organization_id": org["id"], "project_id": project["id"]}}
    found["owner_headers"] = headers
    for level, base in (("project", project_base(project["id"])), ("organisation", org_base(org["id"]))):
        workflow, first, second = built_workflow(client, token, base, f"Foreign {level}")
        outline = client.get(f"{base}/workflows/{workflow['id']}/outline", headers=headers)
        assert outline.status_code == 200, outline.text
        flow_id = outline.json()["flows"][0]["id"]
        wf = f"{base}/workflows/{workflow['id']}"
        lane = client.post(f"{wf}/lanes", json={"name": "Buyer"}, headers=headers)
        area = client.post(f"{wf}/areas", json={"name": "Front stage"}, headers=headers)
        stage = client.post(f"{wf}/stages", json={"name": "Request"}, headers=headers)
        version = client.post(f"{wf}/versions", json={}, headers=headers)
        assert lane.status_code == 201 and stage.status_code == 201, (lane.text, stage.text)
        assert version.status_code in (200, 201), version.text
        found[level] = {
            "workflow_id": workflow["id"], "record_id": workflow["id"], "step_id": first["id"],
            "lane_id": lane.json()["id"], "stage_id": stage.json()["id"], "area_id": area.json()["id"],
            "version_id": version.json()["id"], "replaced_workflow_id": workflow["id"], "flow_id": flow_id,
        }
    return found


def test_the_walk_sees_the_routes_it_should():
    routes = _routes()
    assert len(routes) >= 130
    assert any(p.startswith(ORG_PREFIX) for _m, p in routes) and any(p.startswith(PROJECT_PREFIX) for _m, p in routes)
    assert any(p.endswith("/transition") for _m, p in routes)
    assert any(p.endswith("/publish") for _m, p in routes)
    assert any(p.endswith("/reports/workflow-comparison") for _m, p in routes)
    assert any(p.endswith("/import-bpmn") for _m, p in routes)


def test_nobody_signed_in_is_refused_everywhere(client, world):
    wrong = [(m, p, s) for m, p in _routes() if (s := _call(client, m, p, world["ids"], None).status_code) != 401]
    assert not wrong, "\n".join(map(str, wrong))


def test_an_administrator_of_another_organisation_is_refused_everywhere(client, world):
    wrong = [
        (m, p, s) for m, p in _routes()
        if (s := _call(client, m, p, world["ids"], world["outsider"]).status_code) not in REFUSED
    ]
    assert not wrong, "\n".join(map(str, wrong))


def test_a_plain_project_member_changes_nothing(client, world):
    wrong = [
        (m, p, s) for m, p in _routes()
        if m in MUTATING and (m, p) not in MEMBER_MAY_MUTATE
        and (s := _call(client, m, p, world["ids"], world["member"]).status_code) not in REFUSED
    ]
    assert not wrong, "\n".join(map(str, wrong))


def test_a_plain_project_member_cannot_reach_the_organisation_level(client, world):
    """The organisation's own surface is open to its administrators and holders of an organisation role only."""
    wrong = [
        (m, p, s) for m, p in _routes()
        if p.startswith(ORG_PREFIX) and m in MUTATING
        and (s := _call(client, m, p, world["ids"], world["member"]).status_code) not in REFUSED
    ]
    assert not wrong, "\n".join(map(str, wrong))


def test_a_switched_off_module_answers_nobody(client, admin_token):
    """With the module off for the organisation even its administrator reaches no route (a 404, as an unknown module)."""
    org, token = create_org_admin_in(client, admin_token, f"Gates Off {uuid_lib.uuid4().hex[:8]}")
    project = create_project(client, token, org["id"], "Off")
    off = client.put(
        f"/api/v1/orgs/{org['id']}/modules/{KEY}", json={"enabled": False}, headers=auth_headers(token),
    )
    assert off.status_code == 200, off.text
    ids = {"organization_id": org["id"], "project_id": project["id"]}
    wrong = [
        (m, p, s) for m, p in _routes()
        if (s := _call(client, m, p, ids, auth_headers(token)).status_code) not in REFUSED
    ]
    assert not wrong, "\n".join(map(str, wrong))


@pytest.mark.parametrize("level", ["project", "organisation"])
def test_an_identifier_of_another_organisation_never_reaches_its_record(client, world, foreign, level):
    """Every route of this organisation, called by its administrator with another organisation's identifiers in the
    address, answers no 2xx (nothing read or changed) and no 5xx (nothing unhandled)."""
    ids = {**world["ids"], **foreign[level]}
    prefix = ORG_PREFIX if level == "organisation" else PROJECT_PREFIX
    own = {**foreign["owner"], **foreign[level]}
    control = _call(client, "GET", f"{prefix}/workflows/{{workflow_id}}", own, foreign["owner_headers"])
    assert control.status_code == 200, "the identifiers must be real: the owner reads the record"
    reached = []
    walked = 0
    for method, path in _routes():
        if not path.startswith(prefix) or not any(f"{{{name}}}" in path for name in foreign[level]):
            continue
        walked += 1
        status = _call(client, method, path, ids, world["admin"]).status_code
        if status < 300 or status >= 500:
            reached.append((method, path, status))
    assert walked >= 40
    assert not reached, "\n".join(map(str, reached))


def test_an_identifier_of_another_project_in_the_same_organisation_never_reaches_its_record(client, admin_token):
    """A second project of the organisation owns its workflows: the first project's address does not reach them."""
    org, project, token = setup(client, admin_token, f"Gates Sibling {uuid_lib.uuid4().hex[:8]}")
    sibling = create_project(client, token, org["id"], "Sibling")
    headers = auth_headers(token)
    workflow, step, _second = built_workflow(client, token, project_base(sibling["id"]), "Sibling workflow")
    ids = {
        "organization_id": org["id"], "project_id": project["id"], "workflow_id": workflow["id"],
        "record_id": workflow["id"], "step_id": step["id"],
    }
    reached = []
    for method, path in _routes():
        if not path.startswith(PROJECT_PREFIX) or not any(f"{{{n}}}" in path for n in ("workflow_id", "step_id", "record_id")):
            continue
        status = _call(client, method, path, ids, headers).status_code
        if status < 300 or status >= 500:
            reached.append((method, path, status))
    assert not reached, "\n".join(map(str, reached))


def _rows(body):
    """The records of a list answer, whether it is a bare list or a page with `items`."""
    return body["items"] if isinstance(body, dict) else body


@pytest.mark.parametrize("level", ["project", "organisation"])
def test_an_identifier_of_another_organisation_in_the_query_never_reaches_its_record(client, admin_token, world, foreign, level):
    """A saved version, a workflow to filter by or a source workflow named in the query string is looked up inside the
    address's own owner: a read of the caller's own workflow with another organisation's identifier answers no 2xx."""
    admin = world["admin"]
    base = (
        project_base(world["ids"]["project_id"]) if level == "project"
        else org_base(world["ids"]["organization_id"])
    )
    mine, _first, _second = built_workflow(client, _token_of(admin), base, f"Own {level}")
    other = foreign[level]
    own_workflow = f"{base}/workflows/{mine['id']}"
    probes = [
        f"{own_workflow}?version_id={other['version_id']}", f"{own_workflow}/check?version_id={other['version_id']}",
        f"{own_workflow}/views/bpmn?version_id={other['version_id']}", f"{own_workflow}/views/bpmn?format=svg&version_id={other['version_id']}",
        f"{own_workflow}/views/blueprint?version_id={other['version_id']}", f"{own_workflow}/markers?version_id={other['version_id']}",
    ]
    reached = []
    for url in probes:
        resp = client.get(url, headers=admin)
        if resp.status_code < 300 or resp.status_code >= 500:
            reached.append((url.split("workflow_capture")[1], resp.status_code))
    assert not reached, "\n".join(map(str, reached))
    listed = client.get(f"{base}/steps?workflow_id={other['workflow_id']}", headers=admin)
    assert listed.status_code in REFUSED or _rows(listed.json()) == [], "a filter by another owner's workflow lists no step"
    if level == "project":
        related = client.get(f"{own_workflow}/related-records?source_workflow_id={other['workflow_id']}", headers=admin)
        missing = client.get(f"{own_workflow}/related-records?source_workflow_id={uuid_lib.uuid4()}", headers=admin)
        assert related.status_code == missing.status_code == 200
        assert related.json()["records"] == [] and related.json()["source"]["locked"] is True
        assert missing.json()["records"] == [] and missing.json()["source"]["locked"] is True, "no oracle for existence"
