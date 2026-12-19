"""An organisation-owned Strategy, Future State or Guiding Principle is a link target for the records of any project of its
organisation, and for no other organisation's."""

from __future__ import annotations

import uuid

from app.modules.context_strategy.tests.test_context_strategy_api import _create_org_strategy, _create_project_strategy
from app.modules.traceability.tests.test_traceability_far_end_conditions import STRATEGY, _scenario
from tests.conftest import auth_headers
from tests.link_world import REQ, World


def test_a_project_record_links_to_its_organisations_strategy_and_the_picker_offers_it(client, admin_token):
    scenario = _scenario(client, admin_token, "Org Link Targets Org")
    world = scenario.world
    requirement = scenario.requirement("Project Requirement", "Source")
    organisation = uuid.UUID(_create_org_strategy(client, world.token, world.org["id"])["id"])
    own = uuid.UUID(_create_project_strategy(client, world.token, scenario.project["id"])["id"])
    for strategy in (organisation, own):
        resp = world.generic_link(scenario.project, (REQ, requirement), scenario.derives, (STRATEGY, strategy))
        assert resp.status_code == 201, resp.text
    graph = world.graph(scenario.project, (REQ, requirement))
    assert graph.status_code == 200, graph.text
    offered = client.get(
        f"/api/v1/projects/{scenario.project['id']}/artefacts/{REQ}/{requirement}/link-candidates",
        params={"other_type": STRATEGY}, headers=auth_headers(world.token),
    )
    assert offered.status_code == 200, offered.text
    assert {item["id"] for item in offered.json()["items"]} == {str(organisation), str(own)}


def test_another_organisations_strategy_is_not_a_link_target(client, admin_token):
    scenario = _scenario(client, admin_token, "Org Link Mine Org")
    other = World(client, admin_token, "Org Link Other Org", context_strategy=True)
    foreign = uuid.UUID(_create_org_strategy(client, other.token, other.org["id"])["id"])
    requirement = scenario.requirement("Project Requirement", "Source")
    resp = scenario.world.generic_link(scenario.project, (REQ, requirement), scenario.derives, (STRATEGY, foreign))
    assert resp.status_code == 404, resp.text
