"""
Tests for the options comparison record through its real HTTP API: create, read, edit with the version lock, the state path
with approval on, off and required, who may do what (roles, custom roles, owners, Decision roles), the type list, the
project's setting, files, isolation, due dates and the bundle.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from itertools import product
from typing import Any

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.modules.decisions.comparisons import service
from app.modules.decisions.comparisons.enums import ComparisonStatus
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.modules.decisions.tests.test_comparison_skeleton import World
from app.services import client_date
from app.services.lifecycles import approved_states_in
from tests.conftest import (
    auth_headers,
    create_org_admin_in,
    create_org_group,
    create_org_user,
    create_project,
    create_project_group,
    login,
)

PASSWORD = "Password123!"
TYPE = COMPARISON_ARTEFACT_TYPE
REASON: dict[str, Any] = {"reason": "The supplier withdrew."}


class Comparisons(World):
    """A `World` with the comparison endpoints of its project. `token` is the organisation administrator's."""

    def url(self, suffix: str = "", *, project_id: str | None = None) -> str:
        return f"/api/v1/projects/{project_id or self.project['id']}/modules/decisions/comparisons{suffix}"

    def types(self, *, project_id: str | None = None) -> dict[str, str]:
        """The project's comparison types by name."""
        base = f"/api/v1/projects/{project_id or self.project['id']}/modules/decisions/comparison-types"
        return {t["name"]: t["id"] for t in self.ok(self.client.get(base, headers=self.headers))}

    def body(self, *, project_id: str | None = None, type_name: str = "Architecture", **values) -> dict:
        """A create body that leaves the type's template out, so a comparison starts empty unless a test asks for it."""
        return {
            "title": "Which database?", "comparison_type_id": self.types(project_id=project_id)[type_name], "apply_template": False,
            **values,
        }

    def post(self, *, token: str | None = None, project_id: str | None = None, **values):
        """The response to creating a comparison."""
        return self.client.post(
            self.url(project_id=project_id), json=self.body(project_id=project_id, **values),
            headers=auth_headers(token or self.token),
        )

    def create(self, **values) -> dict:
        return self.ok(self.post(**values))

    def get(self, comparison_id: str) -> dict:
        return self.ok(self.client.get(self.url(f"/{comparison_id}"), headers=self.headers))

    def move(self, comparison_id: str, action: str, *, token: str | None = None, headers: dict | None = None, **body):
        """The response to a move that quotes the current version."""
        return self.client.post(
            self.url(f"/{comparison_id}/{action}"), json={"row_version": self.get(comparison_id)["row_version"], **body},
            headers={**auth_headers(token or self.token), **(headers or {})},
        )

    def edit(self, comparison_id: str, *, token: str | None = None, **changes):
        """The response to an edit that keeps every other field."""
        current = self.get(comparison_id)
        keep = ("row_version", "title", "comparison_type_id", "question", "due_date", "summary", "recommendation")
        people = {k: {"type": v["type"], "id": v["id"]} if (v := current[k]) else None for k in ("owner", "moderator")}
        return self.client.put(
            self.url(f"/{comparison_id}"), json={**{k: current[k] for k in keep}, **people, **changes},
            headers=auth_headers(token or self.token),
        )

    def end(self, comparison_id: str, action: str, *, token: str | None = None, **body):
        """The response to a shared end-state move (withdraw, abandon, reinstate, restart)."""
        return self.client.post(
            f"/api/v1/projects/{self.project['id']}/artefacts/{TYPE}/{comparison_id}/{action}", json=body,
            headers=auth_headers(token or self.token),
        )

    def reason_id(self, kind: str) -> str:
        rows = self.ok(self.client.get(f"/api/v1/projects/{self.project['id']}/end-reasons", headers=self.headers))
        return next(r["id"] for r in rows if r["kind"] == kind)

    def in_state(self, state: str) -> str:
        """A new comparison brought to `state` by the administrator; returns its id."""
        record = self.create()["id"]
        if state == "abandoned":
            self.ok(self.end(record, "abandon", reason_id=self.reason_id("not_needed"), note="Set aside"))
            return record
        for action in {"draft": (), "in_progress": ("start",), "concluded": ("start", "conclude"),
                       "approved": ("start", "conclude", "approve"), "withdrawn": ("start", "conclude", "approve")}[state]:
            self.ok(self.move(record, action))
        if state == "withdrawn":
            self.ok(self.end(record, "withdraw", reason_id=self.reason_id("revoked"), note="Out of date"))
        return record

    def person(self, label: str, *roles: str) -> tuple[str, str]:
        """A project member with these module roles: `(user id, token)`."""
        email = f"{label}-{uuid.uuid4().hex[:8]}@example.com"
        return self.member(email, *roles), login(self.client, email, PASSWORD)

    def custom(self, user_id: str, *permissions: str) -> None:
        """Grants a project custom role with these permissions to the person."""
        role = self.ok(self.client.post(
            f"/api/v1/orgs/{self.org['id']}/custom-roles", headers=self.headers,
            json={"name": f"Role {uuid.uuid4().hex[:6]}", "description": "", "scope": "project", "permissions": list(permissions)},
        ))
        self.ok(self.client.post(
            f"/api/v1/orgs/{self.org['id']}/custom-roles/{role['id']}/users/{user_id}",
            json={"project_id": self.project["id"]}, headers=self.headers,
        ))

    def approval(self, *, off: bool):
        """The response to turning the project's approval state off or on."""
        return self.client.put(
            f"/api/v1/projects/{self.project['id']}/lifecycles/{TYPE}", json={"disabled_states": ["approved"] if off else []},
            headers=self.headers,
        )

    def events(self, comparison_id: str) -> list[AuditEvent]:
        with SessionLocal() as db:
            return list(db.scalars(
                select(AuditEvent).where(AuditEvent.entity_id == comparison_id)
                .order_by(AuditEvent.created_at, AuditEvent.id)
            ).all())


