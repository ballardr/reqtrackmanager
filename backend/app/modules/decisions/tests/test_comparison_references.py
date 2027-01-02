"""
Tests for the records a comparison names: options and criteria made from records of other types, the links that follow them, what
a reader who may not view a record is told, reassessment when a record changes, what remains when one is deleted for good, and
how parts and their records travel in a project bundle, a copy, a template and a baseline.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.relationship import ArtefactLink
from app.models.requirement import BaselineItem
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.modules.context_strategy.tests.test_context_strategy_pain_point_scoring import _entry, _levels
from app.modules.decisions.comparisons.models import ComparisonReference
from app.modules.decisions.tests.comparison_helpers import SCALE, Matrix
from app.modules.decisions.tests.test_comparisons import TYPE
from app.modules.stakeholders.engagements import FINDING_ARTEFACT_TYPE
from tests.conftest import auth_headers, create_project, login

Ref = dict[str, str]


@pytest.fixture
def world(client, admin_token) -> Matrix:
    return Matrix(client, admin_token, f"References {uuid.uuid4().hex[:8]}")


def _links(comparison_id: str) -> dict[tuple[str, str], str]:
    """`{(link type, record id): link id}` of the comparison's outgoing links."""
    with SessionLocal() as db:
        return {
            (name, str(target)): str(link_id) for link_id, target, name in db.execute(
                select(ArtefactLink.id, ArtefactLink.target_id, RequirementLinkTypeDefinition.forward_name)
                .join(RequirementLinkTypeDefinition, RequirementLinkTypeDefinition.id == ArtefactLink.link_type_id)
                .where(ArtefactLink.source_type == TYPE, ArtefactLink.source_id == uuid.UUID(comparison_id))
                .order_by(ArtefactLink.id)
            )
        }


def _options(world: Matrix, record: str, **query: Any) -> list[dict[str, Any]]:
    return world.read(record, "/options", **query)["items"]


def _add(world: Matrix, record: str, refs: list[Ref]) -> dict[str, Any]:
    return world.ok(world.call("POST", record, "/options/from-records", {"records": refs}))


def _requirement_url(world: Matrix, ref: Ref) -> str:
    return f"/api/v1/projects/{world.project['id']}/requirements/{ref['id']}"


def _rename_requirement(world: Matrix, ref: Ref, name: str) -> None:
    now = world.ok(world.client.get(_requirement_url(world, ref), headers=world.headers))
    version = now.get("current_version") or now
    world.ok(world.client.put(_requirement_url(world, ref), headers=world.headers, json={
        "name": name, "component_id": version["component_id"], "category_id": version["category_id"], "owner": version["owner"],
    }))


# --- records as options -----------------------------------------------------------------------------------------------


def test_records_of_several_types_are_added_in_bulk_and_keep_their_own_ratings(world):
    world.enable("context_strategy", "stakeholders", "product_feedback")
    pain_points = f"/api/v1/projects/{world.project['id']}/modules/context_strategy/pain-points"
    type_id = world.ok(world.client.get(f"{pain_points[:-len('pain-points')]}pain-point-types", headers=world.headers))[0]["id"]
    levels = _levels(world.client, world.token, world.project["id"])
    scored = world.ok(world.client.post(pain_points, headers=world.headers, json={
        "title": "Slow search", "pain_point_type_id": type_id, "scores": [_entry(levels, severity="Blocker", frequency="Rare", confidence="High")],
    }))
    pain: Ref = {"type": "pain_point", "id": scored["id"]}
    others = [r for t in (FINDING_ARTEFACT_TYPE, "enhancement_request", "requirement") for r in world.records(t)]
    before = world.ok(world.client.get(f"{pain_points}/{scored['id']}", headers=world.headers))

    record = world.create()["id"]
    added = _add(world, record, [pain, *others, pain])
    assert len(added["option_ids"]) == 4 and added["already_present"] == 0 and added["notices"] == []
    assert _add(world, record, [pain])["already_present"] == 1
    options = _options(world, record)
    assert options[0]["label"] == f"{scored['unique_code']} Slow search" and options[0]["description"] is None
    assert [o["record"]["record_type"] for o in options] == ["pain_point", *(r["type"] for r in others)]
    assert all(o["record"]["is_readable"] and o["record"]["is_linked"] for o in options)
    assert {name for name, _ in _links(record)} == {"Evaluates"}

    fit = world.criterion(record, "Fit")
    world.ok(world.score(record, {(o["id"], fit): n + 1 for n, o in enumerate(options)}))
    rated = _options(world, record)[0]
    assert rated["record_rating"] and float(rated["result"]["total"]) == 1
    after = world.ok(world.client.get(f"{pain_points}/{scored['id']}", headers=world.headers))
    assert after == before


