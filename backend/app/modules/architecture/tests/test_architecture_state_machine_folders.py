"""Tests for state machine diagrams in folders: they share the project's diagram folders with block diagrams. Covers filing
on create and edit, one move of both types, deleting a folder, the record table's Folder column and filter, a copy keeping
its folder, the project bundle, and the two gates of the shared tree (each type's sub-component and manage permission).
Every test builds its own organisation."""

from __future__ import annotations

import csv
import io
import json
import zipfile

from app.modules.architecture._shared import DIAGRAM_MANAGE_PERMISSION
from app.modules.architecture.tests._helpers import (
    add_member,
    machine_version,
    make_diagram,
    make_element,
    make_machine,
    project_base,
    setup,
)
from tests.conftest import auth_headers, create_project

MACHINE = "architecture_state_machine_diagram"


def _folder(client, token, project_id, name, *, kind="diagram", parent=None) -> str:
    resp = client.post(
        f"{project_base(project_id)}/{kind}-folders", json={"name": name, "parent_id": parent}, headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _counts(client, token, project_id) -> dict[str, int]:
    resp = client.get(f"{project_base(project_id)}/diagram-folders", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return {f["path"]: f["record_count"] for f in resp.json()}


def _machine(client, token, project_id, machine_id) -> dict:
    resp = client.get(f"{project_base(project_id)}/state-machine-diagrams/{machine_id}", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _move(client, token, project_id, record_ids, folder_id):
    return client.post(
        f"{project_base(project_id)}/diagram-folders/move-records", json={"record_ids": record_ids, "folder_id": folder_id},
        headers=auth_headers(token),
    )


def _switch(client, token, project_id, key, enabled) -> None:
    resp = client.put(
        f"/api/v1/projects/{project_id}/modules/architecture/subcomponents/{key}", json={"enabled": enabled},
        headers=auth_headers(token),
    )
    assert resp.status_code in (200, 204), resp.text


def test_a_state_machine_diagram_is_filed_on_create_and_edit_in_a_diagram_folder_only(client, admin_token):
    org, project, token = setup(client, admin_token, "Arch smd folder fields")
    pid = project["id"]
    element = make_element(client, token, pid, "Controller")["id"]
    folder = _folder(client, token, pid, "Behaviour")
    machine = make_machine(client, token, pid, element, folder_id=folder)
    assert (machine["folder_id"], machine["folder_path"]) == (folder, "Behaviour")

    url = f"{project_base(pid)}/state-machine-diagrams/{machine['id']}"
    renamed = client.put(url, json={"version": machine["version"], "name": "Modes 2"}, headers=auth_headers(token))
    assert renamed.status_code == 200 and renamed.json()["folder_id"] == folder  # a field left out is kept
    top = client.put(url, json={"version": renamed.json()["version"], "folder_id": None}, headers=auth_headers(token))
    assert top.status_code == 200 and top.json()["folder_id"] is None and top.json()["folder_path"] is None

    other = create_project(client, token, org["id"], "Other")
    for unusable in (_folder(client, token, pid, "Parts", kind="element"), _folder(client, token, other["id"], "Foreign")):
        make_machine(client, token, pid, element, folder_id=unusable, expect=400)
        body = {"version": machine_version(client, token, pid, machine["id"]), "folder_id": unusable}
        refused = client.put(url, json=body, headers=auth_headers(token))
        assert refused.status_code == 400


def test_one_move_files_both_types_and_deleting_the_folder_moves_both_up(client, admin_token):
    org, project, token = setup(client, admin_token, "Arch smd folder move")
    pid = project["id"]
    element = make_element(client, token, pid, "Controller")["id"]
    parent = _folder(client, token, pid, "Design")
    folder = _folder(client, token, pid, "Flight", parent=parent)
    block, machine = make_diagram(client, token, pid, "Context"), make_machine(client, token, pid, element)

    moved = _move(client, token, pid, [block["id"], machine["id"]], folder)
    assert moved.status_code == 200 and moved.json() == {"moved": 2}
    after = _machine(client, token, pid, machine["id"])
    assert after["folder_path"] == "Design/Flight" and after["version"] == machine["version"] + 1
    assert _counts(client, token, pid) == {"Design": 0, "Design/Flight": 2}

    foreign_project = create_project(client, token, org["id"], "Other")["id"]
    foreign = make_machine(client, token, foreign_project, make_element(client, token, foreign_project, "Elsewhere")["id"])
    assert _move(client, token, pid, [block["id"], foreign["id"]], None).status_code == 404
    assert _counts(client, token, pid)["Design/Flight"] == 2  # nothing moved with the refused record

    deleted = client.delete(f"{project_base(pid)}/diagram-folders/{folder}", headers=auth_headers(token))
    assert deleted.status_code == 204
    assert _machine(client, token, pid, machine["id"])["folder_path"] == "Design"
    assert _counts(client, token, pid) == {"Design": 2}


def test_the_record_table_has_the_folder_column_and_filter_and_a_copy_keeps_its_folder(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch smd folder table")
    pid = project["id"]
    element = make_element(client, token, pid, "Controller")["id"]
    parent = _folder(client, token, pid, "Design")
    folder = _folder(client, token, pid, "Flight", parent=parent)
    filed = make_machine(client, token, pid, element, "Filed", folder_id=folder)
    make_machine(client, token, pid, element, "Loose")

    def exported(**params) -> dict[str, str]:
        resp = client.get(f"/api/v1/projects/{pid}/records/{MACHINE}/export", params=params, headers=auth_headers(token))
        assert resp.status_code == 200, resp.text
        return {r["name"]: r["folder"] for r in csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig")))}

    assert exported() == {"Filed": "Design/Flight", "Loose": ""}
    assert exported(folder="Design") == {}
    assert exported(folder="Design", subfolders="true") == {"Filed": "Design/Flight"}

    copy = client.post(f"/api/v1/projects/{pid}/records/{MACHINE}/rows/{filed['unique_code']}/copy", json={}, headers=auth_headers(token))
    assert copy.status_code == 201, copy.text
    assert exported(folder="Design/Flight").keys() == {"Filed", "Filed (copy)"}


def test_the_project_bundle_carries_the_folder_of_a_state_machine_diagram(client, admin_token):
    org, project, token = setup(client, admin_token, "Arch smd folder bundle")
    pid = project["id"]
    element = make_element(client, token, pid, "Controller")["id"]
    make_machine(client, token, pid, element, "Filed", folder_id=_folder(client, token, pid, "Behaviour"))
    make_machine(client, token, pid, element, "Loose")
    content = client.get(f"/api/v1/projects/{pid}/export", headers=auth_headers(token)).content
    data = json.loads(zipfile.ZipFile(io.BytesIO(content)).read("project.json"))
    assert {m["name"]: m["folder"] for m in data["architecture_state_machine_diagrams"]} == {"Filed": "Behaviour", "Loose": None}

    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Arch smd folder bundle copy"},
        files={"file": ("bundle.zip", content, "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text
    copies = client.get(f"{project_base(imported.json()['project']['id'])}/state-machine-diagrams", headers=auth_headers(token)).json()
    assert {m["name"]: m["folder_path"] for m in copies} == {"Filed": "Behaviour", "Loose": None}
    assert _counts(client, token, imported.json()["project"]["id"]) == {"Behaviour": 1}


def test_the_shared_tree_stays_while_either_part_is_on_and_counts_and_moves_only_what_is_on(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch smd folder parts")
    pid = project["id"]
    element = make_element(client, token, pid, "Controller")["id"]
    folder = _folder(client, token, pid, "Behaviour")
    make_diagram(client, token, pid, "Context", folder_id=folder)
    machine = make_machine(client, token, pid, element, folder_id=folder)
    assert _counts(client, token, pid) == {"Behaviour": 2}

    _switch(client, token, pid, "architecture_state_machine", False)
    assert _counts(client, token, pid) == {"Behaviour": 1}
    assert _move(client, token, pid, [machine["id"]], None).status_code == 404

    _switch(client, token, pid, "architecture_state_machine", True)
    _switch(client, token, pid, "architecture_diagram", False)
    assert _counts(client, token, pid) == {"Behaviour": 1}
    assert _move(client, token, pid, [machine["id"]], None).json() == {"moved": 1}

    _switch(client, token, pid, "architecture_state_machine", False)
    gone = client.get(f"{project_base(pid)}/diagram-folders", headers=auth_headers(token))
    assert gone.status_code == 404


def test_a_person_who_may_manage_only_block_diagrams_cannot_move_a_state_machine_diagram(client, admin_token):
    org, project, token = setup(client, admin_token, "Arch smd folder rights")
    pid = project["id"]
    element = make_element(client, token, pid, "Controller")["id"]
    folder = _folder(client, token, pid, "Behaviour")
    block, machine = make_diagram(client, token, pid, "Context"), make_machine(client, token, pid, element)
    user_id, member = add_member(client, token, org["id"], pid, "arch.smd.folders@example.com")
    assert _move(client, member, pid, [block["id"]], folder).status_code == 403

    role = client.post(
        f"/api/v1/orgs/{org['id']}/custom-roles",
        json={"name": "Block diagrams only", "description": "", "scope": "project", "permissions": [DIAGRAM_MANAGE_PERMISSION]},
        headers=auth_headers(token),
    )
    assert role.status_code == 201, role.text
    granted = client.post(
        f"/api/v1/orgs/{org['id']}/custom-roles/{role.json()['id']}/users/{user_id}", json={"project_id": pid}, headers=auth_headers(token),
    )
    assert granted.status_code in (200, 201, 204), granted.text
    assert _move(client, member, pid, [block["id"], machine["id"]], folder).status_code == 404
    assert _counts(client, token, pid) == {"Behaviour": 0}
    assert _move(client, member, pid, [block["id"]], folder).json() == {"moved": 1}