@pytest.fixture
def world(client, admin_token) -> Comparisons:
    return Comparisons(client, admin_token, f"Comparisons {uuid.uuid4().hex[:8]}")


# --- the record -------------------------------------------------------------------------------------------------------


def test_a_new_comparison_is_a_coded_draft_owned_by_its_creator(world):
    first, second = world.create(question="Which one?"), world.create()
    assert (first["unique_code"], second["unique_code"]) == ("MCA-001", "MCA-002")
    assert first["status"] == "draft" and first["owner"]["id"] == first["creator_id"]
    assert first["comparison_type_name"] == "Architecture" and first["allowed_next_statuses"] == ["in_progress", "abandoned"]
    listed = world.ok(world.client.get(world.url(), headers=world.headers))
    assert [c["id"] for c in listed] == [first["id"], second["id"]]
    assert [e.action for e in world.events(first["id"])] == ["created"]


def test_an_edit_names_the_changed_fields_and_refuses_an_old_version(world):
    record = world.create()
    stale = record["row_version"]
    edited = world.ok(world.edit(record["id"], title="Which store?", summary="PostgreSQL fits."))
    assert edited["title"] == "Which store?" and edited["row_version"] == stale + 1
    assert world.events(record["id"])[-1].detail == {"fields": ["summary", "title"]}
    assert world.edit(record["id"], row_version=stale, title="Mine").status_code == 409
    assert world.client.post(world.url(f"/{record['id']}/start"), json={"row_version": stale}, headers=world.headers).status_code == 409
    assert world.get(record["id"])["title"] == "Which store?"


def test_an_edit_that_changes_nothing_keeps_the_version_and_writes_no_event(world):
    record = world.create()
    assert world.ok(world.edit(record["id"]))["row_version"] == record["row_version"]
    assert len(world.events(record["id"])) == 1


def test_text_over_its_limit_and_a_blank_reason_are_refused(world):
    record = world.create()
    assert world.edit(record["id"], question="x" * 50_001).status_code == 422
    concluded = world.in_state("concluded")
    assert world.move(concluded, "reopen", reason="  ").status_code == 422
    assert world.get(concluded)["status"] == "concluded"


def test_a_comparison_belongs_to_its_project_and_is_unknown_elsewhere(world, client, admin_token):
    record = world.create()
    other = create_project(client, world.token, world.org["id"], "Comparisons other project")
    for method, suffix in product(("get",), ("", "/files")):
        assert getattr(client, method)(
            world.url(f"/{record['id']}{suffix}", project_id=other["id"]), headers=world.headers,
        ).status_code == 404
    assert client.post(
        world.url(f"/{record['id']}/start", project_id=other["id"]), json={"row_version": 1}, headers=world.headers,
    ).status_code == 404
    stranger = Comparisons(client, admin_token, f"Comparisons Other {uuid.uuid4().hex[:8]}")
    assert client.get(world.url(f"/{record['id']}"), headers=stranger.headers).status_code in (403, 404)
    assert client.get(world.url(), headers=stranger.headers).status_code in (403, 404)


def test_people_and_types_of_another_organisation_are_refused(world, client, admin_token):
    other = Comparisons(client, admin_token, f"Comparisons Foreign {uuid.uuid4().hex[:8]}")
    group = create_org_group(client, other.token, other.org["id"], "Foreign group")
    outsider = create_org_user(client, other.token, other.org["id"], f"outsider-{uuid.uuid4().hex[:6]}@example.com")
    assert world.post(owner={"type": "org_group", "id": group}).status_code == 400
    assert world.post(moderator={"type": "user", "id": outsider}).status_code == 400
    foreign_type = other.create()["comparison_type_id"]
    assert world.post(comparison_type_id=foreign_type).status_code == 400


