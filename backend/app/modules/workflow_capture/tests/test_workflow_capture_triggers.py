"""
Module: modules.workflow_capture.tests.test_workflow_capture_triggers

An event's trigger and the list of step types the type chooser shows first: the rules on setting a trigger, the flow check
warning, how a BPMN file's message, timer and conditional events are read and written, the marker the drawing adds, and that
a trigger travels in versions, bundles and the record table; the common step types setting (default, project choice,
inheritance, organisation lock, bundle and the workflow detail). Each test has its own organisation.
"""

from __future__ import annotations

import csv
import io

import pytest

from app.modules.workflow_capture import bpmn_shapes
from app.modules.workflow_capture.bpmn_xml import BpmnDocument
from app.modules.workflow_capture.enums import DEFAULT_COMMON_STEP_TYPES
from app.modules.workflow_capture.tests._helpers import (
    add_step,
    create_workflow,
    detail,
    org_base,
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


def _steps(client, token, base: str, workflow_id: str) -> dict[str, dict]:
    return {s["name"]: s for s in detail(client, token, base, workflow_id)["content"]["steps"]}


def _import_bpmn(client, token, base: str, body: str, definitions: str = ""):
    xml = f'<?xml version="1.0"?><definitions {_NS} id="D" targetNamespace="x">{definitions}<process id="P">{body}</process></definitions>'
    return client.post(f"{base}/workflows/import-bpmn", json={"xml": xml}, headers=auth_headers(token))


# --- Setting a trigger -------------------------------------------------------


def test_an_event_takes_a_trigger_with_its_words_and_no_other_step_does(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Trigger Rules Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Rules")
    wid = workflow["id"]
    refused = client.post(
        f"{base}/workflows/{wid}/steps", json={"name": "Work", "trigger": "timer"}, headers=auth_headers(token),
    )
    assert refused.status_code == 400 and "event" in refused.json()["detail"]
    no_words = client.post(
        f"{base}/workflows/{wid}/steps", json={"name": "Wait", "step_type": "event", "trigger_detail": "3 days"},
        headers=auth_headers(token),
    )
    assert no_words.status_code == 400
    event = add_step(client, token, base, wid, "Wait", step_type="event", trigger="timer", trigger_detail=" 3 days ")
    assert (event["trigger"], event["trigger_detail"], event["event_look"]) == ("timer", "3 days", "start")

    task = add_step(client, token, base, wid, "Work")
    assert (task["trigger"], task["trigger_detail"]) == ("none", "")
    assert _put(client, token, base, task, trigger="message").status_code == 400
    assert _put(client, token, base, task, trigger_detail="x").status_code == 400


def test_a_trigger_changes_alone_clears_with_none_and_ends_when_the_step_stops_being_an_event(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Trigger Change Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Change")
    event = add_step(client, token, base, workflow["id"], "Reply", step_type="event")
    changed = _put(client, token, base, event, trigger="message", trigger_detail="Lab result received")
    assert changed.status_code == 200, changed.text
    assert (changed.json()["trigger"], changed.json()["trigger_detail"]) == ("message", "Lab result received")
    words = _put(client, token, base, changed.json(), trigger_detail="Payment received")
    assert words.json()["trigger_detail"] == "Payment received"
    cleared = _put(client, token, base, words.json(), trigger="none")
    assert (cleared.json()["trigger"], cleared.json()["trigger_detail"]) == ("none", "")

    again = _put(client, token, base, cleared.json(), trigger="condition", trigger_detail="Stock is low")
    retyped = _put(client, token, base, again.json(), step_type="task")
    assert retyped.status_code == 200, retyped.text
    assert (retyped.json()["trigger"], retyped.json()["trigger_detail"]) == ("none", "")


def test_a_trigger_never_changes_how_the_event_is_drawn(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Trigger Look Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Look", default_failure_description="Stop.")
    wid = workflow["id"]
    add_step(client, token, base, wid, "Work")
    add_step(client, token, base, wid, "Wait", step_type="event", trigger="timer", trigger_detail="2 days")
    add_step(client, token, base, wid, "More work")
    steps = _steps(client, token, base, wid)
    assert steps["Wait"]["event_look"] == "intermediate"
    assert steps["Wait"]["trigger"] == "timer"


# --- The flow check ----------------------------------------------------------


def test_a_timer_or_condition_that_ends_the_flow_is_a_warning_and_a_message_is_not(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Trigger Check Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base, "Check", default_failure_description="Stop.")
    wid = workflow["id"]
    add_step(client, token, base, wid, "Work")
    add_step(client, token, base, wid, "Sent", step_type="event", flow_role="end", trigger="message", trigger_detail="Receipt")
    found = client.get(f"{base}/workflows/{wid}/check", headers=headers)
    assert found.status_code == 200, found.text
    assert [p["code"] for p in found.json()["problems"] if p["code"] == "trigger_on_end"] == []

    steps = _steps(client, token, base, wid)
    assert _put(client, token, base, steps["Sent"], trigger="timer", trigger_detail="1 day").status_code == 200
    again = client.get(f"{base}/workflows/{wid}/check", headers=headers)
    waits = [p for p in again.json()["problems"] if p["code"] == "trigger_on_end"]
    assert [(p["severity"], p["step_code"]) for p in waits] == [("warning", steps["Sent"]["unique_code"])]


# --- BPMN files ----------------------------------------------------------------


def test_message_timer_and_conditional_events_are_read_as_triggers_with_their_words(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Read Triggers Co")
    base = project_base(project["id"])
    made = _import_bpmn(client, token, base, """
        <startEvent id="S" name="Order placed"><messageEventDefinition messageRef="M1"/></startEvent>
        <intermediateCatchEvent id="T" name="Cool down">
          <timerEventDefinition><timeDuration>PT2H</timeDuration></timerEventDefinition>
        </intermediateCatchEvent>
        <intermediateCatchEvent id="C" name="Stock low">
          <conditionalEventDefinition><condition>stock &lt; 5</condition></conditionalEventDefinition>
        </intermediateCatchEvent>
        <intermediateCatchEvent id="G" name="Alert"><signalEventDefinition/></intermediateCatchEvent>
        <endEvent id="E" name="Done"/>
        <sequenceFlow id="F1" sourceRef="S" targetRef="T"/>
        <sequenceFlow id="F2" sourceRef="T" targetRef="C"/>
        <sequenceFlow id="F3" sourceRef="C" targetRef="G"/>
        <sequenceFlow id="F4" sourceRef="G" targetRef="E"/>
    """, definitions='<message id="M1" name="Purchase order"/>')
    assert made.status_code == 201, made.text
    steps = {s["name"]: s for s in made.json()["content"]["steps"]}
    assert {name: (s["trigger"], s["trigger_detail"]) for name, s in steps.items()} == {
        "Order placed": ("message", "Purchase order"), "Cool down": ("timer", "PT2H"), "Stock low": ("condition", "stock < 5"),
        "Alert": ("none", ""), "Done": ("none", ""),
    }


def test_the_preview_counts_only_the_event_definitions_it_cannot_carry():
    xml = (
        f'<?xml version="1.0"?><definitions {_NS} id="D" targetNamespace="x"><process id="P">'
        '<startEvent id="S" name="Begin"><timerEventDefinition/></startEvent>'
        '<intermediateCatchEvent id="G" name="Alert"><signalEventDefinition/></intermediateCatchEvent>'
        '<sequenceFlow id="F" sourceRef="S" targetRef="G"/></process></definitions>'
    )
    document = BpmnDocument.from_text(xml)
    assert document.dropped() == {"event definitions": 1}


def test_the_file_writes_a_wait_as_a_catch_event_with_its_definition_and_keeps_only_a_message_on_an_end(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Write Triggers Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Write", default_failure_description="Stop.")
    wid = workflow["id"]
    add_step(client, token, base, wid, "Work")
    add_step(client, token, base, wid, "Cool down", step_type="event", trigger="timer", trigger_detail="2 days")
    add_step(client, token, base, wid, "Stock low", step_type="event", trigger="condition", trigger_detail="stock < 5")
    add_step(client, token, base, wid, "Reply", step_type="event", trigger="message", trigger_detail="Receipt")
    add_step(client, token, base, wid, "Closed", step_type="event", flow_role="end", trigger="timer", trigger_detail="never written")
    file = client.get(f"{base}/workflows/{wid}/views/bpmn", headers=auth_headers(token))
    assert file.status_code == 200, file.text
    assert file.text.count("intermediateCatchEvent") >= 6
    assert "timerEventDefinition" in file.text and "conditionalEventDefinition" in file.text and "messageEventDefinition" in file.text
    assert "never written" not in file.text
    document = BpmnDocument.from_text(file.text)
    read = {n.name: (n.trigger, n.trigger_detail) for n in document.nodes() if n.name}
    assert read["Cool down"] == ("timer", "2 days")
    assert read["Stock low"] == ("condition", "stock < 5")
    assert read["Reply"] == ("message", "Receipt")
    assert read["Closed"] == ("none", "")


def test_a_file_written_and_read_again_keeps_each_trigger(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Round Trip Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Round", default_failure_description="Stop.")
    wid = workflow["id"]
    add_step(client, token, base, wid, "Work")
    add_step(client, token, base, wid, "Cool down", step_type="event", trigger="timer", trigger_detail="2 days")
    add_step(client, token, base, wid, "Finish", step_type="event", flow_role="end")
    file = client.get(f"{base}/workflows/{wid}/views/bpmn", headers=auth_headers(token))
    again = client.post(f"{base}/workflows/import-bpmn", json={"xml": file.text, "title": "Again"}, headers=auth_headers(token))
    assert again.status_code == 201, again.text
    steps = {s["name"]: s for s in again.json()["content"]["steps"]}
    assert (steps["Cool down"]["trigger"], steps["Cool down"]["trigger_detail"]) == ("timer", "2 days")


# --- The drawing -----------------------------------------------------------------


@pytest.mark.parametrize("trigger", ["message", "timer", "condition"])
def test_each_trigger_adds_a_marker_inside_every_event_symbol(trigger):
    for kind in ("start_event", "intermediate_event", "end_event"):
        plain = bpmn_shapes.shape_body(kind, 36, 36)
        marked = bpmn_shapes.shape_body(kind, 36, 36, trigger)
        assert marked.startswith(plain) and len(marked) > len(plain), (kind, trigger)
    assert bpmn_shapes.shape_body("task", 120, 80, trigger) == bpmn_shapes.shape_body("task", 120, 80)
    assert bpmn_shapes.shape_body("start_event", 36, 36, "none") == bpmn_shapes.shape_body("start_event", 36, 36)


def test_an_end_event_that_sends_a_message_has_a_filled_envelope_and_a_wait_an_outlined_one():
    sent = bpmn_shapes.shape_body("end_event", 36, 36, "message")
    waiting = bpmn_shapes.shape_body("intermediate_event", 36, 36, "message")
    assert f'height="12.24" fill="{bpmn_shapes.INK}"/>' in sent
    assert f'height="12.24" fill="{bpmn_shapes.INK}"/>' not in waiting


# --- Versions, bundles and the record table -----------------------------------------


def test_a_version_restore_and_a_project_copy_carry_the_trigger(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Carry Trigger Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base, "Carry", default_failure_description="Stop.")
    wid = workflow["id"]
    add_step(client, token, base, wid, "Work")
    add_step(client, token, base, wid, "Reply", step_type="event", trigger="message", trigger_detail="Lab result")
    add_step(client, token, base, wid, "More work")
    saved = client.post(f"{base}/workflows/{wid}/versions", json={"comment": "Waits"}, headers=headers)
    assert saved.status_code == 201, saved.text
    assert [(s["name"], s["trigger"], s["trigger_detail"]) for s in saved.json()["content"]["steps"] if s["name"] == "Reply"] == [
        ("Reply", "message", "Lab result"),
    ]
    reply = _steps(client, token, base, wid)["Reply"]
    assert _put(client, token, base, reply, trigger="none").status_code == 200
    restored = client.post(
        f"{base}/workflows/{wid}/versions/{saved.json()['id']}/restore",
        json={"row_version": detail(client, token, base, wid)["row_version"]}, headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert _steps(client, token, base, wid)["Reply"]["trigger_detail"] == "Lab result"

    exported = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    assert exported.status_code == 200
    copied = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Trigger copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=headers,
    )
    assert copied.status_code in (200, 201), copied.text
    copy_base = project_base(copied.json().get("project", copied.json())["id"])
    (imported,) = client.get(f"{copy_base}/workflows", headers=headers).json()
    reply_copy = _steps(client, token, copy_base, imported["id"])["Reply"]
    assert (reply_copy["trigger"], reply_copy["trigger_detail"]) == ("message", "Lab result")


def test_what_an_event_waits_for_is_found_by_the_global_search(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Search Trigger Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Searchable", default_failure_description="Stop.")
    step = add_step(
        client, token, base, workflow["id"], "Hold", step_type="event", trigger="timer", trigger_detail="quarantinewindowzq",
    )
    found = client.post(
        "/api/v1/search", json={"q": "quarantinewindowzq", "scope": "all", "fields": ["id", "title", "waits_for"]},
        headers=auth_headers(token),
    )
    assert found.status_code == 200, found.text
    hits = found.json()["hits"]
    assert [h["id"] for h in hits] == [step["id"]] and hits[0]["snippet"]["field_key"] == "waits_for"


@pytest.mark.parametrize("label,trigger", [("Message or input", "message"), ("Timer", "timer"), ("Condition", "condition"), ("None", "none")])
def test_the_step_table_exports_the_trigger_and_a_file_sets_it(client, admin_token, label, trigger):
    _, project, token = setup(client, admin_token, f"WF Trigger Table {trigger} Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Table", default_failure_description="Stop.")
    event = add_step(client, token, base, workflow["id"], "Signal", step_type="event")
    tier = f"/api/v1/projects/{project['id']}/records/workflow_step"
    exported = client.get(f"{tier}/export", headers=auth_headers(token))
    assert exported.status_code == 200, exported.text
    rows = list(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig"))))
    row = next(r for r in rows if r["code"] == event["unique_code"])
    assert (row["trigger"], row["trigger_detail"]) == ("None", "")
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerow({**row, "trigger": label, "trigger_detail": "" if trigger == "none" else "Ten minutes"})
    done = client.post(
        f"{tier}/import", params={"dry_run": "false"},
        files={"file": ("steps.csv", out.getvalue().encode("utf-8"), "text/csv")}, headers=auth_headers(token),
    )
    assert done.status_code == 200, done.text
    shown = _steps(client, token, base, workflow["id"])["Signal"]
    assert (shown["trigger"], shown["trigger_detail"]) == (trigger, "" if trigger == "none" else "Ten minutes")


# --- Common step types -------------------------------------------------------------------


def test_the_chooser_lists_the_default_common_types_until_a_project_chooses(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Common Default Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Common")
    assert detail(client, token, base, workflow["id"])["common_step_types"] == list(DEFAULT_COMMON_STEP_TYPES)
    shown = client.get(f"{base}/step-type-settings", headers=auth_headers(token))
    assert shown.status_code == 200, shown.text
    assert shown.json()["source"] == "default" and shown.json()["common_step_types"] == list(DEFAULT_COMMON_STEP_TYPES)
    assert shown.json()["own_common_step_types"] is None


def test_a_project_chooses_its_common_types_and_returns_to_the_inherited_list(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Common Choose Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base, "Common")
    chosen = client.put(
        f"{base}/step-type-settings", json={"common_step_types": ["manual_task", "task", "task", "annotation"]}, headers=headers,
    )
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()["common_step_types"] == ["task", "manual_task", "annotation"]
    assert chosen.json()["source"] == "project"
    assert detail(client, token, base, workflow["id"])["common_step_types"] == ["task", "manual_task", "annotation"]
    inherited = client.put(f"{base}/step-type-settings", json={"common_step_types": None}, headers=headers)
    assert inherited.json()["source"] == "default"
    assert detail(client, token, base, workflow["id"])["common_step_types"] == list(DEFAULT_COMMON_STEP_TYPES)


def test_an_empty_or_unknown_list_is_refused(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Common Refuse Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    assert client.put(f"{base}/step-type-settings", json={"common_step_types": []}, headers=headers).status_code == 422
    assert client.put(f"{base}/step-type-settings", json={"common_step_types": ["pigeon"]}, headers=headers).status_code == 422


def test_the_organisation_default_applies_to_its_projects_and_its_lock_stops_a_project_choosing(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Common Org Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    default = client.put(
        f"{org_base(org['id'])}/step-type-settings", json={"common_step_types": ["task", "event"], "locked": False}, headers=headers,
    )
    assert default.status_code == 200, default.text
    seen = client.get(f"{base}/step-type-settings", headers=headers).json()
    assert (seen["common_step_types"], seen["source"], seen["locked"]) == (["task", "event"], "organization", False)
    own = client.put(f"{base}/step-type-settings", json={"common_step_types": ["user_task"]}, headers=headers)
    assert own.json()["common_step_types"] == ["user_task"]
    locked = client.put(
        f"{org_base(org['id'])}/step-type-settings", json={"common_step_types": ["task", "event"], "locked": True}, headers=headers,
    )
    assert locked.status_code == 200
    assert client.get(f"{base}/step-type-settings", headers=headers).json()["common_step_types"] == ["task", "event"]
    refused = client.put(f"{base}/step-type-settings", json={"common_step_types": ["task"]}, headers=headers)
    assert refused.status_code == 409


def test_an_organisation_workflow_follows_the_organisation_list(client, admin_token):
    org, _, token = setup(client, admin_token, "WF Common Org Workflow Co")
    headers = auth_headers(token)
    client.put(f"{org_base(org['id'])}/step-type-settings", json={"common_step_types": ["task", "annotation"]}, headers=headers)
    workflow = create_workflow(client, token, org_base(org["id"]), "Org flow")
    assert detail(client, token, org_base(org["id"]), workflow["id"])["common_step_types"] == ["task", "annotation"]


def test_the_choice_travels_in_the_project_bundle_and_the_project_configuration(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Common Bundle Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    client.put(f"{base}/step-type-settings", json={"common_step_types": ["task", "event"]}, headers=headers)
    configuration = client.get(
        f"/api/v1/projects/{project['id']}/configuration?section=workflow_capture.common_step_types", headers=headers,
    )
    assert configuration.status_code == 200, configuration.text
    assert '"common_step_types"' in configuration.text and "annotation" not in configuration.text
    exported = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    copied = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Common copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=headers,
    )
    assert copied.status_code in (200, 201), copied.text
    copy_base = project_base(copied.json().get("project", copied.json())["id"])
    assert client.get(f"{copy_base}/step-type-settings", headers=headers).json()["common_step_types"] == ["task", "event"]
