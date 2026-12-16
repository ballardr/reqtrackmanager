"""
Module: modules.workflow_capture.tests.test_workflow_capture_views

The pictures and files a workflow's views give and take: the BPMN view as a file and a picture, the Blueprint view as a
picture, a hidden view having none, and a BPMN file becoming a new draft workflow (the preview, what is left out, hostile
files, and a workflow written out and read back). Each test has its own organisation.
"""

from __future__ import annotations

from app.modules.workflow_capture.bpmn_xml import BpmnDocument
from app.modules.workflow_capture.tests._helpers import (
    add_flow,
    add_member,
    add_step,
    audit_events,
    create_workflow,
    detail,
    grant_project_role,
    org_base,
    project_base,
    setup,
)
from tests.conftest import auth_headers
from tests.db_helpers import audit_detail

_NS = (
    'xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" '
    'xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI"'
)


def _lane(client, token, base: str, workflow_id: str, name: str, **fields) -> dict:
    resp = client.post(f"{base}/workflows/{workflow_id}/lanes", json={"name": name, **fields}, headers=auth_headers(token))
    assert resp.status_code == 201, resp.text
    return resp.json()


def _bpmn_workflow(client, token, base: str, title: str = "Order to cash") -> dict:
    """A workflow with two pools, a lane, a gateway with two branches, a failure path, a note and a step with children,
    returned as `{"workflow", "ids"}` where `ids` maps each step's name to its id."""
    workflow = create_workflow(client, token, base, title)
    wid = workflow["id"]
    customer = _lane(client, token, base, wid, "Customer", kind="pool")
    shop = _lane(client, token, base, wid, "Shop", kind="pool")
    sales = _lane(client, token, base, wid, "Sales", pool_id=shop["id"])
    ids: dict[str, str] = {}

    def step(name: str, **fields) -> None:
        ids[name] = add_step(client, token, base, wid, name, **fields)["id"]

    step("Place order", step_type="user_task", lane_id=customer["id"])
    step("Order placed", step_type="event", flow_role="end")
    step("Check stock", step_type="exclusive_gateway", lane_id=sales["id"])
    step("Ship", step_type="task")
    step("Backorder", step_type="task")
    step("Pack", step_type="task", parent_step_id=ids["Ship"])
    step("Label", step_type="task", parent_step_id=ids["Ship"])
    step("Policy", step_type="annotation", lane_id=sales["id"])
    add_flow(client, token, base, wid, ids["Check stock"], ids["Ship"], label="in stock")
    add_flow(client, token, base, wid, ids["Check stock"], ids["Backorder"], label="no stock")
    add_flow(client, token, base, wid, ids["Ship"], ids["Backorder"], flow_kind="failure", label="lost")
    add_flow(client, token, base, wid, ids["Policy"], ids["Ship"], flow_kind="association")
    return {"workflow": workflow, "ids": ids}


def _shape(content: dict) -> dict:
    """A workflow's content by names: each step's type, parent, pool and lane, and every connection, explicit and implied."""
    names = {s["id"]: s["name"] for s in content["steps"]}
    steps = {
        s["name"]: (
            s["step_type"], names.get(s["parent_step_id"]), s["pool_name"], s["lane_name"],
        )
        for s in content["steps"]
    }
    flows = {(names[f["source_step_id"]], names[f["target_step_id"]], f["flow_kind"], f.get("label", "")) for f in content["flows"]}
    implied = {(names[f["source_step_id"]], names[f["target_step_id"]], f["flow_kind"], "") for f in content["implied_flows"]}
    return {"steps": steps, "connections": flows | implied}


def _preview(client, token, base: str, xml: str, **fields):
    return client.post(f"{base}/workflows/import-bpmn/preview", json={"xml": xml, **fields}, headers=auth_headers(token))


def _import(client, token, base: str, xml: str, **fields):
    return client.post(f"{base}/workflows/import-bpmn", json={"xml": xml, **fields}, headers=auth_headers(token))