def test_switching_options_comparisons_off_closes_the_api_and_keeps_the_records(world):
    record = world.create()
    world.switch("options_comparison", False, project_id=world.project["id"])
    base = f"/api/v1/projects/{world.project['id']}/modules/decisions"
    for path in ("/comparisons", f"/comparisons/{record['id']}", "/comparison-types", "/comparison-settings"):
        assert world.client.get(base + path, headers=world.headers).status_code == 404, path
    world.switch("options_comparison", True, project_id=world.project["id"])
    world.switch("decision", False)
    assert world.get(record["id"])["title"] == record["title"]


# --- the state path ---------------------------------------------------------------------------------------------------

_MOVES = {"start": ("draft",), "conclude": ("in_progress",), "approve": ("concluded",), "return": ("concluded",),
          "reopen": ("concluded", "approved")}
_REACHES = {"start": "in_progress", "conclude": "concluded", "approve": "approved", "return": "in_progress", "reopen": "in_progress"}


@pytest.mark.parametrize("state", ["draft", "in_progress", "concluded", "approved", "withdrawn", "abandoned"])
def test_each_state_allows_exactly_the_moves_of_the_path(world, state):
    for action, allowed_from in _MOVES.items():
        record = world.in_state(state)
        resp = world.move(record, action, **(REASON if action in ("return", "reopen") else {}))
        if state in allowed_from:
            assert world.ok(resp)["status"] == _REACHES[action], action
        else:
            assert resp.status_code == 409, f"{action} from {state}: {resp.text}"
            assert world.get(record)["status"] == state


def test_the_transition_table_covers_every_state():
    assert set(service.ALLOWED_TRANSITIONS) == set(ComparisonStatus)
    assert all(targets for targets in service.ALLOWED_TRANSITIONS.values())


@pytest.mark.parametrize("state", ["concluded", "approved"])
def test_a_finished_comparison_is_locked_until_it_is_reopened(world, state):
    record = world.in_state(state)
    assert world.edit(record, title="Changed").status_code == 409
    files = world.url(f"/{record}/files")
    assert world.client.post(files, files={"file": ("a.txt", b"a", "text/plain")}, headers=world.headers).status_code == 409
    reopened = world.ok(world.move(record, "reopen", **REASON))
    assert reopened["status_reason"] == REASON["reason"]
    assert all(reopened[k] is None for k in ("concluded_at", "concluded_by_id", "approved_at", "approved_by_id", "approval_comment"))
    assert world.events(record)[-1].detail == {"comment": REASON["reason"]}
    world.ok(world.edit(record, title="Changed"))


def test_approval_records_who_when_and_the_comment_and_changes_no_decision(world):
    types = world.ok(world.client.get(f"/api/v1/projects/{world.project['id']}/modules/decisions/decision-types", headers=world.headers))
    decision = world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/modules/decisions", headers=world.headers,
        json={"title": "Use it", "decision_statement": "We use it.", "decision_type_id": types[0]["id"]},
    ))
    approved = world.ok(world.move(world.in_state("concluded"), "approve", comment="Sound."))
    assert approved["approval_comment"] == "Sound." and approved["approved_at"] and approved["approved_by_name"]
    after = world.ok(world.client.get(f"/api/v1/projects/{world.project['id']}/modules/decisions/{decision['id']}", headers=world.headers))
    assert after["status"] == "draft"


def test_with_approval_turned_off_concluded_is_the_last_step(world):
    world.ok(world.approval(off=True))
    record = world.in_state("concluded")
    assert world.get(record)["allowed_next_statuses"] == ["in_progress", "withdrawn"]
    assert world.move(record, "approve").status_code == 409
    world.ok(world.move(record, "reopen", **REASON))
    world.ok(world.approval(off=False))
    world.ok(world.move(record, "conclude"))
    assert world.ok(world.move(record, "approve"))["status"] == "approved"


def test_an_organisation_that_requires_approval_stops_a_project_turning_it_off(world):
    world.ok(world.approval(off=True))
    world.ok(world.client.put(
        f"/api/v1/orgs/{world.org['id']}/lifecycles/{TYPE}", json={"required_states": ["approved"]}, headers=world.headers,
    ))
    assert world.approval(off=True).status_code in (400, 409, 422)
    assert world.ok(world.move(world.in_state("concluded"), "approve"))["status"] == "approved"


@pytest.mark.parametrize("state", ["concluded", "approved"])
def test_a_withdrawn_comparison_returns_to_the_state_it_was_in(world, state):
    record = world.in_state(state)
    world.ok(world.end(record, "withdraw", reason_id=world.reason_id("revoked"), note="Out of date"))
    assert world.get(record)["status"] == "withdrawn"
    listed = world.ok(world.client.get(world.url(), headers=world.headers))
    assert record not in [c["id"] for c in listed]
    ended = world.ok(world.client.get(world.url("?include_archived=true"), headers=world.headers))
    assert record in [c["id"] for c in ended]
    world.ok(world.end(record, "reinstate", comment="Still right"))
    restored = world.get(record)
    assert restored["status"] == state and bool(restored["approved_at"]) is (state == "approved")