def test_external_and_record_options_mix_with_every_optional_module_off(world):
    record = world.create()["id"]
    world.option(record, "Buy a product", supplier="Acme")
    fit = world.criterion(record, "Fit")
    alone = _options(world, record)
    assert [o["record"] for o in alone] == [None]
    [requirement] = world.records("requirement")
    _add(world, record, [requirement])
    first, second = _options(world, record)
    world.ok(world.score(record, {(first["id"], fit): 5, (second["id"], fit): 2}))
    assert [r[2] for r in world.results(record).values()] == [1, 2]


def test_a_module_switched_off_hides_the_record_and_the_comparison_still_works(world):
    world.enable("context_strategy")
    record = world.create()["id"]
    _add(world, record, world.records("pain_point"))
    fit = world.criterion(record, "Fit")
    [option] = _options(world, record)
    world.ok(world.client.put(
        f"/api/v1/orgs/{world.org['id']}/modules/context_strategy", json={"enabled": False}, headers=world.headers,
    ))
    world.ok(world.score(record, {(option["id"], fit): 3}))
    [option] = _options(world, record)
    assert option["record"]["is_readable"] is False and option["record"]["record_type"] is None and option["result"]["rank"] == 1


def test_one_record_may_be_an_option_and_the_source_of_a_criterion(world):
    [requirement] = world.records("requirement")
    record = world.create()["id"]
    _add(world, record, [requirement])
    criterion = world.criterion(record, sources=[requirement])
    [shown] = world.read(record, "/criteria")["items"]
    assert shown["id"] == criterion and shown["criterion_type"] == "scale" and shown["sources"][0]["in_both_roles"] is True
    assert _options(world, record)[0]["record"]["in_both_roles"] is True
    assert {name for name, _ in _links(record)} == {"Evaluates", "Uses as a criterion"}


def test_a_criterion_from_an_approved_requirement_is_mandatory_unless_said_otherwise(world):
    draft, approved = world.records("requirement", 2)
    world.ok(world.client.post(f"{_requirement_url(world, approved)}/approve", headers=world.headers))
    record = world.create()["id"]
    for source, kind in ((draft, None), (approved, None), (approved, "scale")):
        world.criterion(record, sources=[source], **({"criterion_type": kind} if kind else {}))
    assert [(c["criterion_type"], c["is_mandatory"], c["is_weighted"]) for c in world.read(record, "/criteria")["items"]] == [
        ("scale", False, True), ("pass_fail", True, False), ("scale", False, True),
    ]


# --- links ------------------------------------------------------------------------------------------------------------


def test_a_link_follows_its_references_and_is_kept_while_one_remains(world):
    [requirement] = world.records("requirement")
    record = world.create()["id"]
    first = world.criterion(record, "First", sources=[requirement])
    second = world.criterion(record, "Second", sources=[requirement])
    key = ("Uses as a criterion", requirement["id"])
    [link] = _links(record).values()
    world.ok(world.call("DELETE", record, f"/criteria/{first}"))
    assert _links(record) == {key: link}
    world.ok(world.call("PUT", record, f"/criteria/{second}", {"label": "Second", **SCALE, "sources": []}))
    assert _links(record) == {}


