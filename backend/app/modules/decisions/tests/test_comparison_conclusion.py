"""
Tests for concluding an options comparison through the HTTP API: the recommended options and when they need a reason, the
warnings, who may conclude and approve, the draft Decision made from a conclusion, its link, and what the approver of a Decision is
told about the comparisons behind it.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.modules.decisions.models import Decision
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE as TYPE
from app.modules.decisions.tests.comparison_helpers import statements
from app.modules.decisions.tests.test_comparison_evaluators import Panel
from app.modules.decisions.tests.test_comparison_references import _rename_requirement
from tests.conftest import auth_headers

WHY = "The second tenderer can start in March."
PICTURE = "![The plan](attachment:{})"


class Conclusions(Panel):
    """A `Panel` with the endpoints of a conclusion and of Decisions."""

    def ranked(self, *totals: float | None, started: bool = True) -> tuple[str, list[str]]:
        """A comparison whose options A, B, C... score `totals` under one criterion: `(id, options)`; `None` leaves one unscored."""
        record = self.create(question="Which **supplier**?")["id"]
        options = [self.option(record, chr(ord("A") + n)) for n in range(len(totals))]
        criterion = self.criterion(record, "Cost")
        self.ok(self.score(record, {(o, criterion): total for o, total in zip(options, totals, strict=True) if total is not None}))
        if started:
            self.ok(self.move(record, "start"))
        return record, options

    def conclude(self, record: str, *, token: str | None = None, **values: Any):
        """The response to concluding with these fields."""
        return self.move(record, "conclude", token=token, **values)

    def decision_type(self) -> str:
        rows = self.ok(self.client.get(
            f"/api/v1/projects/{self.project['id']}/modules/decisions/decision-types", headers=self.headers,
        ))
        return next(r["id"] for r in rows if r["is_enabled"])

    def decide(self, record: str, *, token: str | None = None, **values: Any):
        """The response to creating a Decision from the comparison."""
        return self.call("POST", record, "/decision", {"decision_type_id": self.decision_type(), **values}, token=token)

    def decision(self, decision_id: str) -> dict[str, Any]:
        return self.ok(self.client.get(
            f"/api/v1/projects/{self.project['id']}/modules/decisions/{decision_id}", headers=self.headers,
        ))

    def decision_move(self, decision_id: str, action: str, *, token: str | None = None, **body: Any):
        return self.client.post(
            f"/api/v1/projects/{self.project['id']}/modules/decisions/{decision_id}/{action}", json=body,
            headers=auth_headers(token or self.token),
        )

    def advisories(self, decision_id: str, *, token: str | None = None) -> list[dict[str, Any]]:
        return self.ok(self.client.get(
            f"/api/v1/projects/{self.project['id']}/artefacts/decision/{decision_id}/approval-advisories",
            headers=auth_headers(token or self.token),
        ))

    def supporting(self, decision_id: str, *, token: str | None = None) -> list[dict[str, Any]]:
        """The comparisons the Decision's page lists."""
        return self.ok(self.client.get(
            f"/api/v1/projects/{self.project['id']}/modules/decisions/{decision_id}/comparisons", headers=auth_headers(token or self.token),
        ))

    def link_to(self, comparison: str, decision_id: str, name: str = "Supports"):
        """The response to linking the comparison to the Decision through the ordinary links route."""
        base = f"/api/v1/projects/{self.project['id']}/artefacts/{TYPE}/{comparison}"
        offered = self.ok(self.client.get(f"{base}/link-types", params={"other_type": "decision"}, headers=self.headers))
        kind = next(t for t in offered if t["forward_name"] == name and t["direction"] == "outgoing")
        return self.client.post(f"{base}/links", headers=self.headers, json={
            "link_type_id": kind["link_type_id"], "direction": "outgoing", "other_type": "decision", "other_id": decision_id,
        })


@pytest.fixture
def world(client, admin_token) -> Conclusions:
    return Conclusions(client, admin_token, f"Conclusions {uuid.uuid4().hex[:8]}")


