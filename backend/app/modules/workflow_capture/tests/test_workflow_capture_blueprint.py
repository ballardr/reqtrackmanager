"""
Module: modules.workflow_capture.tests.test_workflow_capture_blueprint

Service blueprints through the API: the starting grid, lanes held in area order, one save of the whole grid that keeps
each step's code and links, the choice before a linked step goes, what marks a step, downloads, and the grid travelling
through versions, bundles and record files. Each test builds its own organisation.
"""

from __future__ import annotations

import csv
import io

from app.modules.workflow_capture.tests._helpers import (
    add_diagram,
    add_member,
    add_step,
    audit_events,
    create_workflow,
    detail,
    link,
    org_base,
    project_base,
    setup,
)
from tests.conftest import auth_headers, create_component_and_category, create_project

_AREAS = ["physical_evidence", "customer_actions", "frontstage_actions", "backstage_actions", "support_processes"]


def _url(base: str, shown: dict) -> str:
    return f"{base}/workflows/{shown['diagram']['workflow_id']}/diagrams/{shown['diagram']['id']}/blueprint"


def _blueprint(client, token, base: str, title: str = "Order coffee") -> dict:
    """A workflow with one new service blueprint, as the grid endpoint shows it."""
    workflow = create_workflow(client, token, base, title)
    diagram = add_diagram(client, token, base, workflow["id"], "Blueprint", kind="service_blueprint")
    resp = client.get(f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}/blueprint", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _content(shown: dict) -> dict:
    """The body that saves exactly what `shown` holds."""
    diagram = shown["diagram"]
    return {
        "row_version": diagram["row_version"],
        "lanes": [{"ref": x["id"], "name": x["name"], "area": x["area"]} for x in diagram["lanes"]],
        "stages": [{"ref": x["id"], "name": x["name"]} for x in diagram["stages"]],
        "steps": [
            {
                "ref": s["id"], "name": s["name"], "description": s["description"], "lane_ref": s["lane_id"],
                "stage_ref": s["stage_id"],
            }
            for s in diagram["steps"]
        ],
        "flows": [
            {
                "ref": f["id"], "source_ref": f["source_step_id"], "target_ref": f["target_step_id"],
                "flow_kind": f["flow_kind"], "label": f["label"],
            }
            for f in diagram["flows"]
        ],
    }