def test_a_link_a_person_made_is_never_removed(world):
    [requirement] = world.records("requirement")
    record = world.create()["id"]
    types = world.ok(world.client.get(f"/api/v1/orgs/{world.org['id']}/link-types", headers=world.headers))
    evaluates = next(t["id"] for t in types if t["forward_name"] == "Evaluates")
    world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/artefacts/{TYPE}/{record}/links", headers=world.headers,
        json={"link_type_id": evaluates, "other_type": "requirement", "other_id": requirement["id"], "direction": "outgoing"},
    ))
    [link] = _links(record).values()
    [option] = _add(world, record, [requirement])["option_ids"]
    world.ok(world.call("DELETE", record, f"/options/{option}"))
    assert list(_links(record).values()) == [link]


def test_a_required_change_request_leaves_the_record_named_without_a_link(world):
    [requirement] = world.records("requirement")
    world.ok(world.client.post(f"{_requirement_url(world, requirement)}/approve", headers=world.headers))
    world.ok(world.client.patch(
        f"/api/v1/projects/{world.project['id']}", json={"require_change_request_for_approved_links": True}, headers=world.headers,
    ))
    record = world.create()["id"]
    added = _add(world, record, [requirement])
    assert len(added["notices"]) == 1 and "without a link" in added["notices"][0]
    assert _links(record) == {}
    assert _options(world, record)[0]["record"]["is_linked"] is False


# --- who may see ------------------------------------------------------------------------------------------------------


def test_a_record_the_reader_may_not_view_is_only_counted(world, client):
    [theirs] = world.records("requirement")
    child = create_project(client, world.token, world.org["id"], f"Child {uuid.uuid4().hex[:6]}", parent_project_id=world.project["id"])
    world.project = child
    record = world.create()["id"]
    option = _add(world, record, [theirs])["option_ids"][0]
    criterion = world.criterion(record, "Rule", sources=[theirs])
    world.ok(world.call("PUT", record, "/scores", {"scores": [
        {"option_id": option, "criterion_id": criterion, "score": 3, "evidence": [theirs]},
    ]}))
    seen = _options(world, record)[0]
    assert seen["record"]["project_id"] != child["id"] and seen["cells"][0]["evidence"][0]["is_readable"]

    _, token = world.person("child-lead", "comparison_lead")
    [option_out] = world.read(record, "/options", token=token)["items"]
    [criterion_out] = world.read(record, "/criteria", token=token)["items"]
    assert {k: v for k, v in option_out["record"].items() if v not in (None, False)} == {}
    assert criterion_out["sources"] == [] and criterion_out["hidden_sources"] == 1
    assert option_out["cells"][0]["evidence"] == [] and option_out["cells"][0]["hidden_evidence"] == 1
    assert option_out["record_rating"] is None
    # It cannot be named again by that person, is indistinguishable from a missing one, and survives their edits.
    for ref in (theirs, {"type": "requirement", "id": str(uuid.uuid4())}):
        refused = world.call("POST", record, "/options", {"label": "x", "record": ref}, token=token)
        assert refused.status_code == 404 and refused.json()["detail"] == "A record named here was not found."
    world.ok(world.call("PUT", record, f"/criteria/{criterion}", {"label": "Rule", **SCALE, "sources": []}, token=token))
    assert world.read(record, "/criteria")["items"][0]["sources"][0]["record_id"] == theirs["id"]


def test_a_record_of_another_organisation_or_an_unrelated_project_cannot_be_named(world, client, admin_token):
    other = Matrix(client, admin_token, f"Foreign {uuid.uuid4().hex[:8]}")
    record = world.create()["id"]
    unrelated = create_project(client, world.token, world.org["id"], f"Unrelated {uuid.uuid4().hex[:6]}")
    for ref in (other.records("requirement")[0], world.records("requirement", project_id=unrelated["id"])[0],
                {"type": "no_such_type", "id": str(uuid.uuid4())}):
        assert world.call("POST", record, "/options/from-records", {"records": [ref]}).status_code == 404
    assert world.call("POST", record, "/options/from-records", {"records": [{"type": TYPE, "id": record}]}).status_code == 400
    assert _options(world, record) == []


