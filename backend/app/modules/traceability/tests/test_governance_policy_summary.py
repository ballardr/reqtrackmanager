"""Tests for the kind filter and the in-effect scope of the policy file export, and for the readable governance policy
summary report: it states what the file carries, applies the export's rights and tenant checks, neutralises spreadsheet
formulas and reads a flat number of statements however many profiles and rows exist."""

from __future__ import annotations

import csv
import io
import uuid as uuid_lib

import pytest
from sqlalchemy import event

from app.database import SessionLocal, engine
from app.models.audit import AuditEvent
from app.modules.traceability import policy_summary, policy_wording
from app.modules.traceability.tests.test_governance_policy_files import DESCRIPTION_FIELD, Org
from tests.conftest import auth_headers, create_org_user, login

REVIEW = "traceability:review"
APPROVAL = "traceability:approval"
RULES = "traceability:traceability_rules"
SUMMARY = "/reports/governance-policy"


@pytest.fixture
def org(client, admin_token):
    return Org(client, admin_token, f"Policy Summary {uuid_lib.uuid4().hex[:8]}")


def _org_report(org: Org, *, fmt: str = "json", headers=None, org_id: str | None = None, status: int = 200, **params):
    resp = org.client.get(
        f"/api/v1/orgs/{org_id or org.org_id}/modules/traceability{SUMMARY}", params={"format": fmt, **params},
        headers=headers or org.headers,
    )
    assert resp.status_code == status, resp.text
    return resp.json() if fmt == "json" and status == 200 else resp


def _project_report(org: Org, project_id: str, *, fmt: str = "json", headers=None, status: int = 200, **params):
    resp = org.client.get(
        f"/api/v1/projects/{project_id}/modules/traceability{SUMMARY}", params={"format": fmt, **params},
        headers=headers or org.headers,
    )
    assert resp.status_code == status, resp.text
    return resp.json() if fmt == "json" and status == 200 else resp


def _section(report: dict, key: str) -> dict:
    return next(s for s in report["sections"] if s["key"] == key)


def _populate(org: Org, name: str = "Regulated", days: int = 30) -> dict:
    profile = org.profile(name, mode="default")
    org.set_review(profile["id"], days)
    org.set_baseline(profile["id"], fields=[DESCRIPTION_FIELD])
    resp = org.client.put(
        org.url(f"/profiles/{profile['id']}/approval/change_request"), json={"roles": [{"kind": "project", "key": "stakeholder"}]},
        headers=org.headers,
    )
    assert resp.status_code == 200, resp.text
    return profile


# --- export: kinds and scope ---------------------------------------------------------------------------


def test_an_export_limited_to_a_kind_carries_only_that_kind_and_leaves_out_profiles_without_it(org):
    full = _populate(org, "Full")
    empty = org.profile("Empty", mode="default")
    file = org.client.get(org.url(f"/policy-files/export?kind={REVIEW}"), headers=org.headers).json()
    assert [p["name"] for p in file["profiles"]] == ["Full"]
    assert set(file["profiles"][0]["policies"]) == {REVIEW}
    named = org.client.get(
        org.url(f"/policy-files/export?kind={REVIEW}&profile_id={full['id']}&profile_id={empty['id']}"), headers=org.headers,
    ).json()
    assert [p["name"] for p in named["profiles"]] == ["Full", "Empty"]


def test_an_unknown_kind_is_refused_and_so_is_the_in_effect_scope_for_an_organisation(org):
    assert org.client.get(org.url("/policy-files/export?kind=traceability:nothing"), headers=org.headers).status_code == 422
    assert org.client.get(
        f"/api/v1/projects/{org.parent['id']}/modules/traceability/policy-files/export?kind=traceability:required_groups",
        headers=org.headers,
    ).status_code == 422


def test_a_project_export_in_effect_carries_the_profiles_that_apply_and_the_own_policy_it_follows(org):
    enforced = org.profile("Mandated", mode="enforced")
    org.set_review(enforced["id"], 90)
    base = f"/api/v1/projects/{org.child['id']}/modules/traceability"
    parent_base = f"/api/v1/projects/{org.parent['id']}/modules/traceability"
    resp = org.client.put(
        f"{parent_base}/review-policies/requirement", json={"settings": {"interval_days": 40}}, headers=org.headers,
    )
    assert resp.status_code == 200, resp.text
    own = org.client.get(f"{base}/policy-files/export", headers=org.headers).json()
    assert own["source"]["scope"] == "own" and own["profiles"] == []
    in_effect = org.client.get(f"{base}/policy-files/export?scope=in_effect", headers=org.headers).json()
    assert in_effect["source"] == {"level": "project", "project_code": org.child["code"], "scope": "in_effect"}
    assert [p["name"] for p in in_effect["profiles"]] == ["Mandated"]
    assert in_effect["profiles"][0]["owner_project_code"] is None
    assert in_effect["own_policies"][REVIEW][0]["interval_days"] == 40
    assert in_effect["own_policies_owner"] == {REVIEW: org.parent["code"]}
    limited = org.client.get(f"{base}/policy-files/export?scope=in_effect&kind={APPROVAL}", headers=org.headers).json()
    assert limited["profiles"] == [] and limited["own_policies"] == {}


