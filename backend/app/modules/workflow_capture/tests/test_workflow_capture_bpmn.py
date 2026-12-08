"""
Module: modules.workflow_capture.tests.test_workflow_capture_bpmn

BPMN diagrams through the API: the document and the step and flow rows stay in agreement whichever side changes, a step
with links is never lost without a choice, a stale save is refused, and a document is read as untrusted input. Each test
builds its own organisation.
"""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import event

from app.database import engine
from app.modules.workflow_capture.bpmn_xml import MAX_XML_BYTES, BpmnDocument
from app.modules.workflow_capture.tests._helpers import (
    add_diagram,
    add_member,
    add_step,
    audit_events,
    create_workflow,
    detail,
    grant_project_role,
    link,
    make_valid,
    org_base,
    project_base,
    setup,
)
from tests.conftest import auth_headers, create_component_and_category


@contextmanager
def _statements() -> Iterator[list[str]]:
    """Collects the SQL statements run inside the block."""
    found: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        found.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield found
    finally:
        event.remove(engine, "before_cursor_execute", record)


def _drawing_url(base: str, workflow_id: str, diagram_id: str) -> str:
    return f"{base}/workflows/{workflow_id}/diagrams/{diagram_id}/bpmn"


def _bpmn(client, token, base: str, title: str = "Order goods") -> tuple[dict, dict]:
    """A workflow with one empty BPMN diagram."""
    workflow = create_workflow(client, token, base, title)
    return workflow, add_diagram(client, token, base, workflow["id"], "Process", kind="bpmn")