# --- reassessment -----------------------------------------------------------------------------------------------------


def _marks(world: Matrix, record: str) -> list[bool]:
    """Whether each cell carries the mark, option by option."""
    return [c["needs_reassessment_since"] is not None for o in _options(world, record) for c in o["cells"]]


def test_a_changed_record_marks_the_scores_that_rest_on_it_until_they_are_confirmed(world):
    as_option, as_source, as_evidence = world.records("requirement", 3)
    record = world.create()["id"]
    [a] = _add(world, record, [as_option])["option_ids"]
    b = world.option(record, "Buy")
    rule, cost = world.criterion(record, "Rule", kind="weighted", sources=[as_source]), world.criterion(record, "Cost")
    world.ok(world.score(record, {(a, rule): 1, (a, cost): 2, (b, rule): 3, (b, cost): 4}))
    world.ok(world.call("PUT", record, "/scores", {"scores": [{"option_id": b, "criterion_id": cost, "evidence": [as_evidence]}]}))
    assert _marks(world, record) == [False] * 4

    _rename_requirement(world, as_option, "Changed option")
    assert _marks(world, record) == [True, True, False, False]
    _rename_requirement(world, as_source, "Changed source")
    assert _marks(world, record) == [True, True, True, False]
    _rename_requirement(world, as_evidence, "Changed evidence")
    assert world.ranking(record)["needs_reassessment"] == 4

    world.ok(world.score(record, {(a, rule): 1}))
    version = world.get(record)["row_version"]
    confirmed = world.ok(world.call("POST", record, "/scores/confirm", {"cells": [{"option_id": a, "criterion_id": cost}]}))
    assert confirmed["confirmed"] == 1 and confirmed["row_version"] == version
    assert _marks(world, record) == [False, False, True, True]
    assert "needs_reassessment" in {e.action for e in world.events(record)}


def test_a_concluded_comparison_is_marked_and_confirmed_too(world):
    world.enable("context_strategy")
    [pain] = world.records("pain_point")
    record = world.create()["id"]
    [a] = _add(world, record, [pain])["option_ids"]
    b = world.option(record, "Buy")
    look = world.criterion(record, "Look", score_method="pairwise")
    world.ok(world.judge(record, f"/criteria/{look}/judgements", (a, b, 2)))
    for action in ("start", "conclude"):
        world.ok(world.move(record, action))
    url = f"/api/v1/projects/{world.project['id']}/modules/context_strategy/pain-points/{pain['id']}"
    now = world.ok(world.client.get(url, headers=world.headers))
    world.ok(world.client.put(url, headers=world.headers, json={**now, "title": "Said differently"}))
    assert world.ranking(record)["needs_reassessment"] == 1 and _marks(world, record) == [True, True]
    assert world.ok(world.call("POST", record, "/scores/confirm", {}))["confirmed"] == 1
    assert world.ranking(record)["needs_reassessment"] == 0 and world.get(record)["status"] == "concluded"


# --- a record deleted for good ----------------------------------------------------------------------------------------


