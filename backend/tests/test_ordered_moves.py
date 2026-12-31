"""Moving an item of a person-ordered list (`services.ordering`): to a position as well as one place, as one transaction with
one audit event; a project's merged type list, whose untouched rows get no override and whose moved ones still read as the
organisation's; and a requirement among its component and category, with repeated order numbers and a constant number of
statements."""

from __future__ import annotations

import pytest
from sqlalchemy import event, select

from app.database import SessionLocal, engine
from app.models.audit import AuditEvent
from app.models.requirement import RequirementVersion
from app.models.requirement_type import ProjectRequirementType
from tests.conftest import auth_headers, create_component_and_category, create_org_user, create_project, login
from tests.db_helpers import audit_detail


def _events(entity_type: str, action: str = "reordered") -> list[AuditEvent]:
    with SessionLocal() as db:
        return list(db.scalars(
            select(AuditEvent).where(AuditEvent.entity_type == entity_type, AuditEvent.action == action)
            .order_by(AuditEvent.created_at, AuditEvent.id)
        ))


def _enable(client, token, org_id, module: str) -> None:
    response = client.put(f"/api/v1/orgs/{org_id}/modules/{module}", json={"enabled": True}, headers=auth_headers(token))
    assert response.status_code == 200, response.text


def _statuses(client, token, org_id) -> list[dict]:
    return client.get(f"/api/v1/orgs/{org_id}/project-statuses", headers=auth_headers(token)).json()


def test_a_position_moves_an_organisation_entry_over_several_rows_with_one_audit_event(client, admin_token, org_id):
    h = auth_headers(admin_token)
    base = f"/api/v1/orgs/{org_id}/project-statuses"
    for name in ("Alpha", "Beta", "Gamma"):
        assert client.post(base, json={"name": name}, headers=h).status_code == 201
    before = _statuses(client, admin_token, org_id)
    gamma = before[-1]
    assert gamma["name"] == "Gamma" and len(before) >= 4
    events = len(_events("project_status_definition"))

    assert client.post(f"{base}/{gamma['id']}/move", json={"position": 1}, headers=h).status_code == 200
    assert [s["name"] for s in _statuses(client, admin_token, org_id)] == ["Gamma", *[s["name"] for s in before[:-1]]]
    recorded = _events("project_status_definition")[events:]
    assert [audit_detail(e) for e in recorded] == [{"direction": None, "position": 1, "new_position": 1}]

    # The same position again, and one place up from the first, change and record nothing.
    assert client.post(f"{base}/{gamma['id']}/move", json={"position": 1}, headers=h).status_code == 200
    assert client.post(f"{base}/{gamma['id']}/move", json={"direction": "up"}, headers=h).status_code == 200
    assert len(_events("project_status_definition")) == events + 1

    assert client.post(f"{base}/{gamma['id']}/move", json={"position": len(before)}, headers=h).status_code == 200
    assert [s["name"] for s in _statuses(client, admin_token, org_id)] == [s["name"] for s in before]
    assert client.post(f"{base}/{gamma['id']}/move", json={"position": len(before) + 1}, headers=h).status_code == 400
    for body in ({}, {"direction": "up", "position": 1}, {"position": 0}, {"direction": "sideways"}):
        assert client.post(f"{base}/{gamma['id']}/move", json=body, headers=h).status_code == 422, body


def _requirement_types(client, token, project_id) -> list[dict]:
    return client.get(f"/api/v1/projects/{project_id}/requirement-types", headers=auth_headers(token)).json()