def test_an_approved_comparison_is_reinstated_to_concluded_once_approval_is_off(world):
    record = world.in_state("approved")
    world.ok(world.end(record, "withdraw", reason_id=world.reason_id("revoked"), note="Out of date"))
    world.ok(world.approval(off=True))
    world.ok(world.end(record, "reinstate", comment="Still right"))
    restored = world.get(record)
    assert restored["status"] == "concluded" and restored["approved_at"] is None and restored["approved_by_id"] is None


def test_work_is_abandoned_with_a_reason_and_restarts_as_a_draft(world):
    record = world.in_state("in_progress")
    assert world.end(record, "withdraw", reason_id=world.reason_id("revoked"), note="x").status_code == 409
    world.ok(world.end(record, "abandon", reason_id=world.reason_id("not_needed"), note="Budget withdrawn"))
    assert world.get(record)["status"] == "abandoned"
    world.ok(world.end(record, "restart", comment="Budget restored"))
    assert world.get(record)["status"] == "draft"


# --- rights -----------------------------------------------------------------------------------------------------------

_ACTIONS = ("create", "edit", "start", "conclude", "reopen", "approve", "return")
_LEAD = {"create", "edit", "start", "conclude", "reopen"}
_OWNER = _LEAD - {"create"}
_APPROVER = {"approve", "return"}
_NEEDS = {"edit": "draft", "start": "draft", "conclude": "in_progress", "reopen": "concluded", "approve": "concluded", "return": "concluded"}


def _may(world: Comparisons, token: str, *, owner: dict | None = None) -> set[str]:
    """The actions the person may take, each tried on a comparison of its own (owned by `owner`, or by the administrator)."""
    allowed = set()
    for action in _ACTIONS:
        if action == "create":
            resp = world.post(token=token)
        else:
            record = world.in_state("draft")
            if owner:
                world.ok(world.edit(record, owner=owner))
            for step in {"draft": (), "in_progress": ("start",), "concluded": ("start", "conclude")}[_NEEDS[action]]:
                world.ok(world.move(record, step))
            if action == "edit":
                resp = world.edit(record, token=token, title="Edited")
            else:
                resp = world.move(record, action, token=token, **(REASON if action in ("return", "reopen") else {}))
        assert resp.status_code in (200, 201, 403), f"{action}: {resp.status_code} {resp.text}"
        if resp.status_code != 403:
            allowed.add(action)
    return allowed


@pytest.mark.parametrize(("roles", "expected"), [
    ((), set()), (("comparison_lead",), _LEAD), (("comparison_approver",), _APPROVER),
    (("decision_owner",), _LEAD), (("decision_approver",), _APPROVER),
])
def test_what_each_role_may_do(world, roles, expected):
    _, token = world.person("role", *roles)
    assert _may(world, token) == expected


@pytest.mark.parametrize("role", ["decision_owner", "decision_approver"])
def test_a_decision_role_gives_nothing_on_comparisons_once_the_link_is_off(world, role):
    _, token = world.person("linked", role)
    expected = _LEAD if role == "decision_owner" else _APPROVER
    probe = "create" if role == "decision_owner" else "approve"
    record = world.in_state("concluded")

    def attempt() -> int:
        return (world.post(token=token) if probe == "create" else world.move(record, "approve", token=token)).status_code

    world.ok(world.link(False))
    assert attempt() == 403, "the change applies to the next request"
    assert _may(world, token) == set()
    world.ok(world.link(True, project_id=world.project["id"]))
    assert attempt() in (200, 201)
    assert _may(world, token) == expected
    world.ok(world.link(None, project_id=world.project["id"]))
    assert _may(world, token) == set()


def test_a_comparison_role_gives_nothing_on_decisions(world):
    base = f"/api/v1/projects/{world.project['id']}/modules/decisions"
    types = world.ok(world.client.get(f"{base}/decision-types", headers=world.headers))
    content = {"title": "Use it", "decision_statement": "We use it.", "decision_type_id": types[0]["id"]}
    decision = world.ok(world.client.post(base, json=content, headers=world.headers))
    _, token = world.person("comparison-only", "comparison_lead", "comparison_approver")
    headers = auth_headers(token)
    assert world.client.post(f"{base}/{decision['id']}/submit-for-review", headers=headers).status_code == 403
    world.ok(world.client.post(f"{base}/{decision['id']}/submit-for-review", headers=world.headers))
    assert world.client.post(f"{base}/{decision['id']}/approve", json={}, headers=headers).status_code == 403
    assert world.client.post(f"{base}/{decision['id']}/reject", json={"comment": "No"}, headers=headers).status_code == 403
    assert world.client.post(f"{base}/decision-types", json={"name": "Mine"}, headers=headers).status_code == 403


