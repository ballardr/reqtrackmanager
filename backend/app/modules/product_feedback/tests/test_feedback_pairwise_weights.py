"""Importances of a weighted-sum request model calculated from pairwise judgements: the API on both tiers, refusals,
manual change, hidden criteria, the unchanged score of an existing model, and both bundles. Every test builds its own
organisation."""

from __future__ import annotations

import io
import json
import uuid
import zipfile

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.scoring import ScoringCustomModel
from app.modules.product_feedback.tests._helpers import create_request, setup
from app.modules.product_feedback.tests.test_feedback_custom_scoring import (
    _call,
    _ids,
    _model,
    _org_url,
    _project_url,
    _walk,
)
from app.modules.product_feedback.tests.test_feedback_export_import import _export, _import_project
from tests.conftest import auth_headers

#: Impact over Effort 3, Effort over Confidence 3, Impact over Confidence 5: published weights .637, .258 and .105.
JUDGEMENTS = [
    {"preferred": "impact", "other": "effort", "strength": 3}, {"preferred": "effort", "other": "confidence", "strength": 3},
    {"preferred": "impact", "other": "confidence", "strength": 5},
]
IMPORTANCE = {"impact": 63.7, "effort": 25.8, "confidence": 10.5}


def _axes(**importance: float) -> list[dict]:
    axes: list[dict] = [{"axis_key": key, "role": "sum"} for key in ("impact", "effort", "confidence")]
    axes[1]["lower_is_better"] = True
    return [a | ({"importance": importance[a["axis_key"]]} if importance else {}) for a in axes]


def _payload(**overrides) -> dict:
    return {"label": "Judged", "combination": "weighted_sum", "axes": _axes(), "pairwise_judgements": JUDGEMENTS} | overrides


@pytest.mark.parametrize("tier", ["org", "project"])
def test_the_server_calculates_the_importances_and_returns_the_judgements(client, admin_token, tier):
    org, project, token = setup(client, admin_token, "Pairwise Co")
    url = _org_url(org["id"]) if tier == "org" else _project_url(project["id"])
    model = _model(_call(client, token, "post", url + "/models", json=_payload()).json(), "m_judged")
    assert model["importance"] == IMPORTANCE and sum(IMPORTANCE.values()) == 100
    assert model["pairwise_judgements"] == JUDGEMENTS and model["inverted_axis_keys"] == ["effort"]
    # What a client reads can be sent back unchanged.
    again = _call(client, token, "patch", url + "/models/m_judged", json={
        "axes": _axes(**IMPORTANCE), "pairwise_judgements": JUDGEMENTS}).json()
    assert _model(again, "m_judged") == model


def test_a_judged_model_scores_as_the_same_percentages_entered_directly(client, admin_token):
    org, project, token = setup(client, admin_token, "Pairwise Same Score Co")
    url = _org_url(org["id"], "/models")
    _call(client, token, "post", url, json=_payload(label="Direct", axes=_axes(**IMPORTANCE), pairwise_judgements=None))
    scheme = _call(client, token, "get", _project_url(project["id"])).json()
    assert _model(scheme, "m_direct")["pairwise_judgements"] is None
    request = create_request(client, token, project["id"], levels={
        "impact": _ids(scheme, "impact")["High"], "effort": _ids(scheme, "effort")["Small"],
        "confidence": _ids(scheme, "confidence")["Medium"]})
    before = request["scores"]["m_direct"]
    _call(client, token, "post", url, json=_payload())
    after = _call(
        client, token, "get", f"/api/v1/projects/{project['id']}/modules/product_feedback/requests/{request['id']}").json()["scores"]
    assert after["m_direct"] == before and after["m_judged"]["raw"] == pytest.approx(before["raw"])


@pytest.mark.parametrize("change, message", [
    ({"pairwise_judgements": JUDGEMENTS[:1]}, "Not connected: Confidence."),
    ({"pairwise_judgements": []}, "Not connected: Effort, Confidence."),
    ({"pairwise_judgements": [*JUDGEMENTS, {"preferred": "effort", "other": "impact", "strength": 2}]}, "judged twice"),
    ({"pairwise_judgements": [*JUDGEMENTS, {"preferred": "reach", "other": "impact", "strength": 2}]}, "not compared: reach"),
    ({"axes": _axes(impact=50, effort=25, confidence=25)}, "importance of Impact is calculated"),
    ({"combination": "product", "axes": [{"axis_key": "impact", "role": "multiply"}]}, "Only a weighted sum"),
])
def test_judgements_that_give_no_importances_or_disagree_with_them_are_refused(client, admin_token, change, message):
    org, _, token = setup(client, admin_token, "Pairwise Rules Co")
    resp = _call(client, token, "post", _org_url(org["id"], "/models"), expect=400, json=_payload(**change))
    assert message in resp.json()["detail"]


def test_the_strength_is_a_whole_number_from_one_to_nine(client, admin_token):
    org, _, token = setup(client, admin_token, "Pairwise Strength Co")
    for strength in (0, 10, 2.5):
        judgements = [JUDGEMENTS[0] | {"strength": strength}, *JUDGEMENTS[1:]]
        _call(client, token, "post", _org_url(org["id"], "/models"), expect=422, json=_payload(pairwise_judgements=judgements))


def test_the_servers_ceiling_applies(client, admin_token, monkeypatch):
    org, _, token = setup(client, admin_token, "Pairwise Ceiling Co")
    monkeypatch.setattr(get_settings(), "pairwise_max_items", 2)
    resp = _call(client, token, "post", _org_url(org["id"], "/models"), expect=400, json=_payload())
    assert "at most 2 items" in resp.json()["detail"]