def test_an_in_effect_file_previews_into_another_project_as_its_own_profiles(org):
    enforced = org.profile("Mandated", mode="enforced")
    org.set_review(enforced["id"], 90)
    file = org.client.get(
        f"/api/v1/projects/{org.parent['id']}/modules/traceability/policy-files/export?scope=in_effect", headers=org.headers,
    ).json()
    plan = org.client.post(
        f"/api/v1/projects/{org.other['id']}/modules/traceability/policy-files/preview", json={"file": file}, headers=org.headers,
    )
    assert plan.status_code == 200, plan.text
    assert any(p["state"] == "create" for p in plan.json()["profiles"])


def test_an_export_records_one_event_naming_the_scope_and_kinds_and_no_values(org):
    _populate(org)
    org.client.get(org.url(f"/policy-files/export?kind={REVIEW}"), headers=org.headers)
    with SessionLocal() as db:
        event_row = db.query(AuditEvent).filter(
            AuditEvent.entity_type == "governance_policy_file", AuditEvent.action == "exported",
        ).order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).first()
        assert event_row is not None and event_row.detail is not None
        assert event_row.detail["kinds"] == [REVIEW] and event_row.detail["scope"] == "own"
        assert set(event_row.detail) == {"profiles", "rows", "by_token", "scope", "kinds"} and event_row.detail["rows"] == 1


# --- the summary ---------------------------------------------------------------------------------------


def test_the_summary_words_every_row_of_the_file_for_the_same_profiles(org):
    profile = _populate(org)
    file = org.export()
    report = _org_report(org)
    policy = _section(report, "policy")
    file_rows = sum(len(rows) for p in file["profiles"] for rows in p["policies"].values())
    assert len(policy["rows"]) == file_rows == 3
    by_policy = {row[policy["columns"].index("Policy")]: row for row in policy["rows"]}
    sentence = policy["columns"].index("Requirement or setting")
    assert "review every 30 days" in by_policy["Review policy"][sentence]
    assert "approval by the role Stakeholder" in by_policy["Approval policy"][sentence]
    assert "Checks run before stage baselines" in by_policy["Baseline policy"][sentence]
    assert {row[0] for row in policy["rows"]} == {profile["name"]}
    metrics = {m["label"]: m["value"] for m in report["metrics"]}
    assert metrics == {"Profiles": 1, "Policy rows": 3, "Exemptions": 0}


def test_the_summary_lists_the_reach_mode_and_exemptions(org):
    mandated = org.profile("Mandated", mode="enforced")
    resp = org.client.post(
        org.url(f"/profiles/{mandated['id']}/exemptions"),
        json={"project_id": org.other["id"], "include_children": False, "reason": "Covered elsewhere."}, headers=org.headers,
    )
    assert resp.status_code in (200, 201), resp.text
    report = _org_report(org)
    profile_row = _section(report, "profiles")["rows"][0]
    assert profile_row[:5] == ["Mandated", "Enforced", "Every project", "Organisation", "1"]
    assert _section(report, "exemptions")["rows"] == [["Mandated", org.other["code"], "No", "Covered elsewhere."]]


def test_a_profile_limits_the_summary_and_a_project_run_states_the_policy_in_effect(org):
    _populate(org, "Alpha", 10)
    beta = _populate(org, "Beta", 20)
    only = _org_report(org, profile_id=beta["id"])
    assert {row[0] for row in _section(only, "policy")["rows"]} == {"Beta"}
    project = _project_report(org, org.parent["id"])
    sources = {row[0]: row[3] for row in _section(project, "policy")["rows"]}
    assert sources == {"Alpha": "Organisation", "Beta": "Organisation"}


def test_the_csv_is_the_policy_rows_and_a_cell_that_starts_a_formula_is_neutralised(org):
    org.profile("=SUM(A1)", mode="default")
    profile = org.profiles()["=SUM(A1)"]
    org.set_review(profile["id"], 12)
    resp = _org_report(org, fmt="csv")
    assert resp.status_code == 200
    rows = list(csv.reader(io.StringIO(resp.text)))
    assert rows[0] == policy_summary.POLICY_COLUMNS
    assert rows[1][0] == "'=SUM(A1)"