def test_erasing_a_person_leaves_their_code_and_nothing_else(world):
    world.enable("stakeholders")
    base = f"/api/v1/projects/{world.project['id']}/modules/stakeholders"
    type_id = world.ok(world.client.get(f"{base}/stakeholder-types", headers=world.headers))[0]["id"]
    name = "Marguerite Example"
    person = world.ok(world.client.post(f"{base}/stakeholders", json={"name": name, "stakeholder_type_id": type_id}, headers=world.headers))
    ref: Ref = {"type": "stakeholder", "id": person["id"]}
    record = world.create()["id"]
    [option] = _add(world, record, [ref])["option_ids"]
    criterion = world.criterion(record, sources=[ref])
    world.ok(world.score(record, {(option, criterion): 4}))
    assert name in _options(world, record)[0]["label"]

    assert world.client.delete(f"{base}/stakeholders/{person['id']}", headers=world.headers).status_code == 204
    code = person["unique_code"]
    [shown] = _options(world, record)
    [rule] = world.read(record, "/criteria")["items"]
    assert (shown["label"], rule["label"]) == (code, code)
    assert shown["record"]["is_deleted"] and shown["record"]["unique_code"] == code and shown["record"]["title"] is None
    assert shown["result"]["rank"] == 1
    assert name not in str([e.detail for e in world.events(record)])
    with SessionLocal() as db:
        assert name not in str(list(db.scalars(select(ComparisonReference.label).order_by(ComparisonReference.id))))


def test_every_way_of_deleting_a_record_for_good_tells_the_comparison(world):
    world.enable("stakeholders", "workflow_capture")
    api = f"/api/v1/projects/{world.project['id']}/modules"
    alone, with_engagement = world.records(FINDING_ARTEFACT_TYPE, 2)
    engagement = world.ok(world.client.get(f"{api}/stakeholders/findings/{with_engagement['id']}", headers=world.headers))["engagement_id"]
    [step] = world.records("workflow_step")
    workflow = world.ok(world.client.get(f"{api}/workflow_capture/steps/{step['id']}", headers=world.headers))["workflow_id"]
    record = world.create()["id"]
    named = [alone, with_engagement, {"type": "engagement", "id": engagement}, step, {"type": "workflow", "id": workflow}]
    _add(world, record, named)

    def deleted() -> list[bool]:
        return [o["record"]["is_deleted"] for o in _options(world, record)]

    assert deleted() == [False] * 5
    world.ok(world.client.delete(f"{api}/stakeholders/findings/{alone['id']}", headers=world.headers))
    assert deleted() == [True, False, False, False, False]
    world.ok(world.client.delete(f"{api}/stakeholders/engagements/{engagement}", headers=world.headers))
    assert deleted() == [True, True, True, False, False]
    world.ok(world.client.delete(f"{api}/workflow_capture/workflows/{workflow}", params={"delete_links": True}, headers=world.headers))
    assert deleted() == [True] * 5
    assert all(" " not in o["label"] for o in _options(world, record))


def test_only_codes_of_the_projects_own_records_are_listed_for_the_code_rule(world, client):
    world.enable("stakeholders")
    child = create_project(client, world.token, world.org["id"], f"Child {uuid.uuid4().hex[:6]}", parent_project_id=world.project["id"])
    [own, source] = world.records("requirement", 2)
    [elsewhere] = world.records("requirement", project_id=child["id"])
    record = world.create()["id"]
    assert world.get(record)["record_codes"] == []
    [first, other] = _add(world, record, [own, elsewhere])["option_ids"]
    world.option(record, "ISO-9001 certified broker")
    world.criterion(record, sources=[source])
    code, source_code = (world.ok(client.get(_requirement_url(world, r), headers=world.headers))["unique_code"] for r in (own, source))
    labels = {o["id"]: o["label"] for o in _options(world, record)}
    assert labels[first].startswith(f"{code} ") and labels[other].startswith(f"{child['code']}-")
    assert world.get(record)["record_codes"] == sorted([code, source_code])

    # A list names only the recommended options.
    [listed] = world.ok(client.get(world.url(), headers=world.headers))
    assert listed["record_codes"] == []

    # The code of a person who was erased is still one of the project's own.
    [person] = world.records("stakeholder")
    [option] = _add(world, record, [person])["option_ids"]
    erased = f"/api/v1/projects/{world.project['id']}/modules/stakeholders/stakeholders/{person['id']}"
    assert client.delete(erased, headers=world.headers).status_code == 204
    left = {o["id"]: o["label"] for o in _options(world, record)}[option]
    assert " " not in left and left in world.get(record)["record_codes"]


