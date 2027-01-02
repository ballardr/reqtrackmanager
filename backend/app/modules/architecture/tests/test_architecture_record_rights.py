"""
Module: modules.architecture.tests.test_architecture_record_rights

What the page of an element, connection or diagram is told the reader may do, held against what the routes then allow, and
what is held on an element of the organisation.
"""

from __future__ import annotations

import pytest

from tests.rights_helpers import RightsWorld

MODULE = "architecture"
PATHS = {
    "architecture_element": "elements", "architecture_connection": "connections", "architecture_diagram": "diagrams",
    "architecture_state_machine_diagram": "state-machine-diagrams",
}


@pytest.fixture
def world(client, admin_token) -> RightsWorld:
    """An organisation and project with Architecture on."""
    return RightsWorld(client, admin_token, MODULE)


@pytest.mark.parametrize("artefact_type", list(PATHS))
def test_the_rights_on_a_record_are_what_its_routes_allow(world, artefact_type):
    def operations(record_id: str):
        base = f"/modules/{MODULE}/{PATHS[artefact_type]}/{record_id}"
        return {"edit": (("POST", f"{base}/status", {"status": "under_review", "version": 1}), ("DELETE", base, None))}

    other = "architecture_element" if artefact_type != "architecture_element" else "architecture_connection"
    world.check(artefact_type, lambda: world.record(artefact_type), operations, {
        "member": (world.person()[1], frozenset()),
        "another type's grant": (world.person(permissions=((other, "manage"),))[1], frozenset()),
        "grant": (world.person(permissions=((artefact_type, "manage"),))[1], frozenset({"edit"})),
        "architect": (world.person((MODULE, "architect"))[1], frozenset({"edit"})),
    })


def test_an_organisations_element_is_changed_in_the_organisation_only(world):
    base = f"/modules/{MODULE}/elements"
    types = world.ok(world.send("GET", world.org_path(f"/modules/{MODULE}/element-types"), None, world.token))

    def make() -> str:
        return world.ok(world.send("POST", world.org_path(base), {"name": "Gateway", "element_type_id": types[0]["id"]}, world.token))["id"]

    def operations(record_id: str):
        return {"edit": (("POST", f"{base}/{record_id}/status", {"status": "under_review", "version": 1}), ("DELETE", f"{base}/{record_id}", None))}

    world.check("architecture_element", make, operations, {
        "member": (world.person()[1], frozenset()),
        "architect": (world.person((MODULE, "architect"))[1], frozenset()),
        "organisation admin": (world.person(org_roles=((MODULE, "architecture_org_admin"),))[1], frozenset({"edit"})),
    }, organization=True)
