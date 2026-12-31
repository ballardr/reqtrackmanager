"""Tests for the links other modules make to an architecture element: a Risk "Impacts" and a Stakeholder or Persona "Uses"
an element, made from either end, through the generic link endpoint and the Stakeholders relationship endpoint; what
happens with System Architecture off, with an element the organisation owns, in a project bundle, and in the migration
that names the element type in the link types an organisation already stores. Every test builds its own organisation."""

from __future__ import annotations

import io
import json
import uuid
import zipfile

import pytest
from sqlalchemy import text

from alembic import command
from app.database import engine
from app.modules.architecture.tests._helpers import grant, make_collection, make_element, make_org_element, org_base
from tests.conftest import auth_headers, build_alembic_config
from tests.link_world import World

ELEMENT = "architecture_element"
RETIRED = "system_element"


def _world(client, admin_token, name: str) -> World:
    world = World(client, admin_token, name)
    for key in ("architecture", "risk_management", "stakeholders"):
        world.enable(key)
    return world


def _risk(world: World, project: dict) -> tuple[str, uuid.UUID]:
    base = f"/api/v1/projects/{project['id']}/modules/risk_management"
    resp = world.client.post(f"{base}/risks", json={"title": "Gateway fails"}, headers=auth_headers(world.token))
    assert resp.status_code == 201, resp.text
    return "risk", uuid.UUID(resp.json()["id"])


def _stakeholder(world: World, project: dict, kind: str = "stakeholder", name: str = "Operator") -> tuple[str, uuid.UUID]:
    base = f"/api/v1/projects/{project['id']}/modules/stakeholders"
    resp = world.client.post(f"{base}/{kind}s", json={"name": name}, headers=auth_headers(world.token))
    assert resp.status_code == 201, resp.text
    return kind, uuid.UUID(resp.json()["id"])


def _uses(world: World, project: dict, holder: tuple[str, uuid.UUID], target_type: str, target_id):
    return world.client.post(
        f"/api/v1/projects/{project['id']}/modules/stakeholders/{holder[0]}s/{holder[1]}/relationships",
        json={"kind": "uses_design_element", "target_type": target_type, "target_id": str(target_id)},
        headers=auth_headers(world.token),
    )


