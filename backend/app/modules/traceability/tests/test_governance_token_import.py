"""A personal access token never gains access for a group through a project import.

Choosing an opt-in governance profile whose required group grants roles is an access change, which a token may not
make through the profile's own screen. A project import carries the same choice, so it takes the same refusal."""

from __future__ import annotations

import uuid as uuid_lib

import pytest

from app.models.enums import ProjectRole
from app.modules.traceability.tests.test_governance_profiles import _choose
from app.modules.traceability.tests.test_governance_required_groups import STAKEHOLDER, World


@pytest.fixture
def world(client, admin_token):
    return World(client, admin_token, f"Token Import {uuid_lib.uuid4().hex[:8]}")


def _imported(world: World, bundle: bytes, headers: dict, name: str) -> dict:
    resp = world.client.post(
        "/api/v1/projects/import", data={"organization_id": world.org_id, "name": name},
        files={"file": ("bundle.zip", bundle, "application/zip")}, headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _opted_in_bundle(world: World) -> bytes:
    """The export of a project that chose an opt-in profile requiring the organisation group."""
    profile = world.profile("Optional safety", mode="opt_in")
    world.require(profile, org_group=world.org_group, roles=(STAKEHOLDER,))
    _choose(world.client, world.token, world.project["id"], profile["id"], True)
    exported = world.client.get(f"/api/v1/projects/{world.project['id']}/export", headers=world.headers)
    assert exported.status_code == 200, exported.text
    return exported.content


def test_a_session_import_applies_the_choice_and_its_required_group(world):
    bundle = _opted_in_bundle(world)
    copy = _imported(world, bundle, world.headers, "Session copy")
    assert world.roles_of(world.user_id, copy["project"]["id"]) == {ProjectRole.STAKEHOLDER}


def test_a_token_import_does_not_apply_a_choice_that_grants_access(world):
    bundle = _opted_in_bundle(world)
    result = _imported(world, bundle, world.token_headers(), "Token copy")
    assert world.roles_of(world.user_id, result["project"]["id"]) == set()
    assert any("token" in message.lower() for message in result["warnings"])