# --- recommended options ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("totals", "chosen", "needs_reason"), [
    ((5, 4, 3), (0,), False),
    ((5, 4, 3), (0, 1), False),
    ((5, 4, 3), (1,), True),
    ((5, 4, 3), (0, 2), True),
    ((5, 4, 4, 2), (0, 1), False),
    ((5, 4, 4, 2), (0, 2), False),
    ((5, 4, 4, 2), (1, 2), True),
    ((5, 4, None), (0, 2), True),
    ((5, 4, 3), (), False),
])
def test_only_a_set_that_is_not_the_first_of_the_ranking_needs_a_reason(world, totals, chosen, needs_reason):
    record, options = world.ranked(*totals)
    wanted: dict[str, Any] = {"recommended_option_ids": [options[n] for n in chosen]}
    world.ok(world.versioned("PUT", record, "/recommended-options", option_ids=wanted["recommended_option_ids"]))
    assert world.read(record, "/conclusion-check")["reason_required"] is needs_reason
    if needs_reason:
        assert world.conclude(record, **wanted).status_code == 422
        assert world.conclude(record, **wanted, recommendation_reason="  ").status_code == 422
        assert world.get(record)["status"] == "in_progress" and world.read(record, "/versions")["total_count"] == 0
        wanted["recommendation_reason"] = WHY
    done = world.ok(world.conclude(record, **wanted))
    assert [o["id"] for o in done["recommended_options"]] == [options[n] for n in chosen]
    assert (done["status"], done["version_number"], done["recommendation_reason"]) == ("concluded", 1, WHY if needs_reason else None)
    event = world.events(record)[-1]
    assert event.action == "concluded" and event.detail["version"] == 1 and event.detail["recommended"] == ["ABCD"[n] for n in chosen]
    assert event.detail.get("comment") == (WHY if needs_reason else None)


def test_an_option_ruled_out_by_a_mandatory_criterion_needs_a_reason(world):
    record, options = world.ranked(5, 4)
    must = world.criterion(record, "Certified", criterion_type="pass_fail")
    world.ok(world.score(record, {(options[0], must): "fail", (options[1], must): "pass"}))
    assert world.conclude(record, recommended_option_ids=[options[0]]).status_code == 422
    world.ok(world.conclude(record, recommended_option_ids=[options[1]]))


def test_options_that_only_pass_or_fail_are_recommended_without_a_reason(world):
    record = world.create()["id"]
    options = [world.option(record, name) for name in "AB"]
    must = world.criterion(record, "Certified", criterion_type="pass_fail")
    world.ok(world.score(record, dict.fromkeys([(o, must) for o in options], "pass")))
    world.ok(world.move(record, "start"))
    world.ok(world.conclude(record, recommended_option_ids=[options[1]]))


def test_a_reason_belongs_to_the_options_it_was_given_for(world):
    record, options = world.ranked(5, 4, 3)

    def recommend(*chosen: int, **values: Any) -> tuple[list[str], str | None]:
        world.ok(world.versioned("PUT", record, "/recommended-options", option_ids=[options[n] for n in chosen], **values))
        now = world.get(record)
        return [o["label"] for o in now["recommended_options"]], now["recommendation_reason"]

    assert recommend(2, reason=WHY) == (["C"], WHY)
    version = world.get(record)["row_version"]
    assert recommend(2) == (["C"], WHY) and world.get(record)["row_version"] == version
    assert recommend(1, 2) == (["B", "C"], None)
    assert recommend(1, 2, reason=WHY) == (["B", "C"], WHY)
    assert recommend(1, 2, reason=None) == (["B", "C"], None)
    assert recommend() == ([], None)
    changes = [e.detail for e in world.events(record) if e.action == "recommendation_changed"]
    assert changes[0] == {"recommended": ["C"], "comment": WHY} and changes[-1] == {"recommended": []}