def test_an_import_gives_the_names_the_codes_their_records_have_there(world, client):
    world.enable("stakeholders")
    [gone, first, second] = world.records(FINDING_ARTEFACT_TYPE, 3)
    record = world.create()["id"]
    [option] = _add(world, record, [second])["option_ids"]
    world.criterion(record, sources=[first, second])
    typed = world.option(record, "ISO-9001 certified broker")
    before = {o["id"]: o["label"] for o in _options(world, record)}
    findings = f"/api/v1/projects/{world.project['id']}/modules/stakeholders/findings"
    world.ok(client.delete(f"{findings}/{gone['id']}", headers=world.headers))
    bundle = client.get(f"/api/v1/projects/{world.project['id']}/export", headers=world.headers)
    world.project = _import(world, bundle.content)["project"]
    [copy] = world.ok(client.get(world.url(), headers=world.headers))
    options = {o["label"].partition(" ")[2]: o for o in _options(world, copy["id"])}
    renewed = options[before[option].partition(" ")[2]]
    assert renewed["label"].split(" ")[0] == renewed["record"]["unique_code"]
    assert before[typed] in {o["label"] for o in options.values()}
    [criterion] = world.read(copy["id"], "/criteria")["items"]
    assert criterion["label"].split(" ")[0] in {s["unique_code"] for s in criterion["sources"]}
    assert criterion["label"].endswith(criterion["sources"][0]["title"])
    assert world.get(copy["id"])["record_codes"] == sorted(s["unique_code"] for s in criterion["sources"])
    assert renewed["record"]["unique_code"] != before[option].split(" ")[0], "the import numbered the records as they were"


# --- bundle, copy, template and baseline ------------------------------------------------------------------------------


def _full(world: Matrix) -> tuple[str, Ref]:
    """A comparison with every kind of part: `(id, the record it names)`."""
    [requirement] = world.records("requirement")
    record = world.create()["id"]
    [a] = _add(world, record, [requirement])["option_ids"]
    b = world.option(record, "Buy", description="A **product**.", supplier="Acme", external_reference="Q-1", url="https://example.com/q")
    look = world.criterion(record, "Look", score_method="pairwise", lowest_meaning="Poor", highest_meaning="Good")
    cost = world.criterion(record, "Cost", description="Over *five* years.", sources=[requirement])
    rule = world.criterion(record, "Certified", criterion_type="pass_fail")
    remarks = world.criterion(record, "Remarks", criterion_type="text", is_mandatory=True)
    price = world.criterion(
        record, "Price", criterion_type="number", unit="EUR per year", is_weighted=True, scale_min=0, scale_max=100,
        number_scoring={"method": "ranges", "ranges": [{"up_to": 0, "score": 100}, {"up_to": 2000, "score": 62.5}, {"score": 0}]},
    )
    local = world.criterion(record, "Local", criterion_type="pass_fail", is_mandatory=False, is_weighted=True)
    world.ok(world.scoring(record, weighting_method="pairwise", scale_max=10))
    world.ok(world.change(record, cost, is_mandatory=True, minimum_score=7))
    world.ok(world.change(record, local, pass_score=8, fail_score=2.5))
    world.ok(world.judge(record, "/weight-judgements", (cost, local, 3), (look, local, 2), (cost, price, 4)))
    world.ok(world.judge(record, "/weight-judgements", (cost, look, 3)))
    world.ok(world.judge(record, f"/criteria/{look}/judgements", (a, b, 2)))
    world.ok(world.score(record, {(a, cost): 7.5, (b, cost): 9, (a, rule): "pass", (b, rule): "fail", (a, local): "pass", (b, local): "fail"}))
    world.ok(world.score(record, {
        (a, remarks): {"text_value": "Ready in **May**."}, (b, remarks): {"text_value": "Unknown."}, (a, price): {"number_value": 1250.5},
        (b, price): {"number_value": -3},
    }))
    world.ok(world.call("PUT", record, "/scores", {"scores": [
        {"option_id": a, "criterion_id": cost, "rationale": "Quoted.", "evidence": [requirement]},
    ]}))
    file = {"file": ("quote.txt", b"quote", "text/plain")}
    world.ok(world.client.post(world.url(f"/{record}/options/{b}/files"), files=file, headers=world.headers))
    world.ok(world.client.post(world.url(f"/{record}/files"), files={"file": ("whole.txt", b"w", "text/plain")}, headers=world.headers))
    _rename_requirement(world, requirement, "Changed")
    return record, requirement