def _get(client, token, base: str, workflow_id: str, diagram_id: str, **params) -> dict:
    resp = client.get(_drawing_url(base, workflow_id, diagram_id), params=params, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _put(client, token, base: str, shown: dict, document: BpmnDocument | str, **body):
    diagram = shown["diagram"]
    xml = document if isinstance(document, str) else document.to_text()
    return client.put(
        _drawing_url(base, diagram["workflow_id"], diagram["id"]),
        json={"row_version": diagram["row_version"], "xml": xml, **body}, headers=auth_headers(token),
    )


def _saved(client, token, base: str, shown: dict, document: BpmnDocument | str, **body) -> dict:
    resp = _put(client, token, base, shown, document, **body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _document(shown: dict) -> BpmnDocument:
    return BpmnDocument.from_text(shown["xml"])


def _steps(shown: dict) -> dict[str, dict]:
    return {s["name"]: s for s in shown["diagram"]["steps"]}


def _connections(shown: dict) -> list[tuple[str, str, str, str]]:
    names = {s["id"]: s["name"] for s in shown["diagram"]["steps"]}
    return sorted(
        (names[f["source_step_id"]], names[f["target_step_id"]], f["flow_kind"], f["label"])
        for f in shown["diagram"]["flows"]
    )


def _drawn(client, token, base: str) -> tuple[dict, dict[str, str]]:
    """A saved drawing of Start, then Raise, then Approve: `(drawing, {name: element id})`."""
    workflow, diagram = _bpmn(client, token, base)
    shown = _get(client, token, base, workflow["id"], diagram["id"])
    document = _document(shown)
    ids = {
        "Start": document.add_node("start_event", "Start"),
        "Raise": document.add_node("user_task", "Raise"),
        "Approve": document.add_node("task", "Approve"),
    }
    document.add_link("sequence", ids["Start"], ids["Raise"])
    document.add_link("sequence", ids["Raise"], ids["Approve"], "Submitted")
    return _saved(client, token, base, shown, document), ids


def _link_requirement(client, token, org: dict, project: dict, step: dict) -> None:
    component, category = create_component_and_category(client, token, project["id"])
    requirement = client.post(
        f"/api/v1/projects/{project['id']}/requirements",
        json={"name": "Orders are approved", "component_id": component, "category_id": category},
        headers=auth_headers(token),
    ).json()
    made = link(
        client, token, project["id"], "requirement", requirement["id"], "workflow_step", step["id"], "Implements",
        org["id"],
    )
    assert made.status_code == 201, made.text


# --- The drawing to the rows -------------------------------------------------


def test_saving_a_drawing_creates_steps_and_connections_with_codes(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Add Co")
    base = project_base(project["id"])
    workflow, diagram = _bpmn(client, token, base)
    empty = _get(client, token, base, workflow["id"], diagram["id"])
    assert empty["diagram"]["steps"] == [] and _document(empty).nodes() == []

    document = _document(empty)
    start = document.add_node("start_event", "Start")
    raise_ = document.add_node("user_task", "Raise")
    note = document.add_node("annotation", "Twice a week")
    document.add_link("sequence", start, raise_, "Go")
    document.add_link("association", note, raise_)
    shown = _saved(client, token, base, empty, document)

    steps = shown["diagram"]["steps"]
    assert [(s["name"], s["step_type"], s["diagram_element_id"], s["position"]) for s in steps] == [
        ("Start", "start_event", start, 0), ("Raise", "user_task", raise_, 1), ("Twice a week", "annotation", note, 2),
    ]
    assert [s["unique_code"] for s in steps] == ["STP-001", "STP-002", "STP-003"]
    assert _connections(shown) == [("Start", "Raise", "sequence", "Go"), ("Twice a week", "Raise", "association", "")]
    assert shown["diagram"]["row_version"] == empty["diagram"]["row_version"] + 1
    assert detail(client, token, base, workflow["id"])["step_count"] == 3


def test_renaming_and_moving_keep_the_step_its_code_and_its_links(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Rename Co")
    base = project_base(project["id"])
    shown, ids = _drawn(client, token, base)
    before = _steps(shown)["Raise"]
    _link_requirement(client, token, org, project, before)

    document = _document(shown)
    document.update_node(ids["Raise"], name="Raise the order", step_type="manual_task")
    shape = document._di_of(ids["Approve"])[0]
    shape[0].set("x", "900")
    after = _saved(client, token, base, shown, document)

    renamed = _steps(after)["Raise the order"]
    assert (renamed["id"], renamed["unique_code"], renamed["step_type"]) == (
        before["id"], before["unique_code"], "manual_task",
    )
    # Moving a shape changes no step.
    assert _steps(after)["Approve"]["row_version"] == _steps(shown)["Approve"]["row_version"]
    moved = _document(after).bounds(ids["Approve"])
    assert moved is not None and moved[0] == 900
    graph = client.get(
        f"/api/v1/projects/{project['id']}/artefacts/workflow_step/{before['id']}/link-graph", headers=auth_headers(token),
    )
    assert graph.status_code == 200 and "Orders are approved" in graph.text


def test_removing_an_element_with_links_asks_and_can_keep_or_delete_the_step(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Remove Co")
    base = project_base(project["id"])
    shown, ids = _drawn(client, token, base)
    raise_, approve = _steps(shown)["Raise"], _steps(shown)["Approve"]
    _link_requirement(client, token, org, project, raise_)
    document = _document(shown)
    document.remove_node(ids["Raise"])
    document.remove_node(ids["Approve"])

    refused = _put(client, token, base, shown, document)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "steps_in_use"
    assert refused.json()["detail"]["steps"] == [raise_["unique_code"]]
    unchanged = _get(client, token, base, shown["diagram"]["workflow_id"], shown["diagram"]["id"])
    assert unchanged == shown

    kept = _saved(client, token, base, shown, document, linked_steps="keep")
    assert _steps(kept)["Raise"]["diagram_element_id"] is None
    assert "Approve" not in _steps(kept)
    assert kept["diagram"]["flows"] == []
    assert client.get(f"{base}/steps/{approve['id']}", headers=auth_headers(token)).status_code == 404

    # The kept step goes back on the drawing as itself.
    again = _document(kept)
    element = again.add_node("user_task", "Raise")
    placed = _saved(client, token, base, kept, again, placed={element: raise_["id"]})
    assert (_steps(placed)["Raise"]["id"], _steps(placed)["Raise"]["diagram_element_id"]) == (raise_["id"], element)

    last = _document(placed)
    last.remove_node(element)
    deleted = _saved(client, token, base, placed, last, linked_steps="delete")
    assert "Raise" not in _steps(deleted)
    graph = client.get(
        f"/api/v1/projects/{project['id']}/artefacts/workflow_step/{raise_['id']}/link-graph", headers=auth_headers(token),
    )
    assert "Orders are approved" not in graph.text


def test_an_element_that_returns_brings_its_step_back_with_its_code(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Return Co")
    base = project_base(project["id"])
    shown, ids = _drawn(client, token, base)
    approve = _steps(shown)["Approve"]
    document = _document(shown)
    document.remove_node(ids["Approve"])
    without = _saved(client, token, base, shown, document)
    assert "Approve" not in _steps(without)

    back = _saved(client, token, base, without, shown["xml"])
    returned = _steps(back)["Approve"]
    assert (returned["id"], returned["unique_code"]) == (approve["id"], approve["unique_code"])
    assert _connections(back) == _connections(shown)


def test_a_save_based_on_an_old_version_is_refused_and_one_with_no_change_writes_nothing(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Conflict Co")
    base = project_base(project["id"])
    shown, ids = _drawn(client, token, base)
    workflow_id = shown["diagram"]["workflow_id"]

    same = _saved(client, token, base, shown, shown["xml"])
    assert same["diagram"]["row_version"] == shown["diagram"]["row_version"]
    events = len(audit_events(workflow_id))

    document = _document(shown)
    document.update_node(ids["Raise"], name="First writer")
    _saved(client, token, base, shown, document)
    second = _document(shown)
    second.update_node(ids["Raise"], name="Second writer")
    stale = _put(client, token, base, shown, second)
    assert stale.status_code == 409
    assert "First writer" in _steps(_get(client, token, base, workflow_id, shown["diagram"]["id"]))
    assert len(audit_events(workflow_id)) == events + 1


def test_a_document_is_refused_when_it_is_not_safe_or_not_allowed(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Hostile Co")
    base = project_base(project["id"])
    shown, ids = _drawn(client, token, base)
    root = '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL">'
    entity = (
        '<?xml version="1.0"?><!DOCTYPE d [<!ENTITY secret SYSTEM "file:///etc/passwd">]>'
        f'{root}<process id="p"><task id="t" name="&secret;"/></process></definitions>'
    )
    duplicate = f'{root}<process id="p"><task id="t"/><task id="t"/></process></definitions>'
    long_name = f'{root}<process id="p"><task id="t" name="{"x" * 201}"/></process></definitions>'
    bad_link = (
        f'{root}<process id="p"><task id="t"/><textAnnotation id="a"/>'
        '<sequenceFlow id="f" sourceRef="t" targetRef="a"/></process></definitions>'
    )
    for xml in (entity, duplicate, long_name, bad_link, "<html/>", "not xml"):
        resp = _put(client, token, base, shown, xml)
        assert resp.status_code == 400, (xml[:60], resp.text)
        assert "root:" not in resp.text
    assert _put(client, token, base, shown, "x" * (MAX_XML_BYTES + 1)).status_code == 422
    workflow_id = shown["diagram"]["workflow_id"]
    assert _get(client, token, base, workflow_id, shown["diagram"]["id"]) == shown

    written = add_diagram(client, token, base, workflow_id, "In words")
    url = _drawing_url(base, workflow_id, written["id"])
    assert client.get(url, headers=auth_headers(token)).status_code == 400
    put = client.put(url, json={"row_version": 1, "xml": shown["xml"]}, headers=auth_headers(token))
    assert put.status_code == 400


def test_content_the_product_does_not_project_stays_in_the_document(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Unknown Co")
    base = project_base(project["id"])
    workflow, diagram = _bpmn(client, token, base)
    shown = _get(client, token, base, workflow["id"], diagram["id"])
    xml = (
        '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:x="urn:other" id="d">'
        '<process id="p"><task id="t" name="Known"><extensionElements><x:colour value="red"/></extensionElements></task>'
        '<implicitThrowEvent id="g" name="Not projected"/></process></definitions>'
    )
    saved = _saved(client, token, base, shown, xml)
    assert list(_steps(saved)) == ["Known"]
    assert "implicitThrowEvent" in saved["xml"] and 'value="red"' in saved["xml"]
    renamed = client.put(
        f"{base}/steps/{_steps(saved)['Known']['id']}", json={"row_version": 1, "name": "Renamed"},
        headers=auth_headers(token),
    )
    assert renamed.status_code == 200, renamed.text
    after = _get(client, token, base, workflow["id"], diagram["id"])
    assert "implicitThrowEvent" in after["xml"] and 'value="red"' in after["xml"] and 'name="Renamed"' in after["xml"]


# --- The rows to the drawing -------------------------------------------------


def test_changes_made_in_the_outline_are_drawn(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Outline Co")
    base = project_base(project["id"])
    workflow, diagram = _bpmn(client, token, base)
    headers = auth_headers(token)
    diagram_url = f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}"
    first = add_step(client, token, base, workflow["id"], diagram["id"], "Raise", step_type="user_task")
    second = add_step(client, token, base, workflow["id"], diagram["id"], "Approve")
    made = client.post(
        f"{diagram_url}/flows", json={"source_step_id": first["id"], "target_step_id": second["id"], "label": "Sent"},
        headers=headers,
    )
    assert made.status_code == 201, made.text

    drawn = _document(_get(client, token, base, workflow["id"], diagram["id"]))
    assert [(n.name, n.step_type) for n in drawn.nodes()] == [("Raise", "user_task"), ("Approve", "task")]
    assert [(link_.kind, link_.label) for link_ in drawn.links()] == [("sequence", "Sent")]
    assert all(drawn.bounds(node.id) for node in drawn.nodes())

    changed = client.put(
        f"{base}/steps/{second['id']}", json={"row_version": 1, "name": "Authorise", "step_type": "manual_task"},
        headers=headers,
    )
    assert changed.status_code == 200, changed.text
    drawn = _document(_get(client, token, base, workflow["id"], diagram["id"]))
    assert [(n.name, n.step_type) for n in drawn.nodes()][1] == ("Authorise", "manual_task")

    assert client.delete(f"{base}/steps/{first['id']}", headers=headers).status_code == 204
    drawn = _document(_get(client, token, base, workflow["id"], diagram["id"]))
    assert [n.name for n in drawn.nodes()] == ["Authorise"] and drawn.links() == []

    third = add_step(client, token, base, workflow["id"], diagram["id"], "Pay")
    message = client.post(
        f"{diagram_url}/flows",
        json={"source_step_id": second["id"], "target_step_id": third["id"], "flow_kind": "message"}, headers=headers,
    )
    assert message.status_code == 400
    unsupported = client.post(f"{diagram_url}/steps", json={"name": "x", "step_type": "blueprint_step"}, headers=headers)
    assert unsupported.status_code == 400


# --- Rights, scopes and kept versions ----------------------------------------


def test_saving_needs_the_author_role_and_reading_needs_membership(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Rights Co")
    base = project_base(project["id"])
    shown, ids = _drawn(client, token, base)
    user_id, member = add_member(client, token, org["id"], project["id"], "bpmn.member@example.com")
    workflow_id, diagram_id = shown["diagram"]["workflow_id"], shown["diagram"]["id"]
    assert _get(client, member, base, workflow_id, diagram_id)["xml"] == shown["xml"]
    document = _document(shown)
    document.update_node(ids["Raise"], name="No")
    assert _put(client, member, base, shown, document).status_code == 403
    grant_project_role(client, token, project["id"], user_id, "workflow_author")
    assert _put(client, member, base, shown, document).status_code == 200


def test_an_organisation_drawing_is_read_only_in_a_project_and_shows_the_active_version(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Org Co")
    company = org_base(org["id"])
    shown, ids = _drawn(client, token, company)
    workflow_id, diagram_id = shown["diagram"]["workflow_id"], shown["diagram"]["id"]
    make_valid(client, token, company, workflow_id)
    shown = _get(client, token, company, workflow_id, diagram_id)
    activated = client.post(
        f"{company}/workflows/{workflow_id}/transition",
        json={"to": "active", "row_version": detail(client, token, company, workflow_id)["row_version"]},
        headers=auth_headers(token),
    )
    assert activated.status_code == 200, activated.text

    document = _document(shown)
    document.update_node(ids["Raise"], name="Proposed wording")
    _saved(client, token, company, shown, document)

    base = project_base(project["id"])
    served = _get(client, token, base, workflow_id, diagram_id)
    assert "Proposed wording" not in served["xml"] and "Raise" in _steps(served)
    assert _put(client, token, base, served, document).status_code == 404
    assert "Proposed wording" in _get(client, token, company, workflow_id, diagram_id)["xml"]
    assert "Proposed wording" not in _get(client, token, company, workflow_id, diagram_id, view="active")["xml"]


def test_restoring_a_version_brings_back_the_drawing_and_the_codes(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Restore Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    shown, ids = _drawn(client, token, base)
    workflow_id, diagram_id = shown["diagram"]["workflow_id"], shown["diagram"]["id"]
    version = client.post(f"{base}/workflows/{workflow_id}/versions", json={}, headers=headers)
    assert version.status_code == 201, version.text

    document = _document(shown)
    document.remove_node(ids["Approve"])
    later = document.add_node("task", "Added later")
    changed = _saved(client, token, base, shown, document)
    _link_requirement(client, token, org, project, _steps(changed)["Added later"])

    restored = client.post(
        f"{base}/workflows/{workflow_id}/versions/{version.json()['id']}/restore",
        json={"row_version": detail(client, token, base, workflow_id)["row_version"], "linked_steps": "keep"},
        headers=headers,
    )
    assert restored.status_code == 200, restored.text
    after = _get(client, token, base, workflow_id, diagram_id)
    assert _steps(after)["Approve"]["unique_code"] == _steps(shown)["Approve"]["unique_code"]
    assert _steps(after)["Approve"]["diagram_element_id"] == ids["Approve"]
    assert _steps(after)["Added later"]["diagram_element_id"] is None
    assert later not in after["xml"] and _connections(after) == _connections(shown)
    # Saving the restored drawing as it is changes nothing.
    assert _saved(client, token, base, after, after["xml"])["diagram"] == after["diagram"]


# --- Bundles -----------------------------------------------------------------


def _rewritten(content: bytes, change) -> bytes:
    """The bundle with `project.json` changed by `change(data)`."""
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


def _imported(client, token, org_id: str, content: bytes, name: str) -> tuple[str, dict]:
    """Imports a project bundle and returns `(module base, the first workflow's detail)`."""
    resp = client.post(
        "/api/v1/projects/import", data={"organization_id": org_id, "name": name},
        files={"file": ("bundle.zip", content, "application/zip")}, headers=auth_headers(token),
    )
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    base = project_base(body.get("project", body)["id"])
    listed = client.get(f"{base}/workflows", headers=auth_headers(token)).json()
    return base, detail(client, token, base, listed[0]["id"])


def test_a_bundle_carries_the_drawing_and_its_versions(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Bundle Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    shown, ids = _drawn(client, token, base)
    saved = client.post(f"{base}/workflows/{shown['diagram']['workflow_id']}/versions", json={}, headers=headers)
    assert saved.status_code == 201, saved.text
    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    assert export.status_code == 200, export.text

    copy_base, copy = _imported(client, token, org["id"], export.content, "BPMN Bundle Copy")
    drawing = _get(client, token, copy_base, copy["id"], copy["diagrams"][0]["id"])
    assert _connections(drawing) == _connections(shown)
    assert {s["diagram_element_id"] for s in drawing["diagram"]["steps"]} == set(ids.values())
    assert _document(drawing).nodes() == _document(shown).nodes()
    assert _document(drawing).bounds(ids["Raise"]) == _document(shown).bounds(ids["Raise"])

    version = client.get(f"{copy_base}/workflows/{copy['id']}/versions", headers=headers).json()[0]
    restored = client.post(
        f"{copy_base}/workflows/{copy['id']}/versions/{version['id']}/restore",
        json={"row_version": copy["row_version"]}, headers=headers,
    )
    assert restored.status_code == 200, restored.text
    again = _get(client, token, copy_base, copy["id"], copy["diagrams"][0]["id"])
    assert _document(again).nodes() == _document(shown).nodes() and _connections(again) == _connections(shown)


def test_a_hand_edited_drawing_in_a_bundle_is_made_to_agree_with_its_rows(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Bundle Hostile Co")
    base = project_base(project["id"])
    shown, ids = _drawn(client, token, base)
    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(token))
    assert export.status_code == 200, export.text

    def extra_element(data: dict) -> None:
        diagram = data["workflows"][0]["diagrams"][0]
        diagram["diagram_xml"] = diagram["diagram_xml"].replace("</bpmn:process>", '<bpmn:task id="stray"/></bpmn:process>')
        diagram["steps"][1]["name"] = "Renamed in the file"
        diagram["lanes"] = [{"ref": "l1", "name": "Only in the file"}]

    copy_base, copy = _imported(client, token, org["id"], _rewritten(export.content, extra_element), "BPMN Agree Copy")
    drawing = _get(client, token, copy_base, copy["id"], copy["diagrams"][0]["id"])
    assert "stray" not in drawing["xml"]
    # A lane the file lists and the drawing lacks is drawn, in a pool.
    lanes = drawing["diagram"]["lanes"]
    assert [(lane["kind"], lane["name"]) for lane in lanes] == [("pool", "Pool"), ("lane", "Only in the file")]
    assert {lane["diagram_element_id"] for lane in lanes} == {c.id for c in _document(drawing).containers()}
    assert [n.name for n in _document(drawing).nodes()] == ["Start", "Renamed in the file", "Approve"]

    def unreadable(data: dict) -> None:
        data["workflows"][0]["diagrams"][0]["diagram_xml"] = '<!DOCTYPE d [<!ENTITY a "b">]><definitions/>'

    copy_base, copy = _imported(client, token, org["id"], _rewritten(export.content, unreadable), "BPMN Unread Copy")
    drawing = _get(client, token, copy_base, copy["id"], copy["diagrams"][0]["id"])
    assert _document(drawing).nodes() == [] and "ENTITY" not in drawing["xml"]
    assert [s["diagram_element_id"] for s in drawing["diagram"]["steps"]] == [None, None, None]
    assert drawing["diagram"]["flows"] == []


# --- Cost and audit ----------------------------------------------------------


def _chain(client, token, base: str, title: str, length: int) -> tuple[dict, dict]:
    workflow, diagram = _bpmn(client, token, base, title)
    shown = _get(client, token, base, workflow["id"], diagram["id"])
    document = _document(shown)
    nodes = [document.add_node("task", f"Step {n}") for n in range(length)]
    for source, target in zip(nodes, nodes[1:], strict=False):
        document.add_link("sequence", source, target)
    return _saved(client, token, base, shown, document), shown


def test_reading_and_resaving_a_drawing_cost_the_same_however_many_steps_it_has(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Cost Co")
    base = project_base(project["id"])
    costs = []
    for length in (3, 12):
        shown, _ = _chain(client, token, base, f"Chain {length}", length)
        diagram = shown["diagram"]
        with _statements() as read:
            _get(client, token, base, diagram["workflow_id"], diagram["id"])
        with _statements() as resave:
            _saved(client, token, base, shown, shown["xml"])
        costs.append((len(read), len(resave)))
    assert costs[0] == costs[1], costs


def test_the_audit_log_names_the_change_and_never_holds_the_document(client, admin_token):
    org, project, token = setup(client, admin_token, "BPMN Audit Co")
    base = project_base(project["id"])
    shown, ids = _drawn(client, token, base)
    events = [e for e in audit_events(shown["diagram"]["workflow_id"]) if e.action == "diagram_drawn"]
    assert len(events) == 1
    detail_of = events[0].detail
    assert detail_of is not None
    assert (detail_of["steps_added"], detail_of["connections_changed"]) == (3, 2)
    written = json.dumps(detail_of)
    assert "definitions" not in written and "Raise" not in written and ids["Raise"] not in written