def test_an_option_of_another_comparison_and_an_old_version_are_refused(world):
    record, options = world.ranked(5, 4)
    _, [foreign] = world.ranked(5)
    assert world.versioned("PUT", record, "/recommended-options", option_ids=[foreign]).status_code == 404
    assert world.conclude(record, recommended_option_ids=[foreign]).status_code == 404
    assert world.call("PUT", record, "/recommended-options", {"row_version": 1, "option_ids": options[:1]}).status_code == 409
    assert world.versioned("PUT", record, "/recommended-options", option_ids=options[:1], reason="x" * 10_001).status_code == 422
    world.ok(world.conclude(record))
    assert world.versioned("PUT", record, "/recommended-options", option_ids=options[:1]).status_code == 409


def test_the_conclusion_is_written_with_the_move_and_what_is_left_out_is_kept(world):
    record, options = world.ranked(5, 4)
    world.ok(world.edit(record, summary="A is cheapest."))
    done = world.ok(world.conclude(record, recommended_option_ids=options[:1], recommendation="Choose A."))
    assert (done["summary"], done["recommendation"]) == ("A is cheapest.", "Choose A.")
    world.ok(world.move(record, "reopen", reason="A new price"))
    again = world.ok(world.conclude(record))
    assert again["version_number"] == 2 and [o["label"] for o in again["recommended_options"]] == ["A"]
    assert again["recommendation"] == "Choose A."


# --- warnings ---------------------------------------------------------------------------------------------------------


def _kinds(found: dict[str, Any]) -> dict[str, int]:
    return {w["kind"]: w["count"] for w in found["warnings"]}


def test_warnings_are_told_and_never_stop_a_conclusion(world):
    record = world.create()["id"]
    assert _kinds(world.read(record, "/conclusion-check")) == {"no_options": 0}
    option = world.option(record, "A")
    assert _kinds(world.read(record, "/conclusion-check")) == {"no_criteria": 0}
    criteria = [world.criterion(record, name) for name in ("Cost", "Risk")]
    [evidence] = world.records("requirement")
    world.ok(world.score(record, {(option, criteria[0]): 3}, evidence=[evidence]))
    world.ok(world.ai("PUT", record, "/scores", {"scores": [
        {"option_id": option, "criterion_id": criteria[1], "score": 2, "rationale": "Untested."},
    ]}))
    _rename_requirement(world, evidence, "Changed")
    other = world.option(record, "B")
    expected = {"incomplete": 1, "needs_reassessment": 1, "unconfirmed": 1}
    check = world.read(record, "/conclusion-check")
    assert _kinds(check) == expected and all(w["text"].endswith(".") for w in check["warnings"])
    world.ok(world.move(record, "start"))
    done = world.ok(world.conclude(record, recommended_option_ids=[option]))
    assert _kinds(done) == expected and world.events(record)[-1].detail["warnings"] == expected
    assert _kinds(world.read(record, "/versions/1")) == expected and other


def test_sealed_scores_are_opened_first_and_the_check_says_nothing_until_then(world):
    people = [world.person("one"), world.person("two")]
    record, options, criteria, evaluators = world.panel(*people, criteria=1)
    world.ok(world.move(record, "start"))
    for evaluator, (_, token), value in zip(evaluators, people, (2, 5), strict=True):
        world.ok(world.give(record, evaluator, token, {(o, criteria[0]): value for o in options}))
        world.ok(world.submit(record, evaluator, token))
    check = world.read(record, "/conclusion-check")
    assert check["scores_withheld"] and check["reason_required"] is None and check["warnings"] == []
    refused = world.conclude(record, recommended_option_ids=options[:1], summary="Too early")
    assert refused.status_code == 409 and world.get(record)["summary"] is None and world.get(record)["recommended_options"] == []
    world.ok(world.open(record))
    assert _kinds(world.read(record, "/conclusion-check")) == {"unagreed": 2}
    assert _kinds(world.ok(world.conclude(record))) == {"unagreed": 2}


# --- who may ----------------------------------------------------------------------------------------------------------


