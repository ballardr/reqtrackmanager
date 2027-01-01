"""
Tests for the concluded versions of an options comparison through the HTTP API: what one holds and that later work never changes
it, its approval and end, what each reader is told, the erasure of a record it names, and its journey through a bundle, a copy, a
template and a baseline.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import io
import json
import re
import uuid
import zipfile
from typing import Any

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.requirement import BaselineItem
from app.modules.decisions.comparisons.models import ComparisonVersion, ComparisonVersionOption
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE as TYPE
from app.modules.decisions.tests.comparison_helpers import statements
from app.modules.decisions.tests.test_comparison_conclusion import PICTURE, WHY, Conclusions
from app.modules.decisions.tests.test_comparison_evaluators import _restore, _scored
from app.modules.decisions.tests.test_comparison_references import _add, _full, _rename_requirement, _said
from tests.conftest import create_org_group, create_project

PNG = bytes.fromhex("89504e470d0a1a0a") + b"\0" * 32


@pytest.fixture
def world(client, admin_token) -> Conclusions:
    return Conclusions(client, admin_token, f"Versions {uuid.uuid4().hex[:8]}")


def _whole(world: Conclusions, record: str, number: int = 1, *, token: str | None = None) -> dict[str, Any]:
    """Everything a reader is told about a version, except what happens to it after the conclusion."""
    base = f"/versions/{number}"
    out = world.read(record, base, token=token)
    for name in [n for n in out if n.startswith(("approv", "ended", "is_current", "is_self"))]:
        del out[name]
    answers = {
        str(query): world.call("GET", record, f"{base}/judgements", token=token, **query).json()
        for query in [{}, *({"criterion_id": c["id"]} for c in out["criteria"]["items"] if c["score_method"] == "pairwise")]
    }
    return {"version": out, "options": world.read(record, f"{base}/options", token=token), "answers": answers}


def _concluded(world: Conclusions) -> tuple[str, dict[str, str]]:
    """A concluded comparison with every kind of part: `(id, the record it names)`."""
    record, named = _full(world)
    world.ok(world.move(record, "start"))
    picture = world.ok(world.client.post(
        world.url(f"/{record}/files"), headers=world.headers, files={"file": ("plan.png", PNG, "image/png")},
    ))["id"]
    options = world.read(record, "/options")["items"]
    world.ok(world.conclude(
        record, recommended_option_ids=[options[1]["id"]], recommendation_reason=WHY, summary=f"Buy it. {PICTURE.format(picture)}",
    ))
    return record, named


# --- what a version holds ---------------------------------------------------------------------------------------------


def test_a_version_says_what_the_comparison_said(world):
    record, _ = _concluded(world)
    version = world.read(record, "/versions/1")
    live = world.get(record)
    assert {k: version[k] for k in ("title", "summary", "recommendation_reason", "scale_max", "weighting_method", "concluded_at")} == {
        k: live[k] for k in ("title", "summary", "recommendation_reason", "scale_max", "weighting_method", "concluded_at")}
    assert version["comparison_type_name"] == "Architecture" and version["owner"] == live["owner"]
    assert version["concluded_by_name"] == live["concluded_by_name"] and version["is_current"] and version["option_count"] == 2
    assert sorted(f["filename"] for f in version["files"]) == ["plan.png", "quote.txt", "whole.txt"]
    for part, path in (("criteria", "/criteria"), ("ranking", "/ranking")):
        now = _said(world.read(record, path))
        held = _said(version[part])
        for listed in (now, held):
            for item in listed.get("items", []):
                for source in item["sources"]:
                    source.pop("is_linked"), source.pop("in_both_roles")
        assert held == now, part
    for order in ("position", "rank"):
        now, held = (world.read(record, f"{base}/options", order=order)["items"] for base in ("", "/versions/1"))
        assert [o["label"] for o in held] == [o["label"] for o in now]
        for a, b in zip(now, held, strict=True):
            assert a["result"] == b["result"] and [c["score"] for c in a["cells"]] == [c["score"] for c in b["cells"]]
            assert [c["rationale"] for c in a["cells"]] == [c["rationale"] for c in b["cells"]] and b["moderation"] == []
            assert (a["record"] or {}).get("title") == (b["record"] or {}).get("title")
    look = next(c["id"] for c in version["criteria"]["items"] if c["label"] == "Look")
    for query, path in (({}, "/weight-judgements"), ({"criterion_id": look}, f"/criteria/{look}/judgements")):
        held, now = world.read(record, "/versions/1/judgements", **query), world.read(record, path)
        assert held["judgements"] == now["judgements"] and held["shares"] == now["shares"]
    assert world.call("GET", record, "/versions/2").status_code == 404
    other = version["criteria"]["items"][1]["id"]
    assert world.call("GET", record, "/versions/1/judgements", criterion_id=other).status_code == 404


def test_an_approved_version_is_unchanged_by_everything_done_after_reopening(world):
    record, named = _concluded(world)
    world.ok(world.move(record, "approve", comment="Agreed."))
    before = _whole(world, record)
    world.ok(world.move(record, "reopen", reason="A new price"))
    options = world.read(record, "/options")["items"]
    world.ok(world.call("DELETE", record, f"/options/{options[0]['id']}"))
    world.option(record, "Rent")
    world.ok(world.edit(record, title="Another question?", summary="Rent it."))
    cost = next(c for c in world.read(record, "/criteria")["items"] if c["label"] == "Cost")
    world.ok(world.score(record, {(options[1]["id"], cost["id"]): 1}, rationale="Dear."))
    world.ok(world.call("DELETE", record, f"/criteria/{cost['id']}"))
    _rename_requirement(world, named, "Renamed again")
    after = _whole(world, record)
    before["version"]["files"] = after["version"]["files"] = None
    assert after == before
    [listed] = world.read(record, "/versions")["items"]
    assert listed["approval_comment"] == "Agreed." and listed["approved_at"] and not listed["is_current"] and listed["is_self_approved"]
    assert (listed["ended_as"], listed["ended_reason"]) == ("reopened", "A new price") and listed["ended_by_name"]

    world.ok(world.conclude(record, recommended_option_ids=[]))
    world.ok(world.move(record, "return", reason="Score the rent."))
    world.ok(world.conclude(record))
    found = world.read(record, "/versions")
    assert [(v["version_number"], v["ended_as"], v["is_current"], bool(v["approved_at"])) for v in found["items"]] == [
        (3, None, True, False), (2, "returned", False, False), (1, "reopened", False, True)]
    assert found["total_count"] == 3 and [v["version_number"] for v in world.read(record, "/versions", limit=1, offset=1)["items"]] == [2]
    assert [o["label"] for o in found["items"][2]["recommended_options"]] == ["Buy"]
    assert world.read(record, "/versions/3")["title"] == "Another question?"


@pytest.mark.parametrize("off", [False, True])
def test_a_reinstated_comparison_keeps_its_version_and_the_approval_only_while_approved(world, off):
    record, _ = world.ranked(5)
    world.ok(world.conclude(record))
    world.ok(world.move(record, "approve", comment="Agreed."))
    world.ok(world.end(record, "withdraw", reason_id=world.reason_id("revoked"), note="Out of date"))
    assert world.read(record, "/versions/1")["approval_comment"] == "Agreed."
    world.ok(world.approval(off=off))
    world.ok(world.end(record, "reinstate", comment="Needed"))
    [version] = world.read(record, "/versions")["items"]
    assert world.get(record)["status"] == ("concluded" if off else "approved")
    assert version["is_current"] and version["approval_comment"] == (None if off else "Agreed.") and bool(version["approved_at"]) is not off


def test_a_removed_file_or_picture_is_gone_from_the_version_too(world):
    record, _ = _concluded(world)
    world.ok(world.move(record, "reopen", reason="Wrong plan"))
    picture = next(f for f in world.read(record, "/files") if f["filename"] == "plan.png")
    world.ok(world.edit(record, summary="Buy it."))
    world.ok(world.call("DELETE", record, f"/files/{picture['id']}"))
    version = world.read(record, "/versions/1")
    assert version["summary"] == "Buy it. The plan"
    assert [f["file_id"] is None for f in sorted(version["files"], key=lambda f: f["filename"])] == [True, False, False]


# --- who is told what -------------------------------------------------------------------------------------------------


def test_evaluators_scores_in_a_version_are_for_those_who_read_them_in_the_comparison(world):
    record, options, [cost], evaluators, people = _scored(world, 2, 5)
    world.ok(world.agree(record, {(o, cost): 4 for o in options}, rationale="Agreed."))
    world.ok(world.call("POST", record, f"/evaluators/{evaluators[1]}/withdraw", {"reason": "Left the team"}))
    world.ok(world.move(record, "start"))
    world.ok(world.conclude(record))
    _, reader = world.person("reader")

    def individual(token: str) -> tuple[bool, list[list[float]], list[Any], str | None]:
        page = world.read(record, "/versions/1/options", token=token)
        version = world.read(record, "/versions/1", token=token)
        cells = [cell for option in page["items"] for cell in option["moderation"]]
        assert all(float(cell["agreed_score"]) == 4 and cell["option_label"] and cell["criterion_label"] == "Criterion 0" for cell in cells)
        assert page["shows_individual"] == version["shows_individual"]
        return (
            page["shows_individual"], [[float(v["score"]) for v in cell["values"]] for cell in cells], [cell["lowest"] for cell in cells],
            version["evaluators"][1]["withdrawn_reason"],
        )

    for token in (world.token, people[0][1]):
        shown, values, lowest, why = individual(token)
        assert shown and values == [[2, 5]] * 2 and None not in lowest and why == "Left the team"
    assert individual(reader) == (False, [[], []], [None, None], None)
    assert world.read(record, "/versions/1", token=people[0][1])["evaluators"][0]["is_own"]

    world.ok(world.move(record, "reopen", reason="Score again"))
    world.ok(world.call("POST", record, "/scoring/reopen", {"row_version": world.get(record)["row_version"], "reason": "A new quote"}))
    assert individual(world.token)[:3] == (False, [[], []], [None, None])


def test_an_evaluators_pairwise_answers_in_a_version_are_guarded_the_same_way(world):
    person = world.person("one")
    record, options, _, [evaluator] = world.panel(person, criteria=0)
    look = world.criterion(record, "Look", score_method="pairwise")
    world.ok(world.call("PUT", record, f"/evaluators/{evaluator}/criteria/{look}/judgements", {
        "judgements": [{"preferred_id": options[0], "other_id": options[1], "strength": 5, "rationale": "Neater."}],
    }, token=person[1]))
    world.ok(world.submit(record, evaluator, person[1]))
    world.ok(world.open(record))
    world.ok(world.move(record, "start"))
    world.ok(world.conclude(record))
    query = {"criterion_id": look, "evaluator_id": evaluator}
    [answer] = world.read(record, "/versions/1/judgements", **query)["judgements"]
    assert (answer["strength"], answer["rationale"]) == (5, "Neater.")
    _, reader = world.person("reader")
    assert world.call("GET", record, "/versions/1/judgements", token=reader, **query).status_code == 403
    unknown = {"criterion_id": look, "evaluator_id": str(uuid.uuid4())}
    assert world.call("GET", record, "/versions/1/judgements", token=reader, **unknown).status_code == 403
    assert world.call("GET", record, "/versions/1/judgements", **unknown).status_code == 404


def test_a_record_the_reader_may_not_view_is_only_counted_in_a_version(world, client):
    child = create_project(client, world.token, world.org["id"], f"Child {uuid.uuid4().hex[:6]}", parent_project_id=world.project["id"])
    [theirs] = world.records("requirement", project_id=child["id"])
    record = world.create()["id"]
    option = world.option(record, "Theirs", record=theirs)
    criterion = world.criterion(record, "Rule", sources=[theirs])
    world.ok(world.score(record, {(option, criterion): 3}, evidence=[theirs]))
    world.ok(world.move(record, "start"))
    _, token = world.person("lead", "comparison_lead")
    world.ok(world.conclude(record, token=token))

    [seen] = world.read(record, "/versions/1/options")["items"]
    assert seen["record"]["record_id"] == theirs["id"] and seen["cells"][0]["evidence"][0]["unique_code"]
    assert seen["record"]["project_code"] == world.ok(client.get(f"/api/v1/projects/{child['id']}", headers=world.headers))["code"]
    [hidden] = world.read(record, "/versions/1/options", token=token)["items"]
    assert {k: v for k, v in hidden["record"].items() if v not in (None, False)} == {} and hidden["record_rating"] is None
    assert hidden["cells"][0]["evidence"] == [] and hidden["cells"][0]["hidden_evidence"] == 1
    [rule] = world.read(record, "/versions/1", token=token)["criteria"]["items"]
    assert rule["sources"] == [] and rule["hidden_sources"] == 1
    assert theirs["id"] not in json.dumps([hidden, rule])


def test_a_version_belongs_to_its_comparison_and_project(world, client, admin_token):
    record, _ = world.ranked(5)
    world.ok(world.conclude(record))
    other, _ = world.ranked(5)
    stranger = Conclusions(client, admin_token, f"Versions Other {uuid.uuid4().hex[:8]}")
    for path in ("/versions/1", "/versions/1/options", "/versions/1/judgements"):
        assert world.call("GET", other, path).status_code == 404
        assert world.call("GET", record, path, token=stranger.token).status_code in (403, 404)
    assert world.call("GET", record, "/versions", token=stranger.token).status_code in (403, 404)


# --- erasure ----------------------------------------------------------------------------------------------------------


def test_erasing_a_person_removes_them_from_every_version(world):
    world.enable("stakeholders")
    base = f"/api/v1/projects/{world.project['id']}/modules/stakeholders"
    type_id = world.ok(world.client.get(f"{base}/stakeholder-types", headers=world.headers))[0]["id"]
    name = "Marguerite Example"
    person = world.ok(world.client.post(f"{base}/stakeholders", json={"name": name, "stakeholder_type_id": type_id}, headers=world.headers))
    ref = {"type": "stakeholder", "id": person["id"]}
    record = world.create()["id"]
    [option] = _add(world, record, [ref])["option_ids"]
    criterion = world.criterion(record, sources=[ref])
    world.ok(world.score(record, {(option, criterion): 4}, evidence=[ref]))
    world.ok(world.move(record, "start"))
    world.ok(world.conclude(record))
    world.ok(world.move(record, "reopen", reason="Once more"))
    # The comparison itself names the person no longer, so only the version does.
    world.ok(world.call("DELETE", record, f"/options/{option}"))
    world.ok(world.call("DELETE", record, f"/criteria/{criterion}"))
    assert name in json.dumps(_whole(world, record))

    assert world.client.delete(f"{base}/stakeholders/{person['id']}", headers=world.headers).status_code == 204
    told = _whole(world, record)
    [shown], [rule] = told["options"]["items"], told["version"]["criteria"]["items"]
    assert shown["label"] == rule["label"] == shown["record"]["unique_code"] == person["unique_code"]
    assert shown["record"]["is_deleted"] and rule["sources"][0]["is_deleted"] and shown["cells"][0]["evidence"][0]["is_deleted"]
    assert float(shown["result"]["total"]) == 4
    with SessionLocal() as db:
        version = db.scalars(select(ComparisonVersion).where(ComparisonVersion.comparison_id == uuid.UUID(record))).one()
        rows = db.scalars(select(ComparisonVersionOption).where(ComparisonVersionOption.version_id == version.id)).all()  # query-order-ok: one row
        held = json.dumps([version.content, *([r.label, r.content] for r in rows)])
        assert version.named_record_ids == [] and all(r.named_record_ids == [] for r in rows)
    assert name not in held and person["id"] not in held
    assert [e.action for e in world.events(record)].count("named_record_deleted") == 1


# --- bundle, copy, template and baseline ------------------------------------------------------------------------------


def _portable(told: dict[str, Any]) -> Any:
    """What a version says, without what differs in every copy."""
    said = _said(told)
    for option in said["options"]["items"]:
        option["cells"] = [{**cell, "evidence": [e["unique_code"] for e in cell["evidence"]]} for cell in option["cells"]]
    for answers in said["answers"].values():
        answers.pop("shares", None)
    said["answers"] = list(said["answers"].values())
    return said


def test_a_project_bundle_restores_every_version_with_its_approval(world):
    record, _ = _concluded(world)
    world.ok(world.move(record, "approve", comment="Agreed."))
    world.ok(world.move(record, "reopen", reason="A new price"))
    world.ok(world.conclude(record))
    before, listed = _portable(_whole(world, record)), _said(world.read(record, "/versions"))
    imported, copy = _restore(world)
    assert not [w for w in imported["warnings"] if "omparison" in w or "version" in w]
    assert _said(world.read(copy, "/versions")) == listed
    after = _portable(_whole(world, copy))
    for told in (before, after):
        told["version"]["summary"] = re.sub("attachment:[0-9a-f-]+", "attachment:", told["version"]["summary"])
    assert after == before
    version = world.read(copy, "/versions/1")
    files = {f["filename"]: f["file_id"] for f in version["files"]}
    assert all(files.values()) and files["plan.png"] in version["summary"]
    [option] = [o for o in world.read(copy, "/versions/1/options")["items"] if o["record"]]
    [requirement] = [o for o in world.read(copy, "/options")["items"] if o["record"]]
    assert option["record"]["record_id"] == requirement["record"]["record_id"]
    world.ok(world.move(copy, "reopen", reason="Work in the copy"))
    assert world.ok(world.conclude(copy))["version_number"] == 3


def test_a_bundle_keeps_evaluators_scores_and_a_deleted_group_in_a_version(world, client):
    person = world.person("first")
    group = create_org_group(client, world.token, world.org["id"], "Panel", users=[person[0]])
    record, options, [cost], _ = world.panel(criteria=1)
    evaluator = world.evaluator(record, group, "org_group")
    world.ok(world.give(record, evaluator, person[1], {(o, cost): 3 for o in options}, rationale="Seen it."))
    world.ok(world.submit(record, evaluator, person[1]))
    world.ok(world.open(record))
    world.ok(world.move(record, "start"))
    world.ok(world.conclude(record))
    world.ok(client.delete(f"/api/v1/orgs/{world.org['id']}/groups/{group}", headers=world.headers))
    _, copy = _restore(world)
    [listed] = world.read(copy, "/versions/1")["evaluators"]
    assert listed["evaluator"]["exists"] is False
    [first, _] = world.read(copy, "/versions/1/options")["items"]
    [value] = first["moderation"][0]["values"]
    assert (float(value["score"]), value["rationale"], value["evaluator_id"]) == (3, "Seen it.", listed["id"])


def _altered(world: Conclusions, change: Any) -> dict[str, Any]:
    """Imports the project's bundle after `change` was applied to its first comparison; `world` then points at the copy."""
    bundle = world.client.get(f"/api/v1/projects/{world.project['id']}/export", headers=world.headers)
    out = io.BytesIO()
    found = []

    def find(value: Any) -> None:
        if isinstance(value, dict):
            if isinstance(value.get("comparisons"), list):
                found.extend(value["comparisons"])
            for item in value.values():
                find(item)

    with zipfile.ZipFile(io.BytesIO(bundle.content)) as packed, zipfile.ZipFile(out, "w") as again:
        for name in packed.namelist():
            data = packed.read(name)
            if name.endswith(".json"):
                parsed = json.loads(data)
                before = len(found)
                find(parsed)
                if len(found) > before:
                    change(found[before])
                    data = json.dumps(parsed).encode()
            again.writestr(name, data)
    assert found
    imported = world.ok(world.client.post(
        "/api/v1/projects/import", data={"organization_id": world.org["id"], "name": f"Altered {uuid.uuid4().hex[:6]}"},
        files={"file": ("bundle.zip", out.getvalue(), "application/zip")}, headers=world.headers,
    ))
    world.project = imported["project"]
    return imported