def test_a_draft_is_concluded_by_skipping_a_step_where_the_project_allows_it(world):
    draft, skip = world.create()["id"], {"X-Lifecycle-Skip-Reason": "Decided%20in%20a%20workshop"}
    assert world.move(draft, "conclude").status_code == 409
    refused = world.move(draft, "conclude", headers=skip)
    assert refused.status_code == 409 and "not allowed in this project" in refused.json()["detail"]
    lifecycles = f"/api/v1/projects/{world.project['id']}/lifecycles"
    world.ok(world.client.put(f"{lifecycles}/skip", json={"allowed": True}, headers=world.headers))
    offered = next(x for x in world.ok(world.client.get(lifecycles, headers=world.headers))["lifecycles"] if x["artefact_type"] == TYPE)
    assert offered["skip_transitions"] == {"draft": {"concluded": ["in_progress"]}}
    assert world.move(draft, "approve", headers=skip).status_code == 409
    done = world.ok(world.move(draft, "conclude", headers=skip))
    assert (done["status"], done["version_number"]) == ("concluded", 1)
    assert [e.action for e in world.events(draft)][-2:] == ["steps_skipped", "concluded"]


@pytest.mark.parametrize("kind", ["user", "org_group", "project_group"])
def test_an_owner_may_edit_and_conclude_and_never_approve(world, kind):
    user_id, token = world.person("owner")
    if kind == "user":
        owner_id = user_id
    elif kind == "org_group":
        inner = create_org_group(world.client, world.token, world.org["id"], "Inner", users=[user_id])
        owner_id = create_org_group(world.client, world.token, world.org["id"], "Outer", nested=[inner])
    else:
        owner_id = create_project_group(world.client, world.token, world.project["id"], "Evaluators", users=[user_id])
    assert _may(world, token, owner={"type": kind, "id": owner_id}) == _OWNER
    assert _may(world, token) == set()


def test_a_custom_role_carries_the_permissions_it_names(world):
    lead, lead_token = world.person("custom-lead")
    world.custom(lead, f"{TYPE}:manage:")
    assert _may(world, lead_token) == _LEAD
    approver, approver_token = world.person("custom-approver")
    world.custom(approver, f"{TYPE}:approve_baseline:")
    assert _may(world, approver_token) == _APPROVER


def test_a_custom_role_limited_to_one_type_covers_that_type_only(world):
    user_id, token = world.person("tenders")
    world.custom(user_id, f"{TYPE}:manage:Tender evaluation")
    mine = world.post(token=token, type_name="Tender evaluation")
    assert mine.status_code == 201, mine.text
    assert world.post(token=token, type_name="Architecture").status_code == 403
    others = world.create(type_name="Tender evaluation")["id"]
    world.ok(world.edit(others, token=token, title="Edited"))
    elsewhere = world.edit(others, token=token, comparison_type_id=world.types()["Architecture"])
    assert elsewhere.status_code == 403, "a type change needs the right to the new type"
    assert world.edit(world.create()["id"], token=token, title="Edited").status_code == 403


def test_withdrawing_an_approved_comparison_needs_an_approver_and_a_concluded_one_its_editor(world):
    _, lead = world.person("lead", "comparison_lead")
    _, approver = world.person("approver", "comparison_approver")
    body = {"reason_id": world.reason_id("revoked"), "note": "Out of date"}
    approved = world.in_state("approved")
    assert world.end(approved, "withdraw", token=lead, **body).status_code == 403
    world.ok(world.end(approved, "withdraw", token=approver, **body))
    assert world.end(approved, "reinstate", token=lead, comment="Back").status_code == 403
    concluded = world.in_state("concluded")
    assert world.end(concluded, "withdraw", token=approver, **body).status_code == 403
    world.ok(world.end(concluded, "withdraw", token=lead, **body))


def test_the_creator_cannot_approve_where_the_project_separates_approval(world):
    _, lead = world.person("creator", "comparison_lead", "comparison_approver")
    world.ok(world.client.put(
        f"/api/v1/projects/{world.project['id']}/approval-separation/{TYPE}", json={"separate_approver": True}, headers=world.headers,
    ))
    record = world.ok(world.post(token=lead))["id"]
    world.ok(world.move(record, "start", token=lead))
    world.ok(world.move(record, "conclude", token=lead))
    assert world.move(record, "approve", token=lead).status_code in (403, 409)
    _, approver = world.person("second", "comparison_approver")
    assert world.ok(world.move(record, "approve", token=approver))["status"] == "approved"


# --- the type list ----------------------------------------------------------------------------------------------------


def test_a_new_organisation_starts_with_the_default_types(world):
    assert list(world.types()) == list(service.DEFAULT_COMPARISON_TYPES)


def test_a_project_hides_and_restores_a_default_type(world):
    base = f"/api/v1/projects/{world.project['id']}/modules/decisions/comparison-types"
    kept = world.create(type_name="Prioritisation")
    hidden = world.types()["Tender evaluation"]
    world.ok(world.client.delete(f"{base}/{hidden}", headers=world.headers))
    assert "Tender evaluation" not in world.types()
    assert world.post(comparison_type_id=hidden).status_code == 400
    names = [t["name"] for t in world.ok(world.client.get(f"{base}/hidden", headers=world.headers))]
    assert names == ["Tender evaluation"]
    world.ok(world.client.post(f"{base}/restore", json={}, headers=world.headers))
    assert "Tender evaluation" in world.types()
    assert world.get(kept["id"])["comparison_type_name"] == "Prioritisation"


