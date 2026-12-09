"""
Module: modules.workflow_capture.tests.test_workflow_capture_actors

Lane actors: which records a lane may name and from where, the links kept between a workflow and those records, what a
reader who may not view one is told, the words a downloaded drawing writes (with the personal-data policy), and what
publishing, restoring, deleting a record, bundles and templates do with them. Each test builds its own organisation.
"""

from __future__ import annotations

from sqlalchemy import event

from app.database import engine
from app.modules.workflow_capture.tests._helpers import (
    add_diagram,
    add_member,
    audit_events,
    built_workflow,
    create_workflow,
    detail,
    grant_org_role,
    link,
    make_valid,
    org_base,
    project_base,
    setup,
)
from tests.conftest import auth_headers, create_project

_ACTOR_MODULES = ("stakeholders", "architecture")


def _world(client, admin_token, name: str):
    """`(org, project, administrator token)` with the workflow module and the modules actors come from enabled."""
    org, project, token = setup(client, admin_token, name)
    for module in _ACTOR_MODULES:
        resp = client.put(f"/api/v1/orgs/{org['id']}/modules/{module}", json={"enabled": True}, headers=auth_headers(token))
        assert resp.status_code == 200, resp.text
    return org, project, token


def _owner_path(project_id: str | None, org_id: str | None) -> str:
    return f"/api/v1/projects/{project_id}" if project_id else f"/api/v1/orgs/{org_id}"


def _post(client, token, url: str, body: dict) -> dict:
    resp = client.post(url, json=body, headers=auth_headers(token))
    assert resp.status_code == 201, resp.text
    return resp.json()


def _persona(client, token, owner: str, name: str = "Shopper") -> str:
    return _post(client, token, f"{owner}/modules/stakeholders/personas", {"name": name})["id"]


def _stakeholder(client, token, owner: str, name: str = "Robin Example") -> str:
    return _post(client, token, f"{owner}/modules/stakeholders/stakeholders", {"name": name})["id"]


def _group(client, token, owner: str, name: str = "Warehouse staff") -> str:
    return _post(client, token, f"{owner}/modules/stakeholders/stakeholder-groups", {"name": name})["id"]


def _element(client, token, owner: str, name: str = "Order service") -> str:
    types = client.get(f"{owner}/modules/architecture/element-types", headers=auth_headers(token)).json()
    return _post(
        client, token, f"{owner}/modules/architecture/elements", {"name": name, "element_type_id": types[0]["id"]},
    )["id"]


def _lanes_url(base: str, workflow_id: str, diagram_id: str) -> str:
    return f"{base}/workflows/{workflow_id}/diagrams/{diagram_id}/lanes"


def _lane(client, token, base: str, workflow_id: str, diagram_id: str, name: str) -> str:
    return _post(client, token, _lanes_url(base, workflow_id, diagram_id), {"name": name})["id"]


def _name_actor(client, token, base: str, workflow_id: str, diagram_id: str, lane_id: str, ref, *, expect: int = 200):
    body = {"actor": None if ref is None else {"type": ref[0], "id": ref[1]}}
    resp = client.put(
        f"{_lanes_url(base, workflow_id, diagram_id)}/{lane_id}/actor", json=body, headers=auth_headers(token),
    )
    assert resp.status_code == expect, resp.text
    return resp.json()


def _named(client, token, base: str, ref, title: str = "Order goods", lane: str = "Buyer"):
    """A workflow with one written diagram and one lane naming `ref`: `(workflow id, diagram id, lane id)`."""
    workflow = create_workflow(client, token, base, title)
    diagram = add_diagram(client, token, base, workflow["id"])
    lane_id = _lane(client, token, base, workflow["id"], diagram["id"], lane)
    if ref is not None:
        _name_actor(client, token, base, workflow["id"], diagram["id"], lane_id, ref)
    return workflow["id"], diagram["id"], lane_id


