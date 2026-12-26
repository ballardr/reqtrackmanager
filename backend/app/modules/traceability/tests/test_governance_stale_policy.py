"""Tests for the stale record thresholds of governance profiles (`modules.traceability.lifecycle_policy.set_stale`, the routes
under `/profiles/{id}/lifecycle-stale`): who sets them, what they validate, how a profile's value merges with the
organisation's and a project's (the shortest wins, so no source lengthens a profile's), how several profiles merge, the counts
beside a profile and the organisation and project bundle round trips."""

from __future__ import annotations

import io
import json
import uuid as uuid_lib
import zipfile
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.database import SessionLocal
from app.models.stale_policy import OrganizationStalePolicy
from app.modules.traceability import lifecycle_policy
from app.modules.traceability.models import GovernanceStalePolicy
from app.modules.traceability.tests.test_governance_profiles import _create, _setup
from app.services import record_staleness
from tests.conftest import auth_headers, create_component_and_category, create_project

BASE = "/api/v1/orgs/{org}/modules/traceability/profiles/{profile}"
REQUIREMENT = "requirement"


def _set(client, token, org_id, profile_id, artefact_type=REQUIREMENT, remind=10, abandon=None, comment=False, status=200):
    resp = client.post(
        BASE.format(org=org_id, profile=profile_id) + "/lifecycle-stale", headers=auth_headers(token),
        json={"artefact_type": artefact_type, "remind_after_days": remind, "abandon_after_days": abandon, "post_comment": comment},
    )
    assert resp.status_code == status, resp.text
    return resp.json()