def test_who_may_recommend_conclude_approve_and_return(world):
    lead, approver, member = (world.person(n, *r)[1] for n, r in (("l", ["comparison_lead"]), ("a", ["comparison_approver"]), ("m", [])))
    record, options = world.ranked(5, 4)
    for token, allowed in ((member, False), (approver, False), (lead, True)):
        resp = world.call(
            "PUT", record, "/recommended-options", {"row_version": world.get(record)["row_version"], "option_ids": options[:1]}, token=token,
        )
        assert resp.status_code == (200 if allowed else 403)
    assert world.conclude(record, token=member).status_code == 403 and world.conclude(record, token=approver).status_code == 403
    world.ok(world.conclude(record, token=lead))
    assert world.move(record, "approve", token=lead).status_code == 403
    assert world.move(record, "return", token=lead, reason="No").status_code == 403
    assert world.move(record, "return", token=approver).status_code == 422
    world.ok(world.move(record, "return", token=approver, reason="Add the running cost."))
    world.ok(world.conclude(record, token=lead))
    world.ok(world.move(record, "approve", token=approver, comment="Agreed."))
    assert [e.action for e in world.events(record)][-4:] == ["concluded", "returned", "concluded", "approved"]


def test_an_ai_client_may_not_approve_or_return_without_the_settings(world):
    record, _ = world.ranked(5, 4)
    world.ok(world.conclude(record))
    for action, body in (("approve", {}), ("return", {"reason": "No"})):
        resp = world.ai("POST", record, f"/{action}", {"row_version": world.get(record)["row_version"], **body})
        assert resp.status_code == 403
    assert world.get(record)["status"] == "concluded"


def test_the_creator_may_not_approve_where_approvals_are_separate(world):
    lead = world.person("both", "comparison_lead", "comparison_approver")[1]
    other = world.person("other", "comparison_approver")[1]
    world.ok(world.client.put(
        f"/api/v1/projects/{world.project['id']}/approval-separation/{TYPE}", json={"separate_approver": True}, headers=world.headers,
    ))
    record = world.create(token=lead)["id"]
    world.ok(world.move(record, "start"))
    world.ok(world.conclude(record, token=lead))
    assert world.move(record, "approve", token=lead).status_code == 403
    assert world.ok(world.move(record, "approve", token=other))["approved_by_id"] != world.get(record)["creator_id"]


# --- the Decision -----------------------------------------------------------------------------------------------------


def test_a_decision_from_a_comparison_is_a_linked_draft_with_its_words(world):
    record, options = world.ranked(5, 4, None)
    picture = world.ok(world.client.post(
        world.url(f"/{record}/files"), headers=world.headers,
        files={"file": ("plan.png", bytes.fromhex("89504e470d0a1a0a") + b"\0" * 32, "image/png")},
    ))["id"]
    world.ok(world.conclude(
        record, recommended_option_ids=[options[1]], recommendation_reason=WHY, summary=f"B is best.\n\n{PICTURE.format(picture)}",
        recommendation="Choose B.",
    ))
    made = world.ok(world.decide(record))
    assert made["is_linked"] and made["notices"] == []
    decision = world.decision(made["decision_id"])
    assert (decision["status"], decision["title"], decision["decision_statement"]) == ("draft", "Which database?", "Select B.")
    assert decision["context"] == "Which **supplier**?\n\nFrom options comparison MCA-001, version 1."
    assert decision["options_considered"] == "- **A**: rank 1, total 5 / 5 (100%)\n- **B**: rank 2, total 4 / 5 (80%)\n- **C**: incomplete"
    assert decision["chosen_option"] == "- B" and decision["rationale"] == f"B is best.\n\nThe plan\n\nChoose B.\n\n{WHY}"
    graph = world.ok(world.client.get(
        f"/api/v1/projects/{world.project['id']}/artefacts/decision/{made['decision_id']}/link-graph", headers=world.headers,
    ))
    assert record in str(graph)
    event = world.events(record)[-1]
    assert event.action == "decision_created" and event.detail["decision"] == made["unique_code"]