def test_an_altered_version_is_cleaned_or_left_out_and_never_stops_an_import(world):
    record, _ = _concluded(world)
    world.ok(world.move(record, "reopen", reason="A new price"))
    world.ok(world.conclude(record))

    def change(entry: dict[str, Any]) -> None:
        first, second = entry["versions"]
        second["content"]["criteria"] = {"items": [{"label": 3}]}
        for option in first["options"]:
            option["content"]["option"]["url"] = "javascript:alert(1)"
        first["content"]["summary"] = "s\0" * 60_000
        first["content"]["criteria"]["items"][1]["sources"][0]["record_ref"]["key"] = str(uuid.uuid4())
        first["concluded_by_email"] = None
        entry["versions"] += [{"version_number": 1}, "nonsense", {**first, "version_number": -4}]

    imported = _altered(world, change)
    assert sum("version" in w for w in imported["warnings"]) >= 3
    [copy] = world.ok(world.client.get(world.url(), headers=world.headers))
    [version] = world.read(copy["id"], "/versions")["items"]
    assert version["version_number"] == 1 and version["concluded_by_id"] is None
    told = world.read(copy["id"], "/versions/1")
    assert 0 < len(told["summary"]) <= 50_000 and told["criteria"]["items"][1]["sources"][0]["is_deleted"]
    assert {o["url"] for o in world.read(copy["id"], "/versions/1/options")["items"]} == {None}