def _save(client, token, base: str, shown: dict, body: dict) -> dict:
    resp = client.put(_url(base, shown), json=body, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _filled(client, token, base: str) -> dict:
    """A blueprint with two stages and two connected steps."""
    shown = _blueprint(client, token, base)
    body = _content(shown)
    customer, front = body["lanes"][1]["ref"], body["lanes"][2]["ref"]
    body["stages"].append({"ref": "new:pay", "name": "Pay"})
    body["steps"] = [
        {"ref": "new:order", "name": "Order", "lane_ref": customer, "stage_ref": body["stages"][0]["ref"]},
        {"ref": "new:take", "name": "Take payment", "lane_ref": front, "stage_ref": "new:pay"},
    ]
    body["flows"] = [{"ref": "new:flow", "source_ref": "new:order", "target_ref": "new:take", "label": "Card"}]
    return _save(client, token, base, shown, body)


def _steps(shown: dict) -> dict[str, dict]:
    return {s["name"]: s for s in shown["diagram"]["steps"]}


def _pain_point(client, token, project_id: str, title: str) -> dict:
    base = f"/api/v1/projects/{project_id}/modules/context_strategy"
    types = client.get(f"{base}/pain-point-types", headers=auth_headers(token)).json()
    resp = client.post(
        f"{base}/pain-points", json={"pain_point_type_id": types[0]["id"], "title": title}, headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _enable_pain_points(client, token, org_id: str) -> None:
    resp = client.put(
        f"/api/v1/orgs/{org_id}/modules/context_strategy", json={"enabled": True}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text


def _occurs_at(client, token, org: dict, project: dict, pain_point: dict, step: dict) -> None:
    made = link(
        client, token, project["id"], "pain_point", pain_point["id"], "workflow_step", step["id"], "Occurs at", org["id"],
    )
    assert made.status_code == 201, made.text


# --- The starting grid and its lanes and stages ------------------------------


def test_a_new_blueprint_starts_with_a_lane_for_each_area_and_one_stage(client, admin_token):
    _, project, token = setup(client, admin_token, "Blueprint Start Co")
    shown = _blueprint(client, token, project_base(project["id"]))
    assert [(x["area"], x["kind"], x["position"]) for x in shown["diagram"]["lanes"]] == [
        (area, "lane", position) for position, area in enumerate(_AREAS)
    ]
    assert [x["name"] for x in shown["diagram"]["lanes"]][:2] == ["Physical evidence", "Customer actions"]
    assert [x["name"] for x in shown["diagram"]["stages"]] == ["Stage 1"]
    assert shown["diagram"]["steps"] == [] and shown["markers"] == []


def test_lanes_stay_in_area_order_and_need_an_area(client, admin_token):
    _, project, token = setup(client, admin_token, "Blueprint Lanes Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    shown = _blueprint(client, token, base)
    diagram_url = f"{base}/workflows/{shown['diagram']['workflow_id']}/diagrams/{shown['diagram']['id']}"

    refused = client.post(f"{diagram_url}/lanes", json={"name": "No area"}, headers=headers)
    assert refused.status_code == 400 and "area" in refused.json()["detail"]
    pool = client.post(f"{diagram_url}/lanes", json={"name": "P", "kind": "pool", "area": "backstage_actions"}, headers=headers)
    assert pool.status_code == 400
    added = client.post(f"{diagram_url}/lanes", json={"name": "Kiosk", "area": "customer_actions"}, headers=headers)
    assert added.status_code == 201, added.text
    names = [x["name"] for x in detail(client, token, base, shown["diagram"]["workflow_id"])["diagrams"][0]["lanes"]]
    assert names[1:4] == ["Customer actions", "Kiosk", "Frontstage actions"]

    # Moving a lane to the top of the grid keeps it within its area.
    client.put(f"{diagram_url}/lanes/{added.json()['id']}", json={"position": 0}, headers=headers)
    names = [x["name"] for x in detail(client, token, base, shown["diagram"]["workflow_id"])["diagrams"][0]["lanes"]]
    assert names[:3] == ["Physical evidence", "Kiosk", "Customer actions"]

    written = add_diagram(client, token, base, shown["diagram"]["workflow_id"], "Outline")
    other = f"{base}/workflows/{shown['diagram']['workflow_id']}/diagrams/{written['id']}"
    assert client.post(f"{other}/lanes", json={"name": "L", "area": "customer_actions"}, headers=headers).status_code == 400
    assert client.post(f"{other}/stages", json={"name": "S"}, headers=headers).status_code == 400


def test_stages_are_added_renamed_reordered_and_deleted_leaving_their_steps(client, admin_token):
    _, project, token = setup(client, admin_token, "Blueprint Stages Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    shown = _filled(client, token, base)
    workflow_id = shown["diagram"]["workflow_id"]
    stages_url = f"{base}/workflows/{workflow_id}/diagrams/{shown['diagram']['id']}/stages"

    added = client.post(stages_url, json={"name": "Leave"}, headers=headers).json()
    assert added["position"] == 2
    moved = client.put(f"{stages_url}/{added['id']}", json={"name": "Depart", "position": 0}, headers=headers)
    assert moved.status_code == 200, moved.text
    diagram = detail(client, token, base, workflow_id)["diagrams"][0]
    assert [x["name"] for x in diagram["stages"]] == ["Depart", "Stage 1", "Pay"]
    pay = diagram["stages"][2]["id"]
    assert client.delete(f"{stages_url}/{pay}", headers=headers).status_code == 204
    take = next(s for s in detail(client, token, base, workflow_id)["diagrams"][0]["steps"] if s["name"] == "Take payment")
    assert take["stage_id"] is None and take["lane_id"] is not None
    actions = [e.action for e in audit_events(workflow_id)]
    assert {"stage_added", "stage_updated", "stage_deleted"} <= set(actions)


# --- One save of the whole grid ----------------------------------------------


def test_a_save_creates_records_and_answers_with_their_ids(client, admin_token):
    _, project, token = setup(client, admin_token, "Blueprint Save Co")
    base = project_base(project["id"])
    shown = _filled(client, token, base)
    assert set(shown["ids"]) == {"new:pay", "new:order", "new:take", "new:flow"}
    assert [(s["name"], s["step_type"], s["unique_code"], s["stage_name"]) for s in shown["diagram"]["steps"]] == [
        ("Order", "blueprint_step", "STP-001", "Stage 1"), ("Take payment", "blueprint_step", "STP-002", "Pay"),
    ]
    assert _steps(shown)["Order"]["id"] == shown["ids"]["new:order"]
    assert [(f["label"], f["flow_kind"]) for f in shown["diagram"]["flows"]] == [("Card", "sequence")]


def test_moving_a_step_keeps_its_code_and_links(client, admin_token):
    org, project, token = setup(client, admin_token, "Blueprint Move Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    shown = _filled(client, token, base)
    order = _steps(shown)["Order"]
    component, category = create_component_and_category(client, token, project["id"])
    requirement = client.post(
        f"/api/v1/projects/{project['id']}/requirements",
        json={"name": "Orders are taken", "component_id": component, "category_id": category}, headers=headers,
    ).json()
    made = link(client, token, project["id"], "requirement", requirement["id"], "workflow_step", order["id"], "Implements", org["id"])
    assert made.status_code == 201, made.text

    body = _content(shown)
    body["steps"][0].update(lane_ref=body["lanes"][3]["ref"], stage_ref=body["stages"][1]["ref"])
    after = _save(client, token, base, shown, body)
    moved = _steps(after)["Order"]
    assert (moved["id"], moved["unique_code"], moved["lane_name"], moved["stage_name"]) == (
        order["id"], order["unique_code"], "Backstage actions", "Pay",
    )
    assert _steps(after)["Take payment"]["row_version"] == _steps(shown)["Take payment"]["row_version"]
    graph = client.get(f"/api/v1/projects/{project['id']}/artefacts/workflow_step/{order['id']}/link-graph", headers=headers)
    assert "Orders are taken" in graph.text


def test_a_save_that_changes_nothing_writes_nothing_and_a_stale_one_is_refused(client, admin_token):
    _, project, token = setup(client, admin_token, "Blueprint Same Co")
    base = project_base(project["id"])
    shown = _filled(client, token, base)
    workflow_id = shown["diagram"]["workflow_id"]
    events = len(audit_events(workflow_id))
    same = _save(client, token, base, shown, _content(shown))
    assert same["diagram"]["row_version"] == shown["diagram"]["row_version"] and same["ids"] == {}
    assert len(audit_events(workflow_id)) == events

    stale = {**_content(shown), "row_version": shown["diagram"]["row_version"] - 1}
    assert client.put(_url(base, shown), json=stale, headers=auth_headers(token)).status_code == 409


def test_content_that_does_not_hang_together_is_refused(client, admin_token):
    _, project, token = setup(client, admin_token, "Blueprint Broken Co")
    base = project_base(project["id"])
    shown = _filled(client, token, base)
    for damage in (
        lambda b: b["steps"].append({**b["steps"][0]}),
        lambda b: b["steps"][0].update(lane_ref="nowhere"),
        lambda b: b["flows"][0].update(target_ref="nowhere"),
        lambda b: b["stages"][0].update(name="  "),
        lambda b: b["flows"][0].update(flow_kind="failure"),
    ):
        body = _content(shown)
        damage(body)
        resp = client.put(_url(base, shown), json=body, headers=auth_headers(token))
        assert resp.status_code == 400, resp.text
    assert _content(_save(client, token, base, shown, _content(shown))) == _content(shown)


def test_another_diagrams_records_are_never_taken_over(client, admin_token):
    _, project, token = setup(client, admin_token, "Blueprint Foreign Co")
    base = project_base(project["id"])
    first = _filled(client, token, base)
    second = _blueprint(client, token, base, "Second")
    foreign = first["diagram"]["steps"][0]
    body = _content(second)
    body["steps"] = [{"ref": foreign["id"], "name": "Taken", "lane_ref": None, "stage_ref": None}]
    saved = _save(client, token, base, second, body)
    assert saved["ids"][foreign["id"]] != foreign["id"]
    unchanged = client.get(f"{base}/steps/{foreign['id']}", headers=auth_headers(token)).json()
    assert (unchanged["name"], unchanged["diagram_id"]) == (foreign["name"], first["diagram"]["id"])


def test_leaving_out_a_linked_step_asks_and_can_keep_or_delete_it(client, admin_token):
    org, project, token = setup(client, admin_token, "Blueprint Remove Co")
    _enable_pain_points(client, token, org["id"])
    base = project_base(project["id"])
    headers = auth_headers(token)
    shown = _filled(client, token, base)
    order = _steps(shown)["Order"]
    _occurs_at(client, token, org, project, _pain_point(client, token, project["id"], "Long queue"), order)
    body = _content(shown)
    body["steps"] = body["steps"][1:]
    body["flows"] = []

    refused = client.put(_url(base, shown), json=body, headers=headers)
    assert refused.status_code == 409
    assert (refused.json()["detail"]["code"], refused.json()["detail"]["steps"]) == ("steps_in_use", [order["unique_code"]])
    kept = _save(client, token, base, shown, {**body, "linked_steps": "keep"})
    stayed = _steps(kept)["Order"]
    assert (stayed["id"], stayed["lane_id"], stayed["stage_id"], stayed["position"]) == (order["id"], None, None, 1)

    body = _content(kept)
    body["steps"] = [s for s in body["steps"] if s["ref"] != order["id"]]
    gone = _save(client, token, base, kept, {**body, "linked_steps": "delete"})
    assert "Order" not in _steps(gone)

    # Naming a deleted step again brings it back with its code.
    body = _content(gone)
    body["steps"].append({"ref": order["id"], "name": "Order", "lane_ref": None, "stage_ref": None})
    back = _save(client, token, base, gone, body)
    assert (_steps(back)["Order"]["unique_code"], back["ids"]) == (order["unique_code"], {})


def test_saving_needs_the_rights_and_an_active_workflow_starts_a_revision(client, admin_token):
    org, project, token = setup(client, admin_token, "Blueprint Rights Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    shown = _filled(client, token, base)
    workflow_id = shown["diagram"]["workflow_id"]
    _, member = add_member(client, token, org["id"], project["id"], "blueprint-member@example.com")
    assert client.get(_url(base, shown), headers=auth_headers(member)).status_code == 200
    assert client.put(_url(base, shown), json=_content(shown), headers=auth_headers(member)).status_code == 403

    current = detail(client, token, base, workflow_id)
    activated = client.post(
        f"{base}/workflows/{workflow_id}/transition", json={"to": "active", "row_version": current["row_version"]},
        headers=headers,
    )
    assert activated.status_code == 200, activated.text
    _save(client, token, base, shown, _content(shown))
    assert detail(client, token, base, workflow_id)["status"] == "active"
    body = _content(shown)
    body["steps"][0]["name"] = "Order online"
    revised = _save(client, token, base, shown, body)
    assert _steps(revised).keys() == {"Order online", "Take payment"}
    assert detail(client, token, base, workflow_id)["status"] == "draft"
    served = client.get(_url(base, shown) + "?view=active", headers=headers).json()
    assert _steps(served).keys() == {"Order", "Take payment"}
    assert [x["name"] for x in served["diagram"]["stages"]] == ["Stage 1", "Pay"]


# --- Markers and downloads ---------------------------------------------------


def test_steps_are_marked_with_their_pain_points_and_tags_on_screen_and_in_the_file(client, admin_token):
    org, project, token = setup(client, admin_token, "Blueprint Marks Co")
    _enable_pain_points(client, token, org["id"])
    base = project_base(project["id"])
    headers = auth_headers(token)
    shown = _filled(client, token, base)
    order = _steps(shown)["Order"]
    pain_point = _pain_point(client, token, project["id"], "Long queue")
    _occurs_at(client, token, org, project, pain_point, order)
    tagged = client.put(
        f"/api/v1/projects/{project['id']}/artefacts/workflow_step/{order['id']}/tags", json={"tags": ["Fail point"]},
        headers=headers,
    )
    assert tagged.status_code == 200, tagged.text

    marked = client.get(_url(base, shown), headers=headers).json()
    (marker,) = marked["markers"]
    assert marker["step_id"] == order["id"]
    assert [p["unique_code"] for p in marker["pain_points"]] == [pain_point["unique_code"]]
    assert marker["tags"] == ["Fail point"]

    file_url = f"{base}/workflows/{shown['diagram']['workflow_id']}/diagrams/{shown['diagram']['id']}/file"
    picture = client.get(f"{file_url}?format=svg", headers=headers)
    assert picture.status_code == 200, picture.text
    assert picture.headers["content-type"].startswith("image/svg+xml")
    assert picture.headers["content-disposition"].startswith("attachment")
    assert picture.headers["x-content-type-options"] == "nosniff"
    for words in (pain_point["unique_code"], "Fail point", "Line of visibility", "Take payment", "Card"):
        assert words in picture.text, words
    assert "Long queue" not in picture.text
    assert client.get(f"{file_url}?format=bpmn", headers=headers).status_code == 400
    exported = audit_events(project["id"])[-1]
    assert exported.detail is not None
    assert (exported.action, exported.detail["format"], exported.detail["diagram_id"]) == (
        "records_exported", "svg", shown["diagram"]["id"],
    )


def test_a_reader_without_pain_points_sees_no_pain_point_marker(client, admin_token):
    org, project, token = setup(client, admin_token, "Blueprint Hidden Co")
    _enable_pain_points(client, token, org["id"])
    base = project_base(project["id"])
    headers = auth_headers(token)
    shown = _filled(client, token, base)
    pain_point = _pain_point(client, token, project["id"], "Long queue")
    _occurs_at(client, token, org, project, pain_point, _steps(shown)["Order"])
    off = client.put(f"/api/v1/orgs/{org['id']}/modules/context_strategy", json={"enabled": False}, headers=headers)
    assert off.status_code == 200, off.text

    assert client.get(_url(base, shown), headers=headers).json()["markers"] == []
    file_url = f"{base}/workflows/{shown['diagram']['workflow_id']}/diagrams/{shown['diagram']['id']}/file"
    assert pain_point["unique_code"] not in client.get(f"{file_url}?format=svg", headers=headers).text


def test_a_pain_point_of_a_parent_project_is_named_with_that_projects_code(client, admin_token):
    org, parent, token = setup(client, admin_token, "Blueprint Parent Co")
    _enable_pain_points(client, token, org["id"])
    child = create_project(client, token, org["id"], "Blueprint Child", parent_project_id=parent["id"])
    base = project_base(child["id"])
    headers = auth_headers(token)
    shown = _filled(client, token, base)
    pain_point = _pain_point(client, token, parent["id"], "Long queue")
    types = client.get(f"/api/v1/orgs/{org['id']}/link-types", headers=headers).json()
    made = client.post(
        f"/api/v1/projects/{child['id']}/artefacts/workflow_step/{_steps(shown)['Order']['id']}/links",
        json={
            "link_type_id": next(t["id"] for t in types if t["forward_name"] == "Occurs at"), "direction": "incoming",
            "other_type": "pain_point", "other_id": pain_point["id"], "other_project_id": parent["id"],
        },
        headers=headers,
    )
    assert made.status_code == 201, made.text

    (marker,) = client.get(_url(base, shown), headers=headers).json()["markers"]
    (record,) = marker["pain_points"]
    assert record["from_project_code"] == parent["code"]
    file_url = f"{base}/workflows/{shown['diagram']['workflow_id']}/diagrams/{shown['diagram']['id']}/file"
    assert f"{parent['code']}-{pain_point['unique_code']}" in client.get(f"{file_url}?format=svg", headers=headers).text


def test_words_are_escaped_in_the_picture(client, admin_token):
    _, project, token = setup(client, admin_token, "Blueprint Escape Co")
    base = project_base(project["id"])
    shown = _filled(client, token, base)
    body = _content(shown)
    body["steps"][0]["name"] = '<script>alert("x")</script>'
    _save(client, token, base, shown, body)
    file_url = f"{base}/workflows/{shown['diagram']['workflow_id']}/diagrams/{shown['diagram']['id']}/file"
    picture = client.get(f"{file_url}?format=svg", headers=auth_headers(token)).text
    assert "<script>" not in picture and "&lt;script&gt;" in picture


def test_an_organisations_blueprint_saves_and_downloads(client, admin_token):
    org, project, token = setup(client, admin_token, "Blueprint Org Co")
    shared = org_base(org["id"])
    shown = _filled(client, token, shared)
    assert [s["name"] for s in shown["diagram"]["steps"]] == ["Order", "Take payment"]
    file_url = f"{shared}/workflows/{shown['diagram']['workflow_id']}/diagrams/{shown['diagram']['id']}/file?format=svg"
    assert "Take payment" in client.get(file_url, headers=auth_headers(token)).text
    # A project reads it and cannot change it.
    project_url = _url(project_base(project["id"]), shown)
    assert client.get(project_url, headers=auth_headers(token)).status_code == 200
    assert client.put(project_url, json=_content(shown), headers=auth_headers(token)).status_code == 404


# --- Versions, bundles and record files --------------------------------------


def test_a_restore_brings_back_the_grid(client, admin_token):
    _, project, token = setup(client, admin_token, "Blueprint Restore Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    shown = _filled(client, token, base)
    workflow_id = shown["diagram"]["workflow_id"]
    kept = client.post(f"{base}/workflows/{workflow_id}/versions", json={}, headers=headers).json()
    body = _content(shown)
    body["stages"] = [{"ref": "new:only", "name": "Only"}]
    body["lanes"] = [{**body["lanes"][0], "name": "Evidence"}]
    for step in body["steps"]:
        step.update(lane_ref=None, stage_ref=None)
    body["flows"] = []
    _save(client, token, base, shown, body)

    restored = client.post(
        f"{base}/workflows/{workflow_id}/versions/{kept['id']}/restore",
        json={"row_version": detail(client, token, base, workflow_id)["row_version"]}, headers=headers,
    )
    assert restored.status_code == 200, restored.text
    again = client.get(_url(base, shown), headers=headers).json()
    expected = _content(shown)
    found = _content(again)
    found["flows"], expected["flows"] = [], []
    assert {k: v for k, v in found.items() if k != "row_version"} == {k: v for k, v in expected.items() if k != "row_version"}
    assert [f["label"] for f in again["diagram"]["flows"]] == ["Card"]


def test_step_files_name_the_lane_and_stage(client, admin_token):
    _, project, token = setup(client, admin_token, "Blueprint Files Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    shown = _filled(client, token, base)
    records = f"/api/v1/projects/{project['id']}/records/workflow_step"
    exported = client.get(f"{records}/export?format=csv", headers=headers)
    assert exported.status_code == 200, exported.text
    rows = list(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig"))))
    assert [(r["name"], r["lane"], r["stage"]) for r in rows] == [
        ("Order", "Customer actions", "Stage 1"), ("Take payment", "Frontstage actions", "Pay"),
    ]
    rows[0].update(stage="Pay")
    rows[1].update(stage="Nowhere")
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    imported = client.post(
        f"{records}/import?dry_run=false", files={"file": ("steps.csv", out.getvalue(), "text/csv")}, headers=headers,
    )
    assert imported.status_code == 200, imported.text
    assert "no stage named" in imported.text
    after = client.get(_url(base, shown), headers=headers).json()
    assert _steps(after)["Order"]["stage_name"] == "Pay"


def test_a_step_added_in_the_outline_may_name_its_place(client, admin_token):
    _, project, token = setup(client, admin_token, "Blueprint Outline Co")
    base = project_base(project["id"])
    shown = _blueprint(client, token, base)
    diagram = shown["diagram"]
    step = add_step(
        client, token, base, diagram["workflow_id"], diagram["id"], "Greet", step_type="blueprint_step",
        lane_id=diagram["lanes"][2]["id"], stage_id=diagram["stages"][0]["id"],
    )
    assert (step["lane_name"], step["stage_name"]) == ("Frontstage actions", "Stage 1")
    other = _blueprint(client, token, base, "Second")["diagram"]
    refused = client.put(
        f"{base}/steps/{step['id']}",
        json={"row_version": step["row_version"], "stage_id": other["stages"][0]["id"]}, headers=auth_headers(token),
    )
    assert refused.status_code == 404
