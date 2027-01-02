"""
Module: tests.test_record_rights_core

The record rights mechanism of core: every registered type states its rights or why it has none, the organisation's route, the
rights on an action, and a template project.
"""

from __future__ import annotations

import uuid

import pytest

from app.database import SessionLocal
from app.models.project import Project
from app.modules.registry import (
    get_all_registered_artefact_types,
    get_module_registry,
    get_no_record_rights_types,
    get_record_rights_provider,
    get_record_table_providers,
)
from app.services.record_rights_core import CORE_NO_RECORD_RIGHTS, CORE_RECORD_RIGHTS
from tests.db_helpers import must_get
from tests.rights_helpers import FILE, RightsWorld


def test_every_type_states_its_rights_or_why_it_has_none():
    """A new type declares `ModuleDefinition.record_rights`, or gives its reason in `no_record_rights`."""
    reasons = get_no_record_rights_types()
    for artefact_type in sorted(get_all_registered_artefact_types()):
        stated = get_record_rights_provider(artefact_type) is not None
        assert stated != (artefact_type in reasons), f"{artefact_type} needs record rights or a reason, and not both"
        assert stated or len(reasons[artefact_type]) > 20, artefact_type


def test_rights_and_reasons_are_declared_by_the_owner_of_the_type():
    owned: set[str] = set()
    for definition in get_module_registry().values():
        types = set(definition.artefact_types)
        assert set(definition.record_rights) | set(definition.no_record_rights) <= types
        owned |= types
    assert not (set(CORE_RECORD_RIGHTS) | set(CORE_NO_RECORD_RIGHTS)) & owned
    assert set(get_no_record_rights_types()) <= get_all_registered_artefact_types()


def test_a_type_the_organisation_can_own_states_its_rights_there():
    for artefact_type, table in get_record_table_providers().items():
        provider = get_record_rights_provider(artefact_type)
        if provider is not None:
            assert (provider.held_in_organization is not None) is (table.organization is not None), artefact_type


@pytest.fixture
def world(client, admin_token) -> RightsWorld:
    """An organisation and project with Stakeholders on, whose records the organisation can own."""
    return RightsWorld(client, admin_token, "stakeholders")


def test_the_rights_on_an_action_are_what_its_routes_allow(world):
    def operations(record_id: str):
        base = f"/actions/{record_id}"
        stored = world.ok(world.send("GET", world.project_path(base), None, world.token))
        return {"edit": (
            ("PATCH", base, {"title": "Measure it", "action_type_id": stored["action_type_id"]}),
            ("PUT", f"{base}/results", {"result": "passed"}), ("POST", f"{base}/files", FILE),
        )}

    world.check("requirement_action", lambda: world.record("requirement_action"), operations, {
        "member": (world.person()[1], frozenset()),
        "stakeholder": (world.person(project_role="stakeholder")[1], frozenset({"edit"})),
    })


def _organization_persona(world: RightsWorld) -> str:
    """A new persona of the organisation."""
    base = world.org_path("/modules/stakeholders")
    types = world.ok(world.send("GET", f"{base}/persona-types", None, world.token))
    return world.ok(world.send("POST", f"{base}/personas", {"name": "Operator", "persona_type_id": types[0]["id"]}, world.token))["id"]


def test_the_organisations_route_answers_for_its_own_records_only(world, client, admin_token):
    shared, own = _organization_persona(world), world.record("persona")
    other = RightsWorld(client, admin_token, "stakeholders")

    def status(scope: RightsWorld, artefact_type: str, record_id: str, token: str) -> int:
        return world.send("GET", scope.org_path(f"/artefacts/{artefact_type}/{record_id}/rights"), None, token).status_code

    assert status(world, "persona", shared, world.token) == 200
    assert status(world, "persona", own, world.token) == 404
    assert status(world, "persona", str(uuid.uuid4()), world.token) == 404
    assert status(other, "persona", shared, other.token) == 404
    assert status(world, "persona", shared, other.token) == 403
    assert status(world, "persona", shared, admin_token) == 403


def test_a_template_is_read_only_below_its_managers(world):
    _, owner = world.person(("stakeholders", "persona_owner"))
    record_id = world.record("persona")
    assert "edit" in world.told("persona", record_id, owner)
    with SessionLocal() as db:
        must_get(db, Project, uuid.UUID(world.project["id"])).is_template = True
        db.commit()
    assert world.told("persona", record_id, owner) == set()
    assert "edit" in world.told("persona", record_id, world.token)
    refused = world.send("POST", world.project_path(f"/modules/stakeholders/personas/{record_id}/activate"), {}, owner)
    assert refused.status_code == 403
