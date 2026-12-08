"""
Module: modules.workflow_capture.tests.test_workflow_capture_validation

The flow check: each rule on its own, the check endpoint, the gate on submitting and activating, the default failure
mode, the diagram rule and its inheritance, and what bundles do with all of them. The rule tests build content by value;
the others use the API, each with its own organisation.
"""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Sequence
from typing import Any

import pytest

from app.modules.workflow_capture.bpmn_xml import BpmnDocument
from app.modules.workflow_capture.tests._helpers import (
    add_diagram,
    add_member,
    add_step,
    audit_events,
    built_workflow,
    create_workflow,
    detail,
    org_base,
    project_base,
    setup,
)
from app.modules.workflow_capture.validation import check
from tests.conftest import auth_headers

# --- The rules ---------------------------------------------------------------


def _step(key: str, step_type: str = "task", lane: str | None = None, element: str | None = None) -> dict[str, Any]:
    return {"id": key, "code": key.upper(), "name": key, "step_type": step_type, "lane_id": lane, "element_id": element}


def _flow(source: str, target: str, kind: str = "sequence", label: str = "") -> dict[str, Any]:
    return {"source_step_id": source, "target_step_id": target, "flow_kind": kind, "label": label}


def _diagram(
    steps: Sequence[dict], flows: Sequence[dict] = (), kind: str = "written", lanes: Sequence[dict] = (),
    xml: str | None = None,
) -> dict[str, Any]:
    return {
        "id": "d", "name": "Main", "kind": kind, "diagram_xml": xml, "lanes": list(lanes), "steps": list(steps),
        "flows": list(flows),
    }


def _content(*diagrams: dict, default: str = "", handler: str | None = None) -> dict[str, Any]:
    return {"default_failure_description": default, "default_failure_step_id": handler, "diagrams": list(diagrams)}


def _found(content: dict, rule: str = "optional", severity: str = "error") -> list[tuple[str, str | None]]:
    return [(p.code, p.step_id) for p in check(content, content_rule=rule) if p.severity == severity]


def _complete(*extra_flows: dict) -> dict[str, Any]:
    """Start, an activity with a failure path to a second end, and an end."""
    return _diagram(
        [_step("start", "start_event"), _step("work"), _step("done", "end_event"), _step("failed", "end_event")],
        [_flow("start", "work"), _flow("work", "done"), _flow("work", "failed", "failure"), *extra_flows],
    )


def test_a_complete_diagram_has_no_problem():
    assert check(_content(_complete()), content_rule="diagram_required") == []


@pytest.mark.parametrize("step_type", ["task", "user_task", "script_task", "sub_process", "call_activity", "transaction"])
def test_every_activity_needs_a_failure_path_or_a_default_failure_mode(step_type):
    diagram = _diagram(
        [_step("start", "start_event"), _step("work", step_type), _step("done", "end_event")],
        [_flow("start", "work"), _flow("work", "done")],
    )
    assert _found(_content(diagram)) == [("no_failure_path", "work")]
    assert _found(_content(diagram, default="Tell the owner.")) == []
    assert _found(_content(diagram, default="   ")) == [("no_failure_path", "work")]


def test_a_process_has_exactly_one_start_and_at_least_one_end():
    no_ends = _diagram([_step("a", "intermediate_event"), _step("b", "intermediate_event")], [_flow("a", "b"), _flow("b", "a")])
    assert _found(_content(no_ends)) == [("missing_start", None), ("missing_end", None)]
    two_starts = _diagram(
        [_step("s1", "start_event"), _step("s2", "start_event"), _step("done", "end_event")],
        [_flow("s1", "done"), _flow("s2", "done")],
    )
    assert _found(_content(two_starts)) == [("multiple_starts", None)]


def test_every_step_but_an_end_leads_on_and_is_reached_from_the_start():
    diagram = _diagram(
        [
            _step("start", "start_event"), _step("gate", "parallel_gateway"), _step("island", "intermediate_event"),
            _step("done", "end_event"), _step("note", "annotation"), _step("data", "data_object"),
        ],
        [_flow("start", "gate"), _flow("island", "done")],
    )
    assert _found(_content(diagram)) == [("no_outgoing", "gate"), ("unreachable", "island"), ("unreachable", "done")]


