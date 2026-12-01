"""Tests for the generic module hold (`ModuleDefinition.hold_provider`, `modules.registry.project_module_hold`,
`services.module_use`), with a stand-in provider on a module that declares none: a held module is on whatever the
project's switch says, its switch refuses to go off, and only the parts the hold names, with what they require, follow."""

from __future__ import annotations

import dataclasses
import uuid as uuid_lib

from app.database import SessionLocal
from app.modules import registry
from app.modules.registry import ModuleDefinition, ModuleSubComponentDefinition
from app.modules.seams import ModuleHold, ModuleHoldProvider
from app.services import module_use
from tests.conftest import auth_headers, create_org_admin_in, create_project

MODULE = "decisions"


def test_a_hold_keeps_what_its_parts_require():
    definition = ModuleDefinition(
        key="stand_in", name="Stand-in", description="", version="1", default_enabled=False, implemented=True,
        get_router=lambda: None,
        sub_components=(
            ModuleSubComponentDefinition(key="base", name="Base"),
            ModuleSubComponentDefinition(key="middle", name="Middle", requires=("base",)),
            ModuleSubComponentDefinition(key="top", name="Top", requires=("middle",)),
            ModuleSubComponentDefinition(key="apart", name="Apart"),
        ),
    )
    assert registry.with_required_sub_components(definition, {"top", "unknown"}) == {"top", "middle", "base"}
    assert registry.with_required_sub_components(definition, ()) == frozenset()


def test_the_refusal_names_every_source():
    assert module_use.kept_on_message("Matrices", "no_such_module", ["One"]) == (
        "Matrices is kept on for this project by the requirement One and cannot be switched off here."
    )


def test_a_held_module_is_on_and_its_switch_is_locked(client, admin_token, monkeypatch):
    org, token = create_org_admin_in(client, admin_token, f"Module Hold {uuid_lib.uuid4().hex[:8]}")
    headers = auth_headers(token)
    enabled = client.put(
        f"/api/v1/orgs/{org['id']}/modules/{MODULE}", json={"enabled": True, "default_project_enabled": False}, headers=headers,
    )
    assert enabled.status_code == 200, enabled.text
    project = create_project(client, token, org["id"], "Held")
    url = f"/api/v1/projects/{project['id']}/modules/{MODULE}/enablement"
    assert client.get(url, headers=headers).json()["effective_enabled"] is False

    held = {uuid_lib.UUID(project["id"])}
    provider = ModuleHoldProvider(
        source_label="Stand-in rule",
        for_project=lambda _db, project_id: ModuleHold(("Rule A",)) if project_id in held else None,
        for_organization=lambda _db, _org: {project_id: ModuleHold(("Rule A",)) for project_id in held},
    )
    definition = registry.get_module_registry()[MODULE]
    assert definition.hold_provider is None
    monkeypatch.setitem(registry.get_module_registry(), MODULE, dataclasses.replace(definition, hold_provider=provider))

    state = client.get(url, headers=headers).json()
    assert (state["effective_enabled"], state["kept_on_by"], state["kept_on_label"]) == (True, ["Rule A"], "Stand-in rule")
    refused = client.put(url, json={"enabled": False}, headers=headers)
    assert refused.status_code == 409
    assert "by the Stand-in rule Rule A" in refused.json()["detail"]
    db = SessionLocal()
    try:
        organization_id = uuid_lib.UUID(org["id"])
        using = module_use.projects_using(db, organization_id, MODULE)
        assert using == [uuid_lib.UUID(project["id"])]
        assert module_use.kept_on_by(db, organization_id, MODULE, using) == (["Rule A"], "Stand-in rule")
    finally:
        db.close()

    held.clear()
    assert client.get(url, headers=headers).json()["effective_enabled"] is False