def test_a_person_without_the_governance_right_and_another_organisation_are_refused(client, admin_token, org):
    email = f"summary_{uuid_lib.uuid4().hex[:8]}@example.com"
    create_org_user(client, org.token, org.org_id, email)
    member = auth_headers(login(client, email, "Password123!"))
    assert _org_report(org, headers=member, status=403).status_code == 403
    foreign = Org(client, admin_token, f"Policy Summary Other {uuid_lib.uuid4().hex[:8]}")
    resp = client.get(
        f"/api/v1/orgs/{org.org_id}/modules/traceability{SUMMARY}", params={"format": "json"}, headers=foreign.headers,
    )
    assert resp.status_code in (403, 404)
    resp = client.get(
        f"/api/v1/projects/{org.parent['id']}/modules/traceability{SUMMARY}", params={"format": "json"}, headers=foreign.headers,
    )
    assert resp.status_code in (403, 404)


def _add_rules(org: Org, profile_id: str, count: int, first: int = 0) -> None:
    for index in range(first, first + count):
        resp = org.client.post(
            org.url(f"/profiles/{profile_id}/rules"),
            json={
                "name": f"Rule {index}", "description": "Links.", "source_type": "requirement", "level": "warning",
                "requires": {
                    "op": "link", "direction": "outgoing", "min": 1, "link_types": {"mode": "untyped"},
                    "targets": [{"artefact_type": "requirement"}],
                },
            },
            headers=org.headers,
        )
        assert resp.status_code == 201, resp.text


def _statements(call) -> int:
    seen = 0

    def count(*_args) -> None:
        nonlocal seen
        seen += 1

    event.listen(engine, "before_cursor_execute", count)
    try:
        call()
    finally:
        event.remove(engine, "before_cursor_execute", count)
    return seen


def test_the_statements_of_a_summary_and_an_export_stay_flat_as_a_profile_gains_rows(org):
    profile = _populate(org, "Growing")
    _add_rules(org, profile["id"], 1)
    runs = {
        "summary": lambda: _org_report(org),
        "export": lambda: org.client.get(org.url("/policy-files/export"), headers=org.headers),
    }
    few = {name: _statements(run) for name, run in runs.items()}
    _add_rules(org, profile["id"], 12, first=1)
    many = {name: _statements(run) for name, run in runs.items()}
    assert all(many[n] <= few[n] + 2 for n in few), (few, many)


def test_each_further_profile_costs_a_fixed_number_of_statements(org):
    _populate(org, "First")
    one = _statements(lambda: org.client.get(org.url("/policy-files/export"), headers=org.headers))
    for index in range(4):
        _populate(org, f"More {index}")
    five = _statements(lambda: org.client.get(org.url("/policy-files/export"), headers=org.headers))
    assert (five - one) / 4 <= 20, (one, five)


# --- wording -------------------------------------------------------------------------------------------


def test_every_policy_kind_of_the_module_words_its_rows_and_claims_its_tables():
    from app.modules import registry

    for module_key, contributor in registry.get_profile_contributors():
        assert contributor.tables, f"{module_key}:{contributor.key} claims no table"
        assert contributor.describe_row is not None, f"{module_key}:{contributor.key} has no wording"


def test_the_wording_states_a_rule_with_its_conditions_and_a_row_of_an_unknown_shape_as_fields():
    rule = {
        "name": "Linked", "source_type": "requirement", "source_subtype": "Business Requirement", "level": "required",
        "enabled": False, "enforce_at": ["manual_approval"], "refuse_link": False,
        "requires": {
            "op": "all", "children": [
                {"op": "link", "direction": "outgoing", "min": 1, "max": None, "link_types": {"mode": "any"},
                 "targets": [{"artefact_type": "requirement", "subtype": "Stakeholder Requirement", "approval": "approved"}]},
                {"op": "not", "child": {"op": "condition", "field": "status", "operator": "in", "value": ["draft", "rejected"]}},
            ],
        },
    }
    text = policy_wording.describe_rule(rule)
    assert "Linked" in text and "Required" in text and "switched off" in text and "enforced at Manual approval" in text
    assert "at least 1 outgoing links to" in text and "Approved" in text and "not Status is one of draft, rejected" in text
    assert policy_wording.describe_fields({"kind": "x", "colour": "blue", "empty": None}) == "Colour: blue"
