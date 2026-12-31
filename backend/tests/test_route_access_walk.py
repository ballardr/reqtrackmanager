"""Every route of the application refuses a caller it does not belong to.

Walks each registered route, core and module, and calls it as nobody signed in and as an administrator of another
organisation, with the identifiers of a real organisation and project in its address. A route a caller who is not signed in may
reach is named here with the reason, and no route answers another organisation, so a new route without a gate fails the walk.

The refusal is read from the status. A gate that sits after request validation answers 422 to the empty body, which says
nothing about who may call the route, so such a route is given a valid request in `VALID_REQUEST`."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.routing import APIRoute

from app.main import app
from tests.conftest import auth_headers, create_org_admin_in, create_project

REFUSED = {401, 403, 404}

#: Routes a caller who is not signed in may reach, each with the reason.
ANONYMOUS_MAY_CALL: dict[tuple[str, str], str] = {
    ("GET", "/health"): "container and load balancer probe; states only whether the service runs",
    ("GET", "/metrics"): "scraped by the monitoring system on the private network; counts and timings only",
    ("GET", "/api/v1/system/branding"): "the sign-in page draws the product name and logo",
    ("GET", "/api/v1/system/signup-config"): "the sign-in page asks whether registration is offered",
    ("GET", "/api/v1/announcements/login"): "announcements an administrator chose to show on the sign-in page",
    ("GET", "/api/v1/orgs/by-slug/{slug}/login-info"): "the organisation sign-in page asks which sign-in methods to offer",
    ("GET", "/api/v1/public/policies"): "published terms and policies are read before an account exists",
    ("GET", "/api/v1/public/policies/{policy_id}"): "published terms and policies are read before an account exists",
    ("GET", "/api/v1/auth/oidc/{slug}/login"): "starts single sign-on",
    ("GET", "/api/v1/auth/oidc/callback"): "the identity provider returns the browser here; the state and code authenticate it",
    ("POST", "/api/v1/auth/login"): "signs in",
    ("POST", "/api/v1/auth/2fa/verify"): "second step of signing in; the challenge token authenticates it",
    ("POST", "/api/v1/auth/signup"): "registers an account where registration is offered",
    ("POST", "/api/v1/auth/confirm-email"): "the emailed token authenticates it",
    ("POST", "/api/v1/auth/resend-confirmation"): "asked before the account can sign in; the answer never says whether it exists",
    ("POST", "/api/v1/auth/forgot-password"): "asked by a person who cannot sign in; the answer never says whether the account exists",
    ("POST", "/api/v1/auth/reset-password"): "the emailed token authenticates it",
    ("GET", "/api/v1/notifications/unsubscribe"): "opened from an email; the signed link authenticates it",
    ("GET", "/api/v1/files/{file_id}"): "a logo or policy file is public; any other file needs a signed-in reader, and an unknown one is not found",
    ("GET", "/api/v1/files/{file_id}/details"): "follows the rule of the file itself",
    ("GET", "/scim/v2/ServiceProviderConfig"): "SCIM discovery document, the same for every organisation",
    ("GET", "/scim/v2/ResourceTypes"): "SCIM discovery document, the same for every organisation",
}

_SCORING = "/api/v1/orgs/{organization_id}/scoring-schemes/{scheme_key}"
_LEVEL = {"name": "Low", "weight": 1}

#: What to send to a route that reads its request before it checks the caller, so the refusal is the gate's and not the
#: validation's.
VALID_REQUEST: dict[tuple[str, str], dict[str, Any]] = {
    ("POST", f"{_SCORING}/axes"): {"json": {"label": "Reach", "levels": [_LEVEL, {"name": "High", "weight": 2}]}},
    ("POST", f"{_SCORING}/axes/{{axis_key}}/levels"): {"json": _LEVEL},
    ("POST", f"{_SCORING}/models"): {
        "json": {"label": "Reach only", "combination": "product", "axes": [{"axis_key": "reach", "role": "multiply"}]},
    },
    ("POST", f"{_SCORING}/hidden-criteria"): {"json": {"kind": "axis", "key": "reach"}},
    ("DELETE", f"{_SCORING}/hidden-criteria"): {"params": {"kind": "axis", "key": "reach"}},
    ("PUT", f"{_SCORING}/default-model"): {"json": {"model": None}},
    ("PUT", f"{_SCORING}/enabled-models"): {"json": {"models": None}},
    ("PUT", f"{_SCORING}/models/{{model_key}}/bands"): {"json": {"bands": None}},
    ("PUT", f"{_SCORING}/models/{{model_key}}/cell-ratings"): {"json": {"cells": None}},
    ("POST", "/api/v1/orgs/{organization_id}/records/{record_type}/import"): {
        "files": {"file": ("records.csv", b"code,title\n", "text/csv")},
    },
    ("GET", "/api/v1/orgs/{organization_id}/reports/record-list"): {"params": {"record_type": "strategy"}},
}


def _routes() -> list[tuple[str, str]]:
    """Every `(method, path)` the application serves."""
    return [
        (method, route.path) for route in app.routes if isinstance(route, APIRoute)
        for method in sorted(route.methods - {"HEAD", "OPTIONS"})
    ]


def _scoped(path: str) -> bool:
    """Whether the address names the organisation or the project it acts in."""
    return "{organization_id}" in path or "{project_id}" in path or "{org_id}" in path


def _call(client, method: str, path: str, org_id: str, project_id: str, headers: dict | None) -> int:
    """The status of one call with an empty body (or the one `VALID_REQUEST` gives) and an unused identifier for every other part of the address."""
    url = path.replace("{organization_id}", org_id).replace("{org_id}", org_id).replace("{project_id}", project_id)
    while "{" in url:
        start = url.index("{")
        url = url[:start] + str(uuid.uuid4()) + url[url.index("}") + 1:]
    kwargs: dict[str, Any] = {"headers": headers or {}, "follow_redirects": False}
    if method in {"POST", "PUT", "PATCH"}:
        kwargs["json"] = {}
    if (method, path) in VALID_REQUEST:
        kwargs.pop("json", None)
        kwargs.update(VALID_REQUEST[(method, path)])
    client.cookies.clear()
    return client.request(method, url, **kwargs).status_code


@pytest.fixture
def world(client, admin_token) -> dict:
    """An organisation with a project, and the administrator of another organisation."""
    org, token = create_org_admin_in(client, admin_token, f"Route Walk {uuid.uuid4().hex[:8]}")
    project = create_project(client, token, org["id"], "Walked")
    _, other_token = create_org_admin_in(client, admin_token, f"Route Walk Other {uuid.uuid4().hex[:8]}")
    return {"org_id": org["id"], "project_id": project["id"], "outsider": auth_headers(other_token)}


def test_the_walk_sees_core_and_module_routes():
    routes = _routes()
    assert len(routes) > 2000
    assert any("/modules/" in path for _, path in routes) and any(path.startswith("/api/v1/orgs") for _, path in routes)
    assert set(ANONYMOUS_MAY_CALL) <= set(routes) and set(VALID_REQUEST) <= set(routes)


def test_nobody_signed_in_is_answered_by_a_named_route_only(client, world):
    answered = [
        (method, path, status) for method, path in _routes()
        if (method, path) not in ANONYMOUS_MAY_CALL
        and (status := _call(client, method, path, world["org_id"], world["project_id"], None)) != 401
    ]
    assert not answered, "\n".join(map(str, answered))


def test_an_administrator_of_another_organisation_is_refused_everywhere(client, world):
    answered = [
        (method, path, status) for method, path in _routes()
        if _scoped(path)
        and (status := _call(client, method, path, world["org_id"], world["project_id"], world["outsider"])) not in REFUSED
    ]
    assert not answered, "\n".join(map(str, answered))
