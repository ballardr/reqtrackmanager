"""
Module: modules.workflow_capture.tests.test_workflow_capture_interchange

BPMN files in and out, pools and lanes, conversion of a written diagram and the server's drawing: untrusted XML is
refused, content from other tools survives, rows follow the drawing and the outline writes to it, downloads are audited
and gated, and words on a diagram stay words in the SVG.
"""

from __future__ import annotations

import io
import json
import zipfile

from lxml import etree

from app.modules.workflow_capture.bpmn_svg import render_drawing
from app.modules.workflow_capture.bpmn_xml import MAX_XML_BYTES, BpmnDocument
from app.modules.workflow_capture.tests._helpers import (
    add_diagram,
    add_member,
    add_step,
    audit_events,
    built_workflow,
    create_workflow,
    detail,
    grant_project_role,
    make_valid,
    org_base,
    project_base,
    setup,
)
from app.services.report_svg import sanitize_svg
from tests.conftest import auth_headers

_ROOT = '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL">'


def _diagram_url(base: str, workflow_id: str, diagram_id: str) -> str:
    return f"{base}/workflows/{workflow_id}/diagrams/{diagram_id}"


def _import(client, token, base: str, workflow_id: str, xml: str, name: str = "From a file"):
    return client.post(
        f"{base}/workflows/{workflow_id}/diagrams/import", json={"name": name, "xml": xml}, headers=auth_headers(token),
    )