def test_a_child_project_follows_its_parents_types_until_it_changes_its_own(world, client):
    child = create_project(client, world.token, world.org["id"], "Comparisons child", parent_project_id=world.project["id"])
    parent_types = f"/api/v1/projects/{world.project['id']}/modules/decisions/comparison-types"
    world.ok(client.post(parent_types, json={"name": "Site selection"}, headers=world.headers))
    assert "Site selection" in world.types(project_id=child["id"])
    created = world.create(project_id=child["id"], type_name="Site selection")
    assert created["comparison_type_name"] == "Site selection" and created["unique_code"] == "MCA-001"


def test_the_type_filter_finds_records_made_with_an_inherited_type(world, client):
    child = create_project(client, world.token, world.org["id"], "Comparisons filter child", parent_project_id=world.project["id"])["id"]
    parent_types = f"/api/v1/projects/{world.project['id']}/modules/decisions/comparison-types"
    world.ok(client.post(parent_types, json={"name": "Site selection"}, headers=world.headers))
    made = {name: world.create(project_id=child, type_name=name)["id"] for name in ("Site selection", "Architecture")}

    def found(name: str) -> list[str]:
        url = world.url(f"?comparison_type_id={world.types(project_id=child)[name]}", project_id=child)
        return [c["id"] for c in world.ok(client.get(url, headers=world.headers))]

    assert all(found(name) == [record] for name, record in made.items())
    own = f"/api/v1/projects/{child}/modules/decisions/comparison-types"
    world.ok(client.post(own, json={"name": "Ours"}, headers=world.headers))
    assert all(found(name) == [record] for name, record in made.items()), "also once the child has a list of its own"
    assert found("Ours") == []


def test_only_the_right_people_change_the_type_lists(world):
    _, member = world.person("plain")
    _, lead = world.person("lead", "comparison_lead")
    project_types = f"/api/v1/projects/{world.project['id']}/modules/decisions/comparison-types"
    assert world.client.post(project_types, json={"name": "Mine"}, headers=auth_headers(member)).status_code == 403
    world.ok(world.client.post(project_types, json={"name": "Ours"}, headers=auth_headers(lead)))
    org_types = f"{world.org_modules}/comparison-types"
    assert world.client.post(org_types, json={"name": "All"}, headers=auth_headers(lead)).status_code == 403
    world.ok(world.client.post(org_types, json={"name": "All"}, headers=world.headers))


# --- filters and dates ------------------------------------------------------------------------------------------------


class _Clock(datetime):
    """A UTC clock fixed by the test, for `services.client_date`."""

    at = datetime(2027, 3, 10, tzinfo=UTC)

    @classmethod
    def now(cls, tz=None):
        return cls.at


@pytest.mark.parametrize(("utc_now", "client_day", "yesterday"), [
    # 23:00 on 9 March at UTC-8 is 07:00 on 10 March in UTC.
    (datetime(2027, 3, 10, 7, tzinfo=UTC), "2027-03-09", "2027-03-08"),
    # 09:00 on 11 March at UTC+10 is 23:00 on 10 March in UTC.
    (datetime(2027, 3, 10, 23, tzinfo=UTC), "2027-03-11", "2027-03-10"),
])
def test_a_due_date_passes_at_the_end_of_the_readers_own_day(world, monkeypatch, utc_now, client_day, yesterday):
    due_today, late = world.create(due_date=client_day)["id"], world.create(due_date=yesterday)["id"]
    monkeypatch.setattr(_Clock, "at", utc_now)
    monkeypatch.setattr(client_date, "datetime", _Clock)
    headers = {**world.headers, "X-Client-Date": client_day}
    listed = {c["id"]: c["is_overdue"] for c in world.ok(world.client.get(world.url(), headers=headers))}
    assert listed == {due_today: False, late: True}
    overdue = world.ok(world.client.get(world.url("?overdue=true"), headers=headers))
    assert [c["id"] for c in overdue] == [late] and overdue[0]["due_date"] == yesterday


def test_finished_work_is_never_overdue(world):
    record = world.create(due_date="2020-01-01")["id"]
    assert world.get(record)["is_overdue"] is True
    world.ok(world.move(record, "start"))
    assert world.ok(world.move(record, "conclude"))["is_overdue"] is False


