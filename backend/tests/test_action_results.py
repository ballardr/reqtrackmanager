"""Tests for the results of an action, recorded per requirement it serves (`requirement_action_results`): one result
per use, the rules for a use the action does not serve, a re-run that leaves other results alone, the list summary
and filters, the requirement's own view of its result, and the audit events."""

from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from tests.conftest import auth_headers, create_component_and_category, create_org_admin_in, create_project


def _world(client, admin_token, name):
    org, token = create_org_admin_in(client, admin_token, name)
    project = create_project(client, token, org["id"])
    component_id, category_id = create_component_and_category(client, token, project["id"])
    return token, project["id"], component_id, category_id


def _requirement(client, token, project_id, component_id, category_id, name):
    resp = client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"name": name, "component_id": component_id, "category_id": category_id}, headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _action(client, token, project_id, title="Test"):
    types = client.get(f"/api/v1/projects/{project_id}/action-types", headers=auth_headers(token)).json()
    resp = client.post(
        f"/api/v1/projects/{project_id}/actions", json={"title": title, "action_type_id": types[0]["id"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _link(client, token, project_id, requirement, action):
    resp = client.post(
        f"/api/v1/projects/{project_id}/requirements/{requirement['id']}/actions", json={"action_id": action["id"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 204, resp.text


def _put(client, token, project_id, action, body):
    return client.put(f"/api/v1/projects/{project_id}/actions/{action['id']}/results", json=body, headers=auth_headers(token))


def test_one_action_can_pass_for_one_requirement_and_fail_for_another(client, admin_token):
    token, pid, comp, cat = _world(client, admin_token, "Action Results Co")
    first, second = (_requirement(client, token, pid, comp, cat, n) for n in ("One", "Two"))
    action = _action(client, token, pid)
    _link(client, token, pid, first, action)
    _link(client, token, pid, second, action)

    assert _put(client, token, pid, action, {"requirement_id": first["id"], "result": "passed"}).status_code == 200
    body = _put(client, token, pid, action, {"requirement_id": second["id"], "result": "failed", "note": "Out of tolerance"}).json()

    assert body["result_summary"] == {"uses": 2, "recorded": 2, "passed": 1, "failed": 1}
    by_requirement = {r["requirement_id"]: r for r in body["results"]}
    assert by_requirement[first["id"]]["result"] == "passed" and by_requirement[second["id"]]["note"] == "Out of tolerance"

    seen = client.get(f"/api/v1/projects/{pid}/requirements/{second['id']}/actions", headers=auth_headers(token)).json()
    assert seen[0]["result"]["result"] == "failed"
    other = client.get(f"/api/v1/projects/{pid}/requirements/{first['id']}/actions", headers=auth_headers(token)).json()
    assert other[0]["result"]["result"] == "passed"


def test_a_result_is_replaced_and_cleared_for_its_use_only(client, admin_token):
    token, pid, comp, cat = _world(client, admin_token, "Action Results Clear Co")
    first, second = (_requirement(client, token, pid, comp, cat, n) for n in ("One", "Two"))
    action = _action(client, token, pid)
    _link(client, token, pid, first, action)
    _link(client, token, pid, second, action)
    _put(client, token, pid, action, {"requirement_id": first["id"], "result": "failed"})
    _put(client, token, pid, action, {"requirement_id": second["id"], "result": "failed"})

    replaced = _put(client, token, pid, action, {"requirement_id": first["id"], "result": "passed"}).json()
    assert replaced["result_summary"]["recorded"] == 2 and replaced["result_summary"]["passed"] == 1

    cleared = client.delete(
        f"/api/v1/projects/{pid}/actions/{action['id']}/results", params={"requirement_id": first["id"]},
        headers=auth_headers(token),
    ).json()
    assert [r["requirement_id"] for r in cleared["results"]] == [second["id"]]
    again = client.delete(
        f"/api/v1/projects/{pid}/actions/{action['id']}/results", params={"requirement_id": first["id"]},
        headers=auth_headers(token),
    )
    assert again.status_code == 200 and again.json()["result_summary"]["recorded"] == 1


def test_a_result_for_a_requirement_the_action_does_not_serve_is_refused(client, admin_token):
    token, pid, comp, cat = _world(client, admin_token, "Action Results Refuse Co")
    served, unserved = (_requirement(client, token, pid, comp, cat, n) for n in ("Served", "Unserved"))
    action = _action(client, token, pid)
    _link(client, token, pid, served, action)

    assert _put(client, token, pid, action, {"requirement_id": unserved["id"], "result": "passed"}).status_code == 400
    assert _put(client, token, pid, action, {"result": "passed"}).status_code == 400
    assert _put(client, token, pid, action, {"requirement_id": served["id"], "result": "passed", "note": "x" * 1001}).status_code == 400
    assert _put(client, token, pid, action, {"requirement_id": served["id"], "result": "maybe"}).status_code == 422


def test_an_action_serving_no_requirement_has_one_unlinked_result(client, admin_token):
    token, pid, _, _ = _world(client, admin_token, "Action Results Unlinked Co")
    action = _action(client, token, pid)
    body = _put(client, token, pid, action, {"result": "failed"}).json()
    assert body["result_summary"] == {"uses": 1, "recorded": 1, "passed": 0, "failed": 1}
    assert body["results"][0]["requirement_id"] is None


def test_the_list_filters_by_result(client, admin_token):
    token, pid, comp, cat = _world(client, admin_token, "Action Results Filter Co")
    requirement = _requirement(client, token, pid, comp, cat, "R")
    passed, failed, open_ = (_action(client, token, pid, n) for n in ("Passed", "Failed", "Open"))
    for action in (passed, failed, open_):
        _link(client, token, pid, requirement, action)
    _put(client, token, pid, passed, {"requirement_id": requirement["id"], "result": "passed"})
    _put(client, token, pid, failed, {"requirement_id": requirement["id"], "result": "failed"})

    def titles(value):
        rows = client.get(f"/api/v1/projects/{pid}/actions", params={"outcome_status": value}, headers=auth_headers(token)).json()
        return [r["title"] for r in rows]

    assert titles("failed") == ["Failed"] and titles("completed") == ["Passed"] and titles("pending") == ["Open"]


def test_recording_and_clearing_a_result_are_audited(client, admin_token):
    token, pid, comp, cat = _world(client, admin_token, "Action Results Audit Co")
    requirement = _requirement(client, token, pid, comp, cat, "R")
    action = _action(client, token, pid)
    _link(client, token, pid, requirement, action)
    _put(client, token, pid, action, {"requirement_id": requirement["id"], "result": "passed"})
    client.delete(
        f"/api/v1/projects/{pid}/actions/{action['id']}/results", params={"requirement_id": requirement["id"]},
        headers=auth_headers(token),
    )
    with SessionLocal() as db:
        actions = [
            e.action for e in db.scalars(
                select(AuditEvent).where(AuditEvent.entity_id == action["id"]).order_by(AuditEvent.created_at, AuditEvent.id)
            )
        ]
    assert "result_recorded" in actions and "result_cleared" in actions
