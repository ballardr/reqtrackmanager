"""
Module: modules.stakeholders.tests.test_stakeholders_record_rights

What the page of a Persona, Stakeholder, Engagement or Need is told the reader may do, held against what the routes then
allow: in a project, for the organisation's own record, and for the organisation's record opened from a project.
"""

from __future__ import annotations

import uuid

import pytest

from tests.rights_helpers import FILE, RightsWorld

MODULE = "stakeholders"
NONE: frozenset[str] = frozenset()


@pytest.fixture
def world(client, admin_token) -> RightsWorld:
    """An organisation and project with Stakeholders on."""
    return RightsWorld(client, admin_token, MODULE)


def _organization_record(world: RightsWorld, artefact_type: str) -> str:
    """A new persona or stakeholder of the organisation."""
    base = world.org_path(f"/modules/{MODULE}")
    types = world.ok(world.send("GET", f"{base}/{artefact_type}-types", None, world.token))
    body = {"name": f"Shared {uuid.uuid4().hex[:6]}", f"{artefact_type}_type_id": types[0]["id"]}
    return world.ok(world.send("POST", f"{base}/{artefact_type}s", body, world.token))["id"]


def _content(world: RightsWorld, artefact_type: str, *, organization: bool):
    """`{"edit": requests}` of a persona or stakeholder."""

    def operations(record_id: str):
        base = f"/modules/{MODULE}/{artefact_type}s/{record_id}"
        full = world.org_path(base) if organization else world.project_path(base)
        stored = world.ok(world.send("GET", full, None, world.token))
        return {"edit": (("PUT", base, stored), ("POST", f"{base}/activate", {}), ("POST", f"{base}/files", FILE))}

    return operations


@pytest.mark.parametrize(("artefact_type", "extra"), [("persona", NONE), ("stakeholder", frozenset({"groups"}))])
def test_the_rights_on_a_project_record_are_what_its_routes_allow(world, artefact_type, extra):
    people = {
        "member": (world.person()[1], NONE),
        "organisation owner": (world.person(org_roles=((MODULE, f"org_{artefact_type}_owner"),))[1], NONE),
        "owner": (world.person((MODULE, f"{artefact_type}_owner"))[1], frozenset({"edit", "set_in_project"}) | extra),
    }
    world.check(artefact_type, lambda: world.record(artefact_type), _content(world, artefact_type, organization=False), people)


@pytest.mark.parametrize(("artefact_type", "extra"), [("persona", NONE), ("stakeholder", frozenset({"groups"}))])
def test_the_rights_on_an_organisations_record_come_from_the_organisation(world, artefact_type, extra):
    people = {
        "member": (world.person()[1], NONE),
        "project owner": (world.person((MODULE, f"{artefact_type}_owner"))[1], NONE),
        "owner": (world.person(org_roles=((MODULE, f"org_{artefact_type}_owner"),))[1], frozenset({"edit"}) | extra),
    }
    world.check(
        artefact_type, lambda: _organization_record(world, artefact_type), _content(world, artefact_type, organization=True), people,
        organization=True,
    )


@pytest.mark.parametrize(("artefact_type", "extra"), [("persona", NONE), ("stakeholder", frozenset({"groups"}))])
def test_a_project_sets_its_own_view_of_an_organisations_record_and_not_its_content(world, artefact_type, extra):
    def operations(record_id: str):
        base = f"/modules/{MODULE}/{artefact_type}s/{record_id}"
        weight = (("PUT", f"{base}/weight", {"weight": 5}),) if artefact_type == "persona" else ()
        return {"set_in_project": (("PUT", f"{base}/visibility", {"hidden": True}), *weight)}

    people = {
        "member": (world.person()[1], NONE),
        "owner": (world.person((MODULE, f"{artefact_type}_owner"))[1], frozenset({"set_in_project"}) | extra),
    }
    world.check(artefact_type, lambda: _organization_record(world, artefact_type), operations, people)


def test_a_group_grant_sets_the_groups_of_a_stakeholder_and_nothing_else(world):
    group = world.record("stakeholder_group")

    def operations(record_id: str):
        members = f"/modules/{MODULE}/stakeholder-groups/{group}/members"
        return {"groups": (("POST", members, {"stakeholder_id": record_id}),)}

    world.check("stakeholder", lambda: world.record("stakeholder"), operations, {
        "member": (world.person()[1], NONE),
        "group manager": (world.person(permissions=(("stakeholder_group", "manage"),))[1], frozenset({"groups"})),
    })


def test_the_rights_on_an_engagement_are_what_its_routes_allow(world):
    def operations(record_id: str):
        base = f"/modules/{MODULE}/engagements/{record_id}"
        stored = world.ok(world.send("GET", world.project_path(base), None, world.token))
        return {
            "edit": (("PUT", base, stored), ("POST", f"{base}/files", FILE)),
            "findings": (("POST", f"{base}/findings", {"title": "They print it", "finding": "They print it", "statement": "They print it"}),),
        }

    world.check("engagement", lambda: world.record("engagement"), operations, {
        "member": (world.person()[1], NONE),
        "owner": (world.person((MODULE, "engagement_owner"))[1], frozenset({"edit", "findings"})),
        "researcher": (world.person(permissions=(("research_finding", "manage"),))[1], frozenset({"findings"})),
    })


def test_the_rights_on_a_need_are_what_its_routes_allow(world):
    def operations(record_id: str):
        base = f"/modules/{MODULE}/needs/{record_id}"
        stored = world.ok(world.send("GET", world.project_path(base), None, world.token))
        return {"edit": (("PUT", base, stored), ("POST", f"{base}/activate", {}), ("POST", f"{base}/files", FILE))}

    world.check("stakeholder_need", lambda: world.record("stakeholder_need"), operations, {
        "member": (world.person()[1], NONE),
        "owner": (world.person((MODULE, "stakeholder_need_owner"))[1], frozenset({"edit"})),
    })