def test_no_move_of_the_comparison_changes_the_decision(world):
    record, options = world.ranked(5, 4)
    world.ok(world.conclude(record, recommended_option_ids=options[:1]))
    made = world.ok(world.decide(record, title="Supplier"))
    first = world.decision(made["decision_id"])
    world.ok(world.move(record, "approve"))
    world.ok(world.move(record, "reopen", reason="A new price"))
    world.ok(world.conclude(record, recommended_option_ids=options, summary="Both"))
    with SessionLocal() as db:
        actions = list(db.scalars(
            select(AuditEvent.action).where(AuditEvent.entity_id == made["decision_id"], AuditEvent.entity_type == "decision")
            .order_by(AuditEvent.created_at, AuditEvent.id)
        ))
    assert world.decision(made["decision_id"]) == first and first["title"] == "Supplier" and actions == ["created"]


def test_a_decision_needs_a_conclusion_a_usable_type_and_the_decisions_part(world):
    record, _ = world.ranked(5)
    assert world.decide(record).status_code == 409
    world.ok(world.conclude(record))
    assert world.decide(record, decision_type_id=str(uuid.uuid4())).status_code == 400
    kind = world.decision_type()
    world.ok(world.client.put(
        f"/api/v1/projects/{world.project['id']}/modules/decisions/subcomponents/decision", json={"enabled": False}, headers=world.headers,
    ))
    assert world.call("POST", record, "/decision", {"decision_type_id": kind}).status_code == 404
    with SessionLocal() as db:
        assert db.scalar(select(Decision.id).where(Decision.project_id == uuid.UUID(world.project["id"])).limit(1)) is None


def test_a_member_creates_the_decision_and_is_told_that_it_is_not_linked(world):
    record, _ = world.ranked(5)
    world.ok(world.conclude(record))
    made = world.ok(world.decide(record, token=world.person("member")[1]))
    assert not made["is_linked"] and len(made["notices"]) == 1
    assert world.ok(world.decide(record, token=world.person("owner", "decision_owner")[1]))["is_linked"]


def test_names_and_long_text_reach_the_decision_intact(world):
    record = world.create(question="q" * 50_000)["id"]
    world.option(record, "*Fast* [db] | `x`", supplier="A_B")
    world.ok(world.move(record, "start"))
    world.ok(world.conclude(record, summary="s" * 30_000, recommendation="r" * 30_000))
    decision = world.decision(world.ok(world.decide(record))["decision_id"])
    assert decision["options_considered"] == r"- **\*Fast\* \[db\] \| \`x\`** (A\_B): incomplete"
    assert "q" not in decision["context"].replace("question", "") and "See MCA-001." in decision["context"]
    assert decision["rationale"].startswith("s" * 30_000) and decision["rationale"].endswith("See MCA-001.")
    assert "r" * 100 not in decision["rationale"]


def test_a_comparison_is_started_from_other_records_with_its_links(world):
    made = world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/modules/decisions", headers=world.headers,
        json={"title": "Buy", "decision_statement": "Buy one.", "decision_type_id": world.decision_type()},
    ))
    base = f"/api/v1/projects/{world.project['id']}/artefacts"
    offered = world.ok(world.client.get(
        f"{base}/{TYPE}/00000000-0000-0000-0000-000000000000/link-types", params={"other_type": "decision"}, headers=world.headers,
    ))
    kind = next(t for t in offered if t["direction"] == "outgoing" and t["forward_name"] == "Supports")
    created = world.ok(world.client.post(f"{base}/{TYPE}", headers=world.headers, json={
        "fields": world.body(),
        "links": [{"link_type_id": kind["link_type_id"], "direction": "outgoing", "other_type": "decision", "other_id": made["id"]}],
    }))
    assert created["record"]["status"] == "draft" and len(created["links"]) == 1


# --- what the approver of a Decision is told --------------------------------------------------------------------------