def test_the_list_filters_by_type_state_owner_and_text(world):
    user_id, token = world.person("mine")
    group = create_org_group(world.client, world.token, world.org["id"], "Panel", users=[user_id])
    tender = world.create(type_name="Tender evaluation", title="Road works", owner={"type": "org_group", "id": group})
    world.create()
    started = world.in_state("in_progress")

    def ids(query: str, who: str | None = None) -> list[str]:
        return [c["id"] for c in world.ok(world.client.get(world.url(f"?{query}"), headers=auth_headers(who or world.token)))]

    assert ids(f"comparison_type_id={tender['comparison_type_id']}") == [tender["id"]]
    assert ids("status=in_progress") == [started]
    assert ids("owner_mine=true", token) == [tender["id"]]
    assert ids(f"owner_type=org_group&owner_id={group}") == [tender["id"]]
    assert ids("search=road") == [tender["id"]] and ids(f"search={tender['unique_code'].lower()}") == [tender["id"]]


# --- the project's setting --------------------------------------------------------------------------------------------


def _settings_url(project_id: str) -> str:
    return f"/api/v1/projects/{project_id}/modules/decisions/comparison-settings"


def _counted(project_id: str) -> set[str]:
    with SessionLocal() as db:
        return set(approved_states_in(db, uuid.UUID(project_id), TYPE) or ())


def test_only_an_approved_comparison_counts_as_approved_until_the_project_says_otherwise(world, client):
    project_id = world.project["id"]
    child = create_project(client, world.token, world.org["id"], "Comparisons settings child", parent_project_id=project_id)["id"]
    assert _counted(project_id) == {"approved"}
    changed = world.ok(client.put(_settings_url(project_id), json={"concluded_counts_as_approved": True}, headers=world.headers))
    assert changed == {
        "concluded_counts_as_approved": True, "concluded_counts_as_approved_source": "project", "own_concluded_counts_as_approved": True,
        "inherited_concluded_counts_as_approved": False, "inherited_concluded_counts_as_approved_source": "default",
        "moderation_by": "editors", "moderation_by_source": "default", "own_moderation_by": None,
        "inherited_moderation_by": "editors", "inherited_moderation_by_source": "default",
    }
    assert _counted(project_id) == {"concluded", "approved"} == _counted(child)
    inherited = world.ok(client.get(_settings_url(child), headers=world.headers))
    assert inherited["concluded_counts_as_approved_source"] == "parent_project" and inherited["own_concluded_counts_as_approved"] is None
    own = world.ok(client.put(_settings_url(child), json={"concluded_counts_as_approved": False}, headers=world.headers))
    assert own["inherited_concluded_counts_as_approved"] is True
    assert own["inherited_concluded_counts_as_approved_source"] == "parent_project"
    assert _counted(child) == {"approved"}
    world.ok(client.put(_settings_url(project_id), json={"concluded_counts_as_approved": None}, headers=world.headers))
    assert _counted(project_id) == {"approved"}


def test_the_setting_needs_the_right_to_manage_the_project_and_is_audited(world, client):
    _, lead = world.person("lead", "comparison_lead", "comparison_approver")
    url = _settings_url(world.project["id"])
    assert client.put(url, json={"concluded_counts_as_approved": True}, headers=auth_headers(lead)).status_code == 403
    world.ok(client.put(url, json={"concluded_counts_as_approved": True}, headers=world.headers))
    with SessionLocal() as db:
        events = db.scalars(select(AuditEvent).where(
            AuditEvent.entity_type == service.SETTINGS_ENTITY_TYPE, AuditEvent.project_id == uuid.UUID(world.project["id"]),
        ).order_by(AuditEvent.created_at, AuditEvent.id)).all()
        assert len(events) == 1


# --- agent clients ----------------------------------------------------------------------------------------------------


def test_an_agent_cannot_change_an_approval_without_the_ai_setting(world):
    mcp = {"X-Reqtrack-Client": "mcp-server"}
    concluded, approved = world.in_state("concluded"), world.in_state("approved")
    assert world.move(concluded, "approve", headers=mcp).status_code == 403
    assert world.move(concluded, "return", headers=mcp, **REASON).status_code == 403
    assert world.move(approved, "reopen", headers=mcp, **REASON).status_code == 403
    world.ok(world.move(concluded, "reopen", headers=mcp, **REASON))
    assert world.events(concluded)[-1].detail == {"comment": REASON["reason"], "via": "mcp"}


# --- files, copy and the bundle ---------------------------------------------------------------------------------------


def test_files_are_attached_listed_and_removed_by_an_editor(world):
    record = world.create()["id"]
    url = world.url(f"/{record}/files")
    _, member = world.person("reader")
    upload = {"file": ("quote.txt", b"42", "text/plain")}
    assert world.client.post(url, files=upload, headers=auth_headers(member)).status_code == 403
    asset = world.ok(world.client.post(url, files=upload, headers=world.headers))
    assert [f["id"] for f in world.ok(world.client.get(url, headers=auth_headers(member)))] == [asset["id"]]
    assert world.client.delete(f"{url}/{asset['id']}", headers=auth_headers(member)).status_code == 403
    world.ok(world.client.delete(f"{url}/{asset['id']}", headers=world.headers))
    assert world.ok(world.client.get(url, headers=world.headers)) == []


