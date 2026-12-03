"""Reordering a project's stages: one place up or down and to a position, the same order for a retried position, a
renumbered sequence after deletions left repeated values, the manage-the-project permission, the audit entry, and the
direction value being validated on every move route."""

from __future__ import annotations

import pytest

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.project import ProjectStage
from tests.conftest import auth_headers, create_org_user, create_project, login


def _url(project_id: str, tail: str = "") -> str:
    return f"/api/v1/projects/{project_id}/{tail}"


def _names(client, token, project_id) -> list[str]:
    return [s["name"] for s in client.get(_url(project_id, "stages"), headers=auth_headers(token)).json()]


def _project_with_stages(client, token, org_id, name, extra=("Design", "Build")) -> tuple[dict, dict[str, str]]:
    project = create_project(client, token, org_id, name)
    for stage_name in extra:
        assert client.post(_url(project["id"], "stages"), json={"name": stage_name}, headers=auth_headers(token)).status_code == 201
    ids = {s["name"]: s["id"] for s in client.get(_url(project["id"], "stages"), headers=auth_headers(token)).json()}
    return project, ids


def _move(client, token, project_id, stage_id, **body):
    return client.post(_url(project_id, f"stages/{stage_id}/move"), json=body, headers=auth_headers(token))


def _events(stage_id: str) -> list[AuditEvent]:
    db = SessionLocal()
    try:
        return list(db.query(AuditEvent).filter_by(entity_type="project_stage", entity_id=stage_id, action="reordered")
                    .order_by(AuditEvent.created_at, AuditEvent.id))
    finally:
        db.close()


def test_a_stage_moves_one_place_up_or_down_and_the_response_lists_the_new_order(client, admin_token, org_id):
    project, ids = _project_with_stages(client, admin_token, org_id, "Stage order step")
    assert _names(client, admin_token, project["id"]) == ["Scoping", "Design", "Build"]

    up = _move(client, admin_token, project["id"], ids["Build"], direction="up")
    assert up.status_code == 200, up.text
    assert [s["name"] for s in up.json()] == ["Scoping", "Build", "Design"]
    assert [s["sort_order"] for s in up.json()] == [0, 1, 2]
    assert _names(client, admin_token, project["id"]) == ["Scoping", "Build", "Design"]

    down = _move(client, admin_token, project["id"], ids["Scoping"], direction="down")
    assert [s["name"] for s in down.json()] == ["Build", "Scoping", "Design"]


def test_a_move_past_either_end_changes_nothing_and_records_nothing(client, admin_token, org_id):
    project, ids = _project_with_stages(client, admin_token, org_id, "Stage order ends")
    assert _move(client, admin_token, project["id"], ids["Scoping"], direction="up").status_code == 200
    assert _move(client, admin_token, project["id"], ids["Build"], direction="down").status_code == 200
    assert _names(client, admin_token, project["id"]) == ["Scoping", "Design", "Build"]
    assert _events(ids["Scoping"]) == [] and _events(ids["Build"]) == []


def test_a_position_is_one_based_and_repeating_it_leaves_the_same_order(client, admin_token, org_id):
    project, ids = _project_with_stages(client, admin_token, org_id, "Stage order position")
    first = _move(client, admin_token, project["id"], ids["Build"], position=1)
    assert [s["name"] for s in first.json()] == ["Build", "Scoping", "Design"]
    again = _move(client, admin_token, project["id"], ids["Build"], position=1)
    assert [s["name"] for s in again.json()] == ["Build", "Scoping", "Design"]
    assert len(_events(ids["Build"])) == 1  # the repeat moved nothing and recorded nothing
    last = _move(client, admin_token, project["id"], ids["Build"], position=3)
    assert [s["name"] for s in last.json()] == ["Scoping", "Design", "Build"]


@pytest.mark.parametrize("body", [{}, {"direction": "up", "position": 1}, {"direction": "sideways"}, {"position": 0}])
def test_a_move_needs_exactly_one_valid_instruction(client, admin_token, org_id, body):
    project, ids = _project_with_stages(client, admin_token, org_id, "Stage order invalid", extra=())
    assert _move(client, admin_token, project["id"], ids["Scoping"], **body).status_code == 422


def test_a_position_beyond_the_last_stage_is_refused(client, admin_token, org_id):
    project, ids = _project_with_stages(client, admin_token, org_id, "Stage order beyond")
    resp = _move(client, admin_token, project["id"], ids["Design"], position=4)
    assert resp.status_code == 400 and "between 1 and 3" in resp.json()["detail"]
    assert _names(client, admin_token, project["id"]) == ["Scoping", "Design", "Build"]


def test_only_a_stage_of_the_project_moves(client, admin_token, org_id):
    project, _ = _project_with_stages(client, admin_token, org_id, "Stage order own")
    other, other_ids = _project_with_stages(client, admin_token, org_id, "Stage order other", extra=())
    assert _move(client, admin_token, project["id"], other_ids["Scoping"], direction="down").status_code == 404
    assert other["id"] != project["id"]