def test_the_handler_of_the_default_failure_mode_counts_as_reached():
    diagram = _diagram(
        [_step("start", "start_event"), _step("work"), _step("done", "end_event"), _step("recover"), _step("end2", "end_event")],
        [_flow("start", "work"), _flow("work", "done"), _flow("recover", "end2")],
    )
    assert _found(_content(diagram, default="Recover.")) == [("unreachable", "recover"), ("unreachable", "end2")]
    assert _found(_content(diagram, default="Recover.", handler="recover")) == []


def test_unlabelled_branches_are_a_warning_only():
    for gateway, warned in (("exclusive_gateway", True), ("inclusive_gateway", True), ("parallel_gateway", False)):
        diagram = _diagram(
            [_step("start", "start_event"), _step("which", gateway), _step("yes", "end_event"), _step("no", "end_event")],
            [_flow("start", "which"), _flow("which", "yes", label="Yes"), _flow("which", "no")],
        )
        assert _found(_content(diagram)) == []
        assert _found(_content(diagram), severity="warning") == ([("unlabelled_branch", "which")] if warned else [])


def test_a_written_outline_with_no_sequence_connection_is_read_in_order():
    outline = _diagram([_step("first"), _step("second")])
    assert _found(_content(outline)) == [("no_failure_path", "first"), ("no_failure_path", "second")]
    assert _found(_content(outline, default="Stop.")) == []
    drawn = _diagram([_step("first"), _step("second")], kind="bpmn")
    assert ("missing_start", None) in _found(_content(drawn, default="Stop."))


def test_each_pool_with_steps_is_a_process_of_its_own():
    lanes = [{"id": "p1", "kind": "pool", "name": "Shop"}, {"id": "p2", "kind": "pool", "name": "Supplier"},
             {"id": "p3", "kind": "pool", "name": "Outside"}]
    diagram = _diagram(
        [
            _step("a", "start_event", "p1"), _step("b", "end_event", "p1"),
            _step("c", "intermediate_event", "p2"), _step("d", "end_event", "p2"),
        ],
        [_flow("a", "b"), _flow("c", "d"), _flow("a", "c", "message")], kind="bpmn", lanes=lanes,
    )
    problems = check(_content(diagram), content_rule="optional")
    assert [(p.code, p.message) for p in problems] == [
        ("missing_start", 'Pool "Supplier" of diagram "Main" has no start event.'),
    ]


def test_a_blueprint_asks_only_that_its_steps_are_in_lanes():
    diagram = _diagram(
        [_step("a", "blueprint_step"), _step("b", "blueprint_step", "lane")], kind="service_blueprint",
        lanes=[{"id": "lane", "kind": "frontstage", "name": "Front"}],
    )
    assert _found(_content(diagram)) == [("no_lane", "a")]


def test_missing_and_empty_diagrams_follow_the_rule():
    empty = _content(_diagram([]))
    for rule, no_diagram, empty_diagram in (
        ("optional", "warning", "warning"), ("no_empty_diagrams", "warning", "error"),
        ("diagram_required", "error", "error"),
    ):
        assert [(p.code, p.severity) for p in check(_content(), content_rule=rule)] == [("no_diagram", no_diagram)]
        assert [(p.code, p.severity) for p in check(empty, content_rule=rule)] == [("empty_diagram", empty_diagram)]


def test_paths_the_rows_do_not_hold_are_read_from_the_drawing():
    document = BpmnDocument.from_text(
        '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" id="d" targetNamespace="x"><process id="p">'
        '<startEvent id="s"/><task id="work"/><endEvent id="done"/><task id="late"/><endEvent id="lateDone"/>'
        '<boundaryEvent id="timer" attachedToRef="work"><timerEventDefinition id="t"/></boundaryEvent>'
        '<sequenceFlow id="f1" sourceRef="s" targetRef="work"/><sequenceFlow id="f2" sourceRef="work" targetRef="done"/>'
        '<sequenceFlow id="f3" sourceRef="timer" targetRef="late"/><sequenceFlow id="f4" sourceRef="late" targetRef="lateDone"/>'
        "</process></definitions>"
    )
    steps = [
        _step(n.id, n.step_type, element=n.id) for n in document.nodes()
    ]
    flows = [_flow(link.source, link.target, link.kind) for link in document.links() if link.source != "timer"]
    diagram = _diagram(steps, flows, kind="bpmn", xml=document.to_text())
    assert _found(_content(diagram, default="Stop.")) == []


