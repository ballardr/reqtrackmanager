"""
A project bundle exported before the standard end states imports: the archive flag, the retired status values and the
merged states map onto the current ones, and the helper that maps an archived record agrees with the registered state kinds.
"""

from __future__ import annotations

import io
import json
import zipfile

import pytest

from app.modules.registry import STATE_KIND_ABANDONED, STATE_KIND_APPROVED, STATE_KIND_WITHDRAWN, get_lifecycles
from app.services.bundle_legacy_end import legacy_end_status
from tests.conftest import auth_headers, create_component_and_category, create_org_admin_in, create_project


@pytest.mark.parametrize("artefact_type", sorted(get_lifecycles()))
def test_an_archived_record_maps_to_the_type_end_state_its_kind_names(artefact_type):
    definition = get_lifecycles()[artefact_type][1]
    kinds = definition.state_kinds
    for state, kind in kinds.items():
        mapped = legacy_end_status(artefact_type, state, archived=True)
        assert legacy_end_status(artefact_type, state, archived=False) == state
        if kind in (STATE_KIND_WITHDRAWN, STATE_KIND_ABANDONED) or mapped == state:
            continue
        wanted = STATE_KIND_WITHDRAWN if kind == STATE_KIND_APPROVED else STATE_KIND_ABANDONED
        assert kinds[mapped] == wanted, (artefact_type, state, mapped)


def test_a_project_bundle_written_before_end_states_imports_with_the_current_states(client, admin_token):
    org, token = create_org_admin_in(client, admin_token, "Legacy End Bundle Co")
    project = create_project(client, token, org["id"], "Legacy End Bundle Source")
    component_id, category_id = create_component_and_category(client, token, project["id"])
    headers = auth_headers(token)
    ids = []
    for name in ("In force", "Never approved", "Under review"):
        created = client.post(
            f"/api/v1/projects/{project['id']}/requirements",
            json={"name": name, "component_id": component_id, "category_id": category_id}, headers=headers,
        )
        assert created.status_code == 201, created.text
        ids.append(created.json()["id"])
    assert client.post(f"/api/v1/projects/{project['id']}/requirements/{ids[0]}/approve", json={}, headers=headers).status_code == 200
    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    assert export.status_code == 200

    source = zipfile.ZipFile(io.BytesIO(export.content))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as out:
        for member in source.namelist():
            data = source.read(member)
            if member == "project.json":
                body = json.loads(data)
                by_name = {r["versions"][-1]["name"]: r for r in body["requirements"]}
                by_name["In force"]["is_archived"] = True
                by_name["Never approved"]["is_archived"] = True
                by_name["Under review"]["versions"][-1]["status"] = "reviewed"
                data = json.dumps(body).encode()
            out.writestr(member, data)
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Legacy End Bundle Copy"},
        files={"file": ("bundle.zip", buffer.getvalue(), "application/zip")}, headers=headers,
    )
    assert imported.status_code == 201, imported.text
    listed = client.get(f"/api/v1/projects/{imported.json()['project']['id']}/requirements?include_archived=true", headers=headers).json()
    assert {r["name"]: r["status"] for r in listed} == {
        "In force": "withdrawn", "Never approved": "abandoned", "Under review": "under_review",
    }