def test_moving_a_stage_needs_the_right_to_manage_the_project(client, admin_token, org_id):
    project, ids = _project_with_stages(client, admin_token, org_id, "Stage order permission")
    user_id = create_org_user(client, admin_token, org_id, "stage-order-stakeholder@example.com")
    granted = client.post(_url(project["id"], "roles"), json={"user_id": user_id, "role": "stakeholder"}, headers=auth_headers(admin_token))
    assert granted.status_code in (200, 201, 204), granted.text
    token = login(client, "stage-order-stakeholder@example.com", "Password123!")
    assert _move(client, token, project["id"], ids["Design"], direction="up").status_code == 403
    assert _names(client, admin_token, project["id"]) == ["Scoping", "Design", "Build"]


def test_a_move_is_audited_with_the_new_place_and_leaves_status_and_current_stage_alone(client, admin_token, org_id):
    project, ids = _project_with_stages(client, admin_token, org_id, "Stage order audit")
    def _state() -> dict:
        listed = client.get(_url(project["id"], "stages"), headers=auth_headers(admin_token)).json()
        return {s["name"]: (s["phase_id"], s["is_current"]) for s in listed}

    before = _state()
    assert _move(client, admin_token, project["id"], ids["Build"], position=1).status_code == 200
    events = _events(ids["Build"])
    assert len(events) == 1 and events[0].detail["new_position"] == 1 and events[0].detail["position"] == 1
    assert _state() == before


def test_a_stage_created_after_a_delete_follows_the_others_and_each_keeps_its_own_place(client, admin_token, org_id):
    project, ids = _project_with_stages(client, admin_token, org_id, "Stage order gaps", extra=("Design", "Build", "Test"))
    deleted = client.delete(_url(project["id"], f"stages/{ids['Design']}?reassign_to={ids['Scoping']}"), headers=auth_headers(admin_token))
    assert deleted.status_code == 204, deleted.text
    created = client.post(_url(project["id"], "stages"), json={"name": "Release"}, headers=auth_headers(admin_token))
    assert created.status_code == 201
    orders = [s["sort_order"] for s in client.get(_url(project["id"], "stages"), headers=auth_headers(admin_token)).json()]
    assert len(set(orders)) == len(orders)
    assert _names(client, admin_token, project["id"]) == ["Scoping", "Build", "Test", "Release"]


def test_repeated_values_left_by_earlier_data_are_renumbered_by_a_move(client, admin_token, org_id):
    project, ids = _project_with_stages(client, admin_token, org_id, "Stage order ties")
    db = SessionLocal()
    try:
        for stage in db.query(ProjectStage).filter(ProjectStage.project_id == project["id"]):
            stage.sort_order = 5
        db.commit()
    finally:
        db.close()
    by_id = [name for name, _ in sorted(ids.items(), key=lambda item: item[1])]
    expected = list(by_id)
    place = expected.index("Build")
    if place > 0:
        expected[place - 1], expected[place] = expected[place], expected[place - 1]
    moved = _move(client, admin_token, project["id"], ids["Build"], direction="up")
    assert moved.status_code == 200
    assert [s["sort_order"] for s in moved.json()] == [0, 1, 2]
    assert [s["name"] for s in moved.json()] == expected
    assert _names(client, admin_token, project["id"]) == expected


@pytest.mark.parametrize("path", [
    "stages/{id}/move", "components/{id}/move", "categories/{id}/move", "action-types/{id}/move",
])
def test_every_move_route_refuses_a_direction_that_is_not_up_or_down(client, admin_token, org_id, path):
    project, ids = _project_with_stages(client, admin_token, org_id, "Direction value", extra=())
    resp = client.post(
        _url(project["id"], path.format(id=ids["Scoping"])), json={"direction": "sideways"}, headers=auth_headers(admin_token),
    )
    assert resp.status_code == 422


def test_the_shared_ordering_renumbers_a_group_whose_values_repeat(client, admin_token, org_id):
    from app.models.project import ProjectComponent

    project = create_project(client, admin_token, org_id, "Component ties")
    ids = {}
    for name, prefix in (("Alpha", "AL"), ("Beta", "BE"), ("Gamma", "GA")):
        created = client.post(_url(project["id"], "components"), json={"name": name, "prefix": prefix}, headers=auth_headers(admin_token))
        ids[name] = created.json()["id"]
    db = SessionLocal()
    try:
        for component in db.query(ProjectComponent).filter(ProjectComponent.project_id == project["id"]):
            component.sort_order = 3
        db.commit()
    finally:
        db.close()
    resp = client.post(_url(project["id"], f"components/{ids['Gamma']}/move"), json={"direction": "up"}, headers=auth_headers(admin_token))
    assert resp.status_code == 200 and resp.json()["sort_order"] != 3
    listed = client.get(_url(project["id"], "components"), headers=auth_headers(admin_token)).json()
    assert [c["sort_order"] for c in listed] == [0, 1, 2]
    expected = sorted(ids.values())
    place = expected.index(ids["Gamma"])
    if place > 0:
        expected[place - 1], expected[place] = expected[place], expected[place - 1]
    assert [c["id"] for c in listed] == expected