def test_a_copy_a_template_and_a_baseline_hold_no_version(world):
    record, _ = _concluded(world)
    world.ok(world.move(record, "approve"))
    world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/records/{TYPE}/rows/{world.get(record)['unique_code']}/copy", json={}, headers=world.headers,
    ))
    copy = world.ok(world.client.get(world.url(), headers=world.headers))[-1]
    assert copy["id"] != record and copy["status"] == "draft" and copy["approved_at"] is None and copy["recommended_options"] == []
    assert world.read(copy["id"], "/versions") == {"total_count": 0, "items": []}
    world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/baselines", json={"label": "Before", "item_types": [TYPE]}, headers=world.headers,
    ))
    with SessionLocal() as db:
        snapshot = db.scalars(select(BaselineItem.snapshot).where(BaselineItem.item_id == uuid.UUID(record))).one()
    assert snapshot is not None and "versions" not in snapshot

    world.ok(world.client.patch(f"/api/v1/projects/{world.project['id']}", json={"is_template": True}, headers=world.headers))
    world.project = world.ok(world.client.post("/api/v1/projects", headers=world.headers, json={
        "organization_id": world.org["id"], "name": f"From template {uuid.uuid4().hex[:6]}", "summary": "",
        "template_project_id": world.project["id"],
    }))
    for made in world.ok(world.client.get(world.url(), headers=world.headers)):
        assert made["status"] == "draft" and made["approved_at"] is None and made["recommended_options"] == []
        assert world.read(made["id"], "/versions")["total_count"] == 0


