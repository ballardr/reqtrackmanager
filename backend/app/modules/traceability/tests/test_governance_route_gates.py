"""Every governance route refuses a caller who holds no right over it.

Walks each route of the Traceability & Governance module and of the organisation audit log and the project
definition-control screens, and calls it as: nobody signed in, a member of another organisation and a plain
member of the project. The refusal is read from the status, so a route whose gate sits after request validation
(a 422 for the empty body) or that answers a caller it should not fails the walk."""

from __future__ import annotations

import uuid as uuid_lib

import pytest
from fastapi.routing import APIRoute

from app.main import app
from app.modules.traceability.tests.test_governance_profiles import _create, _setup
from tests.conftest import auth_headers, create_org_admin_in, create_org_user, create_project, login

ORG_PREFIXES = (
    "/api/v1/orgs/{organization_id}/modules/traceability",
    "/api/v1/orgs/{organization_id}/audit-log",
)
PROJECT_PREFIXES = (
    "/api/v1/projects/{project_id}/modules/traceability",
    "/api/v1/projects/{project_id}/definition-control",
)
MUTATING = {"POST", "PUT", "PATCH", "DELETE"}
REFUSED = {401, 403, 404}

_EXCEPTIONS = "/api/v1/projects/{project_id}/modules/traceability/exceptions"
_REQUESTER = "A member requests, comments on and attaches evidence to an exception; the move gates sit in `exceptions.py`."
_READ = "A POST that only reads: it shows or exports a matrix the member may view."

# Routes a plain member of a project may call, each with the reason. Every other mutating route refuses the member.
MEMBER_MAY_MUTATE: dict[tuple[str, str], str] = {
    ("POST", _EXCEPTIONS): _REQUESTER,
    ("POST", _EXCEPTIONS + "/{exception_id}/reviews"): "The review gate is `exceptions.record_exception_review`; tested with a real exception.",
    ("POST", _EXCEPTIONS + "/{exception_id}/comments"): _REQUESTER,
    ("PATCH", _EXCEPTIONS + "/{exception_id}/comments/{comment_id}"): "A comment's author edits it; the author check is in the handler.",
    ("POST", _EXCEPTIONS + "/{exception_id}/comments/{comment_id}/files"): _REQUESTER,
    ("POST", _EXCEPTIONS + "/{exception_id}/files"): _REQUESTER,
    ("POST", "/api/v1/projects/{project_id}/modules/traceability/matrix-view"): _READ,
    ("POST", "/api/v1/projects/{project_id}/modules/traceability/matrix-export"): _READ,
    ("PUT", "/api/v1/projects/{project_id}/definition-control/{kind}"): "The right to share is checked after the body; a test sends a valid body.",
}


def _routes() -> list[tuple[str, str]]:
    found = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        if route.path.startswith(ORG_PREFIXES + PROJECT_PREFIXES):
            for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
                found.append((method, route.path))
    return found


def _call(client, method: str, path: str, org_id: str, project_id: str, headers: dict | None):
    url = path.replace("{organization_id}", org_id).replace("{project_id}", project_id)
    while "{" in url:
        start = url.index("{")
        url = url[:start] + str(uuid_lib.uuid4()) + url[url.index("}") + 1:]
    kwargs: dict = {"headers": headers or {}}
    if method in {"POST", "PUT", "PATCH"}:
        kwargs["json"] = {}
    return client.request(method, url, **kwargs)


@pytest.fixture
def world(client, admin_token):
    org, token = _setup(client, admin_token, f"Route Gates {uuid_lib.uuid4().hex[:8]}")
    project = create_project(client, token, org["id"], "Gated")
    _other, other_token = create_org_admin_in(client, admin_token, f"Route Gates Other {uuid_lib.uuid4().hex[:8]}")
    email = f"gate_{uuid_lib.uuid4().hex[:8]}@example.com"
    user_id = create_org_user(client, token, org["id"], email)
    resp = client.post(
        f"/api/v1/projects/{project['id']}/roles", json={"user_id": user_id, "role": "member"}, headers=auth_headers(token),
    )
    assert resp.status_code in (200, 201, 204), resp.text
    return {
        "org_id": org["id"], "project_id": project["id"], "outsider": auth_headers(other_token), "admin": auth_headers(token),
        "member": auth_headers(login(client, email, "Password123!")),
    }


def test_the_walk_sees_the_routes_it_should():
    routes = _routes()
    assert len(routes) >= 120
    assert any(p.endswith("/policy-files/apply") for _m, p in routes)
    assert any("/audit-log" in p for _m, p in routes)
    assert any("/setup-files" in p for _m, p in routes)


def test_nobody_signed_in_is_refused_everywhere(client, world):
    wrong = [
        (m, p, _call(client, m, p, world["org_id"], world["project_id"], None).status_code) for m, p in _routes()
    ]
    assert [w for w in wrong if w[2] != 401] == []


def test_a_member_of_another_organisation_is_refused_everywhere(client, world):
    wrong = [
        (m, p, status) for m, p in _routes()
        if (status := _call(client, m, p, world["org_id"], world["project_id"], world["outsider"]).status_code) not in REFUSED
    ]
    assert not wrong, "\n".join(map(str, wrong))


def test_a_plain_project_member_changes_nothing(client, world):
    wrong = [
        (m, p, status) for m, p in _routes()
        if m in MUTATING and (m, p) not in MEMBER_MAY_MUTATE
        and (status := _call(client, m, p, world["org_id"], world["project_id"], world["member"]).status_code) not in REFUSED
    ]
    assert not wrong, "\n".join(map(str, wrong))


def test_a_plain_member_may_not_change_what_a_project_shares(client, world):
    resp = client.get(f"/api/v1/projects/{world['project_id']}/definition-control", headers=world["member"])
    assert resp.status_code == 200
    kinds = [k["kind"] for k in resp.json()["kinds"] if k["inheritable"]]
    assert kinds
    for kind in kinds:
        refused = client.put(
            f"/api/v1/projects/{world['project_id']}/definition-control/{kind}", json={"shared": True},
            headers=world["member"],
        )
        assert refused.status_code == 403, (kind, refused.text)


def test_a_profile_of_another_organisation_is_never_reached_through_this_organisations_address(client, admin_token, world):
    """The organisation in the address is the one the profile must belong to, whoever asks."""
    other_org, other_token = _setup(client, admin_token, f"Route Gates Foreign {uuid_lib.uuid4().hex[:8]}")
    foreign = _create(client, other_token, other_org["id"], "Foreign profile")
    mine, my_token = world["org_id"], world["admin"]
    reached = []
    for method, path in _routes():
        if not path.startswith("/api/v1/orgs/{organization_id}/modules/traceability") or "{profile_id}" not in path:
            continue
        url = path.replace("{organization_id}", mine).replace("{profile_id}", foreign["id"])
        while "{" in url:
            start = url.index("{")
            url = url[:start] + str(uuid_lib.uuid4()) + url[url.index("}") + 1:]
        kwargs: dict = {"headers": my_token}
        if method in {"POST", "PUT", "PATCH"}:
            kwargs["json"] = {}
        status = client.request(method, url, **kwargs).status_code
        if status < 300 or status >= 500:
            reached.append((method, path, status))
    assert not reached, "\n".join(map(str, reached))