def _effective(client, token, project_id, artefact_type=REQUIREMENT) -> dict:
    resp = client.get(f"/api/v1/projects/{project_id}/stale-policy", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return next(row for row in resp.json()["effective"] if row["artefact_type"] == artefact_type)


def test_a_profile_sets_thresholds_that_reach_the_projects_it_applies_to(client, admin_token):
    org, token = _setup(client, admin_token, "Stale Profile Reach Org")
    project = create_project(client, token, org["id"], "Bound")
    profile = _create(client, token, org["id"], "Regulated")
    shown = _set(client, token, org["id"], profile["id"], remind=14, abandon=45, comment=True)
    assert [(r["artefact_type"], r["remind_after_days"], r["abandon_after_days"]) for r in shown["stale"]] == [(REQUIREMENT, 14, 45)]
    assert any(t["artefact_type"] == "*" for t in shown["stale_types"])

    effective = _effective(client, token, project["id"])
    assert (effective["remind_after_days"], effective["abandon_after_days"], effective["post_comment"]) == (14, 45, True)
    assert effective["remind_source"] == "profile" and effective["profile_names"] == ["Regulated"]


def test_a_project_and_the_organisation_can_only_shorten_what_a_profile_sets(client, admin_token):
    org, token = _setup(client, admin_token, "Stale Profile Shortest Org")
    project = create_project(client, token, org["id"], "Shortened")
    profile = _create(client, token, org["id"], "Regulated")
    _set(client, token, org["id"], profile["id"], remind=14, abandon=45)
    longer = client.post(
        f"/api/v1/projects/{project['id']}/stale-policy", headers=auth_headers(token),
        json={"artefact_type": REQUIREMENT, "remind_after_days": 60, "abandon_after_days": 90},
    )
    assert longer.status_code == 200, longer.text
    assert _effective(client, token, project["id"])["remind_after_days"] == 14
    shorter = client.post(
        f"/api/v1/projects/{project['id']}/stale-policy", headers=auth_headers(token),
        json={"artefact_type": REQUIREMENT, "remind_after_days": 3, "abandon_after_days": 20},
    )
    assert shorter.status_code == 200, shorter.text
    effective = _effective(client, token, project["id"])
    assert (effective["remind_after_days"], effective["abandon_after_days"]) == (3, 20)
    assert effective["remind_source"] == "project" and effective["abandon_source"] == "project"


def test_a_read_says_which_types_have_thresholds_of_their_own(client, admin_token):
    org, token = _setup(client, admin_token, "Stale Profile Specific Org")
    project = create_project(client, token, org["id"], "Specific")
    profile = _create(client, token, org["id"], "General")
    _set(client, token, org["id"], profile["id"], artefact_type="*", remind=21)
    general = _effective(client, token, project["id"], artefact_type="*")
    assert (general["remind_after_days"], general["specific"], general["label"]) == (21, True, "All record types")
    followed = _effective(client, token, project["id"])
    assert (followed["remind_after_days"], followed["specific"]) == (21, False)
    _set(client, token, org["id"], profile["id"], remind=7)
    assert _effective(client, token, project["id"])["specific"] is True


def test_several_profiles_merge_to_the_shortest_and_any_may_ask_for_the_comment(client, admin_token):
    org, token = _setup(client, admin_token, "Stale Profile Merge Org")
    project = create_project(client, token, org["id"], "Merged")
    first, second = _create(client, token, org["id"], "A first"), _create(client, token, org["id"], "B second")
    _set(client, token, org["id"], first["id"], remind=20, abandon=60)
    _set(client, token, org["id"], second["id"], remind=30, abandon=40, comment=True)
    effective = _effective(client, token, project["id"])
    assert (effective["remind_after_days"], effective["abandon_after_days"]) == (20, 40)
    assert effective["post_comment"] is True and sorted(effective["profile_names"]) == ["A first", "B second"]


def test_a_profile_row_is_validated_like_any_other(client, admin_token):
    org, token = _setup(client, admin_token, "Stale Profile Invalid Org")
    profile = _create(client, token, org["id"], "Invalid")
    _set(client, token, org["id"], profile["id"], remind=10, abandon=10, status=422)
    _set(client, token, org["id"], profile["id"], artefact_type="no_such_type", remind=10, status=404)
    gone = client.delete(BASE.format(org=org["id"], profile=profile["id"]) + f"/lifecycle-stale/{REQUIREMENT}", headers=auth_headers(token))
    assert gone.status_code == 200 and gone.json()["stale"] == []


def test_the_profile_list_counts_its_stale_rows_and_deleting_the_profile_removes_them(client, admin_token):
    org, token = _setup(client, admin_token, "Stale Profile Count Org")
    profile = _create(client, token, org["id"], "Counted")
    _set(client, token, org["id"], profile["id"], remind=10)
    _set(client, token, org["id"], profile["id"], artefact_type="*", remind=30)
    db = SessionLocal()
    try:
        assert lifecycle_policy.count_rows(db, [uuid_lib.UUID(profile["id"])]) == {uuid_lib.UUID(profile["id"]): 2}
    finally:
        db.close()
    removed = client.delete(BASE.format(org=org["id"], profile=profile["id"]), headers=auth_headers(token))
    assert removed.status_code in (200, 204), removed.text
    db = SessionLocal()
    try:
        assert db.scalars(select(GovernanceStalePolicy).where(GovernanceStalePolicy.profile_id == uuid_lib.UUID(profile["id"]))).all() == []
    finally:
        db.close()


def _import(client, admin_token, bundle: bytes, name: str) -> str:
    resp = client.post(
        "/api/v1/orgs/import", data={"name": name}, files={"file": ("bundle.zip", bundle, "application/zip")},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json().get("id") or resp.json()["organization"]["id"]


def test_stale_policy_travels_in_the_organisation_bundle_with_its_profiles_and_projects(client, admin_token):
    org, token = _setup(client, admin_token, "Stale Bundle Source Org")
    project = create_project(client, token, org["id"], "Bundled")
    profile = _create(client, token, org["id"], "Regulated")
    _set(client, token, org["id"], profile["id"], remind=14, abandon=45, comment=True)
    put_org = client.post(
        f"/api/v1/orgs/{org['id']}/stale-policy", headers=auth_headers(token),
        json={"artefact_type": "*", "remind_after_days": 90, "abandon_after_days": 180},
    )
    assert put_org.status_code == 200, put_org.text
    put_project = client.post(
        f"/api/v1/projects/{project['id']}/stale-policy", headers=auth_headers(token),
        json={"artefact_type": REQUIREMENT, "remind_after_days": 5},
    )
    assert put_project.status_code == 200, put_project.text

    exported = client.get(f"/api/v1/orgs/{org['id']}/export", headers=auth_headers(token))
    assert exported.status_code == 200, exported.text
    archive = zipfile.ZipFile(io.BytesIO(exported.content))
    org_json = json.loads(archive.read("org.json"))
    assert org_json["stale_policy"] == [{
        "artefact_type": "*", "remind_after_days": 90, "abandon_after_days": 180, "post_comment": False, "abandon_reason": None,
    }]
    entry = next(e for e in org_json["governance_profiles"] if e["name"] == "Regulated")
    assert entry["contributions"]["traceability:lifecycle"][0]["kind"] == "stale"

    imported_id = _import(client, admin_token, exported.content, "Stale Bundle Imported Org")
    db = SessionLocal()
    try:
        rows = db.scalars(
            select(OrganizationStalePolicy).where(OrganizationStalePolicy.organization_id == uuid_lib.UUID(imported_id))
            .order_by(OrganizationStalePolicy.artefact_type)
        ).all()
        assert [(r.artefact_type, r.remind_after_days, r.abandon_after_days) for r in rows] == [("*", 90, 180)]
        profile_rows = db.scalars(select(GovernanceStalePolicy)).all()
        assert any((r.remind_after_days, r.abandon_after_days, r.post_comment) == (14, 45, True) for r in profile_rows
                   if r.profile_id != uuid_lib.UUID(profile["id"]))
    finally:
        db.close()


def test_an_import_skips_a_stale_row_that_is_not_valid_and_says_so(client, admin_token):
    org, token = _setup(client, admin_token, "Stale Bundle Warn Org")
    profile = _create(client, token, org["id"], "Target")
    warnings: list[str] = []
    db = SessionLocal()
    try:
        lifecycle_policy.import_rows(
            db, uuid_lib.UUID(profile["id"]),
            [
                {"kind": "stale", "artefact_type": "gone_type", "remind_after_days": 5},
                {"kind": "stale", "artefact_type": REQUIREMENT, "remind_after_days": 9, "abandon_after_days": 3},
                {"kind": "stale", "artefact_type": REQUIREMENT, "remind_after_days": 9, "abandon_after_days": 30},
            ],
            warnings.append,
        )
        db.commit()
        rows = lifecycle_policy.profile_stale(db, uuid_lib.UUID(profile["id"]))
        assert [(r.artefact_type, r.remind_after_days, r.abandon_after_days) for r in rows] == [(REQUIREMENT, 9, 30)]
    finally:
        db.close()
    assert len(warnings) == 2 and "gone_type" in warnings[0]


def _draft_requirement(client, token, project_id, name, places) -> str:
    component_id, category_id = places
    created = client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"name": name, "component_id": component_id, "category_id": category_id}, headers=auth_headers(token),
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def test_governance_health_counts_the_stale_records_per_type_and_off_means_no_row(client, admin_token):
    org, token = _setup(client, admin_token, "Stale Health Org")
    project = create_project(client, token, org["id"], "Health")
    url = f"/api/v1/projects/{project['id']}/modules/traceability/health"
    assert client.get(url, headers=auth_headers(token)).json()["stale_records"] == []

    places = create_component_and_category(client, token, project["id"])
    old, fresh = (_draft_requirement(client, token, project["id"], n, places) for n in ("Old draft", "Fresh draft"))
    put = client.post(
        f"/api/v1/orgs/{org['id']}/stale-policy", headers=auth_headers(token),
        json={"artefact_type": REQUIREMENT, "remind_after_days": 10, "abandon_after_days": 30},
    )
    assert put.status_code == 200, put.text
    rows = client.get(url, headers=auth_headers(token)).json()["stale_records"]
    assert [(r["artefact_type"], r["stale"], r["due_to_abandon"]) for r in rows] == [(REQUIREMENT, 0, 0)]

    db = SessionLocal()
    try:
        for days, expected in ((9, (0, 0)), (11, (2, 0)), (31, (2, 2))):
            now = datetime.now(UTC) + timedelta(days=days)
            figures = {t: (n, due) for t, n, due in record_staleness.count_stale(db, uuid_lib.UUID(project["id"]), now)}
            assert figures[REQUIREMENT] == expected, days
    finally:
        db.close()
    assert old != fresh