def test_a_message_names_a_step_and_never_repeats_its_description():
    step = {**_step("work"), "name": "Pay", "description": "Account 12-34-56"}
    (problem,) = check(_content(_diagram([step])), content_rule="optional")
    assert problem.message == '"Pay" has no failure path, and the workflow has no default failure mode.'
    assert (problem.step_id, problem.step_code, problem.diagram_id) == ("work", "WORK", "d")


# --- The endpoint and the gate -----------------------------------------------


def _check(client, token, base: str, workflow_id: str, **params) -> dict:
    resp = client.get(f"{base}/workflows/{workflow_id}/check", params=params, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _move(client, token, base: str, workflow_id: str, to: str):
    row_version = detail(client, token, base, workflow_id)["row_version"]
    return client.post(
        f"{base}/workflows/{workflow_id}/transition", json={"to": to, "row_version": row_version},
        headers=auth_headers(token),
    )


def _update(client, token, base: str, workflow_id: str, **fields):
    row_version = detail(client, token, base, workflow_id)["row_version"]
    return client.put(
        f"{base}/workflows/{workflow_id}", json={"row_version": row_version, **fields}, headers=auth_headers(token),
    )


def _unfinished(client, token, base: str, title: str = "Unfinished") -> tuple[dict, dict, dict]:
    """A draft whose one activity has no failure path: `(workflow, diagram, step)`."""
    workflow = create_workflow(client, token, base, title)
    diagram = add_diagram(client, token, base, workflow["id"])
    step = add_step(client, token, base, workflow["id"], diagram["id"], "Pay")
    return workflow, diagram, step


def test_drafts_are_never_blocked_and_activation_is_blocked_by_errors_only(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Check Co")
    base = project_base(project["id"])
    workflow, diagram, step = _unfinished(client, token, base)

    result = _check(client, token, base, workflow["id"])
    assert (result["error_count"], result["warning_count"]) == (1, 0)
    assert result["problems"][0]["step_code"] == step["unique_code"]

    refused = _move(client, token, base, workflow["id"], "active")
    assert refused.status_code == 409, refused.text
    body = refused.json()["detail"]
    assert (body["code"], [p["code"] for p in body["problems"]]) == ("workflow_invalid", ["no_failure_path"])
    assert detail(client, token, base, workflow["id"])["status"] == "draft"
    assert client.get(f"{base}/workflows/{workflow['id']}/versions", headers=auth_headers(token)).json() == []

    assert _update(client, token, base, workflow["id"], default_failure_description="Tell **finance**.").status_code == 200
    assert _move(client, token, base, workflow["id"], "active").status_code == 200


def test_submitting_is_blocked_as_activating_is(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Check Submit Co")
    base = project_base(project["id"])
    resp = client.put(f"{base}/approval-settings", json={"approval_required": True}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    workflow, *_ = _unfinished(client, token, base)
    refused = _move(client, token, base, workflow["id"], "in_review")
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "workflow_invalid", refused.text
    assert _move(client, token, base, workflow["id"], "archived").status_code == 200


def test_a_person_who_may_not_activate_is_told_that_and_not_the_problems(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Check Rights Co")
    base = project_base(project["id"])
    workflow, *_ = _unfinished(client, token, base)
    _, member = add_member(client, token, org["id"], project["id"], "wf.check@example.com")
    assert _move(client, member, base, workflow["id"], "active").status_code == 403
    assert _check(client, member, base, workflow["id"])["error_count"] == 1
    _, outsider_org, outsider = setup(client, admin_token, "WF Check Outsider Co")
    refused = client.get(f"{base}/workflows/{workflow['id']}/check", headers=auth_headers(outsider))
    assert refused.status_code in (403, 404), refused.text


def test_save_and_activate_follows_the_diagram_rule(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Check Create Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    saved = client.put(f"{base}/content-settings", json={"content_rule": "diagram_required"}, headers=headers)
    assert saved.status_code == 200, saved.text
    refused = client.post(f"{base}/workflows", json={"title": "Held", "activate": True}, headers=headers)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "workflow_invalid", refused.text
    assert client.get(f"{base}/workflows", headers=headers).json() == []


def test_the_check_reads_the_version_that_is_shown(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Check View Co")
    base = project_base(project["id"])
    workflow, diagram, first, _ = built_workflow(client, token, base)
    assert _move(client, token, base, workflow["id"], "active").status_code == 200
    assert _update(client, token, base, workflow["id"], default_failure_description="").status_code == 200
    assert _check(client, token, base, workflow["id"], view="draft")["error_count"] == 1
    assert _check(client, token, base, workflow["id"], view="active")["error_count"] == 0


def test_an_active_workflow_a_stricter_rule_refuses_stays_active_and_is_reported(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Check Later Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    made = create_workflow(client, token, base, "Words only", activate=True)
    client.put(f"{base}/content-settings", json={"content_rule": "diagram_required"}, headers=headers)
    assert detail(client, token, base, made["id"])["status"] == "active"
    assert _check(client, token, base, made["id"])["error_count"] == 1


# --- The default failure mode ------------------------------------------------


def test_the_handler_is_a_step_of_the_workflow_and_goes_with_it(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Handler Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, diagram, step = _unfinished(client, token, base)
    other, _, foreign = _unfinished(client, token, base, "Other")
    start = add_step(client, token, base, workflow["id"], diagram["id"], "Begin", step_type="start_event")

    assert _update(client, token, base, workflow["id"], default_failure_step_id=step["id"]).status_code == 400
    text = {"default_failure_description": "Stop."}
    assert _update(client, token, base, workflow["id"], **text, default_failure_step_id=foreign["id"]).status_code == 400
    assert _update(client, token, base, workflow["id"], **text, default_failure_step_id=start["id"]).status_code == 400
    chosen = _update(client, token, base, workflow["id"], **text, default_failure_step_id=step["id"])
    assert chosen.status_code == 200, chosen.text
    assert detail(client, token, base, workflow["id"])["default_failure_step_id"] == step["id"]
    assert _update(client, token, base, workflow["id"], default_failure_description="").status_code == 400

    assert client.delete(f"{base}/steps/{step['id']}", headers=headers).status_code == 204
    shown = detail(client, token, base, workflow["id"])
    assert (shown["default_failure_step_id"], shown["default_failure_description"]) == (None, "Stop.")


def test_deleting_the_diagram_of_the_handler_clears_it_and_advances_the_version(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Handler Diagram Co")
    base = project_base(project["id"])
    workflow, diagram, step = _unfinished(client, token, base)
    chosen = _update(
        client, token, base, workflow["id"], default_failure_description="Stop.", default_failure_step_id=step["id"],
    )
    assert chosen.status_code == 200, chosen.text
    before = detail(client, token, base, workflow["id"])["row_version"]

    gone = client.delete(f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}", headers=auth_headers(token))
    assert gone.status_code == 204, gone.text
    shown = detail(client, token, base, workflow["id"])
    assert shown["default_failure_step_id"] is None
    assert shown["row_version"] > before


def test_a_failure_path_starts_at_an_activity_and_leads_elsewhere(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Failure Rules Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, diagram, step = _unfinished(client, token, base)
    start = add_step(client, token, base, workflow["id"], diagram["id"], "Begin", step_type="start_event")
    end = add_step(client, token, base, workflow["id"], diagram["id"], "Done", step_type="end_event")
    url = f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}/flows"

    def add(source: dict, target: dict):
        return client.post(
            url, json={"source_step_id": source["id"], "target_step_id": target["id"], "flow_kind": "failure"},
            headers=headers,
        )

    for source, target in ((start, end), (step, step), (step, start)):
        assert add(source, target).status_code == 400
    assert add(step, end).status_code == 201
    changed = client.put(f"{base}/steps/{step['id']}", json={"row_version": 1, "step_type": "end_event"}, headers=headers)
    assert changed.status_code == 400, changed.text


def test_a_failure_path_on_a_drawing_is_an_error_boundary_event(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Boundary Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base)
    diagram = add_diagram(client, token, base, workflow["id"], "Process", kind="bpmn")
    work = add_step(client, token, base, workflow["id"], diagram["id"], "Pay")
    end = add_step(client, token, base, workflow["id"], diagram["id"], "Refused", step_type="end_event")
    url = f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}"

    made = client.post(
        f"{url}/flows", json={"source_step_id": work["id"], "target_step_id": end["id"], "flow_kind": "failure"},
        headers=headers,
    )
    assert made.status_code == 201, made.text
    shown = client.get(f"{url}/bpmn", headers=headers).json()
    document = BpmnDocument.from_text(shown["xml"])
    assert [(link.kind, link.id) for link in document.links()] == [("failure", made.json()["diagram_element_id"])]
    assert "errorEventDefinition" in shown["xml"] and len(document.error_boundaries()) == 1

    # Saving the drawing back keeps the failure path as one row.
    saved = client.put(
        f"{url}/bpmn", json={"row_version": shown["diagram"]["row_version"], "xml": shown["xml"]}, headers=headers,
    )
    assert saved.status_code == 200, saved.text
    assert [f["flow_kind"] for f in saved.json()["diagram"]["flows"]] == ["failure"]

    assert client.delete(f"{url}/flows/{made.json()['id']}", headers=headers).status_code == 204
    assert "boundaryEvent" not in client.get(f"{url}/bpmn", headers=headers).json()["xml"]


# --- The diagram rule --------------------------------------------------------


def test_the_diagram_rule_is_inherited_locked_audited_and_restricted(client, admin_token):
    org, parent, token = setup(client, admin_token, "WF Rule Co")
    headers = auth_headers(token)
    child = client.post(
        "/api/v1/projects",
        json={"organization_id": org["id"], "name": "WF Rule Child", "summary": "", "parent_project_id": parent["id"]},
        headers=headers,
    ).json()
    shared, parent_base, child_base = org_base(org["id"]), project_base(parent["id"]), project_base(child["id"])

    def put(base: str, who: str = token, **body):
        return client.put(f"{base}/content-settings", json=body, headers=auth_headers(who))

    def seen() -> tuple[str, str]:
        body = client.get(f"{child_base}/content-settings", headers=headers).json()
        return body["content_rule"], body["source"]

    assert seen() == ("optional", "default")
    assert put(shared, content_rule="no_empty_diagrams").status_code == 200
    assert seen() == ("no_empty_diagrams", "organization")
    assert put(parent_base, content_rule="diagram_required").status_code == 200
    assert seen() == ("diagram_required", "parent_project")
    assert put(shared, content_rule="optional", locked=True).status_code == 200
    assert seen() == ("optional", "organization")
    assert put(child_base, content_rule="diagram_required").status_code == 409
    assert put(shared, content_rule="anything").status_code == 422

    _, member = add_member(client, token, org["id"], parent["id"], "wf.rule@example.com")
    assert put(parent_base, member, content_rule="optional").status_code == 403
    assert put(shared, member, content_rule="optional").status_code == 403
    assert [e.action for e in audit_events(parent["id"]) if e.entity_type == "workflow_setting"] == ["updated"]


# --- Bundles -----------------------------------------------------------------


def _rewritten(content: bytes, change) -> bytes:
    source = zipfile.ZipFile(io.BytesIO(content))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            body = source.read(name)
            if name == "project.json":
                data = json.loads(body)
                change(data)
                body = json.dumps(data).encode()
            target.writestr(name, body)
    return out.getvalue()


def _export(client, token, project_id: str) -> bytes:
    resp = client.get(f"/api/v1/projects/{project_id}/export", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.content


def _import(client, token, org_id: str, content: bytes, name: str) -> tuple[str, list[str]]:
    resp = client.post(
        "/api/v1/projects/import", data={"organization_id": org_id, "name": name},
        files={"file": ("bundle.zip", content, "application/zip")}, headers=auth_headers(token),
    )
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    return body.get("project", body)["id"], body.get("warnings", [])


def test_a_bundle_carries_the_default_failure_mode_its_handler_and_the_diagram_rule(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Failure Bundle Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, _, first, second = built_workflow(client, token, base)
    assert _update(client, token, base, workflow["id"], default_failure_step_id=second["id"]).status_code == 200
    client.put(f"{base}/content-settings", json={"content_rule": "diagram_required"}, headers=headers)
    assert _move(client, token, base, workflow["id"], "active").status_code == 200

    copy_id, _ = _import(client, token, org["id"], _export(client, token, project["id"]), "WF Failure Copy")
    copy_base = project_base(copy_id)
    assert client.get(f"{copy_base}/content-settings", headers=headers).json()["own_content_rule"] == "diagram_required"
    (imported,) = client.get(f"{copy_base}/workflows", headers=headers).json()
    shown = detail(client, token, copy_base, imported["id"])
    steps = {s["name"]: s["id"] for s in shown["diagrams"][0]["steps"]}
    assert shown["status"] == "active"
    assert shown["default_failure_description"] == "Tell the requester."
    assert shown["default_failure_step_id"] == steps[second["name"]]
    (version,) = client.get(f"{copy_base}/workflows/{imported['id']}/versions", headers=headers).json()
    kept = client.get(f"{copy_base}/workflows/{imported['id']}/versions/{version['id']}", headers=headers).json()
    assert kept["default_failure_step_id"] == steps[second["name"]]


@pytest.mark.parametrize("status", ["active", "in_review"])
def test_an_import_that_fails_the_flow_check_arrives_as_a_draft(client, admin_token, status):
    org, project, token = setup(client, admin_token, f"WF Import Check {status} Co")
    base = project_base(project["id"])
    workflow, *_ = built_workflow(client, token, base)
    assert _move(client, token, base, workflow["id"], "active").status_code == 200

    def damage(data: dict) -> None:
        data["workflows"][0].update(status=status, default_failure_description="")

    bundle = _rewritten(_export(client, token, project["id"]), damage)
    copy_id, warnings = _import(client, token, org["id"], bundle, f"WF Import Check {status} Copy")
    (imported,) = client.get(f"{project_base(copy_id)}/workflows", headers=auth_headers(token)).json()
    assert imported["status"] == "draft"
    assert any("does not pass the flow check" in warning for warning in warnings), warnings


def test_an_imported_active_version_that_fails_the_check_is_not_served(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Import Served Co")
    base = project_base(project["id"])
    workflow, _, first, _ = built_workflow(client, token, base)
    assert _move(client, token, base, workflow["id"], "active").status_code == 200
    assert _update(client, token, base, workflow["id"], title="Revised").status_code == 200

    def damage(data: dict) -> None:
        for version in data["workflows"][0]["versions"]:
            version["content"]["default_failure_description"] = ""

    bundle = _rewritten(_export(client, token, project["id"]), damage)
    copy_id, warnings = _import(client, token, org["id"], bundle, "WF Import Served Copy")
    (imported,) = client.get(f"{project_base(copy_id)}/workflows", headers=auth_headers(token)).json()
    assert (imported["status"], imported["has_pending_revision"]) == ("draft", False)
    assert any("active version does not pass" in warning for warning in warnings), warnings


def test_a_bundle_cannot_bring_a_failure_path_or_handler_that_is_not_allowed(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Import Hostile Co")
    base = project_base(project["id"])
    workflow, diagram, first, second = built_workflow(client, token, base)
    add_step(client, token, base, workflow["id"], diagram["id"], "Begin", step_type="start_event")

    def damage(data: dict) -> None:
        entry = data["workflows"][0]
        steps = {s["name"]: s["ref"] for s in entry["diagrams"][0]["steps"]}
        entry["default_failure_step"] = steps["Begin"]
        entry["diagrams"][0]["flows"].append(
            {"source": steps["Begin"], "target": steps[first["name"]], "flow_kind": "failure"}
        )

    bundle = _rewritten(_export(client, token, project["id"]), damage)
    copy_id, warnings = _import(client, token, org["id"], bundle, "WF Import Hostile Copy")
    copy_base = project_base(copy_id)
    (imported,) = client.get(f"{copy_base}/workflows", headers=auth_headers(token)).json()
    shown = detail(client, token, copy_base, imported["id"])
    assert shown["default_failure_step_id"] is None
    assert len(shown["diagrams"][0]["flows"]) == 1
    assert len([w for w in warnings if "fail" in w]) == 2, warnings


# --- Lists -------------------------------------------------------------------


def test_the_default_failure_mode_and_its_handler_export_and_import(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Failure Table Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, _, _, second = built_workflow(client, token, base)
    assert _update(client, token, base, workflow["id"], default_failure_step_id=second["id"]).status_code == 200
    records = f"/api/v1/projects/{project['id']}/records/workflow"
    exported = client.get(f"{records}/export?format=csv", headers=headers)
    assert exported.status_code == 200, exported.text
    header, row = exported.text.lstrip("﻿").splitlines()[:2]
    assert "default_failure,default_failure_step" in header
    assert f"Tell the requester.,{second['unique_code']}" in row

    changed = exported.text.replace("Tell the requester.", "Ring the requester.")
    applied = client.post(
        f"{records}/import?dry_run=false", files={"file": ("workflows.csv", changed, "text/csv")}, headers=headers,
    )
    assert applied.status_code == 200, applied.text
    shown = detail(client, token, base, workflow["id"])
    assert shown["default_failure_description"] == "Ring the requester."
    assert shown["default_failure_step_id"] == second["id"]