def test_a_copy_is_a_draft_without_the_conclusion_or_approval(world):
    record = world.create(question="Which one?")["id"]
    world.ok(world.edit(record, summary="PostgreSQL.", recommendation="Use it."))
    for action in ("start", "conclude", "approve"):
        world.ok(world.move(record, action))
    copied = world.client.post(
        f"/api/v1/projects/{world.project['id']}/records/{TYPE}/rows/MCA-001/copy", json={}, headers=world.headers,
    )
    world.ok(copied)
    [_, copy] = world.ok(world.client.get(world.url(), headers=world.headers))
    assert copy["status"] == "draft" and copy["question"] == "Which one?" and copy["unique_code"] == "MCA-002"
    assert all(copy[k] is None for k in ("summary", "recommendation", "concluded_at", "approved_at", "approved_by_id"))


def _comments_url(project_id: str, record_id: str) -> str:
    return f"/api/v1/projects/{project_id}/artefacts/options_comparison/{record_id}/comments"


def test_a_comparison_takes_comments_from_a_reader_and_none_from_outside(world, client, admin_token):
    project_id = world.project["id"]
    url = _comments_url(project_id, world.create()["id"])
    _uid, reader = world.person("reader")
    posted = client.post(url, json={"body": "Compare the running cost too."}, headers=auth_headers(reader))
    assert posted.status_code == 201, posted.text
    assert [c["body"] for c in world.ok(client.get(url, headers=world.headers))["comments"]] == ["Compare the running cost too."]
    _org, outsider = create_org_admin_in(client, admin_token, f"Outside {uuid.uuid4().hex[:6]}")
    assert client.get(url, headers=auth_headers(outsider)).status_code in (403, 404)
    assert client.post(url, json={"body": "Hello"}, headers=auth_headers(outsider)).status_code in (403, 404)


def test_a_project_bundle_restores_the_comparisons_their_types_files_and_setting(world, client):
    project_id = world.project["id"]
    base = f"/api/v1/projects/{project_id}/modules/decisions/comparison-types"
    world.ok(client.post(base, json={"name": "Site selection"}, headers=world.headers))
    world.ok(client.delete(f"{base}/{world.types()['Tender evaluation']}", headers=world.headers))
    group = create_org_group(client, world.token, world.org["id"], "Panel")
    record = world.create(
        type_name="Site selection", question="Where?", due_date="2027-05-01", moderator={"type": "org_group", "id": group},
    )["id"]
    world.ok(client.post(world.url(f"/{record}/files"), files={"file": ("map.txt", b"map", "text/plain")}, headers=world.headers))
    world.ok(world.edit(record, summary="North.", recommendation="Build north."))
    world.ok(world.move(record, "start"))
    world.ok(world.move(record, "conclude"))
    before = world.ok(world.move(record, "approve", comment="Sound."))
    world.ok(client.put(_settings_url(project_id), json={"concluded_counts_as_approved": True}, headers=world.headers))
    world.ok(client.post(_comments_url(project_id, record), json={"body": "Is the road open?"}, headers=world.headers))

    bundle = client.get(f"/api/v1/projects/{project_id}/export", headers=world.headers)
    assert bundle.status_code == 200, bundle.text
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": world.org["id"], "name": f"Restored {uuid.uuid4().hex[:6]}"},
        files={"file": ("bundle.zip", bundle.content, "application/zip")}, headers=world.headers,
    )
    target = world.ok(imported)["project"]["id"]
    [after] = world.ok(client.get(world.url(project_id=target), headers=world.headers))
    same = (
        "title", "question", "comparison_type_name", "status", "due_date", "summary", "recommendation", "owner", "moderator",
        "concluded_at", "concluded_by_id", "approved_at", "approved_by_id", "approval_comment", "scale_min", "scale_max",
        "weighting_method", "scoring_mode",
    )
    assert {k: after[k] for k in same} == {k: before[k] for k in same}
    files = world.ok(client.get(world.url(f"/{after['id']}/files", project_id=target), headers=world.headers))
    assert [f["filename"] for f in files] == ["map.txt"]
    thread = world.ok(client.get(_comments_url(target, after["id"]), headers=world.headers))
    assert [c["body"] for c in thread["comments"]] == ["Is the road open?"]
    names = world.types(project_id=target)
    assert "Site selection" in names and "Tender evaluation" not in names
    assert world.ok(client.get(_settings_url(target), headers=world.headers))["own_concluded_counts_as_approved"] is True


def test_deleting_a_group_that_owns_a_comparison_asks_for_a_replacement(world, client):
    group = create_org_group(client, world.token, world.org["id"], "Owners")
    world.create(owner={"type": "org_group", "id": group})
    resp = client.delete(f"/api/v1/orgs/{world.org['id']}/groups/{group}", headers=world.headers)
    assert resp.status_code == 409, resp.text
    assert "options comparison owners" in resp.text