def _drawing(client, token, base: str, workflow_id: str, diagram_id: str) -> dict:
    resp = client.get(f"{_diagram_url(base, workflow_id, diagram_id)}/bpmn", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _file(client, token, base: str, shown: dict, file_format: str):
    diagram = shown["diagram"]
    return client.get(
        f"{_diagram_url(base, diagram['workflow_id'], diagram['id'])}/file", params={"format": file_format},
        headers=auth_headers(token),
    )


def _lanes(shown: dict) -> list[tuple[str, str]]:
    return [(lane["kind"], lane["name"]) for lane in shown["diagram"]["lanes"]]


def _placed(shown: dict) -> dict[str, str | None]:
    """`{step name: lane name}`."""
    lanes = {lane["id"]: lane["name"] for lane in shown["diagram"]["lanes"]}
    return {s["name"]: lanes.get(s["lane_id"]) for s in shown["diagram"]["steps"]}


def _sample_xml(body: str = "", shapes: str = "") -> str:
    """A document of two pools: one with two lanes and a task in each, one empty."""

    def shape(element_id: str, x: int, y: int, width: int, height: int) -> str:
        return (
            f'<bpmndi:BPMNShape id="{element_id}_di" bpmnElement="{element_id}">'
            f'<dc:Bounds x="{x}" y="{y}" width="{width}" height="{height}"/></bpmndi:BPMNShape>'
        )

    return (
        '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" '
        'xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" '
        'xmlns:x="urn:other" id="defs">'
        '<collaboration id="c"><participant id="shop" name="Shop" processRef="p"/>'
        '<participant id="supplier" name="Supplier"/></collaboration>'
        '<process id="p"><laneSet id="ls">'
        '<lane id="buyer" name="Buyer"><flowNodeRef>raise</flowNodeRef></lane>'
        '<lane id="clerk" name="Clerk"><flowNodeRef>file</flowNodeRef></lane></laneSet>'
        '<task id="raise" name="Raise"><extensionElements><x:colour value="red"/></extensionElements></task>'
        '<task id="file" name="File"/><x:loose note="kept"/>'
        f'<sequenceFlow id="f" sourceRef="raise" targetRef="file"/>{body}</process>'
        '<bpmndi:BPMNDiagram id="d"><bpmndi:BPMNPlane id="pl" bpmnElement="c">'
        + shape("shop", 100, 80, 600, 300) + shape("buyer", 130, 80, 570, 150) + shape("clerk", 130, 230, 570, 150)
        + shape("supplier", 100, 440, 600, 80) + shape("raise", 200, 115, 120, 80) + shape("file", 400, 265, 120, 80)
        + shapes + "</bpmndi:BPMNPlane></bpmndi:BPMNDiagram></definitions>"
    )


# --- Import ------------------------------------------------------------------


def test_a_file_that_is_hostile_or_too_large_is_refused_and_adds_no_diagram(client, admin_token):
    org, project, token = setup(client, admin_token, "Import Hostile Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base)
    external = (
        '<?xml version="1.0"?><!DOCTYPE d [<!ENTITY secret SYSTEM "file:///etc/passwd">]>'
        f'{_ROOT}<process id="p"><task id="t" name="&secret;"/></process></definitions>'
    )
    expanding = (
        '<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
        f'{_ROOT}<process id="p"><task id="t" name="&b;"/></process></definitions>'
    )
    remote = f'<?xml version="1.0"?><!DOCTYPE d SYSTEM "http://example.invalid/d.dtd">{_ROOT}</definitions>'
    for xml in (external, expanding, remote, "<html/>", "not xml"):
        resp = _import(client, token, base, workflow["id"], xml)
        assert resp.status_code == 400, (xml[:50], resp.text)
        assert "root:" not in resp.text
    oversize = f'{_ROOT}<!--{"x" * MAX_XML_BYTES}--></definitions>'
    assert _import(client, token, base, workflow["id"], oversize).status_code == 422
    assert detail(client, token, base, workflow["id"])["diagrams"] == []


def test_an_imported_file_becomes_lanes_steps_and_connections_and_keeps_the_rest(client, admin_token):
    org, project, token = setup(client, admin_token, "Import Kept Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base)
    xml = _sample_xml(
        body='<dataStoreReference id="store" name="Orders"/>'
             '<sequenceFlow id="bad" sourceRef="file" targetRef="note"/><textAnnotation id="note"><text>n</text></textAnnotation>',
        shapes='<bpmndi:BPMNShape id="store_di" bpmnElement="store"><dc:Bounds x="600" y="115" width="50" height="50"/>'
               "</bpmndi:BPMNShape>",
    )
    made = _import(client, token, base, workflow["id"], xml)
    assert made.status_code == 201, made.text
    shown = made.json()
    assert shown["diagram"]["kind"] == "bpmn"
    assert _lanes(shown) == [("pool", "Shop"), ("lane", "Buyer"), ("lane", "Clerk"), ("pool", "Supplier")]
    assert _placed(shown)["Raise"] == "Buyer" and _placed(shown)["File"] == "Clerk"
    assert all(s["unique_code"] for s in shown["diagram"]["steps"])
    assert [f["diagram_element_id"] for f in shown["diagram"]["flows"]] == ["f"]
    # Warnings count what was not carried over and hold no words of the file.
    assert len(shown["warnings"]) == 2 and not any("Orders" in w for w in shown["warnings"])
    for kept in ('value="red"', 'note="kept"', 'id="store"', 'id="bad"'):
        assert kept in shown["xml"], kept

    # The stored document saves again unchanged, the connection that arrived broken included.
    resaved = client.put(
        f"{_diagram_url(base, workflow['id'], shown['diagram']['id'])}/bpmn",
        json={"row_version": shown["diagram"]["row_version"], "xml": shown["xml"]}, headers=auth_headers(token),
    )
    assert resaved.status_code == 200, resaved.text
    assert resaved.json()["diagram"] == shown["diagram"]

    events = [e for e in audit_events(workflow["id"]) if e.action == "diagram_imported"]
    assert len(events) == 1
    written = json.dumps(events[0].detail)
    assert "definitions" not in written and "Raise" not in written
    again = _import(client, token, base, workflow["id"], xml)
    assert again.status_code == 400, again.text


# --- Pools and lanes ---------------------------------------------------------


def test_the_outline_writes_pools_and_lanes_to_the_drawing(client, admin_token):
    org, project, token = setup(client, admin_token, "Lanes Outline Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base)
    diagram = add_diagram(client, token, base, workflow["id"], "Process", kind="bpmn")
    url = _diagram_url(base, workflow["id"], diagram["id"])
    first = add_step(client, token, base, workflow["id"], diagram["id"], "Raise")

    def shown() -> dict:
        return _drawing(client, token, base, workflow["id"], diagram["id"])

    def new_lane(name: str, kind: str = "lane") -> dict:
        resp = client.post(f"{url}/lanes", json={"name": name, "kind": kind}, headers=headers)
        assert resp.status_code == 201, resp.text
        return resp.json()

    buyer = new_lane("Buyer")
    assert _lanes(shown()) == [("pool", "Process"), ("lane", "Buyer")]
    assert _placed(shown())["Raise"] == "Buyer"
    clerk = new_lane("Clerk")
    second = add_step(client, token, base, workflow["id"], diagram["id"], "File", lane_id=clerk["id"])
    document = BpmnDocument.from_text(shown()["xml"])
    assert {n.name: n.lane for n in document.nodes()}["File"] == clerk["diagram_element_id"]

    made = client.post(
        f"{url}/flows", json={"source_step_id": first["id"], "target_step_id": second["id"]}, headers=headers,
    )
    assert made.status_code == 201, made.text
    renamed = client.put(f"{url}/lanes/{clerk['id']}", json={"name": "Accounts"}, headers=headers)
    assert renamed.status_code == 200, renamed.text
    moved_up = client.put(f"{url}/lanes/{clerk['id']}", json={"position": 1}, headers=headers)
    assert moved_up.status_code == 200, moved_up.text
    assert _lanes(shown()) == [("pool", "Process"), ("lane", "Accounts"), ("lane", "Buyer")]
    document = BpmnDocument.from_text(shown()["xml"])
    accounts, buying = document.bounds(clerk["diagram_element_id"]), document.bounds(buyer["diagram_element_id"])
    assert accounts is not None and buying is not None and accounts[1] < buying[1]
    changed_kind = client.put(f"{url}/lanes/{clerk['id']}", json={"kind": "pool"}, headers=headers)
    assert changed_kind.status_code == 400

    # Moving a step to another pool turns its sequence connection into a message connection, with the same row.
    other = new_lane("Supplier", "pool")
    flow_before = shown()["diagram"]["flows"][0]
    moved = client.put(
        f"{base}/steps/{second['id']}", json={"row_version": 1, "lane_id": other["id"]}, headers=headers,
    )
    assert moved.status_code == 200, moved.text
    flow_after = shown()["diagram"]["flows"][0]
    assert (flow_after["id"], flow_after["flow_kind"]) == (flow_before["id"], "message")
    assert _placed(shown())["File"] == "Supplier"

    occupied = client.delete(f"{url}/lanes/{other['id']}", headers=headers)
    assert occupied.status_code == 400, occupied.text
    assert client.delete(f"{url}/lanes/{buyer['id']}", headers=headers).status_code == 204
    assert ("lane", "Buyer") not in _lanes(shown()) and _placed(shown())["Raise"] == "Accounts"


# --- Converting a written diagram --------------------------------------------


def test_a_written_diagram_converts_keeping_its_steps_codes_and_a_version(client, admin_token):
    org, project, token = setup(client, admin_token, "Convert Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, diagram, first, second = built_workflow(client, token, base)
    url = _diagram_url(base, workflow["id"], diagram["id"])
    lane = client.post(f"{url}/lanes", json={"name": "Buyer"}, headers=headers).json()

    document = BpmnDocument.empty()
    raise_id = document.add_node("user_task", "Raise the order")
    approve_id = document.add_node("task", "Approve the order")
    flow_id = document.add_link("sequence", raise_id, approve_id, "Submitted")
    from app.modules.workflow_capture import bpmn_lanes

    lane_element = bpmn_lanes.add_lane(document, "Buyer", "Outline")
    row_version = next(d for d in detail(client, token, base, workflow["id"])["diagrams"])["row_version"]
    body = {
        "row_version": row_version, "xml": document.to_text(),
        "placed": {raise_id: first["id"], approve_id: second["id"]}, "placed_lanes": {lane_element: lane["id"]},
    }
    assert client.post(f"{url}/convert", json={**body, "row_version": row_version + 7}, headers=headers).status_code == 409
    wrong = {**body, "placed_lanes": {"nothing": lane["id"]}}
    assert client.post(f"{url}/convert", json=wrong, headers=headers).status_code == 400

    converted = client.post(f"{url}/convert", json=body, headers=headers)
    assert converted.status_code == 200, converted.text
    shown = converted.json()
    assert shown["diagram"]["kind"] == "bpmn"
    steps = {s["id"]: s for s in shown["diagram"]["steps"]}
    assert steps[first["id"]]["unique_code"] == first["unique_code"]
    assert steps[first["id"]]["diagram_element_id"] == raise_id and len(steps) == 2
    assert [f["diagram_element_id"] for f in shown["diagram"]["flows"]] == [flow_id]
    kept_lane = next(row for row in shown["diagram"]["lanes"] if row["kind"] == "lane")
    assert (kept_lane["id"], kept_lane["diagram_element_id"]) == (lane["id"], lane_element)
    versions = client.get(f"{base}/workflows/{workflow['id']}/versions", headers=headers).json()
    assert [v["event"] for v in versions] == ["before_conversion"]
    assert client.post(f"{url}/convert", json=body, headers=headers).status_code == 400


# --- Downloads ---------------------------------------------------------------


def test_a_download_is_audited_and_gated_and_a_bpmn_file_imports_again(client, admin_token):
    org, project, token = setup(client, admin_token, "Download Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base)
    shown = _import(client, token, base, workflow["id"], _sample_xml()).json()

    as_bpmn = _file(client, token, base, shown, "bpmn")
    assert as_bpmn.status_code == 200, as_bpmn.text
    assert as_bpmn.headers["content-disposition"].startswith("attachment")
    assert as_bpmn.headers["x-content-type-options"] == "nosniff"
    again = _import(client, token, base, workflow["id"], as_bpmn.text, "Imported again")
    assert again.status_code == 201, again.text
    assert _placed(again.json()) == _placed(shown) and _lanes(again.json()) == _lanes(shown)

    as_svg = _file(client, token, base, shown, "svg")
    assert as_svg.headers["content-type"].startswith("image/svg+xml")
    for word in ("Shop", "Buyer", "Supplier", "Raise", "File"):
        assert word in as_svg.text
    exports = [e for e in audit_events(project["id"]) if e.action == "records_exported"]
    assert [e.detail["format"] for e in exports if e.detail] == ["bpmn", "svg"]
    assert "Raise" not in json.dumps([e.detail for e in exports])

    user_id, member = add_member(client, token, org["id"], project["id"], "download.member@example.com")
    assert _file(client, member, base, shown, "svg").status_code == 200
    assert _import(client, member, base, workflow["id"], _sample_xml(), "No").status_code == 403
    grant_project_role(client, token, project["id"], user_id, "workflow_author")
    assert _import(client, member, base, workflow["id"], _sample_xml(), "Yes").status_code == 201
    _, other_project, other_token = setup(client, admin_token, "Download Outsider Co")
    assert _file(client, other_token, base, shown, "svg").status_code in (403, 404)
    assert _file(client, other_token, project_base(other_project["id"]), shown, "svg").status_code == 404


def test_an_organisation_diagram_downloads_in_a_project_as_the_active_version(client, admin_token):
    org, project, token = setup(client, admin_token, "Download Org Co")
    company = org_base(org["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, company)
    shown = _import(client, token, company, workflow["id"], _sample_xml()).json()
    make_valid(client, token, company, workflow["id"])
    activated = client.post(
        f"{company}/workflows/{workflow['id']}/transition",
        json={"to": "active", "row_version": detail(client, token, company, workflow["id"])["row_version"]},
        headers=headers,
    )
    assert activated.status_code == 200, activated.text
    step = next(s for s in shown["diagram"]["steps"] if s["name"] == "Raise")
    row_version = next(s for s in detail(client, token, company, workflow["id"])["diagrams"][0]["steps"] if s["id"] == step["id"])
    changed = client.put(
        f"{company}/steps/{step['id']}", json={"row_version": row_version["row_version"], "name": "Proposed wording"},
        headers=headers,
    )
    assert changed.status_code == 200, changed.text

    base = project_base(project["id"])
    served = _file(client, token, base, shown, "svg")
    assert served.status_code == 200, served.text
    assert "Raise" in served.text and "Proposed" not in served.text


def test_words_on_a_diagram_stay_words_in_the_drawing(client, admin_token):
    hostile = '<script>alert(1)</script>" onload="x'
    document = BpmnDocument.empty()
    first = document.add_node("task", hostile)
    second = document.add_node("end_event", "<image href='http://example.invalid/x'/>")
    document.add_link("sequence", first, second, "]]><a href='javascript:x'>")
    from app.modules.workflow_capture import bpmn_lanes

    bpmn_lanes.add_lane(document, "<foreignObject/>", "</svg><svg onload=alert(1)>")
    svg = render_drawing(document)
    root = etree.fromstring(svg.encode())
    tags = {element.tag.rsplit("}", 1)[-1] for element in root.iter()}
    assert tags <= {"svg", "g", "rect", "line", "circle", "path", "polygon", "polyline", "text"}, tags
    assert not any(str(name).startswith("on") or name == "href" for element in root.iter() for name in element.attrib)
    assert "alert(1)" in "".join(str(text) for text in root.itertext())
    # The product's own SVG check passes it through with its words.
    cleaned = sanitize_svg(svg)
    assert "alert(1)" in "".join(str(text) for text in etree.fromstring(cleaned.encode()).itertext())
    assert render_drawing(document) == svg


# --- Versions and bundles ----------------------------------------------------


def test_versions_and_bundles_carry_pools_and_lanes(client, admin_token):
    org, project, token = setup(client, admin_token, "Lanes Bundle Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base)
    shown = _import(client, token, base, workflow["id"], _sample_xml()).json()
    diagram_id = shown["diagram"]["id"]
    kept = client.post(f"{base}/workflows/{workflow['id']}/versions", json={}, headers=headers)
    assert kept.status_code == 201, kept.text

    url = _diagram_url(base, workflow["id"], diagram_id)
    buyer = next(row for row in shown["diagram"]["lanes"] if row["name"] == "Buyer")
    assert client.delete(f"{url}/lanes/{buyer['id']}", headers=headers).status_code == 204
    restored = client.post(
        f"{base}/workflows/{workflow['id']}/versions/{kept.json()['id']}/restore",
        json={"row_version": detail(client, token, base, workflow["id"])["row_version"]}, headers=headers,
    )
    assert restored.status_code == 200, restored.text
    after = _drawing(client, token, base, workflow["id"], diagram_id)
    assert _lanes(after) == _lanes(shown) and _placed(after) == _placed(shown)
    assert {row["diagram_element_id"] for row in after["diagram"]["lanes"]} == {"shop", "buyer", "clerk", "supplier"}

    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    assert export.status_code == 200, export.text
    assert zipfile.is_zipfile(io.BytesIO(export.content))
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Lanes Bundle Copy"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=headers,
    )
    assert imported.status_code in (200, 201), imported.text
    body = imported.json()
    copy_base = project_base(body.get("project", body)["id"])
    listed = client.get(f"{copy_base}/workflows", headers=headers).json()
    copy = detail(client, token, copy_base, listed[0]["id"])
    drawing = _drawing(client, token, copy_base, copy["id"], copy["diagrams"][0]["id"])
    assert _lanes(drawing) == _lanes(shown) and _placed(drawing) == _placed(shown)
    assert {row["diagram_element_id"] for row in drawing["diagram"]["lanes"]} == {"shop", "buyer", "clerk", "supplier"}