def test_the_approver_of_a_decision_is_told_and_never_stopped(world):
    record, _ = world.ranked(5)
    world.ok(world.conclude(record))
    decision = world.ok(world.decide(record))["decision_id"]
    [told] = world.advisories(decision)
    assert told["code"] == "comparison_not_approved" and told["text"] == "MCA-001 Which database? is concluded and has not been approved."
    assert (told["record_type"], told["record_id"], told["project_id"]) == (TYPE, record, world.project["id"])
    world.ok(world.move(record, "approve"))
    assert world.advisories(decision) == []
    world.ok(world.move(record, "reopen", reason="A new price"))
    assert [a["code"] for a in world.advisories(decision)] == ["comparison_not_concluded"]
    world.ok(world.decision_move(decision, "submit-for-review"))
    assert world.ok(world.decision_move(decision, "approve"))["status"] == "approved"
    with SessionLocal() as db:
        detail = db.scalars(select(AuditEvent.detail).where(
            AuditEvent.entity_id == decision, AuditEvent.action == "approved",
        )).one()
    assert detail == {"advisories": ["comparison_not_concluded"]}


def test_a_concluded_comparison_is_enough_where_the_project_says_so_or_has_no_approval(world):
    record, _ = world.ranked(5)
    world.ok(world.conclude(record))
    decision = world.ok(world.decide(record))["decision_id"]
    assert len(world.advisories(decision)) == 1
    world.ok(world.settings(concluded_counts_as_approved=True))
    assert world.advisories(decision) == []
    world.ok(world.settings(concluded_counts_as_approved=False))
    world.ok(world.approval(off=True))
    assert world.advisories(decision) == []
    world.ok(world.approval(off=False))
    world.ok(world.end(record, "withdraw", reason_id=world.reason_id("revoked"), note="Out of date"))
    assert [(a["code"], a["text"]) for a in world.advisories(decision)] == [
        ("comparison_ended", "MCA-001 Which database? is Withdrawn."),
    ]


def test_an_advisory_is_for_comparisons_that_support_the_decision_and_that_the_reader_may_view(world):
    decision = world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/modules/decisions", headers=world.headers,
        json={"title": "Buy", "decision_statement": "Buy one.", "decision_type_id": world.decision_type()},
    ))["id"]
    about = world.create()["id"]
    world.option(about, None, record={"type": "decision", "id": decision})
    assert world.advisories(decision) == []
    supporting = world.create(title="Which supplier?")["id"]
    world.ok(world.link_to(supporting, decision))
    assert [a["record_id"] for a in world.advisories(decision)] == [supporting]
    world.ok(world.client.put(
        f"/api/v1/projects/{world.project['id']}/modules/decisions/subcomponents/options_comparison", json={"enabled": False}, headers=world.headers,
    ))
    assert world.advisories(decision) == []


def test_advisories_are_for_people_who_may_open_the_record(world, client, admin_token):
    record = world.create()["id"]
    url = f"/api/v1/projects/{world.project['id']}/artefacts/{{}}/{{}}/approval-advisories"
    assert client.get(url.format(TYPE, record), headers=world.headers).json() == []
    assert client.get(url.format("decision", uuid.uuid4()), headers=world.headers).status_code == 404
    assert client.get(url.format("nothing", record), headers=world.headers).status_code == 404
    stranger = Conclusions(client, admin_token, f"Conclusions Other {uuid.uuid4().hex[:8]}")
    assert client.get(url.format(TYPE, record), headers=stranger.headers).status_code in (403, 404)


# --- the comparisons a Decision's page lists --------------------------------------------------------------------------


