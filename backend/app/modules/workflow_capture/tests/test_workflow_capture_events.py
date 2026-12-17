"""
Module: modules.workflow_capture.tests.test_workflow_capture_events

The one Event step type: its flow role and the look derived from its connections, the rules that refuse a role on another
type and a removed type value, the flow check, how a BPMN file's events are read and written, how the drawing adds its
automatic start and end, and that the role travels in versions, bundles and the record table. Each test has its own
organisation.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile

import pytest

from app.modules.workflow_capture import layout_bpmn
from app.modules.workflow_capture.bpmn_xml import BpmnDocument
from app.modules.workflow_capture.drawing_content import bpmn_content
from app.modules.workflow_capture.schemas import ContentOut
from app.modules.workflow_capture.tests._helpers import (
    add_flow,
    add_step,
    create_workflow,
    detail,
    project_base,
    setup,
)
from tests.conftest import auth_headers

_NS = (
    'xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" '
    'xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI"'
)


def _put(client, token, base: str, step: dict, **fields):
    return client.put(
        f"{base}/steps/{step['id']}", json={"row_version": step["row_version"], **fields}, headers=auth_headers(token),
    )


def _looks(client, token, base: str, workflow_id: str) -> dict[str, str | None]:
    return {s["name"]: s["event_look"] for s in detail(client, token, base, workflow_id)["content"]["steps"]}


def _import_bpmn(client, token, base: str, body: str):
    xml = f'<?xml version="1.0"?><definitions {_NS} id="D" targetNamespace="x"><process id="P">{body}</process></definitions>'
    return client.post(f"{base}/workflows/import-bpmn", json={"xml": xml}, headers=auth_headers(token))


# --- The role and the type ---------------------------------------------------


def test_a_role_belongs_to_an_event_and_resets_when_the_step_stops_being_one(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Role Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Roles")
    refused = client.post(
        f"{base}/workflows/{workflow['id']}/steps", json={"name": "Work", "flow_role": "end"}, headers=auth_headers(token),
    )
    assert refused.status_code == 400 and "event" in refused.json()["detail"]
    task = add_step(client, token, base, workflow["id"], "Work")
    assert (task["flow_role"], task["event_look"]) == ("automatic", None)
    assert _put(client, token, base, task, flow_role="start").status_code == 400

    event = add_step(client, token, base, workflow["id"], "Finish", step_type="event", flow_role="end")
    assert event["flow_role"] == "end"
    changed = _put(client, token, base, event, step_type="task")
    assert changed.status_code == 200, changed.text
    assert (changed.json()["step_type"], changed.json()["flow_role"]) == ("task", "automatic")
    both = _put(client, token, base, changed.json(), step_type="task", flow_role="end")
    assert both.status_code == 400


def test_the_removed_event_types_are_refused_with_the_valid_values_listed(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Removed Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Removed")
    step = add_step(client, token, base, workflow["id"], "Work")
    for removed in ("start_event", "intermediate_event", "end_event"):
        made = client.post(
            f"{base}/workflows/{workflow['id']}/steps", json={"name": "x", "step_type": removed}, headers=auth_headers(token),
        )
        assert made.status_code == 422, made.text
        assert "event" in made.text
        assert _put(client, token, base, step, step_type=removed).status_code == 422
    assert _put(client, token, base, step, flow_role="sideways").status_code == 422


def test_an_event_is_read_as_a_start_an_intermediate_event_or_an_end_from_its_place(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Look Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Looks")
    wid = workflow["id"]
    first = add_step(client, token, base, wid, "Begin", step_type="event")
    add_step(client, token, base, wid, "Work")
    add_step(client, token, base, wid, "Waiting", step_type="event")
    add_step(client, token, base, wid, "More work")
    add_step(client, token, base, wid, "Done", step_type="event")
    assert _looks(client, token, base, wid) == {
        "Begin": "start", "Work": None, "Waiting": "intermediate", "More work": None, "Done": "end",
    }
    # Reordering is enough: the first event moved to the end is drawn as an end.
    moved = client.put(
        f"{base}/steps/{first['id']}/move", json={"parent_step_id": None, "position": 4}, headers=auth_headers(token),
    )
    assert moved.status_code == 200, moved.text
    assert _looks(client, token, base, wid) == {
        "Begin": "end", "Work": None, "Waiting": "intermediate", "More work": None, "Done": "intermediate",
    }


def test_a_role_ends_the_flow_in_the_middle_of_the_outline_and_the_next_step_needs_its_own_way_in(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Mid End Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Mid end", default_failure_description="Stop.")
    wid = workflow["id"]
    add_step(client, token, base, wid, "Work")
    stop = add_step(client, token, base, wid, "Rejected", step_type="event", flow_role="end")
    after = add_step(client, token, base, wid, "Recover")
    content = detail(client, token, base, wid)["content"]
    assert [(i["source_step_id"], i["target_step_id"]) for i in content["implied_flows"]][0][1] == stop["id"]
    assert after["id"] not in {i["target_step_id"] for i in content["implied_flows"]}
    assert _looks(client, token, base, wid)["Rejected"] == "end"
    problems = client.get(f"{base}/workflows/{wid}/check", headers=auth_headers(token)).json()["problems"]
    assert [(p["code"], p["step_code"]) for p in problems] == [("unreachable", after["unique_code"])]
    # An explicit connection gives the step its way in, and the end event needs no exit.
    add_flow(client, token, base, wid, stop["id"], after["id"])
    assert _looks(client, token, base, wid)["Rejected"] == "intermediate"
    problems = client.get(f"{base}/workflows/{wid}/check", headers=auth_headers(token)).json()["problems"]
    assert problems == []


def test_a_second_entry_is_allowed_and_reached(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Entries Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Entries", default_failure_description="Stop.")
    wid = workflow["id"]
    add_step(client, token, base, wid, "Begin", step_type="event")
    add_step(client, token, base, wid, "Work")
    other = add_step(client, token, base, wid, "Also begins", step_type="event", flow_role="start")
    last = add_step(client, token, base, wid, "Finish")
    add_flow(client, token, base, wid, other["id"], last["id"])
    problems = client.get(f"{base}/workflows/{wid}/check", headers=auth_headers(token)).json()["problems"]
    assert not [p for p in problems if p["severity"] == "error" and p["code"] != "no_outgoing"], problems
    assert "multiple_starts" not in {p["code"] for p in problems}
    assert _looks(client, token, base, wid)["Also begins"] == "start"


def test_an_event_in_the_middle_with_no_way_in_or_out_is_reported_like_any_other_step(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Loose Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Loose", default_failure_description="Stop.")
    wid = workflow["id"]
    first = add_step(client, token, base, wid, "Work")
    loose = add_step(client, token, base, wid, "Loose event", step_type="event")
    last = add_step(client, token, base, wid, "Finish")
    add_flow(client, token, base, wid, first["id"], last["id"])
    assert _looks(client, token, base, wid)["Loose event"] == "intermediate"
    problems = client.get(f"{base}/workflows/{wid}/check", headers=auth_headers(token)).json()["problems"]
    assert {(p["code"], p["step_code"]) for p in problems} == {
        ("no_outgoing", loose["unique_code"]), ("unreachable", loose["unique_code"]),
    }


# --- BPMN files --------------------------------------------------------------


def test_each_event_element_of_a_file_becomes_an_event_with_the_role_the_file_gave_it(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Read Events Co")
    base = project_base(project["id"])
    made = _import_bpmn(client, token, base, """
        <startEvent id="S" name="Opened"/>
        <task id="T" name="Check"/>
        <intermediateCatchEvent id="C" name="Reply arrives"/>
        <intermediateThrowEvent id="H" name="Notify"/>
        <endEvent id="E" name="Closed"/>
        <sequenceFlow id="F1" sourceRef="S" targetRef="T"/>
        <sequenceFlow id="F2" sourceRef="T" targetRef="C"/>
        <sequenceFlow id="F3" sourceRef="C" targetRef="H"/>
        <sequenceFlow id="F4" sourceRef="H" targetRef="E"/>
    """)
    assert made.status_code == 201, made.text
    steps = {s["name"]: s for s in made.json()["content"]["steps"]}
    assert {name: (s["step_type"], s["flow_role"]) for name, s in steps.items()} == {
        "Opened": ("event", "start"), "Check": ("task", "automatic"), "Reply arrives": ("event", "automatic"),
        "Notify": ("event", "automatic"), "Closed": ("event", "end"),
    }
    assert {name: s["event_look"] for name, s in steps.items() if s["step_type"] == "event"} == {
        "Opened": "start", "Reply arrives": "intermediate", "Notify": "intermediate", "Closed": "end",
    }


def test_an_end_event_in_a_branch_stays_an_end_and_a_start_that_is_entered_becomes_intermediate(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Read Branch Co")
    base = project_base(project["id"])
    made = _import_bpmn(client, token, base, """
        <startEvent id="S" name="Begin"/>
        <exclusiveGateway id="G" name="Ok?"/>
        <endEvent id="Rejected" name="Rejected"/>
        <task id="T" name="Ship"/>
        <endEvent id="Done" name="Done"/>
        <startEvent id="S2" name="Again"/>
        <sequenceFlow id="F1" sourceRef="S" targetRef="G"/>
        <sequenceFlow id="F2" sourceRef="G" targetRef="Rejected" name="no"/>
        <sequenceFlow id="F3" sourceRef="G" targetRef="T" name="yes"/>
        <sequenceFlow id="F4" sourceRef="T" targetRef="Done"/>
        <sequenceFlow id="F5" sourceRef="Done" targetRef="S2"/>
    """)
    assert made.status_code == 201, made.text
    content = made.json()["content"]
    looks = {s["name"]: s["event_look"] for s in content["steps"] if s["step_type"] == "event"}
    assert looks["Begin"] == "start" and looks["Rejected"] == "end"
    # The file leaves the end event and enters the start event, so they are drawn as intermediate events.
    assert looks["Done"] == "intermediate" and looks["Again"] == "intermediate"
    problems = client.get(f"{base}/workflows/{made.json()['id']}/check", headers=auth_headers(token)).json()["problems"]
    assert not [p for p in problems if p["code"] in ("unreachable", "no_outgoing")], problems


def test_a_removed_event_value_in_a_bundle_is_not_read_as_an_event(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Old Bundle Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base, "Bundle")
    add_step(client, token, base, workflow["id"], "Work")
    add_step(client, token, base, workflow["id"], "Signal", step_type="event", flow_role="end")
    exported = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    assert exported.status_code == 200
    source = zipfile.ZipFile(io.BytesIO(exported.content))
    data = json.loads(source.read("project.json"))
    steps = {s["name"]: s for s in data["workflows"][0]["steps"]}
    assert (steps["Signal"]["step_type"], steps["Signal"]["flow_role"]) == ("event", "end")
    steps["Signal"]["step_type"] = "end_event"
    steps["Work"]["flow_role"] = "end"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            target.writestr(name, json.dumps(data).encode() if name == "project.json" else source.read(name))
    copied = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Old copy"},
        files={"file": ("bundle.zip", out.getvalue(), "application/zip")}, headers=headers,
    )
    assert copied.status_code in (200, 201), copied.text
    copy_base = project_base(copied.json().get("project", copied.json())["id"])
    (imported,) = client.get(f"{copy_base}/workflows", headers=headers).json()
    shown = {s["name"]: s for s in detail(client, token, copy_base, imported["id"])["content"]["steps"]}
    # A value that is no longer a type is read as a task, and a role on a step that is not an event is dropped.
    assert (shown["Signal"]["step_type"], shown["Signal"]["flow_role"]) == ("task", "automatic")
    assert (shown["Work"]["step_type"], shown["Work"]["flow_role"]) == ("task", "automatic")


def test_the_file_writes_each_look_as_its_element(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Write Events Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Write")
    wid = workflow["id"]
    for name, step_type in (
        ("Begin", "event"), ("Work", "task"), ("Wait", "event"), ("More work", "task"), ("Finish", "event"),
    ):
        add_step(client, token, base, wid, name, step_type=step_type)
    file = client.get(f"{base}/workflows/{wid}/views/bpmn", headers=auth_headers(token))
    assert file.status_code == 200, file.text
    document = BpmnDocument.from_text(file.text)
    assert {n.name: n.step_type for n in document.nodes() if n.name} == {
        "Begin": "start_event", "Work": "task", "Wait": "intermediate_event", "More work": "task", "Finish": "end_event",
    }


def test_a_start_that_sends_a_message_and_an_end_that_receives_one_are_written_as_intermediate_events(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Message Events Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base, "Messages")
    wid = workflow["id"]
    pools = [
        client.post(f"{base}/workflows/{wid}/lanes", json={"name": name, "kind": "pool"}, headers=headers).json()
        for name in ("Shop", "Supplier")
    ]
    add_step(client, token, base, wid, "Order", step_type="event", lane_id=pools[0]["id"])
    add_step(client, token, base, wid, "Receipt", step_type="event", flow_role="end", lane_id=pools[1]["id"])
    assert _looks(client, token, base, wid) == {"Order": "start", "Receipt": "end"}
    file = client.get(f"{base}/workflows/{wid}/views/bpmn", headers=headers)
    assert file.status_code == 200, file.text
    assert "<startEvent" not in file.text and "<endEvent" not in file.text
    assert "intermediateThrowEvent" in file.text and "intermediateCatchEvent" in file.text
    assert "messageFlow" in file.text


# --- The drawing -------------------------------------------------------------


def test_the_drawing_adds_an_automatic_start_and_end_unless_an_event_is_drawn_there(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Draw Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Draw")
    wid = workflow["id"]
    add_step(client, token, base, wid, "Work")
    add_step(client, token, base, wid, "More work")

    def drawn() -> dict[str, str]:
        content = ContentOut.model_validate(detail(client, token, base, wid)["content"])
        return {s["name"] or s["id"]: s["type"] for s in bpmn_content(content)["steps"]}

    assert list(drawn().values()) == ["start_event", "task", "task", "end_event"]
    first = add_step(client, token, base, wid, "Begin", step_type="event", position=0)
    assert list(drawn().values()) == ["start_event", "task", "task", "end_event"]
    assert "Begin" in drawn()
    last = add_step(client, token, base, wid, "Done", step_type="event")
    assert list(drawn().values()) == ["start_event", "task", "task", "end_event"]
    assert [k for k in drawn() if k in ("Begin", "Done")] == ["Begin", "Done"]
    # An event that is not the first of its process leaves the automatic start in place.
    extra = add_step(client, token, base, wid, "Also begins", step_type="event", flow_role="start", position=2)
    types = list(drawn().values())
    assert types.count("start_event") == 2 and types.count("end_event") == 1
    assert first["id"] and last["id"] and extra["id"]
    shown = ContentOut.model_validate(detail(client, token, base, wid)["content"])
    laid = layout_bpmn.layout(bpmn_content(shown))
    assert len(laid["steps"]) == len(bpmn_content(shown)["steps"])


# --- Versions, bundles and the record table ---------------------------------


def test_a_version_restore_and_a_project_copy_carry_the_role(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Carry Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base, "Carry", default_failure_description="Stop.")
    wid = workflow["id"]
    add_step(client, token, base, wid, "Work")
    add_step(client, token, base, wid, "Rejected", step_type="event", flow_role="end")
    add_step(client, token, base, wid, "Recover")
    saved = client.post(f"{base}/workflows/{wid}/versions", json={"comment": "With roles"}, headers=headers)
    assert saved.status_code == 201, saved.text
    assert [(s["name"], s["flow_role"], s["event_look"]) for s in saved.json()["content"]["steps"]] == [
        ("Work", "automatic", None), ("Rejected", "end", "end"), ("Recover", "automatic", None),
    ]
    events = [s for s in detail(client, token, base, wid)["content"]["steps"] if s["name"] == "Rejected"]
    assert _put(client, token, base, events[0], flow_role="automatic").status_code == 200
    assert _looks(client, token, base, wid)["Rejected"] == "intermediate"
    restored = client.post(
        f"{base}/workflows/{wid}/versions/{saved.json()['id']}/restore",
        json={"row_version": detail(client, token, base, wid)["row_version"]}, headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert _looks(client, token, base, wid)["Rejected"] == "end"

    exported = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    assert exported.status_code == 200
    copied = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Carry copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=headers,
    )
    assert copied.status_code in (200, 201), copied.text
    copy_base = project_base(copied.json().get("project", copied.json())["id"])
    (imported,) = client.get(f"{copy_base}/workflows", headers=headers).json()
    assert _looks(client, token, copy_base, imported["id"])["Rejected"] == "end"


@pytest.mark.parametrize("label,role", [("Ends the flow here", "end"), ("Starts the flow here", "start"), ("Automatic", "automatic")])
def test_the_step_table_exports_the_flow_role_and_a_file_sets_it(client, admin_token, label, role):
    _, project, token = setup(client, admin_token, f"WF Role Table {role} Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Table", default_failure_description="Stop.")
    event = add_step(client, token, base, workflow["id"], "Signal", step_type="event")
    tier = f"/api/v1/projects/{project['id']}/records/workflow_step"
    exported = client.get(f"{tier}/export", headers=auth_headers(token))
    assert exported.status_code == 200, exported.text
    rows = list(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig"))))
    row = next(r for r in rows if r["code"] == event["unique_code"])
    assert row["step_type"] == "Event"
    assert row["flow_role"] == "Automatic"
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerow({**row, "flow_role": label})
    done = client.post(
        f"{tier}/import", params={"dry_run": "false"},
        files={"file": ("steps.csv", out.getvalue().encode("utf-8"), "text/csv")}, headers=auth_headers(token),
    )
    assert done.status_code == 200, done.text
    shown = next(s for s in detail(client, token, base, workflow["id"])["content"]["steps"] if s["id"] == event["id"])
    assert shown["flow_role"] == role