def test_the_bpmn_view_downloads_as_a_file_a_picture_and_the_download_is_audited(client, admin_token):
    org, project, token = setup(client, admin_token, "WF View Co")
    base = project_base(project["id"])
    built = _bpmn_workflow(client, token, base)
    wid = built["workflow"]["id"]

    file = client.get(f"{base}/workflows/{wid}/views/bpmn", headers=auth_headers(token))
    assert file.status_code == 200, file.text
    assert file.headers["content-type"].startswith("application/xml")
    assert "attachment" in file.headers["content-disposition"]
    document = BpmnDocument.from_text(file.text)
    assert {n.name for n in document.nodes()} >= {"Place order", "Check stock", "Ship", "Pack", "Label", "Backorder"}
    assert {c.name for c in document.containers()} == {"Customer", "Shop", "Sales"}
    assert "WFL-" not in file.text and "STP-" not in file.text

    picture = client.get(f"{base}/workflows/{wid}/views/bpmn?format=svg", headers=auth_headers(token))
    assert picture.status_code == 200 and picture.headers["content-type"].startswith("image/svg+xml")
    assert picture.text.startswith("<svg") and "Check stock" in picture.text
    # A sub-process is drawn closed, so its children are not in the picture.
    assert "Label" not in picture.text

    event = next(e for e in audit_events(project["id"]) if e.action == "records_exported")
    assert audit_detail(event)["record_type"] == "workflow" and audit_detail(event)["format"] in ("bpmn", "svg")
    assert "Check stock" not in str(audit_detail(event))