def _relationships(world: World, project: dict, holder: tuple[str, uuid.UUID]) -> list[dict]:
    resp = world.client.get(
        f"/api/v1/projects/{project['id']}/modules/stakeholders/{holder[0]}s/{holder[1]}/relationships",
        headers=auth_headers(world.token),
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.mark.parametrize("from_element", [False, True])
@pytest.mark.parametrize(("kind", "link_type"), [("risk", "Impacts"), ("stakeholder", "Uses"), ("persona", "Uses")])
def test_the_link_to_an_element_is_made_and_read_from_both_ends(client, admin_token, kind, link_type, from_element):
    world = _world(client, admin_token, "Arch impacts")
    project = world.project("Arch impacts project")
    record = _risk(world, project) if kind == "risk" else _stakeholder(world, project, kind)
    element = (ELEMENT, uuid.UUID(make_element(client, world.token, project["id"], "Gateway")["id"]))
    type_id = world.link_types_by_name()[link_type]["id"]
    made = (
        world.generic_link(project, element, type_id, record, direction="incoming") if from_element
        else world.generic_link(project, record, type_id, element)
    )
    assert made.status_code in (200, 201), made.text
    for page, other in ((record, element), (element, record)):
        assert str(other[1]) in {n["id"] for n in world.graph(project, page).json()["nodes"]}


def test_the_former_type_name_is_read_as_an_element(client, admin_token):
    world = _world(client, admin_token, "Arch former name")
    project = world.project("Arch former name project")
    risk = _risk(world, project)
    element = make_element(client, world.token, project["id"], "Gateway")
    made = world.generic_link(project, risk, world.link_types_by_name()["Impacts"]["id"], (RETIRED, uuid.UUID(element["id"])))
    assert made.status_code in (200, 201), made.text


def test_an_element_is_neither_offered_nor_linkable_where_system_architecture_is_off(client, admin_token):
    world = _world(client, admin_token, "Arch off")
    project = world.project("Arch off project")
    risk, holder = _risk(world, project), _stakeholder(world, project)
    element = make_element(client, world.token, project["id"], "Gateway")
    h = auth_headers(world.token)
    types_url = f"/api/v1/projects/{project['id']}/artefacts/risk/{risk[1]}/link-types"
    impacts = [t for t in client.get(types_url, headers=h).json() if t["phrase"] == "Impacts"]
    assert impacts and ELEMENT in {o["type"] for o in impacts[0]["other_types"]}

    off = client.put(f"/api/v1/orgs/{world.org['id']}/modules/architecture", json={"enabled": False}, headers=h)
    assert off.status_code == 200, off.text
    after = client.get(types_url, headers=h)
    assert after.status_code == 200
    assert all(ELEMENT != o["type"] for t in after.json() for o in t["other_types"])
    assert _uses(world, project, holder, ELEMENT, element["id"]).status_code == 404
    assert _relationships(world, project, holder) == []


def test_a_stakeholder_uses_an_organisation_element_only_while_it_is_shared_with_the_project(client, admin_token):
    world = _world(client, admin_token, "Arch uses shared")
    project = world.project("Arch uses shared project")
    holder = _stakeholder(world, project)
    shared = make_org_element(client, world.token, world.org["id"], "Corporate platform", activate=True)
    assert _uses(world, project, holder, ELEMENT, shared["id"]).status_code == 404

    base = org_base(world.org["id"])
    collection = make_collection(client, world.token, base, "Org infra", members=[shared["id"]])
    given = grant(client, world.token, base, collection["id"], project_id=project["id"])
    h = auth_headers(world.token)
    offered = client.get(
        f"/api/v1/projects/{project['id']}/modules/stakeholders/relationship-targets?target_type={ELEMENT}", headers=h,
    ).json()
    assert [t["id"] for t in offered] == [shared["id"]]
    made = _uses(world, project, holder, ELEMENT, shared["id"])
    assert made.status_code == 201, made.text
    assert [r["target_id"] for r in _relationships(world, project, holder)] == [shared["id"]]

    client.delete(f"{base}/collections/{collection['id']}/grants/{given['id']}", headers=h)
    assert _relationships(world, project, holder) == []


@pytest.mark.parametrize("written_as", [ELEMENT, RETIRED])
def test_a_use_of_an_element_travels_in_the_project_bundle(client, admin_token, written_as):
    """`written_as` is the target type name the bundle carries: the registered one, or the one reserved for it."""
    world = _world(client, admin_token, "Arch uses bundle")
    project = world.project("Arch uses bundle project")
    holder = _stakeholder(world, project)
    element = make_element(client, world.token, project["id"], "Gateway")
    assert _uses(world, project, holder, ELEMENT, element["id"]).status_code == 201
    h = auth_headers(world.token)
    content = client.get(f"/api/v1/projects/{project['id']}/export", headers=h).content

    # Without the generic section, the module's own section is what restores the link.
    rewritten = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as source, zipfile.ZipFile(rewritten, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "project.json":
                body = json.loads(data)
                [entry] = body["project_stakeholder_relationships"]
                entry["target_type"] = written_as
                body.pop("record_links", None)
                data = json.dumps(body).encode()
            target.writestr(name, data)
    resp = client.post(
        "/api/v1/projects/import", data={"organization_id": world.org["id"], "name": "Arch uses imported"},
        files={"file": ("bundle.zip", rewritten.getvalue(), "application/zip")}, headers=h,
    )
    assert resp.status_code == 201, resp.text
    imported = resp.json()["project"]
    people = client.get(f"/api/v1/projects/{imported['id']}/modules/stakeholders/stakeholders", headers=h).json()
    [copy] = [p for p in people if p["name"] == "Operator"]
    [relationship] = _relationships(world, imported, ("stakeholder", uuid.UUID(copy["id"])))
    assert relationship["target_type"] == ELEMENT and relationship["target_id"] != element["id"]


def test_a_link_type_that_names_a_reserved_type_can_still_be_edited(client, admin_token):
    """`Impacts` may point at the reserved `design`, which no module registers."""
    world = _world(client, admin_token, "Arch reserved edit")
    impacts = world.link_types_by_name()["Impacts"]
    url, h = f"/api/v1/orgs/{world.org['id']}/link-types/{impacts['id']}", auth_headers(world.token)
    names = {"forward_name": "Impacts", "reverse_name": impacts["reverse_name"]}
    edited = client.patch(url, json={**names, "allowed_source_types": ["risk", "decision"]}, headers=h)
    assert edited.status_code == 200, edited.text
    assert edited.json()["allowed_target_types"] == impacts["allowed_target_types"]
    refused = client.patch(url, json={**names, "allowed_target_types": ["nothing_registers_this"]}, headers=h)
    assert refused.status_code == 422


def _targets(organization_id: str, forward_name: str) -> list[str]:
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT allowed_target_types FROM requirement_link_type_definitions "
                 "WHERE organization_id = :o AND forward_name = :n"),
            {"o": uuid.UUID(organization_id), "n": forward_name},
        ).scalar_one()


def test_the_migration_renames_the_type_in_stored_link_types_and_back(client, admin_token):
    world = _world(client, admin_token, "Arch link type migration")
    org_id = world.org["id"]
    before = world.link_types_by_name()
    seeded = {name: before[name]["allowed_target_types"] for name in ("Impacts", "Uses")}
    assert seeded["Impacts"] == ["requirement", "design", ELEMENT]
    command.downgrade(build_alembic_config(), "0258")
    try:
        assert _targets(org_id, "Impacts") == ["requirement", "design", RETIRED]
        # An administrator already added the registered name beside the reserved one.
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE requirement_link_type_definitions SET allowed_target_types = CAST(:v AS jsonb) "
                     "WHERE organization_id = :o AND forward_name = 'Uses'"),
                {"v": json.dumps([ELEMENT, "design", RETIRED]), "o": uuid.UUID(org_id)},
            )
    finally:
        command.upgrade(build_alembic_config(), "head")
    assert _targets(org_id, "Impacts") == seeded["Impacts"]
    assert _targets(org_id, "Uses") == [ELEMENT, "design"]