def _said(value: Any) -> Any:
    """What the parts say, without the identifiers and instants that differ in every copy."""
    if isinstance(value, list):
        return [_said(v) for v in value]
    if isinstance(value, dict):
        return {k: _said(v) for k, v in value.items() if k not in ("id", "row_version") and not k.endswith(("_id", "_ids", "_at"))
                and k not in ("needs_reassessment_since", "project_code")}
    return value


def _parts(world: Matrix, record: str) -> list[Any]:
    look = next(c["id"] for c in world.read(record, "/criteria")["items"] if c["label"] == "Look")
    judged = [world.read(record, p) for p in ("/weight-judgements", f"/criteria/{look}/judgements")]
    return [
        _said(world.read(record, "/options")), _said(world.read(record, "/criteria")), world.read(record, "/scores")["values"],
        world.results(record), [[j["strength"] for j in p["judgements"]] + [p["consistency_ratio"]] for p in judged],
        _marks(world, record),
    ]


def _import(world: Matrix, content: bytes) -> dict[str, Any]:
    return world.ok(world.client.post(
        "/api/v1/projects/import", data={"organization_id": world.org["id"], "name": f"Restored {uuid.uuid4().hex[:6]}"},
        files={"file": ("bundle.zip", content, "application/zip")}, headers=world.headers,
    ))


def test_a_project_bundle_restores_every_part_with_its_records_links_and_files(world):
    record, _ = _full(world)
    before, links = _parts(world, record), {name for name, _ in _links(record)}
    bundle = world.client.get(f"/api/v1/projects/{world.project['id']}/export", headers=world.headers)
    assert bundle.status_code == 200
    imported = _import(world, bundle.content)
    assert not [w for w in imported["warnings"] if "omparison" in w]

    world.project = imported["project"]
    [copy] = world.ok(world.client.get(world.url(), headers=world.headers))
    after = _parts(world, copy["id"])
    assert after == before
    option = _options(world, copy["id"])[1]
    files = world.ok(world.client.get(world.url(f"/{copy['id']}/options/{option['id']}/files"), headers=world.headers))
    assert [f["filename"] for f in files] == ["quote.txt"]
    whole = world.ok(world.client.get(world.url(f"/{copy['id']}/files"), headers=world.headers))
    assert [f["filename"] for f in whole] == ["whole.txt"]
    assert {name for name, _ in _links(copy["id"])} == links
    # The link still belongs to its reference, so it goes with it.
    world.ok(world.call("DELETE", copy["id"], f"/options/{_options(world, copy['id'])[0]['id']}"))
    assert {name for name, _ in _links(copy["id"])} == {"Uses as a criterion"}


def test_an_import_over_the_ceiling_is_refused(world, monkeypatch):
    from app.config import get_settings

    record = world.create()["id"]
    for name in ("A", "B"):
        world.option(record, name)
    bundle = world.client.get(f"/api/v1/projects/{world.project['id']}/export", headers=world.headers)
    monkeypatch.setattr(get_settings(), "assessment_max_items", 1)
    resp = world.client.post(
        "/api/v1/projects/import", data={"organization_id": world.org["id"], "name": f"Refused {uuid.uuid4().hex[:6]}"},
        files={"file": ("bundle.zip", bundle.content, "application/zip")}, headers=world.headers,
    )
    assert resp.status_code == 422 and "at most 1 options" in resp.text


