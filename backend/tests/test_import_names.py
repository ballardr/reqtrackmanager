"""A bundle import stores a usable name for every record (`services.import_names`): a blank name becomes "Untitled", an
overlong one is shortened, each is reported, and the records that refer to it by that name still find it."""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Callable
from typing import Any

import pytest

from tests.conftest import auth_headers, create_component_and_category, create_org_admin_in, create_project
from tests.test_name_fields import enable_modules

CS, DM = "modules/context_strategy", "modules/decisions"


def _edited(bundle: bytes, change: Callable[[str, Any], None]) -> bytes:
    """The bundle with `change(entry name, document)` applied to each project and organisation document."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(bundle)) as source, zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name.endswith(("project.json", "org.json")):
                document = json.loads(data)
                change(name, document)
                data = json.dumps(document).encode()
            target.writestr(name, data)
    return out.getvalue()


def _replace(value: Any, swaps: dict[str, str]) -> Any:
    """`value` with every string that equals a key of `swaps` replaced, as a bundle carries a name and its references."""
    if isinstance(value, dict):
        return {k: _replace(v, swaps) for k, v in value.items()}
    if isinstance(value, list):
        return [_replace(v, swaps) for v in value]
    return swaps.get(value, value) if isinstance(value, str) else value


@pytest.fixture
def source(client, admin_token):
    """An organisation and a project whose records, types and groups all have names a test can replace."""
    org, token = create_org_admin_in(client, admin_token, "Source")
    h = auth_headers(token)

    def post(url: str, body: dict[str, Any]) -> dict[str, Any]:
        response = client.post(url, json=body, headers=h)
        assert response.status_code == 201, response.text
        return response.json()

    enable_modules(client, token, org["id"], "decisions", "context_strategy")
    project = create_project(client, token, org["id"], "Source project")
    p, o = f"/api/v1/projects/{project['id']}", f"/api/v1/orgs/{org['id']}"
    component, category = create_component_and_category(client, token, project["id"])
    post(p + "/stages", {"name": "NAME-stage"})
    post(p + "/groups", {"name": "NAME-group"})
    post(o + "/groups", {"name": "NAME-orggroup"})
    action_type = post(p + "/action-types", {"name": "NAME-actiontype"})
    post(p + "/actions", {"title": "NAME-action", "action_type_id": action_type["id"]})
    post(p + "/requirements", {"name": "NAME-requirement", "component_id": component, "category_id": category})
    post(f"{o}/{CS}/pain-point-types", {"name": "NAME-orgtype"})
    local = post(f"{p}/{CS}/pain-point-types", {"name": "NAME-localtype"})
    listed = {t["name"]: t["id"] for t in client.get(f"{p}/{CS}/pain-point-types", headers=h).json()}
    post(f"{p}/{CS}/pain-points", {"title": "NAME-pain", "pain_point_type_id": local["id"]})
    post(f"{p}/{CS}/pain-points", {"title": "Typed by the organisation", "pain_point_type_id": listed["NAME-orgtype"]})
    types = client.get(f"{p}/{DM}/decision-types", headers=h).json()
    post(f"{p}/{DM}", {"title": "NAME-decision", "decision_statement": "s", "decision_type_id": types[0]["id"]})
    return {"client": client, "h": h, "token": token, "org": org, "p": p, "o": o}


_LOCAL = ("stage", "group", "actiontype", "action", "requirement", "localtype", "pain", "decision")


def _import_project(source, bundle: bytes) -> tuple[str, list[str]]:
    response = source["client"].post(
        "/api/v1/projects/import", data={"organization_id": source["org"]["id"], "name": "Copy"},
        files={"file": ("b.zip", bundle, "application/zip")}, headers=source["h"],
    )
    assert response.status_code == 201, response.text
    return response.json()["project"]["id"], response.json()["warnings"]


def _names(source, project_id: str) -> dict[str, list[str]]:
    client, h, p = source["client"], source["h"], f"/api/v1/projects/{project_id}"

    def read(url: str, key: str = "name") -> list[str]:
        response = client.get(p + url, headers=h)
        assert response.status_code == 200, response.text
        return [row[key] for row in response.json()]

    return {
        "stage": read("/stages"), "group": read("/groups"), "actiontype": read("/action-types"), "action": read("/actions", "title"),
        "requirement": read("/requirements"), "localtype": read(f"/{CS}/pain-point-types"), "pain": read(f"/{CS}/pain-points", "title"),
        "decision": read(f"/{DM}", "title"),
    }


def _export(source) -> bytes:
    response = source["client"].get(source["p"] + "/export", headers=source["h"])
    assert response.status_code == 200, response.text
    return response.content


def _with(bundle: bytes, swaps: dict[str, str]) -> bytes:
    def change(_name: str, document: dict[str, Any]) -> None:
        replaced = _replace(document, swaps)
        document.clear()
        document.update(replaced)

    return _edited(bundle, change)


def test_a_project_bundle_with_blank_names_imports_them_as_untitled_and_says_so(source):
    swaps = {f"NAME-{kind}": " " * (n + 1) for n, kind in enumerate(_LOCAL)}
    project_id, warnings = _import_project(source, _with(_export(source), swaps))
    for kind, names in _names(source, project_id).items():
        assert "Untitled" in names, (kind, names)
    assert len([w for w in warnings if "a blank name was imported as 'Untitled'." in w]) >= len(_LOCAL)
    assert any(w.startswith("Requirement SW-PERF-001") for w in warnings), warnings


def test_a_project_bundle_with_overlong_names_shortens_them_to_the_column(source):
    swaps = {f"NAME-{kind}": kind + "x" * 2000 for kind in _LOCAL}
    project_id, warnings = _import_project(source, _with(_export(source), swaps))
    limits = {
        "stage": 255, "group": 255, "actiontype": 100, "action": 500, "requirement": 500, "localtype": 100, "pain": 300, "decision": 300,
    }
    for kind, names in _names(source, project_id).items():
        assert (kind + "x" * 2000)[: limits[kind]] in names, kind
    assert len([w for w in warnings if "was shortened to" in w]) >= len(_LOCAL)
    assert all(len(w) < 400 for w in warnings)


@pytest.mark.parametrize("name", ["  ", "t" * 2000])
def test_a_record_still_finds_the_type_whose_name_was_changed(source, name):
    project_id, _ = _import_project(source, _with(_export(source), {"NAME-actiontype": name, "NAME-localtype": name}))
    client, h, p = source["client"], source["h"], f"/api/v1/projects/{project_id}"
    stored = "Untitled" if not name.strip() else name[:100]
    types = {t["id"]: t["name"] for t in client.get(p + "/action-types", headers=h).json()}
    assert [types[a["action_type_id"]] for a in client.get(p + "/actions", headers=h).json()] == [stored]
    assert list(types.values()).count(stored) == 1
    points = client.get(f"{p}/{CS}/pain-points", headers=h).json()
    assert stored in str(next(x for x in points if x["title"] == "NAME-pain"))


def test_names_that_become_equal_are_numbered_where_a_name_is_used_once(source):
    def change(_name: str, document: dict[str, Any]) -> None:
        document["stages"] = [{"name": n, "sort_order": i} for i, n in enumerate(["  ", "   ", "s" * 300, "s" * 301])]

    project_id, _ = _import_project(source, _edited(_export(source), change))
    assert set(_names(source, project_id)["stage"]) == {"Untitled", "Untitled (2)", "s" * 255, "s" * 251 + " (2)"}


def test_a_sound_bundle_gets_no_warning_and_keeps_its_names(source):
    project_id, warnings = _import_project(source, _export(source))
    assert not [w for w in warnings if "blank name" in w or "shortened" in w]
    for kind, names in _names(source, project_id).items():
        assert f"NAME-{kind}" in names


def test_the_project_name_field_of_an_import_is_checked(source):
    for name in ("   ", "x" * 256):
        response = source["client"].post(
            "/api/v1/projects/import", data={"organization_id": source["org"]["id"], "name": name},
            files={"file": ("b.zip", b"-", "application/zip")}, headers=source["h"],
        )
        assert response.status_code == 422 and response.json()["message"].startswith("Name ")


@pytest.mark.parametrize("name", ["  ", "o" * 2000])
def test_an_organisation_bundle_is_imported_and_merged_with_usable_names(source, admin_token, name):
    client = source["client"]
    exported = client.get(source["o"] + "/export", headers=source["h"])
    assert exported.status_code == 200, exported.text
    bundle = _with(exported.content, {"NAME-orggroup": name, "NAME-orgtype": name, "Source project": name, "Source": name})
    imported = client.post("/api/v1/orgs/import", files={"file": ("o.zip", bundle, "application/zip")}, headers=auth_headers(admin_token))
    assert imported.status_code == 201, imported.text
    body = imported.json()
    blank = not name.strip()
    assert body["organization"]["name"] == ("Untitled" if blank else name[:255])
    assert [w for w in body["warnings"] if ("a blank name" if blank else "was shortened") in w and w.startswith("Project:")]

    target, token = create_org_admin_in(client, admin_token, "Target")
    enable_modules(client, token, target["id"], "decisions", "context_strategy")
    merged = client.post(
        f"/api/v1/orgs/{target['id']}/import/merge", data={"resolutions": "{}"},
        files={"file": ("o.zip", bundle, "application/zip")}, headers=auth_headers(token),
    )
    assert merged.status_code == 200, merged.text
    groups = [g["name"] for g in client.get(f"/api/v1/orgs/{target["id"]}/groups", headers=auth_headers(token)).json()]
    assert ("Untitled" if blank else name[:255]) in groups
    projects = client.get("/api/v1/projects", headers=auth_headers(token)).json()
    copy = next(x for x in projects if x["name"] == ("Untitled" if blank else name[:255]))
    points = client.get(f"/api/v1/projects/{copy['id']}/{CS}/pain-points", headers=auth_headers(token)).json()
    typed = next(x for x in points if x["title"] == "Typed by the organisation")
    assert ("Untitled" if blank else name[:100]) in str(typed)
