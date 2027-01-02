"""
Module: tests.rights_helpers

A world for the tests of `ModuleDefinition.record_rights`: an organisation with every module on, records of any type made
through their scaling probes, people with one role or grant each, and a comparison of the rights a person is told against what
the routes then allow them.

Used by the record rights tests of every module; a test builds its own world, so it passes alone, first, last or repeated.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from itertools import count
from typing import Any

from app.modules.registry import ScalingProbeApi, get_module_registry, get_scaling_probes
from app.services.permissions import encode_permission
from tests.conftest import auth_headers, create_org_admin_in, create_org_user, create_project, login

PASSWORD = "Password123!"

#: One request that a right allows: `(method, path below the scope, JSON body or a file marker)`.
Operation = tuple[str, str, Any]
FILE = object()


class _Api(ScalingProbeApi):
    """A probe's view of the API as the organisation's administrator."""

    def __init__(self, world: RightsWorld) -> None:
        self._world = world

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        return self._world.ok(self._world.send(method, f"/api/v1{path}", body, self._world.token))

    def post(self, path: str, body: dict[str, Any] | None = None) -> Any:
        return self._call("POST", path, body or {})

    def put(self, path: str, body: dict[str, Any] | None = None) -> Any:
        return self._call("PUT", path, body or {})

    def get(self, path: str) -> Any:
        return self._call("GET", path)


class RightsWorld:
    """An organisation and project with the named modules on. `token` is the organisation administrator's."""

    def __init__(self, client: Any, admin_token: str, *modules: str) -> None:
        self.client = client
        self._starts = count()  # a probe names what it makes after its start number
        self.org, self.token = create_org_admin_in(client, admin_token, f"Rights {uuid.uuid4().hex[:8]}")
        for key in modules:
            base = f"/api/v1/orgs/{self.org['id']}/modules/{key}"
            for path in (base, *(f"{base}/subcomponents/{part.key}" for part in get_module_registry()[key].sub_components)):
                self.ok(self.send("PUT", path, {"enabled": True}, self.token))
        self.project = create_project(client, self.token, self.org["id"], f"Rights Project {uuid.uuid4().hex[:6]}")

    @staticmethod
    def ok(response: Any) -> Any:
        """The body of a successful response."""
        assert response.status_code in (200, 201, 204), response.text
        return response.json() if response.content else None

    def send(self, method: str, path: str, body: Any, token: str) -> Any:
        """The response to one request; `FILE` as the body sends a small file."""
        sent = {"files": {"file": ("note.txt", b"note", "text/plain")}} if body is FILE else {"json": body}
        return self.client.request(method, path, headers=auth_headers(token), **sent)

    def project_path(self, suffix: str = "") -> str:
        """An address below the project."""
        return f"/api/v1/projects/{self.project['id']}{suffix}"

    def org_path(self, suffix: str = "") -> str:
        """An address below the organisation."""
        return f"/api/v1/orgs/{self.org['id']}{suffix}"

    def record(self, artefact_type: str) -> str:
        """A new record of a type in the project, made by the administrator."""
        return get_scaling_probes()[artefact_type].create(_Api(self), self.project["id"], next(self._starts), 1)[0]

    def person(
        self, *roles: tuple[str, str], org_roles: tuple[tuple[str, str], ...] = (), permissions: tuple[tuple[str, str], ...] = (),
        project_role: str | None = "member",
    ) -> tuple[str, str]:
        """A person with these `(module, role)` pairs and a custom role of `(artefact type, level)` permissions: `(user id, token)`. `project_role`
        is their role in the project, or `None` for somebody outside it."""
        email = f"rights-{uuid.uuid4().hex[:10]}@example.com"
        user_id = create_org_user(self.client, self.token, self.org["id"], email)
        if project_role is not None:
            self.ok(self.send("POST", self.project_path("/roles"), {"user_id": user_id, "role": project_role}, self.token))
        for base, held in ((self.project_path(f"/members/{user_id}"), roles), (self.org_path(f"/users/{user_id}"), org_roles)):
            for module, role in held:
                self.ok(self.send("POST", f"{base}/module-roles", {"module_key": module, "role_key": role}, self.token))
        if permissions:
            made = self.ok(self.send("POST", self.org_path("/custom-roles"), {
                "name": f"Role {uuid.uuid4().hex[:8]}", "description": "", "scope": "project",
                "permissions": [encode_permission(*p) for p in permissions],
            }, self.token))
            self.ok(self.send(
                "POST", self.org_path(f"/custom-roles/{made['id']}/users/{user_id}"), {"project_id": self.project["id"]}, self.token,
            ))
        return user_id, login(self.client, email, PASSWORD)

    def told(self, artefact_type: str, record_id: str, token: str, *, organization: bool = False) -> set[str]:
        """The rights the person with `token` is told they hold on a record."""
        base = self.org_path() if organization else self.project_path()
        return set(self.ok(self.send("GET", f"{base}/artefacts/{artefact_type}/{record_id}/rights", None, token))["rights"])

    def check(
        self, artefact_type: str, make: Callable[[], str], operations: Callable[[str], Mapping[str, tuple[Operation, ...]]],
        people: Mapping[str, tuple[str, frozenset[str]]], *, organization: bool = False,
    ) -> None:
        """Holds the rights each person is told against what is expected and against what the routes allow them.

        Args:
            artefact_type: The record type.
            make: Makes the record the person acts on, one per person, so what one of them changes never reaches another.
            operations: `{right: the requests it allows}` for a record. A request counts as refused when it answers 403; any
                other refusal is about the record, which a right does not speak for.
            people: `{label: (token, the rights expected)}`.
            organization: Ask and act on the organisation's record instead of the project's.
        """
        base = self.org_path() if organization else self.project_path()
        for label, (token, expected) in people.items():
            record_id = make()
            held = self.told(artefact_type, record_id, token, organization=organization)
            assert held == expected, label
            for right, requests in operations(record_id).items():
                for method, path, body in requests:
                    response = self.send(method, f"{base}{path}", body, token)
                    assert response.status_code != 422, (path, response.text)
                    assert (response.status_code != 403) is (right in held), (label, right, method, path, response.text)