def test_a_project_moves_a_type_without_overriding_it_or_the_rows_it_did_not_pass(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Moves types")
    h = auth_headers(admin_token)
    base = f"/api/v1/projects/{project['id']}/requirement-types"
    org_order = [t["name"] for t in client.get(f"/api/v1/orgs/{org_id}/requirement-types", headers=h).json()]
    before = _requirement_types(client, admin_token, project["id"])
    assert len(before) >= 3
    moved = client.post(f"{base}/{before[2]['id']}/move", json={"position": 1}, headers=h)
    assert moved.status_code == 200, moved.text
    names = [t["name"] for t in before]
    expected = [names[2], names[0], names[1], *names[3:]]
    assert [t["name"] for t in moved.json()] == expected
    after = _requirement_types(client, admin_token, project["id"])
    assert [t["name"] for t in after] == expected
    assert {t["source"] for t in after} == {"org"}
    with SessionLocal() as db:
        rows = db.scalars(select(ProjectRequirementType).where(ProjectRequirementType.project_id == project["id"])).all()
        assert len(rows) == 3  # only the moved type and the two it passed
    assert [audit_detail(e) for e in _events("project_requirement_type") if str(e.project_id) == project["id"]] == [
        {"direction": None, "position": 1, "new_position": 1},
    ]
    assert [t["name"] for t in client.get(f"/api/v1/orgs/{org_id}/requirement-types", headers=h).json()] == org_order

    # An entry is still found by the organisation type's id once the project has a row for it.
    again = client.post(f"{base}/{before[2]['id']}/move", json={"direction": "down"}, headers=h)
    assert [t["name"] for t in again.json()] == [names[0], names[2], names[1], *names[3:]]

    renamed = client.put(f"{base}/{after[0]['id']}", json={"name": "Renamed here"}, headers=h)
    assert renamed.status_code == 200, renamed.text
    sources = {t["name"]: t["source"] for t in _requirement_types(client, admin_token, project["id"])}
    assert sources["Renamed here"] == "project_override" and sources[names[0]] == "org"


def test_a_move_that_changes_nothing_leaves_an_inheriting_child_inheriting(client, admin_token, org_id):
    h = auth_headers(admin_token)
    parent = create_project(client, admin_token, org_id, "Moves parent", can_be_parent=True)
    child = create_project(client, admin_token, org_id, "Moves child", parent_project_id=parent["id"])
    first, second = _requirement_types(client, admin_token, parent["id"])[:2]
    assert client.put(
        f"/api/v1/projects/{parent['id']}/requirement-types/{first['id']}", json={"name": "From the parent"}, headers=h,
    ).status_code == 200
    base = f"/api/v1/projects/{child['id']}/requirement-types"
    inherited = _requirement_types(client, admin_token, child["id"])
    assert inherited[0]["name"] == "From the parent"

    assert client.post(f"{base}/{inherited[0]['id']}/move", json={"position": 1}, headers=h).status_code == 200
    with SessionLocal() as db:
        assert db.scalars(select(ProjectRequirementType).where(ProjectRequirementType.project_id == child["id"])).all() == []

    moved = client.post(f"{base}/{inherited[0]['id']}/move", json={"position": 2}, headers=h)
    assert [t["name"] for t in moved.json()][:2] == [second["name"], "From the parent"]
    assert [t["name"] for t in _requirement_types(client, admin_token, parent["id"])][0] == "From the parent"


@pytest.mark.parametrize("module,path", [
    ("risk_management", "risk-types"), ("stakeholders", "persona-types"), ("stakeholders", "stakeholder-types"),
    ("context_strategy", "pain-point-types"), ("decisions", "decision-types"),
])
def test_every_project_type_list_moves_by_position_for_its_manager_only(client, admin_token, org_id, module, path):
    project = create_project(client, admin_token, org_id, f"Moves {path}")
    h = auth_headers(admin_token)
    _enable(client, admin_token, org_id, module)
    base = f"/api/v1/projects/{project['id']}/modules/{module}/{path}"
    listed = client.get(base, headers=h)
    assert listed.status_code == 200, listed.text
    before = [t["name"] for t in listed.json()]
    last = client.get(base, headers=h).json()[-1]
    moved = client.post(f"{base}/{last['id']}/move", json={"position": 1}, headers=h)
    assert moved.status_code == 200, moved.text
    assert [t["name"] for t in moved.json()] == [before[-1], *before[:-1]]
    assert {t["source"] for t in moved.json()} == {"org"}
    assert client.post(f"{base}/{project['id']}/move", json={"position": 1}, headers=h).status_code == 404
    assert client.post(f"{base}/{moved.json()[0]['id']}/move", json={"position": 999}, headers=h).status_code == 400

    email = f"member@{path}.moves.example.com"
    user_id = create_org_user(client, admin_token, org_id, email, role="project_creator")
    client.post(
        f"/api/v1/projects/{project['id']}/roles", json={"user_id": user_id, "role": "contributor"}, headers=h,
    )
    member = login(client, email, "Password123!")
    refused = client.post(f"{base}/{moved.json()[0]['id']}/move", json={"position": 2}, headers=auth_headers(member))
    assert refused.status_code in (403, 404)


def _requirements(client, token, project, count: int) -> list[dict]:
    component_id, category_id = create_component_and_category(client, token, project["id"])
    made = []
    for i in range(count):
        response = client.post(
            f"/api/v1/projects/{project['id']}/requirements",
            json={"name": f"R{i + 1}", "component_id": component_id, "category_id": category_id}, headers=auth_headers(token),
        )
        assert response.status_code == 201, response.text
        made.append(response.json())
    return made


def _names(client, token, project) -> list[str]:
    return [r["name"] for r in client.get(f"/api/v1/projects/{project['id']}/requirements", headers=auth_headers(token)).json()]


def test_a_requirement_moves_to_a_position_even_where_order_numbers_repeat(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Moves requirements")
    made = _requirements(client, admin_token, project, 4)
    h = auth_headers(admin_token)
    url = f"/api/v1/projects/{project['id']}/requirements/{made[3]['id']}/move"
    assert client.post(url, json={"position": 2}, headers=h).status_code == 200
    assert _names(client, admin_token, project) == ["R1", "R4", "R2", "R3"]
    assert client.post(url, json={"position": 5}, headers=h).status_code == 400

    with SessionLocal() as db:
        for version in db.scalars(
            select(RequirementVersion).where(RequirementVersion.requirement_id.in_([m["id"] for m in made]))
            .order_by(RequirementVersion.id)
        ):
            version.sort_order = 0
        db.commit()
    assert _names(client, admin_token, project) == ["R1", "R2", "R3", "R4"]
    assert client.post(url, json={"direction": "up"}, headers=h).status_code == 200
    assert _names(client, admin_token, project) == ["R1", "R2", "R4", "R3"]
    details = [audit_detail(e) for e in _events("requirement", "moved") if str(e.project_id) == project["id"]]
    assert [d["new_position"] for d in details] == [2, 3]


def test_moving_a_requirement_runs_the_same_statements_whatever_the_number_beside_it(client, admin_token, org_id):
    def statements(count: int) -> int:
        project = create_project(client, admin_token, org_id, f"Moves {count}")
        made = _requirements(client, admin_token, project, count)
        seen: list[str] = []

        def record(_conn, _cursor, statement, *_args) -> None:
            seen.append(statement)

        event.listen(engine, "before_cursor_execute", record)
        try:
            response = client.post(
                f"/api/v1/projects/{project['id']}/requirements/{made[-1]['id']}/move", json={"position": 1},
                headers=auth_headers(admin_token),
            )
        finally:
            event.remove(engine, "before_cursor_execute", record)
        assert response.status_code == 200, response.text
        return len(seen)

    statements(2)  # the first request also fills the process's own caches
    assert statements(3) == statements(12)


def test_categories_are_listed_with_their_component_in_the_components_order(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Moves category list")
    h = auth_headers(admin_token)
    base = f"/api/v1/projects/{project['id']}"
    ids = {}
    for name, prefix in (("Zulu", "ZU"), ("Alpha", "AL")):
        component = client.post(f"{base}/components", json={"name": name, "prefix": prefix}, headers=h).json()
        ids[name] = component["id"]
        for number in range(3):
            created = client.post(
                f"{base}/categories", json={"name": f"{name} {number}", "prefix": f"{prefix}{number}", "component_id": component["id"]}, headers=h,
            )
            assert created.status_code == 201, created.text

    def listed() -> list[str]:
        return [c["name"] for c in client.get(f"{base}/categories", headers=h).json() if c["component_id"] in ids.values()]

    assert listed() == ["Zulu 0", "Zulu 1", "Zulu 2", "Alpha 0", "Alpha 1", "Alpha 2"]
    assert client.post(f"{base}/components/{ids['Alpha']}/move", json={"direction": "up"}, headers=h).status_code == 200
    assert listed() == ["Alpha 0", "Alpha 1", "Alpha 2", "Zulu 0", "Zulu 1", "Zulu 2"]