def _links(client, token, project_id: str, artefact_type: str, artefact_id: str) -> list[tuple]:
    """`(phrase, other record id, dedicated, detail)` of the record's links."""
    resp = client.get(
        f"/api/v1/projects/{project_id}/artefacts/{artefact_type}/{artefact_id}/link-graph", params={"depth": 1},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    return sorted((e["phrase"], e["to_id"], e["dedicated"], e["detail"]) for e in resp.json()["edges"])


def _actors_of(shown: dict) -> dict[str, dict | None]:
    return {lane["name"]: lane["actor"] for d in shown["diagrams"] for lane in d["lanes"]}


def _actor(shown: dict, lane: str) -> dict:
    """The actor of the lane called `lane`, which has one."""
    actor = _actors_of(shown)[lane]
    assert actor is not None, lane
    return actor


def _event_detail(event_row) -> dict:
    """The detail of an audit event that records one."""
    assert event_row.detail is not None, event_row.action
    return event_row.detail


def _options(client, token, base: str, workflow_id: str) -> set[tuple[str, str]]:
    resp = client.get(f"{base}/workflows/{workflow_id}/actor-options", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return {(r["type"], r["id"]) for r in resp.json()["records"]}


def test_a_lane_names_each_kind_of_actor_and_the_link_shows_on_both_records(client, admin_token):
    org, project, token = _world(client, admin_token, "WF Actor Kinds Co")
    owner, base = _owner_path(project["id"], None), project_base(project["id"])
    refs = {
        "persona": _persona(client, token, owner),
        "stakeholder": _stakeholder(client, token, owner),
        "stakeholder_group": _group(client, token, owner),
        "architecture_element": _element(client, token, owner),
    }
    workflow = create_workflow(client, token, base)
    diagram = add_diagram(client, token, base, workflow["id"])
    assert _options(client, token, base, workflow["id"]) == set(refs.items())
    for artefact_type, record_id in refs.items():
        lane_id = _lane(client, token, base, workflow["id"], diagram["id"], artefact_type)
        saved = _name_actor(client, token, base, workflow["id"], diagram["id"], lane_id, (artefact_type, record_id))
        assert (saved["actor"]["id"], saved["actor"]["locked"]) == (record_id, False)
        assert saved["actor"]["code"] and saved["actor"]["name"]

    shown = _actors_of(detail(client, token, base, workflow["id"]))
    assert {name: actor["id"] for name, actor in shown.items() if actor} == refs
    from_workflow = _links(client, token, project["id"], "workflow", workflow["id"])
    assert from_workflow == sorted(
        ("Involves", record_id, True, f"Lane: {artefact_type}") for artefact_type, record_id in refs.items()
    )
    for artefact_type, record_id in refs.items():
        assert _links(client, token, project["id"], artefact_type, record_id) == [
            ("Is involved in", workflow["id"], True, f"Lane: {artefact_type}")
        ]


def test_the_link_follows_the_lanes_and_only_the_lanes(client, admin_token):
    org, project, token = _world(client, admin_token, "WF Actor Links Co")
    owner, base = _owner_path(project["id"], None), project_base(project["id"])
    first, second = _persona(client, token, owner, "Shopper"), _persona(client, token, owner, "Clerk")
    workflow_id, diagram_id, lane_id = _named(client, token, base, ("persona", first))
    other = _lane(client, token, base, workflow_id, diagram_id, "Second buyer")
    _name_actor(client, token, base, workflow_id, diagram_id, other, ("persona", first))
    assert _links(client, token, project["id"], "workflow", workflow_id) == [
        ("Involves", first, True, "Lanes: Buyer, Second buyer")
    ]
    renamed = client.put(
        f"{_lanes_url(base, workflow_id, diagram_id)}/{lane_id}", json={"name": "Purchaser"}, headers=auth_headers(token),
    )
    assert renamed.status_code == 200 and renamed.json()["actor"]["id"] == first, renamed.text
    assert _links(client, token, project["id"], "workflow", workflow_id)[0][3] == "Lanes: Purchaser, Second buyer"

    graph = client.get(
        f"/api/v1/projects/{project['id']}/artefacts/workflow/{workflow_id}/link-graph", headers=auth_headers(token),
    ).json()
    refused = client.delete(
        f"/api/v1/projects/{project['id']}/artefacts/workflow/{workflow_id}/links/{graph['edges'][0]['id']}",
        headers=auth_headers(token),
    )
    assert refused.status_code >= 400
    added = link(client, token, project["id"], "workflow", workflow_id, "persona", second, "Involves", org["id"])
    assert added.status_code >= 400

    _name_actor(client, token, base, workflow_id, diagram_id, lane_id, ("persona", second))
    assert [(row[1], row[3]) for row in _links(client, token, project["id"], "workflow", workflow_id)] == sorted(
        [(first, "Lane: Second buyer"), (second, "Lane: Purchaser")]
    )
    deleted = client.delete(f"{_lanes_url(base, workflow_id, diagram_id)}/{other}", headers=auth_headers(token))
    assert deleted.status_code == 204, deleted.text
    assert [row[1] for row in _links(client, token, project["id"], "workflow", workflow_id)] == [second]
    removed = client.delete(f"{base}/workflows/{workflow_id}/diagrams/{diagram_id}", headers=auth_headers(token))
    assert removed.status_code == 204, removed.text
    assert _links(client, token, project["id"], "workflow", workflow_id) == []
    assert _links(client, token, project["id"], "persona", second) == []

    changes = [
        _event_detail(e) for e in audit_events(workflow_id)
        if e.action == "lane_updated" and _event_detail(e).get("fields") == ["actor"]
    ]
    assert len(changes) == 3


def test_only_what_the_owner_may_name_is_accepted(client, admin_token):
    org, project, token = _world(client, admin_token, "WF Actor Rules Co")
    other = create_project(client, token, org["id"], "WF Actor Rules Other")
    mine = _persona(client, token, _owner_path(project["id"], None))
    theirs = _persona(client, token, _owner_path(other["id"], None), "Someone else")
    organisation = _persona(client, token, _owner_path(None, org["id"]), "Company buyer")
    base = project_base(project["id"])
    workflow_id, diagram_id, lane_id = _named(client, token, base, None)
    assert _options(client, token, base, workflow_id) == {("persona", mine), ("persona", organisation)}
    hidden = _name_actor(client, token, base, workflow_id, diagram_id, lane_id, ("persona", theirs), expect=404)
    missing = _name_actor(
        client, token, base, workflow_id, diagram_id, lane_id,
        ("persona", "00000000-0000-0000-0000-000000000000"), expect=404,
    )
    assert hidden == missing
    _name_actor(client, token, base, workflow_id, diagram_id, lane_id, ("requirement", mine), expect=422)

    shared = org_base(org["id"])
    company_id, company_diagram, company_lane = _named(client, token, shared, None, "Company process")
    assert _options(client, token, shared, company_id) == {("persona", organisation)}
    _name_actor(client, token, shared, company_id, company_diagram, company_lane, ("persona", mine), expect=404)
    saved = _name_actor(client, token, shared, company_id, company_diagram, company_lane, ("persona", organisation))
    assert saved["actor"]["organization_id"] == org["id"]

    _, member = add_member(client, token, org["id"], project["id"], "wf-actor-rules-member@example.com")
    _name_actor(client, member, base, workflow_id, diagram_id, lane_id, ("persona", mine), expect=403)
    refused = client.get(f"{base}/workflows/{workflow_id}/actor-options", headers=auth_headers(member))
    assert refused.status_code == 403

    off = client.put(f"/api/v1/orgs/{org['id']}/modules/stakeholders", json={"enabled": False}, headers=auth_headers(token))
    assert off.status_code == 200, off.text
    assert _options(client, token, base, workflow_id) == set()
    _name_actor(client, token, base, workflow_id, diagram_id, lane_id, ("persona", mine), expect=404)


def test_an_organisation_element_is_named_to_those_who_may_read_it_only(client, admin_token):
    org, project, token = _world(client, admin_token, "WF Actor Element Co")
    element = _element(client, token, _owner_path(None, org["id"]), "Payment platform")
    shared = org_base(org["id"])
    workflow_id, _, _ = _named(client, token, shared, ("architecture_element", element))
    assert _actor(detail(client, token, shared, workflow_id), "Buyer")["name"] == "Payment platform"

    user_id, member = add_member(client, token, org["id"], project["id"], "wf-actor-element@example.com")
    grant_org_role(client, token, org["id"], user_id, "org_workflow_author")
    seen = _actors_of(detail(client, member, shared, workflow_id))["Buyer"]
    assert seen == {"locked": True, "type": None, "id": None, "type_label": "", "code": "", "name": "",
                    "organization_id": None}
    assert ("architecture_element", element) not in _options(client, member, shared, workflow_id)


def _download(client, token, base: str, workflow_id: str, diagram_id: str, file_format: str = "svg") -> str:
    resp = client.get(
        f"{base}/workflows/{workflow_id}/diagrams/{diagram_id}/file", params={"format": file_format},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    return resp.text


def _set_label(client, token, base: str, workflow_id: str, value: str) -> None:
    current = detail(client, token, base, workflow_id)
    resp = client.put(
        f"{base}/workflows/{workflow_id}", json={"row_version": current["row_version"], "lane_label": value},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["lane_label"] == value
    assert {d["lane_label"] for d in resp.json()["diagrams"]} <= {value}


def _exports(workflow_owner_id: str) -> list[dict]:
    return [_event_detail(e) for e in audit_events(workflow_owner_id) if e.action == "records_exported"]


def test_a_downloaded_drawing_writes_lanes_as_the_workflow_says_and_keeps_personal_data_rules(client, admin_token):
    org, project, token = _world(client, admin_token, "WF Actor File Co")
    owner, base = _owner_path(project["id"], None), project_base(project["id"])
    person = _stakeholder(client, token, owner, "Robin Example")
    persona = _persona(client, token, owner, "Shopper")
    workflow = create_workflow(client, token, base)
    diagram = add_diagram(client, token, base, workflow["id"], "Journey", kind="service_blueprint")
    shown = detail(client, token, base, workflow["id"])["diagrams"][0]
    lanes = [lane["id"] for lane in shown["lanes"]]
    _name_actor(client, token, base, workflow["id"], diagram["id"], lanes[0], ("stakeholder", person))
    _name_actor(client, token, base, workflow["id"], diagram["id"], lanes[1], ("persona", persona))
    code = _actor(detail(client, token, base, workflow["id"]), shown["lanes"][0]["name"])["code"]

    svg = _download(client, token, base, workflow["id"], diagram["id"])
    assert "Robin" not in svg and "Shopper" not in svg
    assert _exports(project["id"])[-1]["omitted_sensitivity"] == []

    _set_label(client, token, base, workflow["id"], "actor")
    svg = _download(client, token, base, workflow["id"], diagram["id"])
    assert "Shopper" in svg and "Robin" not in svg and code in svg
    assert _exports(project["id"])[-1]["omitted_sensitivity"] == ["personal"]
    assert _exports(project["id"])[-1]["included_sensitivity"] == []

    allowed = client.put(
        f"/api/v1/orgs/{org['id']}/record-sensitivity-policy/personal", json={"allowed": True},
        headers=auth_headers(token),
    )
    assert allowed.status_code == 200, allowed.text
    svg = _download(client, token, base, workflow["id"], diagram["id"])
    assert "Robin" in svg
    assert _exports(project["id"])[-1]["included_sensitivity"] == ["personal"]

    _, member = add_member(client, token, org["id"], project["id"], "wf-actor-file-member@example.com")
    svg = _download(client, member, base, workflow["id"], diagram["id"])
    assert "Robin" not in svg


def _drawing(lane_name: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" '
        'xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" '
        'id="d" targetNamespace="urn:test">'
        '<bpmn:collaboration id="c"><bpmn:participant id="pool" name="' + lane_name + '" processRef="p"/>'
        '</bpmn:collaboration><bpmn:process id="p"/>'
        '<bpmndi:BPMNDiagram id="dg"><bpmndi:BPMNPlane id="pl" bpmnElement="c">'
        '<bpmndi:BPMNShape id="s" bpmnElement="pool" isHorizontal="true"><dc:Bounds x="0" y="0" width="600" height="200"/>'
        "</bpmndi:BPMNShape></bpmndi:BPMNPlane></bpmndi:BPMNDiagram></bpmn:definitions>"
    )


def test_a_bpmn_drawing_keeps_actors_through_saves_and_a_bpmn_file_never_holds_them(client, admin_token):
    org, project, token = _world(client, admin_token, "WF Actor Bpmn Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    persona = _persona(client, token, _owner_path(project["id"], None), "Shopper")
    workflow = create_workflow(client, token, base, lane_label="name_and_actor")
    imported = client.post(
        f"{base}/workflows/{workflow['id']}/diagrams/import", json={"name": "Flow", "xml": _drawing("Sales")},
        headers=headers,
    )
    assert imported.status_code == 201, imported.text
    diagram = imported.json()["diagram"]
    lane = diagram["lanes"][0]
    _name_actor(client, token, base, workflow["id"], diagram["id"], lane["id"], ("persona", persona))

    svg = _download(client, token, base, workflow["id"], diagram["id"])
    assert "Sales (Shopper)" in svg
    assert "Shopper" not in _download(client, token, base, workflow["id"], diagram["id"], "bpmn")

    current = client.get(f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}/bpmn", headers=headers).json()
    url = f"{base}/workflows/{workflow['id']}/diagrams/{diagram['id']}/bpmn"
    saved = client.put(
        url, json={"row_version": current["diagram"]["row_version"], "xml": current["xml"].replace("Sales", "Orders")},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["diagram"]["lanes"][0]["actor"]["id"] == persona
    assert _links(client, token, project["id"], "workflow", workflow["id"])[0][3] == "Lane: Orders"

    emptied = client.put(
        url,
        json={
            "row_version": saved.json()["diagram"]["row_version"],
            "xml": '<?xml version="1.0" encoding="UTF-8"?><bpmn:definitions '
                   'xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="d" targetNamespace="urn:test">'
                   '<bpmn:process id="p"/></bpmn:definitions>',
        },
        headers=headers,
    )
    assert emptied.status_code == 200, emptied.text
    assert _links(client, token, project["id"], "workflow", workflow["id"]) == []


def test_deleting_a_record_leaves_no_lane_naming_it(client, admin_token):
    org, project, token = _world(client, admin_token, "WF Actor Delete Co")
    owner, base = _owner_path(project["id"], None), project_base(project["id"])
    refs = [
        ("stakeholder", _stakeholder(client, token, owner)),
        ("stakeholder_group", _group(client, token, owner)),
        ("architecture_element", _element(client, token, owner)),
    ]
    paths = {
        "stakeholder": "modules/stakeholders/stakeholders",
        "stakeholder_group": "modules/stakeholders/stakeholder-groups",
        "architecture_element": "modules/architecture/elements",
    }
    for number, (artefact_type, record_id) in enumerate(refs):
        workflow_id, _, _ = _named(client, token, base, (artefact_type, record_id), f"Process {number}")
        gone = client.delete(f"{owner}/{paths[artefact_type]}/{record_id}", headers=auth_headers(token))
        assert gone.status_code in (200, 204), gone.text
        assert _actors_of(detail(client, token, base, workflow_id))["Buyer"] is None
        assert _links(client, token, project["id"], "workflow", workflow_id) == []


def _move(client, token, base: str, workflow_id: str, to: str) -> None:
    row_version = detail(client, token, base, workflow_id)["row_version"]
    resp = client.post(
        f"{base}/workflows/{workflow_id}/transition", json={"to": to, "row_version": row_version},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text


def test_a_version_holds_the_actors_and_restoring_it_brings_back_the_links(client, admin_token):
    org, project, token = _world(client, admin_token, "WF Actor Version Co")
    owner, base, headers = _owner_path(project["id"], None), project_base(project["id"]), auth_headers(token)
    first, second = _persona(client, token, owner, "Shopper"), _persona(client, token, owner, "Clerk")
    workflow, diagram, _, _ = built_workflow(client, token, base)
    lane_id = _lane(client, token, base, workflow["id"], diagram["id"], "Buyer")
    _name_actor(client, token, base, workflow["id"], diagram["id"], lane_id, ("persona", first))
    _set_label(client, token, base, workflow["id"], "actor")
    make_valid(client, token, base, workflow["id"])
    _move(client, token, base, workflow["id"], "active")

    _name_actor(client, token, base, workflow["id"], diagram["id"], lane_id, ("persona", second))
    revising = detail(client, token, base, workflow["id"])
    assert revising["has_pending_revision"]
    served = client.get(f"{base}/workflows/{workflow['id']}", params={"view": "active"}, headers=headers).json()
    assert _actor(served, "Buyer")["id"] == first
    assert served["lane_label"] == "actor"

    discarded = client.post(
        f"{base}/workflows/{workflow['id']}/discard-revision", json={"row_version": revising["row_version"]}, headers=headers,
    )
    assert discarded.status_code == 200, discarded.text
    assert _actor(discarded.json(), "Buyer")["id"] == first
    assert [row[1] for row in _links(client, token, project["id"], "workflow", workflow["id"])] == [first]


def test_publishing_keeps_organisation_actors_and_clears_the_projects_own(client, admin_token):
    org, project, token = _world(client, admin_token, "WF Actor Publish Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    own = _persona(client, token, _owner_path(project["id"], None), "Site buyer")
    common = _persona(client, token, _owner_path(None, org["id"]), "Company buyer")
    workflow, diagram, _, _ = built_workflow(client, token, base)
    for name, record in (("Local", own), ("Shared", common)):
        lane_id = _lane(client, token, base, workflow["id"], diagram["id"], name)
        _name_actor(client, token, base, workflow["id"], diagram["id"], lane_id, ("persona", record))
    preview = client.get(f"{base}/workflows/{workflow['id']}/publish", headers=headers).json()
    assert [(c["lane_name"], c["actor"]["id"]) for c in preview["cleared_actors"]] == [("Local", own)]
    published = client.post(
        f"{base}/workflows/{workflow['id']}/publish",
        json={"source": preview["source"], "row_version": preview["row_version"], "mode": "new"}, headers=headers,
    )
    assert published.status_code == 200, published.text
    copy_id = published.json()["id"]
    copy = detail(client, token, org_base(org["id"]), copy_id)
    assert _actors_of(copy)["Local"] is None and _actor(copy, "Shared")["id"] == common
    published_event = next(e for e in audit_events(copy_id) if e.action == "published")
    assert _event_detail(published_event)["actors_cleared"] == 1
    # The project workflow keeps its own actors, so the shared persona's links in the project still show it.
    assert workflow["id"] in {row[1] for row in _links(client, token, project["id"], "persona", common)}


def _statements(read) -> int:
    """The SQL statements `read` runs."""
    counted: list[int] = []

    def count(*_args) -> None:
        counted.append(1)

    event.listen(engine, "before_cursor_execute", count)
    try:
        read()
    finally:
        event.remove(engine, "before_cursor_execute", count)
    return len(counted)


def test_reading_actors_runs_the_same_statements_however_many_lanes_name_one(client, admin_token):
    _, project, token = _world(client, admin_token, "WF Actor Shape Co")
    owner, base = _owner_path(project["id"], None), project_base(project["id"])

    def add_lane(diagram_id: str, workflow_id: str, number: int) -> None:
        lane_id = _lane(client, token, base, workflow_id, diagram_id, f"Lane {number}")
        ref = ("persona", _persona(client, token, owner, f"Persona {number}"))
        _name_actor(client, token, base, workflow_id, diagram_id, lane_id, ref)

    workflow_id = create_workflow(client, token, base, "Order goods")["id"]
    diagram_id = add_diagram(client, token, base, workflow_id)["id"]
    reads = (
        lambda: detail(client, token, base, workflow_id),
        lambda: _links(client, token, project["id"], "workflow", workflow_id),
    )
    add_lane(diagram_id, workflow_id, 0)
    few = [_statements(read) for read in reads]
    for number in range(1, 6):
        add_lane(diagram_id, workflow_id, number)
    assert [_statements(read) for read in reads] == few


def _import_project(client, token, org_id: str, content: bytes, name: str) -> dict:
    resp = client.post(
        "/api/v1/projects/import", data={"organization_id": org_id, "name": name},
        files={"file": ("bundle.zip", content, "application/zip")}, headers=auth_headers(token),
    )
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    return body.get("project", body)


def _built_with_actors(client, token, org_id: str, project_id: str):
    """A workflow with a kept version, naming a project persona, a project element and an organisation persona."""
    owner, base = _owner_path(project_id, None), project_base(project_id)
    refs = {
        "Own": ("persona", _persona(client, token, owner, "Site buyer")),
        "System": ("architecture_element", _element(client, token, owner)),
        "Shared": ("persona", _persona(client, token, _owner_path(None, org_id), "Company buyer")),
    }
    workflow, diagram, _, _ = built_workflow(client, token, base, "Order goods")
    for name, ref in refs.items():
        lane_id = _lane(client, token, base, workflow["id"], diagram["id"], name)
        _name_actor(client, token, base, workflow["id"], diagram["id"], lane_id, ref)
    _set_label(client, token, base, workflow["id"], "name_and_actor")
    make_valid(client, token, base, workflow["id"])
    _move(client, token, base, workflow["id"], "active")
    return refs, workflow["id"]


def _check_copy(client, token, org_id: str, project_id: str, refs: dict) -> str:
    """The copied project's workflow names its own copies of the project's records and the same organisation record."""
    base = project_base(project_id)
    listed = client.get(f"{base}/workflows", headers=auth_headers(token)).json()
    shown = detail(client, token, base, listed[0]["id"])
    assert shown["lane_label"] == "name_and_actor"
    actors = {name: _actor(shown, name) for name in _actors_of(shown)}
    assert actors["Own"]["name"] == "Site buyer" and actors["Own"]["id"] != refs["Own"][1]
    assert actors["System"]["name"] == "Order service" and actors["System"]["id"] != refs["System"][1]
    assert actors["Shared"]["id"] == refs["Shared"][1]
    links = _links(client, token, project_id, "workflow", listed[0]["id"])
    assert [row[1] for row in links] == sorted(actor["id"] for actor in actors.values())
    assert all(row[0] == "Involves" and row[2] for row in links)
    return listed[0]["id"]


def test_a_project_bundle_and_a_template_carry_actors_and_their_links(client, admin_token):
    org, project, token = _world(client, admin_token, "WF Actor Bundle Co")
    headers = auth_headers(token)
    refs, workflow_id = _built_with_actors(client, token, org["id"], project["id"])
    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    assert export.status_code == 200, export.text
    copy = _import_project(client, token, org["id"], export.content, "WF Actor Bundle Copy")
    copied = _check_copy(client, token, org["id"], copy["id"], refs)
    base = project_base(copy["id"])
    versions = client.get(f"{base}/workflows/{copied}/versions", headers=headers).json()
    kept = client.get(f"{base}/workflows/{copied}/versions/{versions[-1]['id']}", headers=headers).json()
    assert {name: a["name"] for name, a in _actors_of(kept).items() if a} == {
        "Own": "Site buyer", "System": "Order service", "Shared": "Company buyer",
    }

    marked = client.patch(f"/api/v1/projects/{project['id']}", json={"is_template": True}, headers=headers)
    assert marked.status_code == 200, marked.text
    made = client.post(
        "/api/v1/projects",
        json={"organization_id": org["id"], "name": "WF Actor From Template", "summary": "",
              "template_project_id": project["id"]},
        headers=headers,
    )
    assert made.status_code == 201, made.text
    _check_copy(client, token, org["id"], made.json()["id"], refs)


def test_an_organisation_bundle_carries_the_actors_of_its_workflows(client, admin_token):
    org, _, token = _world(client, admin_token, "WF Actor Org Bundle Co")
    shared, headers = org_base(org["id"]), auth_headers(token)
    persona = _persona(client, token, _owner_path(None, org["id"]), "Company buyer")
    _named(client, token, shared, ("persona", persona), "Company onboarding")
    export = client.get(f"/api/v1/orgs/{org['id']}/export", headers=headers)
    assert export.status_code == 200, export.text
    resp = client.post(
        "/api/v1/orgs/import", data={"name": "WF Actor Org Bundle Copy"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    copy_id = body.get("organization", body)["id"]

    from app.database import SessionLocal
    from app.models.relationship import ArtefactLink
    from app.modules.workflow_capture.models import Workflow, WorkflowDiagram, WorkflowLane

    db = SessionLocal()
    try:
        workflow = db.query(Workflow).filter(Workflow.organization_id == copy_id).one()
        lane = (
            db.query(WorkflowLane).join(WorkflowDiagram, WorkflowDiagram.id == WorkflowLane.diagram_id)
            .filter(WorkflowDiagram.workflow_id == workflow.id).one()
        )
        assert lane.actor_type == "persona" and lane.actor_id is not None and str(lane.actor_id) != persona
        links = db.query(ArtefactLink).filter(ArtefactLink.source_id == workflow.id).order_by(ArtefactLink.id).all()
        assert [(link.target_type, link.target_id) for link in links] == [("persona", lane.actor_id)]
    finally:
        db.close()


def test_the_lane_label_setting_is_exported_and_imported(client, admin_token):
    org, project, token = _world(client, admin_token, "WF Actor Table Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    create_workflow(client, token, base, "Order goods", lane_label="actor")
    url = f"/api/v1/projects/{project['id']}/records/workflow"
    exported = client.get(f"{url}/export", params={"format": "csv"}, headers=headers)
    assert exported.status_code == 200, exported.text
    assert "lane_label" in exported.text.splitlines()[0] and ",Actor," in exported.text
    changed = exported.text.replace(",Actor,", ",Lane name and actor,")
    applied = client.post(
        f"{url}/import", files={"file": ("workflows.csv", changed.encode(), "text/csv")}, params={"dry_run": "false"},
        headers=headers,
    )
    assert applied.status_code == 200, applied.text
    listed = client.get(f"{base}/workflows", headers=headers).json()
    assert [w["lane_label"] for w in listed] == ["name_and_actor"]


def test_a_step_may_be_performed_by_an_architecture_element(client, admin_token):
    org, project, token = _world(client, admin_token, "WF Actor Performer Co")
    base = project_base(project["id"])
    element = _element(client, token, _owner_path(project["id"], None))
    _, _, first, _ = built_workflow(client, token, base)
    made = link(
        client, token, project["id"], "workflow_step", first["id"], "architecture_element", element, "Performed by",
        org["id"],
    )
    assert made.status_code == 201, made.text
