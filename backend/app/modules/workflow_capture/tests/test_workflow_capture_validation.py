"""
Module: modules.workflow_capture.tests.test_workflow_capture_validation

The flow check: each rule on its own, the check endpoint, the gate on submitting and activating, the default failure
mode, the content rule and its inheritance, and what bundles do with all of them. The rule tests build content by value;
the others use the API, each with its own organisation.
"""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Sequence
from typing import Any

import pytest

from app.modules.workflow_capture.tests._helpers import (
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


def _step(
    key: str, step_type: str = "task", lane: str | None = None, parent: str | None = None, call: str | None = None,
    role: str = "automatic",
) -> dict[str, Any]:
    return {
        "id": key, "code": key.upper(), "name": key, "step_type": step_type, "flow_role": role, "lane_id": lane,
        "stage_id": None, "parent_id": parent, "called_workflow_id": call, "position": 0,
    }


def _flow(source: str, target: str, kind: str = "sequence", label: str = "") -> dict[str, Any]:
    return {"source_step_id": source, "target_step_id": target, "flow_kind": kind, "label": label}


def _content(
    steps: Sequence[dict], flows: Sequence[dict] = (), lanes: Sequence[dict] = (), default: str = "",
    handler: str | None = None,
) -> dict[str, Any]:
    """Content built by value; each step's position is its place among the steps of its parent."""
    counts: dict[str | None, int] = {}
    placed = []
    for step in steps:
        index = counts.get(step["parent_id"], 0)
        counts[step["parent_id"]] = index + 1
        placed.append({**step, "position": index})
    return {
        "default_failure_description": default, "default_failure_step_id": handler, "lanes": list(lanes),
        "steps": placed, "flows": list(flows),
    }


def _found(content: dict, rule: str = "optional", severity: str = "error") -> list[tuple[str, str | None]]:
    return [(p.code, p.step_id) for p in check(content, content_rule=rule) if p.severity == severity]


def _complete(*extra_flows: dict) -> dict[str, Any]:
    """Start, an activity with a failure path to a second end, and an end; the outline connects the rest."""
    return _content(
        [_step("start", "event"), _step("work"), _step("done", "event", role="end"), _step("failed", "event")],
        [_flow("work", "failed", "failure"), *extra_flows],
    )


def test_a_complete_workflow_has_no_problem():
    assert check(_complete(), content_rule="steps_required") == []


@pytest.mark.parametrize("step_type", ["task", "user_task", "script_task", "transaction", "adhoc_sub_process"])
def test_every_activity_needs_a_failure_path_or_a_default_failure_mode(step_type):
    steps = [_step("start", "event"), _step("work", step_type), _step("done", "event")]
    assert _found(_content(steps)) == [("no_failure_path", "work")]
    assert _found(_content(steps, default="Tell the owner.")) == []
    assert _found(_content(steps, default="   ")) == [("no_failure_path", "work")]


def test_a_step_that_has_children_or_calls_a_workflow_is_an_activity():
    steps = [
        _step("start", "event"), _step("outer"), _step("inner", "event", parent="outer"),
        _step("caller", call="00000000-0000-0000-0000-000000000001"), _step("done", "event"),
    ]
    assert _found(_content(steps)) == [("no_failure_path", "outer"), ("no_failure_path", "caller")]
    assert _found(_content(steps, default="Stop.")) == []


def test_a_process_may_have_several_entries_and_the_outline_supplies_the_rest():
    bare = _content([_step("a", "event"), _step("b", "event")])
    assert _found(bare) == []
    two_starts = _content(
        [_step("s1", "event"), _step("s2", "event", role="start"), _step("done", "event")],
        [_flow("s1", "done"), _flow("s2", "done")],
    )
    assert check(two_starts, content_rule="optional") == []


def test_every_step_but_an_end_leads_on_and_is_reached_from_the_start():
    steps = [
        _step("start", "event"), _step("gate", "parallel_gateway"), _step("done", "event"),
        _step("note", "annotation"), _step("data", "data_object"),
    ]
    found = _found(_content(steps, [_flow("start", "done")]))
    assert found == [("no_outgoing", "gate"), ("unreachable", "gate")]


def test_the_handler_of_the_default_failure_mode_counts_as_reached():
    steps = [
        _step("start", "event"), _step("work"), _step("done", "event", role="end"), _step("recover"),
        _step("end2", "event"),
    ]
    assert _found(_content(steps, default="Recover.")) == [("unreachable", "recover"), ("unreachable", "end2")]
    assert _found(_content(steps, default="Recover.", handler="recover")) == []


def test_unlabelled_branches_are_a_warning_only():
    for gateway, warned in (("exclusive_gateway", True), ("inclusive_gateway", True), ("parallel_gateway", False)):
        content = _content(
            [
                _step("start", "event"), _step("which", gateway), _step("yes", "event", role="end"),
                _step("no", "event", role="end"),
            ],
            [_flow("start", "which"), _flow("which", "yes", label="Yes"), _flow("which", "no")],
        )
        assert _found(content) == []
        assert _found(content, severity="warning") == ([("unlabelled_branch", "which")] if warned else [])


def test_steps_with_no_connection_are_read_in_order():
    content = _content([_step("first"), _step("second")])
    assert _found(content) == [("no_failure_path", "first"), ("no_failure_path", "second")]
    assert _found(_content([_step("first"), _step("second")], default="Stop.")) == []


def test_an_explicit_connection_replaces_the_one_the_outline_implies():
    steps = [_step("a", "event"), _step("b"), _step("c"), _step("d", "event")]
    jump = _content(steps, [_flow("a", "c")], default="Stop.")
    assert _found(jump) == [("no_outgoing", "b"), ("unreachable", "b")]
    joined = _content(steps, [_flow("a", "c"), _flow("b", "c")], default="Stop.")
    assert _found(joined) == [("unreachable", "b")]


def test_each_pool_with_steps_is_a_process_of_its_own():
    lanes = [{"id": "p1", "kind": "pool", "name": "Shop"}, {"id": "p2", "kind": "pool", "name": "Supplier"}]
    steps = [
        _step("a", "event", "p1"), _step("b", "event", "p1"),
        _step("c", "event", "p2"), _step("d", "task", "p2"), _step("e", "event", "p2"),
    ]
    assert _found(_content(steps, [], lanes), severity="error") == [("no_failure_path", "d")]
    assert _found(_content(steps, [_flow("c", "e")], lanes)) == [("no_failure_path", "d"), ("no_outgoing", "d"), ("unreachable", "d")]


def test_the_children_of_a_step_are_a_process_of_their_own():
    steps = [
        _step("start", "event"), _step("outer"), _step("done", "event"),
        _step("c1", "event", parent="outer"), _step("c2", "task", parent="outer"), _step("c3", "task", parent="outer"),
    ]
    assert _found(_content(steps, default="Stop.")) == []
    jump = _content(steps, [_flow("c1", "c3")], default="Stop.")
    assert _found(jump) == [("no_outgoing", "c2"), ("unreachable", "c2")]


def test_a_workflow_with_no_steps_follows_the_content_rule():
    for rule, severity in (("optional", "warning"), ("steps_required", "error")):
        assert [(p.code, p.severity) for p in check(_content([]), content_rule=rule)] == [("no_steps", severity)]
    only_notes = _content([_step("note", "annotation")])
    assert [p.code for p in check(only_notes, content_rule="optional")] == ["no_steps"]


def test_a_call_that_cannot_be_followed_is_an_error_on_its_step():
    steps = [_step("start", "event"), _step("work", call="00000000-0000-0000-0000-000000000001"), _step("done", "event")]
    problems = check(_content(steps, default="Stop."), content_rule="optional", call_states={"work": "cycle"})
    assert [(p.code, p.step_id, p.severity) for p in problems] == [("call_cycle", "work", "error")]
    assert problems[0].message == '"work" calls a workflow that leads back to this one.'


def test_a_message_names_a_step_and_never_repeats_its_description():
    step = {**_step("work"), "name": "Pay", "description": "Account 12-34-56"}
    (problem,) = check(_content([step]), content_rule="optional")
    assert problem.message == '"Pay" has no failure path, and the workflow has no default failure mode.'
    assert (problem.step_id, problem.step_code) == ("work", "WORK")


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


def _unfinished(client, token, base: str, title: str = "Unfinished") -> tuple[dict, dict]:
    """A draft whose one activity has no failure path: `(workflow, step)`."""
    workflow = create_workflow(client, token, base, title)
    return workflow, add_step(client, token, base, workflow["id"], "Pay")


def test_drafts_are_never_blocked_and_activation_is_blocked_by_errors_only(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Check Co")
    base = project_base(project["id"])
    workflow, step = _unfinished(client, token, base)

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


def test_save_and_activate_follows_the_content_rule(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Check Create Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    saved = client.put(f"{base}/content-settings", json={"content_rule": "steps_required"}, headers=headers)
    assert saved.status_code == 200, saved.text
    refused = client.post(f"{base}/workflows", json={"title": "Held", "activate": True}, headers=headers)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "workflow_invalid", refused.text
    assert client.get(f"{base}/workflows", headers=headers).json() == []


def test_the_check_reads_the_version_that_is_shown(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Check View Co")
    base = project_base(project["id"])
    workflow, first, _ = built_workflow(client, token, base)
    assert _move(client, token, base, workflow["id"], "active").status_code == 200
    assert _update(client, token, base, workflow["id"], default_failure_description="").status_code == 200
    assert _check(client, token, base, workflow["id"], view="draft")["error_count"] == 1
    assert _check(client, token, base, workflow["id"], view="active")["error_count"] == 0


def test_an_active_workflow_a_stricter_rule_refuses_stays_active_and_is_reported(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Check Later Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    made = create_workflow(client, token, base, "Words only", activate=True)
    client.put(f"{base}/content-settings", json={"content_rule": "steps_required"}, headers=headers)
    assert detail(client, token, base, made["id"])["status"] == "active"
    assert _check(client, token, base, made["id"])["error_count"] == 1


# --- The default failure mode ------------------------------------------------


def test_the_handler_is_a_step_of_the_workflow_and_goes_with_it(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Handler Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, step = _unfinished(client, token, base)
    other, foreign = _unfinished(client, token, base, "Other")
    start = add_step(client, token, base, workflow["id"], "Begin", step_type="event")
    note = add_step(client, token, base, workflow["id"], "Remark", step_type="annotation")

    assert _update(client, token, base, workflow["id"], default_failure_step_id=step["id"]).status_code == 400
    text = {"default_failure_description": "Stop."}
    assert _update(client, token, base, workflow["id"], **text, default_failure_step_id=foreign["id"]).status_code == 400
    assert _update(client, token, base, workflow["id"], **text, default_failure_step_id=note["id"]).status_code == 400
    assert _update(client, token, base, workflow["id"], **text, default_failure_step_id=start["id"]).status_code == 200
    chosen = _update(client, token, base, workflow["id"], **text, default_failure_step_id=step["id"])
    assert chosen.status_code == 200, chosen.text
    assert detail(client, token, base, workflow["id"])["default_failure_step_id"] == step["id"]
    assert _update(client, token, base, workflow["id"], default_failure_description="").status_code == 400

    assert client.delete(f"{base}/steps/{step['id']}", headers=headers).status_code == 204
    shown = detail(client, token, base, workflow["id"])
    assert (shown["default_failure_step_id"], shown["default_failure_description"]) == (None, "Stop.")





def test_a_failure_path_starts_at_an_activity_and_leads_elsewhere(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Failure Rules Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, step = _unfinished(client, token, base)
    start = add_step(client, token, base, workflow["id"], "Begin", step_type="event")
    end = add_step(client, token, base, workflow["id"], "Done", step_type="event")
    url = f"{base}/workflows/{workflow['id']}/flows"

    def add(source: dict, target: dict):
        return client.post(
            url, json={"source_step_id": source["id"], "target_step_id": target["id"], "flow_kind": "failure"},
            headers=headers,
        )

    for source, target in ((start, end), (step, step)):
        assert add(source, target).status_code == 400
    assert add(step, start).status_code == 201
    assert add(step, end).status_code == 201
    changed = client.put(f"{base}/steps/{step['id']}", json={"row_version": 1, "step_type": "event"}, headers=headers)
    assert changed.status_code == 400, changed.text





# --- The content rule --------------------------------------------------------


def test_the_content_rule_is_inherited_locked_audited_and_restricted(client, admin_token):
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
    assert put(shared, content_rule="steps_required").status_code == 200
    assert seen() == ("steps_required", "organization")
    assert put(parent_base, content_rule="steps_required").status_code == 200
    assert seen() == ("steps_required", "parent_project")
    assert put(shared, content_rule="optional", locked=True).status_code == 200
    assert seen() == ("optional", "organization")
    assert put(child_base, content_rule="steps_required").status_code == 409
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


def test_a_bundle_carries_the_default_failure_mode_its_handler_and_the_content_rule(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Failure Bundle Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, first, second = built_workflow(client, token, base)
    assert _update(client, token, base, workflow["id"], default_failure_step_id=second["id"]).status_code == 200
    client.put(f"{base}/content-settings", json={"content_rule": "steps_required"}, headers=headers)
    assert _move(client, token, base, workflow["id"], "active").status_code == 200

    copy_id, _ = _import(client, token, org["id"], _export(client, token, project["id"]), "WF Failure Copy")
    copy_base = project_base(copy_id)
    assert client.get(f"{copy_base}/content-settings", headers=headers).json()["own_content_rule"] == "steps_required"
    (imported,) = client.get(f"{copy_base}/workflows", headers=headers).json()
    shown = detail(client, token, copy_base, imported["id"])
    steps = {s["name"]: s["id"] for s in shown["content"]["steps"]}
    assert shown["status"] == "draft"
    assert shown["default_failure_description"] == "Tell the requester."
    assert shown["default_failure_step_id"] == steps[second["name"]]
    (version,) = client.get(f"{copy_base}/workflows/{imported['id']}/versions", headers=headers).json()
    kept = client.get(f"{copy_base}/workflows/{imported['id']}/versions/{version['id']}", headers=headers).json()
    assert kept["default_failure_step_id"] == steps[second["name"]]


@pytest.mark.parametrize("status", ["active", "in_review", "archived", "draft"])
def test_every_imported_workflow_arrives_as_a_draft(client, admin_token, status):
    org, project, token = setup(client, admin_token, f"WF Import State {status} Co")
    base = project_base(project["id"])
    workflow, *_ = built_workflow(client, token, base)
    assert _move(client, token, base, workflow["id"], "active").status_code == 200

    def stated(data: dict) -> None:
        data["workflows"][0]["status"] = status

    bundle = _rewritten(_export(client, token, project["id"]), stated)
    copy_id, warnings = _import(client, token, org["id"], bundle, f"WF Import State {status} Copy")
    (imported,) = client.get(f"{project_base(copy_id)}/workflows", headers=auth_headers(token)).json()
    assert (imported["status"], imported["has_pending_revision"]) == ("draft", False)
    told = [warning for warning in warnings if "imported as a draft" in warning]
    assert len(told) == (0 if status == "draft" else 1), warnings


def test_a_bundle_cannot_bring_a_failure_path_or_handler_that_is_not_allowed(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Import Hostile Co")
    base = project_base(project["id"])
    workflow, first, second = built_workflow(client, token, base)
    add_step(client, token, base, workflow["id"], "Begin", step_type="event")
    add_step(client, token, base, workflow["id"], "Remark", step_type="annotation")

    def damage(data: dict) -> None:
        entry = data["workflows"][0]
        steps = {s["name"]: s["ref"] for s in entry["steps"]}
        entry["default_failure_step"] = steps["Remark"]
        entry["flows"].append(
            {"source": steps["Begin"], "target": steps[first["name"]], "flow_kind": "failure"}
        )

    bundle = _rewritten(_export(client, token, project["id"]), damage)
    copy_id, warnings = _import(client, token, org["id"], bundle, "WF Import Hostile Copy")
    copy_base = project_base(copy_id)
    (imported,) = client.get(f"{copy_base}/workflows", headers=auth_headers(token)).json()
    shown = detail(client, token, copy_base, imported["id"])
    assert shown["default_failure_step_id"] is None
    assert len(shown["content"]["flows"]) == 1
    assert len([w for w in warnings if "handles failures" in w]) == 1, warnings
    assert len([w for w in warnings if "connections were left out" in w]) == 1, warnings


# --- Lists -------------------------------------------------------------------


def test_the_default_failure_mode_and_its_handler_export_and_import(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Failure Table Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, _, second = built_workflow(client, token, base)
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