def test_the_blueprint_view_downloads_as_a_picture_and_a_hidden_view_has_none(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Hidden Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    built = _bpmn_workflow(client, token, base)
    wid = built["workflow"]["id"]
    assert client.post(f"{base}/workflows/{wid}/areas/standard", headers=headers).status_code in (200, 201)

    blueprint = client.get(f"{base}/workflows/{wid}/views/blueprint", headers=headers)
    assert blueprint.status_code == 200 and blueprint.text.startswith("<svg")
    assert client.get(f"{base}/workflows/{wid}/views/bpmn?format=bpmn", headers=headers).status_code == 200

    hidden = client.put(f"{base}/workflows/{wid}/views", json={"hidden_views": ["bpmn"]}, headers=headers)
    assert hidden.status_code == 200, hidden.text
    for path in ("views/bpmn", "views/bpmn?format=svg"):
        assert client.get(f"{base}/workflows/{wid}/{path}", headers=headers).status_code == 400
    assert client.get(f"{base}/workflows/{wid}/views/blueprint", headers=headers).status_code == 200


def test_the_blueprint_markers_list_the_tags_of_marked_steps_and_a_hidden_view_has_none(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Marker Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    built = _bpmn_workflow(client, token, base)
    wid, ids = built["workflow"]["id"], built["ids"]
    assert client.get(f"{base}/workflows/{wid}/markers", headers=headers).json() == []

    tagged = client.put(
        f"/api/v1/projects/{project['id']}/artefacts/workflow_step/{ids['Backorder']}/tags", json={"tags": ["Hot"]},
        headers=headers,
    )
    assert tagged.status_code == 200, tagged.text
    markers = client.get(f"{base}/workflows/{wid}/markers", headers=headers).json()
    assert [(m["step_id"], m["tags"], m["pain_points"]) for m in markers] == [(ids["Backorder"], ["Hot"], [])]

    hidden = client.put(f"{base}/workflows/{wid}/views", json={"hidden_views": ["blueprint"]}, headers=headers)
    assert hidden.status_code == 200, hidden.text
    assert client.get(f"{base}/workflows/{wid}/markers", headers=headers).status_code == 400


def test_a_workflow_written_as_bpmn_and_imported_again_has_the_same_steps_and_connections(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Round Co")
    base = project_base(project["id"])
    built = _bpmn_workflow(client, token, base)
    wid = built["workflow"]["id"]
    before = _shape(detail(client, token, base, wid)["content"])
    file = client.get(f"{base}/workflows/{wid}/views/bpmn", headers=auth_headers(token)).text

    shown = _preview(client, token, base, file)
    assert shown.status_code == 200, shown.text
    preview = shown.json()
    assert (preview["pools"], preview["lanes"], preview["steps"]) == (2, 1, len(before["steps"]))
    assert preview["warnings"] == []

    made = _import(client, token, base, file, title="Round trip")
    assert made.status_code == 201, made.text
    imported = made.json()
    assert imported["status"] == "draft" and imported["title"] == "Round trip" and imported["id"] != wid
    assert _shape(imported["content"]) == before


def test_an_import_preview_says_what_is_left_out_and_writes_nothing(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Preview Co")
    base = project_base(project["id"])
    xml = f"""<?xml version="1.0"?>
<definitions {_NS} id="D" targetNamespace="x" name="Supplier onboarding">
  <process id="P" name="Onboarding">
    <startEvent id="S"><signalEventDefinition/></startEvent>
    <task id="T1" name="Collect details"><documentation>Ask for the registration number.</documentation></task>
    <callActivity id="C1" name="Check credit" calledElement="Credit"/>
    <endEvent id="E" name="Done"/>
    <sequenceFlow id="F1" sourceRef="S" targetRef="T1"/>
    <sequenceFlow id="F2" sourceRef="T1" targetRef="C1"/>
    <sequenceFlow id="F3" sourceRef="C1" targetRef="E"/>
    <group id="G1"/>
    <extensionElements><vendor xmlns="urn:v" note="x"/></extensionElements>
  </process>
  <bpmndi:BPMNDiagram id="BD"><bpmndi:BPMNPlane id="BP" bpmnElement="P"/></bpmndi:BPMNDiagram>
</definitions>"""
    before = client.get(f"{base}/workflows", headers=auth_headers(token)).json()
    shown = _preview(client, token, base, xml)
    assert shown.status_code == 200, shown.text
    body = shown.json()
    assert body["title"] == "Supplier onboarding"
    assert body["steps"] == 4
    dropped = {d["kind"]: d["count"] for d in body["dropped"]}
    assert dropped["event definitions"] == 1
    assert dropped["calls to other processes"] == 1
    assert dropped["vendor extension elements"] == 1
    assert dropped["groups"] == 1
    assert body["positions_discarded"] is True
    assert client.get(f"{base}/workflows", headers=auth_headers(token)).json() == before

    made = _import(client, token, base, xml)
    assert made.status_code == 201, made.text
    steps = {s["name"]: s for s in made.json()["content"]["steps"]}
    assert steps["Collect details"]["description"] == "Ask for the registration number."
    # A call activity becomes a task with no call target.
    assert steps["Check credit"]["step_type"] == "task" and steps["Check credit"]["call"] is None
    # The order of the steps implies every connection of the file, so none is stored.
    assert made.json()["content"]["flows"] == []
    assert len(made.json()["content"]["implied_flows"]) == 3


def test_a_branch_the_order_does_not_imply_is_stored_as_explicit_connections(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Branch Co")
    base = project_base(project["id"])
    xml = f"""<?xml version="1.0"?>
<definitions {_NS} id="D" targetNamespace="x">
  <process id="P">
    <startEvent id="S" name="Start"/>
    <exclusiveGateway id="G" name="Stock?"/>
    <task id="A" name="Ship"/>
    <task id="B" name="Backorder"/>
    <endEvent id="E" name="End"/>
    <sequenceFlow id="F1" sourceRef="S" targetRef="G"/>
    <sequenceFlow id="F2" sourceRef="G" targetRef="A" name="yes"/>
    <sequenceFlow id="F3" sourceRef="G" targetRef="B" name="no"/>
    <sequenceFlow id="F4" sourceRef="A" targetRef="E"/>
    <sequenceFlow id="F5" sourceRef="B" targetRef="E"/>
  </process>
</definitions>"""
    made = _import(client, token, base, xml)
    assert made.status_code == 201, made.text
    content = made.json()["content"]
    assert [s["name"] for s in content["steps"]] == ["Start", "Stock?", "Ship", "Backorder", "End"]
    shape = _shape(content)["connections"]
    assert shape == {
        ("Start", "Stock?", "sequence", ""), ("Stock?", "Ship", "sequence", "yes"), ("Stock?", "Backorder", "sequence", "no"),
        ("Ship", "End", "sequence", ""), ("Backorder", "End", "sequence", ""),
    }
    explicit = {(f["flow_kind"], f["label"]) for f in content["flows"]}
    assert ("sequence", "yes") in explicit and ("sequence", "no") in explicit
    # The check passes the connections and flags no unreachable or dead-end step.
    problems = client.get(f"{base}/workflows/{made.json()['id']}/check", headers=auth_headers(token)).json()["problems"]
    assert not [p for p in problems if p["code"] in ("unreachable", "no_outgoing")]


def test_hostile_and_unreadable_files_are_refused_without_creating_anything(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Hostile Co")
    base = project_base(project["id"])
    before = client.get(f"{base}/workflows", headers=auth_headers(token)).json()
    entity = '<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
    refused = [
        entity + f'<definitions {_NS}><process id="P"><task id="T" name="&x;"/></process></definitions>',
        "<definitions",
        '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"/>',
        f'<definitions {_NS}><process id="P"><task id="T"/><task id="T"/></process></definitions>',
        f'<definitions {_NS}><process id="P"><task id="T" name="{"x" * 201}"/></process></definitions>',
        f'<definitions {_NS}><process id="P">' + "".join(f'<task id="T{i}"/>' for i in range(501)) + "</process></definitions>",
    ]
    for xml in refused:
        for call in (_preview, _import):
            assert call(client, token, base, xml).status_code == 400, xml[:80]
    # A file over the size limit is refused before it is read.
    assert _import(client, token, base, "<definitions>" + " " * 1_000_001).status_code == 422
    assert client.get(f"{base}/workflows", headers=auth_headers(token)).json() == before


def test_importing_needs_the_right_to_manage_workflows_and_steps(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Rights Co")
    base = project_base(project["id"])
    xml = f'<definitions {_NS} id="D"><process id="P"><task id="T" name="One"/></process></definitions>'
    user_id, member = add_member(client, token, org["id"], project["id"], "wf.viewer@example.com")
    for call in (_preview, _import):
        assert call(client, member, base, xml).status_code == 403
    grant_project_role(client, token, project["id"], user_id, "workflow_author")
    assert _import(client, member, base, xml).status_code == 201


def test_an_import_into_the_organisation_makes_an_organisation_workflow_and_the_audit_holds_counts_only(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Org Import Co")
    base = org_base(org["id"])
    xml = (
        f'<definitions {_NS} id="D"><process id="P"><task id="T" name="Secret supplier name"/>'
        '<task id="U" name="Second"/></process></definitions>'
    )
    made = _import(client, token, base, xml, title="Org import")
    assert made.status_code == 201, made.text
    body = made.json()
    assert body["organization_id"] == org["id"] and body["project_id"] is None
    event = next(e for e in audit_events(body["id"]) if e.action == "imported_bpmn")
    assert audit_detail(event)["steps"] == 2
    assert "Secret supplier name" not in str(audit_detail(event))


def test_a_step_with_no_lane_or_stage_stays_unset_in_the_data_and_is_drawn_in_the_implicit_cells(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Implicit Cells Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base, "Implicit")
    wf = f"{base}/workflows/{workflow['id']}"
    added = client.post(f"{wf}/steps", json={"name": "Greet", "step_type": "task"}, headers=headers)
    assert added.status_code == 201, added.text
    stored = client.get(wf, headers=headers).json()["content"]
    steps = [step for step in stored["steps"] if step["name"] == "Greet"]
    assert len(steps) == 1 and steps[0]["lane_id"] is None and steps[0]["stage_id"] is None
    picture = client.get(f"{wf}/views/blueprint", headers=headers)
    assert picture.status_code == 200, picture.text
    assert "No lane</text>" in picture.text and "No stage</text>" in picture.text and "Greet" in picture.text
    after = client.get(wf, headers=headers).json()["content"]
    assert [lane["name"] for lane in after["lanes"]] == [lane["name"] for lane in stored["lanes"]]
    assert [stage["name"] for stage in after["stages"]] == [stage["name"] for stage in stored["stages"]]