# --- cost -------------------------------------------------------------------------------------------------------------


def test_a_larger_comparison_and_more_versions_cost_no_more_statements(world):
    def cost(options: int, criteria: int, rounds: int) -> dict[str, int]:
        record = world.create()["id"]
        records = world.records("requirement", options)
        rows = [world.option(record, f"Option {n}", record=r) for n, r in enumerate(records)]
        columns = [world.criterion(record, f"Criterion {n}", sources=[records[0]]) for n in range(criteria)]
        world.ok(world.score(record, {(o, c): 3 for o in rows for c in columns}, evidence=[records[0]]))
        world.ok(world.move(record, "start"))
        found: dict[str, int] = {}
        for n in range(rounds):
            if n:
                world.ok(world.move(record, "reopen", reason="Again"))
            body = {"row_version": world.get(record)["row_version"], "recommended_option_ids": rows}
            with statements() as seen:
                world.ok(world.call("POST", record, "/conclude", body))
            found["conclude"] = len(seen)
        kind = world.decision_type()
        for name, path in (("list", "/versions"), ("one", "/versions/1"), ("options", "/versions/1/options"), ("check", "/conclusion-check")):
            with statements() as seen:
                world.read(record, path)
            found[name] = len(seen)
        with statements() as seen:
            world.ok(world.call("POST", record, "/decision", {"decision_type_id": kind}))
        return {**found, "decision": len(seen)}

    cost(1, 1, 1)
    small, large = cost(2, 2, 2), cost(7, 6, 4)
    assert {k: (v, small[k]) for k, v in large.items() if v > small[k]} == {}