def test_a_copy_takes_options_criteria_and_records_and_no_scores(world):
    record, requirement = _full(world)
    world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/records/{TYPE}/rows/{world.get(record)['unique_code']}/copy", json={}, headers=world.headers,
    ))
    copy = world.ok(world.client.get(world.url(), headers=world.headers))[-1]
    assert copy["id"] != record and copy["scale_max"] == 10 and copy["weighting_method"] == "direct"
    first, second = _options(world, copy["id"])
    assert (second["label"], second["supplier"], second["url"], second["file_count"]) == ("Buy", "Acme", "https://example.com/q", 0)
    assert first["record"]["record_id"] == requirement["id"]
    assert all(c["score"] is None and c["result"] is None and not c["evidence"] for o in (first, second) for c in o["cells"])
    assert world.shares(copy["id"]) == world.shares(record)
    assert set(_links(copy["id"])) == set(_links(record))
    assert world.ranking(copy["id"])["needs_reassessment"] == 0


def test_a_template_gives_fresh_parts_without_its_history(world):
    record, _ = _full(world)
    comments = f"/artefacts/{TYPE}/{{}}/comments"
    world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}{comments.format(record)}", json={"body": "Review note"}, headers=world.headers,
    ))
    world.ok(world.client.patch(f"/api/v1/projects/{world.project['id']}", json={"is_template": True}, headers=world.headers))
    made = world.ok(world.client.post("/api/v1/projects", headers=world.headers, json={
        "organization_id": world.org["id"], "name": f"From template {uuid.uuid4().hex[:6]}", "summary": "",
        "template_project_id": world.project["id"],
    }))
    values = world.read(record, "/scores")["values"]
    world.project = made
    [copy] = world.ok(world.client.get(world.url(), headers=world.headers))
    assert copy["status"] == "draft" and world.read(copy["id"], "/scores")["values"] == values
    assert not any(_marks(world, copy["id"]))
    url = f"/api/v1/projects/{made['id']}{comments.format(copy['id'])}"
    assert world.ok(world.client.get(url, headers=world.headers))["comments"] == []
    look, cost, rule, *_ = (c["id"] for c in world.read(copy["id"], "/criteria")["items"])
    cells = {c["criterion_id"]: c["basis"] for c in _options(world, copy["id"])[0]["cells"]}
    assert cells[cost] == cells[rule] == "entered"


def test_a_baseline_holds_the_parts_and_no_person_or_foreign_record(world):
    record, requirement = _full(world)
    world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/baselines", json={"label": "Before", "item_types": [TYPE]}, headers=world.headers,
    ))
    with SessionLocal() as db:
        item = db.scalars(select(BaselineItem).where(BaselineItem.item_id == uuid.UUID(record))).one()
        assert item.snapshot is not None
        content = item.snapshot
    assert content["unique_code"] == world.get(record)["unique_code"]
    assert len(content["options"]) == 2 and len(content["criteria"]) == 6 and len(content["scores"]) == 10
    assert content["options"][0]["record"].keys() == {"type", "code"}
    assert content["options"][0]["label"] == content["options"][0]["record"]["code"]
    assert "@" not in str(content) and requirement["id"] not in str(content) and "Probe requirement" not in str(content)


def test_an_outsider_reads_nothing_of_a_comparison_through_its_records(world, client):
    """The record's own page shows the comparison through its links only to a person who may view comparisons."""
    record, _ = _full(world)
    other = create_project(client, world.token, world.org["id"], f"Other {uuid.uuid4().hex[:6]}")
    email = f"outside-{uuid.uuid4().hex[:8]}@example.com"
    world.member(email, project_id=other["id"])
    headers = auth_headers(login(client, email, "Password123!"))
    for path in ("/options", "/criteria", "/scores", "/ranking"):
        assert client.get(world.url(f"/{record}{path}"), headers=headers).status_code in (403, 404)