def test_importances_set_directly_discard_the_judgements_and_a_rename_keeps_them(client, admin_token):
    org, _, token = setup(client, admin_token, "Pairwise Manual Co")
    url = _org_url(org["id"], "/models")
    _call(client, token, "post", url, json=_payload())
    renamed = _call(client, token, "patch", url + "/m_judged", json={"label": "Renamed"}).json()
    assert _model(renamed, "m_judged")["pairwise_judgements"] == JUDGEMENTS
    # Judgements alone recalculate the axes the model has, keeping how each is used.
    reversed_ = [{"preferred": j["other"], "other": j["preferred"], "strength": j["strength"]} for j in JUDGEMENTS]
    model = _model(_call(client, token, "patch", url + "/m_judged", json={"pairwise_judgements": reversed_}).json(), "m_judged")
    assert model["importance"] == {"impact": 10.5, "effort": 25.8, "confidence": 63.7} and model["inverted_axis_keys"] == ["effort"]
    direct = _call(client, token, "patch", url + "/m_judged", json={"axes": _axes(impact=50, effort=30, confidence=20)}).json()
    model = _model(direct, "m_judged")
    assert model["pairwise_judgements"] is None and model["importance"] == {"impact": 50, "effort": 30, "confidence": 20}
    with SessionLocal() as db:
        details = [e.detail or {} for e in db.scalars(select(AuditEvent).where(
            AuditEvent.entity_type == "scoring_model", AuditEvent.organization_id == uuid.UUID(org["id"]),
        ).order_by(AuditEvent.created_at, AuditEvent.id))]
    assert [d.get("importance_method") for d in details] == ["pairwise", None, "pairwise", "direct"]
    assert details[0]["judgements"] == 3


def test_judgements_survive_hiding_and_restoring_a_criterion_which_cannot_be_deleted_while_used(client, admin_token):
    org, project, token = setup(client, admin_token, "Pairwise Hidden Co")
    pid = project["id"]
    _call(client, token, "post", _org_url(org["id"], "/axes"), json={
        "label": "Strategic fit", "levels": [{"name": "Low", "weight": 1}, {"name": "High", "weight": 3}]})
    judged = [{"preferred": "c_strategic_fit", "other": "impact", "strength": 4}]
    _call(client, token, "post", _org_url(org["id"], "/models"), json=_payload(
        axes=[{"axis_key": "impact", "role": "sum"}, {"axis_key": "c_strategic_fit", "role": "sum"}], pairwise_judgements=judged))
    _call(client, token, "delete", _org_url(org["id"], "/axes/c_strategic_fit"), expect=409)
    hidden = _call(client, token, "post", _project_url(pid, "/hidden-criteria"), json={"kind": "axis", "key": "c_strategic_fit"}).json()
    assert "m_judged" not in {m["key"] for m in hidden["models"]}
    restored = _call(client, token, "delete", _project_url(pid, "/hidden-criteria?kind=axis&key=c_strategic_fit")).json()
    assert _model(restored, "m_judged")["pairwise_judgements"] == judged
    assert _model(restored, "m_judged")["importance"] == {"impact": 20, "c_strategic_fit": 80}


def _local_judged_model(client, token, url: str) -> None:
    """A model that judges an axis of its own tier against Impact, so an import has a key to translate."""
    _call(client, token, "post", url + "/axes", json={
        "label": "Hardware risk", "levels": [{"name": "Low", "weight": 1}, {"name": "High", "weight": 3}]})
    _call(client, token, "post", url + "/models", json=_payload(
        axes=[{"axis_key": "impact", "role": "sum"}, {"axis_key": "c_hardware_risk", "role": "sum"}],
        pairwise_judgements=[{"preferred": "c_hardware_risk", "other": "impact", "strength": 3}]))


def test_judgements_travel_in_the_project_bundle_under_the_new_keys(client, admin_token):
    org, project, token = setup(client, admin_token, "Pairwise Bundle Co")
    _local_judged_model(client, token, _project_url(project["id"]))
    bundle = _export(client, token, f"/api/v1/projects/{project['id']}/export")
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        definitions = next(v for k, v in _walk(json.loads(archive.read("project.json"))) if k == "scoring_definitions")
    assert definitions["models"][0]["definition"]["pairwise"] == [{"preferred": "c_hardware_risk", "other": "impact", "strength": 3}]

    imported = _import_project(client, token, org["id"], bundle, "Restored Pairwise")
    config = _call(client, token, "get", _project_url(imported["id"])).json()
    axis = next(a["key"] for a in config["axes"] if a["owner_project_id"] == imported["id"])
    model = next(m for m in config["models"] if m["owner_project_id"] == imported["id"])
    assert axis != "c_hardware_risk"
    assert model["pairwise_judgements"] == [{"preferred": axis, "other": "impact", "strength": 3}]
    assert model["importance"] == {"impact": 25, axis: 75}


def test_judgements_travel_in_the_organisation_bundle(client, admin_token):
    org, _, token = setup(client, admin_token, "Pairwise Org Bundle Co")
    _local_judged_model(client, token, _org_url(org["id"]))
    export = _export(client, token, f"/api/v1/orgs/{org['id']}/export")
    imported = client.post(
        "/api/v1/orgs/import", data={"name": "Restored Pairwise Org"},
        files={"file": ("bundle.zip", export, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert imported.status_code == 201, imported.text
    with SessionLocal() as db:
        definition = db.scalar(select(ScoringCustomModel.definition).where(
            ScoringCustomModel.organization_id == uuid.UUID(imported.json()["organization"]["id"]), ScoringCustomModel.key == "m_judged"))
    assert definition is not None
    assert definition["pairwise"] == [{"preferred": "c_hardware_risk", "other": "impact", "strength": 3}]
    assert {a["axis_key"]: a["importance"] for a in definition["axes"]} == {"impact": 25, "c_hardware_risk": 75}