def test_a_decision_lists_the_comparisons_that_support_it_with_what_they_recommend(world, client, admin_token):
    record, options = world.ranked(5, 4)
    world.ok(world.conclude(record, recommended_option_ids=options[:1], recommendation="Choose **A**."))
    decision = world.ok(world.decide(record))["decision_id"]
    [row] = world.supporting(decision)
    assert (row["id"], row["unique_code"], row["status"], row["recommendation"]) == (record, "MCA-001", "concluded", "Choose **A**.")
    assert [o["label"] for o in row["recommended_options"]] == ["A"]
    assert row["project_id"] == world.project["id"] and row["from_project_id"] is None
    about = world.create()["id"]
    world.option(about, None, record={"type": "decision", "id": decision})
    assert [r["id"] for r in world.supporting(decision)] == [record]

    url = f"/api/v1/projects/{world.project['id']}/modules/decisions/{{}}/comparisons"
    assert client.get(url.format(uuid.uuid4()), headers=world.headers).status_code == 404
    stranger = Conclusions(client, admin_token, f"Conclusions Other {uuid.uuid4().hex[:8]}")
    assert client.get(url.format(decision), headers=stranger.headers).status_code == 404

    world.ok(client.put(
        f"/api/v1/projects/{world.project['id']}/modules/decisions/subcomponents/options_comparison", json={"enabled": False},
        headers=world.headers,
    ))
    assert world.supporting(decision) == []


def test_listing_the_comparisons_of_a_decision_costs_the_same_however_many_there_are(world):
    record, _ = world.ranked(5)
    world.ok(world.conclude(record))
    decision = world.ok(world.decide(record))["decision_id"]
    with statements() as one:
        world.supporting(decision)
    for number in range(4):
        world.ok(world.link_to(world.create(title=f"Comparison {number}")["id"], decision))
    with statements() as five:
        assert len(world.supporting(decision)) == 5
    assert len(five) <= len(one)


# --- record codes in names --------------------------------------------------------------------------------------------


def test_a_version_and_a_decision_say_which_names_hold_the_projects_own_codes(world):
    [requirement, source] = world.records("requirement", 2)
    record = world.create()["id"]
    [option] = world.ok(world.call("POST", record, "/options/from-records", {"records": [requirement]}))["option_ids"]
    world.criterion(record, sources=[source])
    world.ok(world.move(record, "start"))
    world.ok(world.conclude(record, recommended_option_ids=[option], recommendation_reason=WHY))
    codes = world.get(record)["record_codes"]
    [named] = world.get(record)["recommended_options"]
    code = named["label"].split(" ")[0]
    assert len(codes) == 2 and code in codes
    assert world.read(record, "/versions/1")["record_codes"] == codes
    assert [v["record_codes"] for v in world.read(record, "/versions")["items"]] == [codes]
    [listed] = world.ok(world.client.get(world.url(), headers=world.headers))
    assert listed["record_codes"] == [code]

    made = world.ok(world.decide(record))["decision_id"]
    assert [r["record_codes"] for r in world.supporting(made)] == [[code]]
    assert world.decision(made)["decision_statement"].startswith(f"Select {code} ")


def test_a_decision_writes_the_project_code_where_the_organisation_shows_it_everywhere(world):
    policy = {"kind": "alphanumeric", "min_length": 2, "max_length": 6, "assignment": "auto", "enforce_code_everywhere": True}
    world.ok(world.client.put(f"/api/v1/orgs/{world.org['id']}/code-policy", json=policy, headers=world.headers))
    [requirement] = world.records("requirement")
    record = world.create()["id"]
    [option] = world.ok(world.call("POST", record, "/options/from-records", {"records": [requirement]}))["option_ids"]
    typed = world.option(record, "ISO-9001 certified")
    world.ok(world.move(record, "start"))
    world.ok(world.conclude(record, recommended_option_ids=[option, typed], recommendation_reason=WHY))
    [code] = world.get(record)["record_codes"]
    decision = world.decision(world.ok(world.decide(record))["decision_id"])
    prefix = world.project["code"]
    assert f"{prefix}-{code} " in decision["chosen_option"] and f"{prefix}-MCA-001" in decision["context"]
    assert f"**{prefix}-{code} " in decision["options_considered"] and f"{prefix}-ISO" not in str(decision)
