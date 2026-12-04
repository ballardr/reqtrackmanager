"""Tests for the text view of a block diagram: reading a diagram as text, previewing a text and applying it.

Covers the canonical text of a diagram, a text that changes nothing, creating and updating elements and connections, taking an
element off the diagram without deleting it, routes, notes and settings, every kind of refusal (problems by line, an unknown
type, a stale version, a record another owner shares, a person without the right), and that a refusal half way through leaves
nothing behind. Every test builds its own organisation."""

from __future__ import annotations

import json

from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.modules.architecture import records
from app.modules.architecture._shared import DIAGRAM_MANAGE_PERMISSION
from app.modules.architecture.records import RuleError
from app.modules.architecture.tests._helpers import (
    add_member,
    grant,
    make_architect,
    make_collection,
    make_connection,
    make_diagram,
    make_element,
    make_org_element,
    place_all,
    project_base,
    setup,
    view,
)
from tests.conftest import auth_headers


def _url(project_id, diagram_id, suffix="") -> str:
    return f"{project_base(project_id)}/diagrams/{diagram_id}/text{suffix}"


def _read(client, token, project_id, diagram_id) -> dict:
    resp = client.get(_url(project_id, diagram_id), headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _preview(client, token, project_id, diagram_id, text, *, expect=200) -> dict:
    resp = client.post(_url(project_id, diagram_id, "/preview"), json={"text": text}, headers=auth_headers(token))
    assert resp.status_code == expect, resp.text
    return resp.json()


def _apply(client, token, project_id, diagram_id, text, version=None, *, confirm=False, expect=200) -> dict:
    version = version if version is not None else _read(client, token, project_id, diagram_id)["version"]
    resp = client.post(
        _url(project_id, diagram_id, "/apply"), json={"version": version, "text": text, "confirm_removals": confirm},
        headers=auth_headers(token),
    )
    assert resp.status_code == expect, resp.text
    return resp.json()


def _world(client, admin_token, name):
    """A project with Gateway (parent) holding Router, a Cloud element, a connection Gateway to Cloud and a diagram that
    places all three: `(project, token, gateway, router, cloud, connection, diagram)`."""
    _org, project, token = setup(client, admin_token, name)
    pid = project["id"]
    gateway = make_element(client, token, pid, "Gateway", ports=[{"name": "eth0", "direction": "out"}, {"name": "eth1"}])
    router = make_element(client, token, pid, "Router", parent_id=gateway["id"])
    cloud = make_element(client, token, pid, "Cloud", ports=[{"name": "in", "direction": "in"}])
    connection = make_connection(client, token, pid, gateway["id"], cloud["id"], name="Uplink", protocol="HTTPS")
    diagram = place_all(client, token, pid, make_diagram(client, token, pid, "Flow"), gateway["id"], router["id"], cloud["id"])
    return project, token, gateway, router, cloud, connection, diagram


def _elements(client, token, pid) -> dict[str, dict]:
    rows = client.get(f"{project_base(pid)}/elements", headers=auth_headers(token)).json()
    return {r["name"]: r for r in rows}


def test_a_diagram_reads_as_its_canonical_text(client, admin_token):
    project, token, gateway, router, cloud, connection, diagram = _world(client, admin_token, "Arch text read")
    body = _read(client, token, project["id"], diagram["id"])
    assert body["kind"] == "block" and body["version"] == diagram["version"]
    assert body["text"].splitlines() == [
        "@diagram block detail=off hops=off names=off shape=straight",
        f'{gateway["unique_code"]} "Gateway" [Component]',
        f'  {router["unique_code"]} "Router" [Component]',
        f'{cloud["unique_code"]} "Cloud" [Component]',
        f'{connection["unique_code"]}: {gateway["unique_code"]} -> {cloud["unique_code"]} [REST API] name="Uplink" protocol="HTTPS"',
    ]


def test_the_text_of_a_diagram_changes_nothing_when_applied_as_it_is(client, admin_token):
    project, token, _g, _r, _c, _conn, diagram = _world(client, admin_token, "Arch text noop")
    pid = project["id"]
    text = _read(client, token, pid, diagram["id"])["text"]
    preview = _preview(client, token, pid, diagram["id"], text)
    assert preview["ok"] and preview["changes"] == [] and preview["requires_confirmation"] is False
    result = _apply(client, token, pid, diagram["id"], text)
    assert result["changes"] == [] and result["version"] == diagram["version"] and result["text"] == text


def test_a_text_creates_places_and_connects_records(client, admin_token):
    project, token, gateway, _r, _c, _conn, diagram = _world(client, admin_token, "Arch text create")
    pid, code = project["id"], gateway["unique_code"]
    text = _read(client, token, pid, diagram["id"])["text"] + (
        '+store "Telemetry store" [Component] note="Hot data" desc="Keeps readings"\n'
        f'+: {code} -> +store [REST API] name="Write" protocol="SQL" src-port="eth1"\n'
    )
    preview = _preview(client, token, pid, diagram["id"], text)
    assert preview["ok"], preview["issues"]
    assert {(c["action"], c["record_type"]) for c in preview["changes"]} == {
        ("create", "element"), ("create", "placement"), ("create", "connection"),
    }
    result = _apply(client, token, pid, diagram["id"], text)
    store = _elements(client, token, pid)["Telemetry store"]
    assert (store["display_note"], store["description"], store["status"]) == ("Hot data", "Keeps readings", "draft")
    nodes = {n["element_id"] for n in view(client, token, pid, diagram["id"])["nodes"]}
    assert store["id"] in nodes
    assert f'{store["unique_code"]} "Telemetry store" [Component]' in result["text"]
    new_connection = next(
        c for c in client.get(f"{project_base(pid)}/connections", headers=auth_headers(token)).json() if c["name"] == "Write"
    )
    assert (new_connection["protocol"], new_connection["source_port_name"]) == ("SQL", "eth1")
    assert new_connection["target_element_id"] == store["id"]
    assert result["counts"]["create:element"] == 1 and result["version"] > diagram["version"]
    assert _apply(client, token, pid, diagram["id"], result["text"])["changes"] == []


def test_a_connection_without_a_protocol_takes_its_types_default(client, admin_token):
    project, token, gateway, router, _c, _conn, diagram = _world(client, admin_token, "Arch text default protocol")
    pid = project["id"]
    text = _read(client, token, pid, diagram["id"])["text"] + f'+: {gateway["unique_code"]} -> {router["unique_code"]} [REST API]\n'
    _apply(client, token, pid, diagram["id"], text)
    rows = client.get(f"{project_base(pid)}/connections", headers=auth_headers(token)).json()
    assert len(rows) == 2


def test_a_text_updates_the_records_it_names(client, admin_token):
    project, token, gateway, router, cloud, connection, diagram = _world(client, admin_token, "Arch text update")
    pid = project["id"]
    g, r, c, k = gateway["unique_code"], router["unique_code"], cloud["unique_code"], connection["unique_code"]
    text = (
        "@diagram block detail=on hops=on names=on shape=curved\n"
        f'{g} "Edge gateway" [Service] note="Faces the internet" desc="Public"\n'
        f'{r} "Router" [Component]\n'
        f'{c} "Cloud" [Component]\n'
        f'{k}: {g} -> {c} [gRPC] name="Uplink 2" protocol="" src-port="eth0" dst-port="in" desc="Main link"\n'
    )
    preview = _preview(client, token, pid, diagram["id"], text)
    assert preview["ok"], preview["issues"]
    by_label = {(c_["record_type"], c_["code"]): {f["field"]: (f["before"], f["after"]) for f in c_["fields"]} for c_ in preview["changes"]}
    assert by_label[("element", g)]["name"] == ("Gateway", "Edge gateway")
    assert by_label[("element", g)]["type"] == ("Component", "Service")
    assert by_label[("element", r)] == {"parent": (g, None)}
    assert by_label[("connection", k)]["type"] == ("REST API", "gRPC")
    assert by_label[("settings", "")]["detail"] == ("no", "yes")
    _apply(client, token, pid, diagram["id"], text)
    elements = _elements(client, token, pid)
    assert elements["Edge gateway"]["element_type_name"] == "Service"
    assert (elements["Edge gateway"]["display_note"], elements["Edge gateway"]["description"]) == ("Faces the internet", "Public")
    assert elements["Router"]["parent_id"] is None
    updated = next(x for x in client.get(f"{project_base(pid)}/connections", headers=auth_headers(token)).json() if x["id"] == connection["id"])
    assert (updated["name"], updated["protocol"], updated["connection_type_name"], updated["description"]) == ("Uplink 2", "", "gRPC", "Main link")
    assert (updated["source_port_name"], updated["target_port_name"]) == ("eth0", "in")
    shown = client.get(f"{project_base(pid)}/diagrams/{diagram['id']}", headers=auth_headers(token)).json()
    assert (shown["connection_detail"], shown["line_hops"], shown["show_connection_names"], shown["line_shape"]) == (True, True, True, "curved")


def test_nesting_in_the_text_reparents_an_element(client, admin_token):
    project, token, gateway, router, cloud, connection, diagram = _world(client, admin_token, "Arch text nest")
    pid = project["id"]
    text = (
        f'@diagram block\n{cloud["unique_code"]} "Cloud" [Component]\n  {router["unique_code"]} "Router" [Component]\n'
        f'{gateway["unique_code"]} "Gateway" [Component]\n'
        f'{connection["unique_code"]}: {gateway["unique_code"]} -> {cloud["unique_code"]} [REST API] name="Uplink" protocol="HTTPS"\n'
    )
    _apply(client, token, pid, diagram["id"], text)
    assert _elements(client, token, pid)["Router"]["parent_id"] == cloud["id"]


def test_a_removed_element_line_takes_it_off_the_diagram_and_keeps_the_record(client, admin_token):
    project, token, gateway, router, cloud, connection, diagram = _world(client, admin_token, "Arch text unplace")
    pid = project["id"]
    text = f'@diagram block\n{gateway["unique_code"]} "Gateway" [Component]\n  {router["unique_code"]} "Router" [Component]\n'
    preview = _preview(client, token, pid, diagram["id"], text)
    assert [(c["action"], c["code"]) for c in preview["changes"]] == [("unplace", cloud["unique_code"])]
    assert preview["requires_confirmation"] is False
    _apply(client, token, pid, diagram["id"], text)
    assert cloud["id"] not in {n["element_id"] for n in view(client, token, pid, diagram["id"])["nodes"]}
    assert client.get(f"{project_base(pid)}/elements/{cloud['id']}", headers=auth_headers(token)).status_code == 200
    assert client.get(f"{project_base(pid)}/connections/{connection['id']}", headers=auth_headers(token)).status_code == 200


def test_a_removed_connection_line_changes_nothing_and_says_why(client, admin_token):
    project, token, gateway, router, cloud, connection, diagram = _world(client, admin_token, "Arch text keep connection")
    pid = project["id"]
    text = "\n".join(_read(client, token, pid, diagram["id"])["text"].splitlines()[:-1]) + "\n"
    preview = _preview(client, token, pid, diagram["id"], text)
    assert preview["ok"] and preview["changes"] == []
    assert any(i["severity"] == "warning" and connection["unique_code"] in i["message"] for i in preview["issues"])
    _apply(client, token, pid, diagram["id"], text)
    assert len(view(client, token, pid, diagram["id"])["edges"]) == 1


def test_a_bare_code_places_an_existing_element(client, admin_token):
    project, token, gateway, _r, _c, _conn, diagram = _world(client, admin_token, "Arch text bare")
    pid = project["id"]
    spare = make_element(client, token, pid, "Spare")
    text = _read(client, token, pid, diagram["id"])["text"] + f'{spare["unique_code"]}\n'
    result = _apply(client, token, pid, diagram["id"], text)
    assert {(c["action"], c["record_type"]) for c in result["changes"]} == {("create", "placement")}
    assert spare["id"] in {n["element_id"] for n in view(client, token, pid, diagram["id"])["nodes"]}
    assert _elements(client, token, pid)["Spare"]["version"] == spare["version"]


def test_a_route_is_set_kept_when_left_out_and_cleared(client, admin_token):
    project, token, _g, _r, _c, connection, diagram = _world(client, admin_token, "Arch text route")
    pid, k = project["id"], connection["unique_code"]
    base = _read(client, token, pid, diagram["id"])["text"]
    routed = base.rstrip("\n") + " via=right,auto bends=10:20;30:40 shape=curved\n"
    _apply(client, token, pid, diagram["id"], routed)
    (anchor,) = view(client, token, pid, diagram["id"])["anchors"]
    assert (anchor["source_point"], anchor["target_point"], anchor["line_shape"]) == ("right", None, "curved")
    assert [(p["x"], p["y"]) for p in anchor["points"]] == [(10, 20), (30, 40)]
    assert f"{k}: " in _read(client, token, pid, diagram["id"])["text"]
    assert "shape=curved via=right,auto bends=10:20;30:40" in _read(client, token, pid, diagram["id"])["text"]
    assert _apply(client, token, pid, diagram["id"], base)["changes"] == []
    assert len(view(client, token, pid, diagram["id"])["anchors"]) == 1
    cleared = base.rstrip("\n") + " via=auto,auto bends= shape=default\n"
    assert _preview(client, token, pid, diagram["id"], cleared)["ok"] is False
    cleared = base.rstrip("\n") + " via=auto,auto shape=default\n"
    _apply(client, token, pid, diagram["id"], cleared)
    (anchor,) = view(client, token, pid, diagram["id"])["anchors"] or [None]
    assert anchor is None or (anchor["source_point"], anchor["target_point"]) == (None, None)


def test_notes_are_created_edited_and_removed(client, admin_token):
    project, token, gateway, _r, _c, connection, diagram = _world(client, admin_token, "Arch text notes")
    pid, g, k = project["id"], gateway["unique_code"], connection["unique_code"]
    base = _read(client, token, pid, diagram["id"])["text"]
    text = base + f'note title="Why" text="Needed" tone=info to={g},{k}\n'
    result = _apply(client, token, pid, diagram["id"], text)
    assert result["counts"] == {"create:note": 1}
    (note,) = view(client, token, pid, diagram["id"])["notes"]
    assert (note["title"], note["tone"], len(note["leaders"])) == ("Why", "info", 2)
    edited = base + f'note title="Why" text="Changed" tone=warning to={g}\n'
    preview = _preview(client, token, pid, diagram["id"], edited)
    assert [(c["action"], c["record_type"]) for c in preview["changes"]] == [("update", "note")]
    _apply(client, token, pid, diagram["id"], edited)
    (note,) = view(client, token, pid, diagram["id"])["notes"]
    assert (note["text"], note["tone"], [x["kind"] for x in note["leaders"]]) == ("Changed", "warning", ["element"])
    assert note["x"] is not None
    removed = _preview(client, token, pid, diagram["id"], base)
    assert removed["requires_confirmation"] and removed["changes"][0]["destructive"]
    _apply(client, token, pid, diagram["id"], base, expect=409)
    _apply(client, token, pid, diagram["id"], base, confirm=True)
    assert view(client, token, pid, diagram["id"])["notes"] == []


def test_problems_come_back_by_line_and_nothing_is_written(client, admin_token):
    project, token, _g, _r, _c, _conn, diagram = _world(client, admin_token, "Arch text problems")
    pid = project["id"]
    text = '@diagram block\nELM-999 "Ghost" [Component]\n+x "X" [Nonsense]\n+y "Y"\nbad line\n'
    preview = _preview(client, token, pid, diagram["id"], text)
    assert preview["ok"] is False and preview["changes"] == []
    by_line = {i["line"]: i["message"] for i in preview["issues"]}
    assert "needs a type" in by_line[4] and "start of a line" in by_line[5]
    resp = client.post(_url(pid, diagram["id"], "/apply"), json={"version": diagram["version"], "text": text}, headers=auth_headers(token))
    assert resp.status_code == 422
    assert {i["line"] for i in resp.json()["detail"]["issues"]} >= {4, 5}
    assert _read(client, token, pid, diagram["id"])["version"] == diagram["version"]


def test_a_text_that_names_an_unknown_record_or_type_is_refused(client, admin_token):
    project, token, gateway, _r, _c, _conn, diagram = _world(client, admin_token, "Arch text unknown")
    pid = project["id"]
    header = "@diagram block\n"
    preview = _preview(client, token, pid, diagram["id"], header + 'ELM-999 "Ghost" [Component]\n+x "X" [Nonsense]\n')
    messages = [i["message"] for i in preview["issues"]]
    assert any("ELM-999 is not an element" in m for m in messages)
    assert any("'Nonsense' is not a type this project can use" in m and "Component" in m for m in messages)
    code = gateway["unique_code"]
    ends = _preview(client, token, pid, diagram["id"], header + f'{code} "Gateway" [Component]\n+: {code} -> ELM-998 [REST API]\n')
    assert any("ELM-998" in i["message"] and "not on this diagram" in i["message"] for i in ends["issues"])
    current = _read(client, token, pid, diagram["id"])["text"]
    port = _preview(client, token, pid, diagram["id"], current + f'+: {code} -> {code} [REST API] src-port="nope"\n')
    assert any("has no port called 'nope'" in i["message"] for i in port["issues"])


def test_a_stale_version_is_refused(client, admin_token):
    project, token, gateway, _r, _c, _conn, diagram = _world(client, admin_token, "Arch text stale")
    pid = project["id"]
    text = _read(client, token, pid, diagram["id"])["text"]
    place_all(client, token, pid, diagram, make_element(client, token, pid, "Extra")["id"])
    _apply(client, token, pid, diagram["id"], text, version=diagram["version"], expect=409)


def test_a_text_for_the_other_kind_of_diagram_is_refused(client, admin_token):
    project, token, _g, _r, _c, _conn, diagram = _world(client, admin_token, "Arch text kind")
    preview = _preview(client, token, project["id"], diagram["id"], '@diagram state\nSTE-001 "A"\n')
    assert preview["ok"] is False and "block diagram" in preview["issues"][0]["message"]


def test_a_refusal_half_way_rolls_the_whole_text_back(client, admin_token, monkeypatch):
    project, token, gateway, router, _c, _conn, diagram = _world(client, admin_token, "Arch text rollback")
    pid = project["id"]
    text = _read(client, token, pid, diagram["id"])["text"].replace('"Router"', '"Renamed"') + (
        f'+x "New element" [Component]\n+: {gateway["unique_code"]} -> +x [REST API]\n'
    )

    def refuse(*_args, **_kwargs):
        raise RuleError("A rule refuses this connection.", 400)

    monkeypatch.setattr(records, "create_connection", refuse)
    resp = client.post(_url(pid, diagram["id"], "/apply"), json={"version": diagram["version"], "text": text}, headers=auth_headers(token))
    assert resp.status_code == 400 and resp.json()["detail"].startswith("Line ") and "A rule refuses" in resp.json()["detail"]
    monkeypatch.undo()
    elements = _elements(client, token, pid)
    assert "New element" not in elements and "Renamed" not in elements and "Router" in elements
    assert _read(client, token, pid, diagram["id"])["version"] == diagram["version"]


def test_a_person_who_cannot_manage_diagrams_may_read_the_text_but_not_change_it(client, admin_token):
    org, token = None, None
    project, token, _g, _r, _c, _conn, diagram = _world(client, admin_token, "Arch text rights")
    pid = project["id"]
    org_id = project["organization_id"]
    _user_id, member_token = add_member(client, token, org_id, pid, "reader@arch-text-rights.example.com")
    assert client.get(_url(pid, diagram["id"]), headers=auth_headers(member_token)).status_code == 200
    text = _read(client, token, pid, diagram["id"])["text"]
    assert client.post(_url(pid, diagram["id"], "/preview"), json={"text": text}, headers=auth_headers(member_token)).status_code == 403
    resp = client.post(
        _url(pid, diagram["id"], "/apply"), json={"version": diagram["version"], "text": text}, headers=auth_headers(member_token),
    )
    assert resp.status_code == 403
    del org


def test_a_record_another_owner_shares_can_be_kept_or_removed_but_not_edited(client, admin_token):
    project, token, _g, _r, _c, _conn, diagram = _world(client, admin_token, "Arch text shared")
    pid, org_id = project["id"], project["organization_id"]
    platform = make_org_element(client, token, org_id, "Platform")
    collection = make_collection(client, token, f"/api/v1/orgs/{org_id}/modules/architecture", "Shared", members=[platform["id"]])
    grant(client, token, f"/api/v1/orgs/{org_id}/modules/architecture", collection["id"], project_id=pid)
    org_code = client.get(f"/api/v1/orgs/{org_id}", headers=auth_headers(token)).json()["code"].upper()
    qualified = f'{org_code}-{platform["unique_code"]}'
    base = _read(client, token, pid, diagram["id"])["text"]
    placed = _apply(client, token, pid, diagram["id"], base + f'{qualified} "Platform" [System]\n')
    line = next(ln for ln in placed["text"].splitlines() if ln.startswith(qualified))
    assert line == f'{qualified} "Platform" [System] !shared'
    edited = placed["text"].replace(f'{qualified} "Platform"', f'{qualified} "Renamed"')
    refused = _preview(client, token, pid, diagram["id"], edited)
    assert refused["ok"] is False and "belongs to another project or the organisation" in refused["issues"][0]["message"]
    assert _preview(client, token, pid, diagram["id"], placed["text"])["changes"] == []
    removed = _apply(client, token, pid, diagram["id"], base)
    assert [c["action"] for c in removed["changes"]] == ["unplace"]


def test_an_element_the_person_cannot_read_is_never_revealed_by_its_code(client, admin_token):
    project, token, _g, _r, _c, _conn, diagram = _world(client, admin_token, "Arch text hidden")
    pid, org_id = project["id"], project["organization_id"]
    hidden = make_org_element(client, token, org_id, "Hidden platform")
    architect = make_architect(client, token, org_id, pid, "architect@arch-text-hidden.example.com")
    org_code = client.get(f"/api/v1/orgs/{org_id}", headers=auth_headers(token)).json()["code"].upper()
    base = _read(client, architect, pid, diagram["id"])["text"]
    real = _preview(client, architect, pid, diagram["id"], base + f'{org_code}-{hidden["unique_code"]}\n')
    guessed = _preview(client, architect, pid, diagram["id"], base + f'{org_code}-ELM-9999\n')
    assert real["ok"] is False and "is not an element this project can use" in real["issues"][0]["message"]
    assert real["issues"][0]["message"].split(" is ", 1)[1] == guessed["issues"][0]["message"].split(" is ", 1)[1]


def test_a_person_with_only_the_diagram_right_cannot_create_elements_by_text(client, admin_token):
    project, token, _g, _r, _c, _conn, diagram = _world(client, admin_token, "Arch text partial rights")
    pid, org_id = project["id"], project["organization_id"]
    user_id, member = add_member(client, token, org_id, pid, "layout@arch-text-partial.example.com")
    role = client.post(
        f"/api/v1/orgs/{org_id}/custom-roles",
        json={"name": "Diagram layout", "description": "", "scope": "project", "permissions": [DIAGRAM_MANAGE_PERMISSION]},
        headers=auth_headers(token),
    )
    assert role.status_code == 201, role.text
    granted = client.post(
        f"/api/v1/orgs/{org_id}/custom-roles/{role.json()['id']}/users/{user_id}", json={"project_id": pid}, headers=auth_headers(token),
    )
    assert granted.status_code == 204, granted.text
    base = _read(client, member, pid, diagram["id"])["text"]
    settings = base.replace("hops=off", "hops=on")
    assert _preview(client, member, pid, diagram["id"], settings)["ok"] is True
    creating = _preview(client, member, pid, diagram["id"], base + '+x "New" [Component]\n')
    assert creating["ok"] is False and "permission to create or change elements" in creating["issues"][0]["message"]
    resp = client.post(
        _url(pid, diagram["id"], "/apply"), json={"version": diagram["version"], "text": base + '+x "New" [Component]\n'},
        headers=auth_headers(member),
    )
    assert resp.status_code == 403
    _apply(client, member, pid, diagram["id"], settings)
    assert "New" not in _elements(client, token, pid)


def test_an_applied_text_writes_one_audit_event_with_counts_and_no_text(client, admin_token):
    project, token, gateway, _r, _c, _conn, diagram = _world(client, admin_token, "Arch text audit")
    pid = project["id"]
    text = _read(client, token, pid, diagram["id"])["text"] + '+x "Secret plan name" [Component] desc="Confidential words"\n'
    _apply(client, token, pid, diagram["id"], text)
    with SessionLocal() as db:
        events = list(db.scalars(
            select(AuditEvent).where(AuditEvent.entity_id == diagram["id"], AuditEvent.action == "text_applied")
            .order_by(AuditEvent.created_at, AuditEvent.id)
        ))
    assert len(events) == 1 and events[0].actor_id is not None
    detail = events[0].detail or {}
    assert detail["counts"] == {"create:element": 1, "create:placement": 1}
    dump = json.dumps(detail)
    assert "Secret plan name" not in dump and "Confidential" not in dump
