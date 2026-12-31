"""Coverage of the governance policy file: every table a profile owns joins the file through a registered contributor (or
states why it does not), and a profile that holds a value in every column of every kind comes back from its own file
with every column unchanged. A policy kind or a column added later fails here until the file carries it."""

from __future__ import annotations

import hashlib
import json
import uuid as uuid_lib
from datetime import date, datetime
from typing import Any

import pytest
from sqlalchemy import select, text

from app.database import Base, SessionLocal
from app.modules import registry
from app.modules.traceability.tests.test_governance_policy_files import Org

PROFILES_TABLE = "governance_profiles"
_NOISE = {"id", "created_at", "updated_at", "profile_id", "project_id", "organization_id"}


@pytest.fixture
def org(client, admin_token):
    return Org(client, admin_token, f"Policy Coverage {uuid_lib.uuid4().hex[:8]}")


def _profile_tables() -> list[str]:
    """Every table with a `profile_id` column that refers to a governance profile."""
    names = []
    for table in Base.metadata.sorted_tables:
        column = table.columns.get("profile_id")
        if column is not None and any(fk.column.table.name == PROFILES_TABLE for fk in column.foreign_keys):
            names.append(table.name)
    return sorted(names)


def test_every_table_a_profile_owns_belongs_to_a_registered_policy_kind_or_states_why_it_is_not_in_the_file():
    claimed: dict[str, str] = {}
    excluded: dict[str, str] = {}
    for module_key, definition in registry.get_module_registry().items():
        excluded.update(definition.profile_tables_not_in_file)
        for contributor in definition.profile_contributors:
            for table in contributor.tables:
                assert table not in claimed, f"{table} is claimed by {claimed[table]} and {module_key}:{contributor.key}"
                claimed[table] = f"{module_key}:{contributor.key}"
    for table in _profile_tables():
        assert (table in claimed) != (table in excluded), (
            f"{table} must be claimed by one ProfileContributor.tables or named in profile_tables_not_in_file, not both and not neither"
        )
    for table in {*claimed, *excluded}:
        assert table in _profile_tables(), f"{table} is named but is not a table with a profile_id"
    for reason in excluded.values():
        assert reason.strip()


def _own_tables() -> list[str]:
    """The profile-owned tables whose rows a project can also own, with no profile."""
    return [name for name in _profile_tables() if "project_id" in Base.metadata.tables[name].columns]


def _label_rows(db: Any, owner_column: str, owner_id: uuid_lib.UUID, names: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Each named table's rows for one owner (a profile or a project) as plain values, ids that name another owned row
    replaced by that row's content, and each row's child rows (a table with a key to it) nested."""
    tables = {name: Base.metadata.tables[name] for name in names}
    raw: dict[str, list[dict[str, Any]]] = {}
    for name, table in tables.items():
        query = select(table).where(table.c[owner_column] == owner_id).order_by(*table.primary_key.columns)
        rows = db.execute(query).mappings().all()
        raw[name] = [dict(r) for r in rows]
    children: dict[str, list[tuple[Any, str]]] = {}
    for table in Base.metadata.sorted_tables:
        for fk in table.foreign_keys:
            if fk.column.table.name in tables and table.name not in tables and fk.column.name == "id":
                children.setdefault(fk.column.table.name, []).append((table, fk.parent.name))
    for parent, owned in children.items():
        for row in raw[parent]:
            row["__children__"] = {
                table.name: sorted(
                    (
                        {k: v for k, v in dict(r).items() if k not in _NOISE and k != column}
                        for r in db.execute(select(table).where(table.c[column] == row["id"])).mappings().all()
                    ),
                    key=lambda r: json.dumps(r, sort_keys=True, default=str),
                )
                for table, column in owned
            }
    content = {
        row["id"]: hashlib.sha1(  # noqa: S324 - a label for a comparison, not a secret
            json.dumps({k: v for k, v in row.items() if k not in _NOISE and k != "__children__"}, sort_keys=True, default=str).encode()
        ).hexdigest()[:8]
        for rows in raw.values() for row in rows
    }

    def plain(value: Any) -> Any:
        if isinstance(value, uuid_lib.UUID):
            return content.get(value, str(value))
        if isinstance(value, datetime | date):
            return value.isoformat()
        if isinstance(value, dict):
            return {k: plain(v) for k, v in value.items()}
        if isinstance(value, list):
            return [plain(v) for v in value]
        return value

    return {
        name: sorted(
            ({k: plain(v) for k, v in row.items() if k not in _NOISE} for row in rows),
            key=lambda r: json.dumps(r, sort_keys=True, default=str),
        )
        for name, rows in raw.items()
    }


def _fingerprint(profile_id: str) -> dict[str, list[dict[str, Any]]]:
    with SessionLocal() as db:
        return _label_rows(db, "profile_id", uuid_lib.UUID(profile_id), _profile_tables())


def _own_fingerprint(project_id: str) -> dict[str, list[dict[str, Any]]]:
    with SessionLocal() as db:
        return _label_rows(db, "project_id", uuid_lib.UUID(project_id), _own_tables())


def _put(org: Org, profile_id: str, tail: str, body: dict, *, method: str = "put") -> None:
    resp = getattr(org.client, method)(org.url(f"/profiles/{profile_id}{tail}"), json=body, headers=org.headers)
    assert resp.status_code in (200, 201), f"{method} {tail}: {resp.status_code} {resp.text}"


def _full_profile(org: Org) -> dict:
    """A profile that holds a non-default value in every column of every kind of policy row."""
    group = org.client.post(f"/api/v1/orgs/{org.org_id}/groups", json={"name": "Assurance"}, headers=org.headers)
    assert group.status_code == 201, group.text
    group_id = group.json()["id"]
    workflow = org.client.post(
        f"/api/v1/orgs/{org.org_id}/stage-workflows",
        json={"name": "Safety delivery", "phases": [{"name": "Start", "kind": "open"}, {"name": "Done", "kind": "closed"}]},
        headers=org.headers,
    )
    assert workflow.status_code == 201, workflow.text
    reason = org.client.get(f"/api/v1/orgs/{org.org_id}/end-reasons", headers=org.headers)
    profile = org.profile(
        "Full", mode="enforced", target_kind="selected_projects", description="Every column.",
        targets=[{"project_id": org.parent["id"], "include_children": True}],
    )
    pid = profile["id"]
    resp = org.client.post(
        org.url(f"/profiles/{pid}/exemptions"),
        json={"project_id": org.other["id"], "include_children": True, "reason": "Covered elsewhere."}, headers=org.headers,
    )
    assert resp.status_code in (200, 201), resp.text
    _put(org, pid, "/lifecycle/requirement", {"required": ["under_review"]})
    _put(org, pid, "/lifecycle/skip", {"forbidden": True})
    _put(org, pid, "/stage-workflow", {"workflow_id": workflow.json()["id"], "mode": "restrict"})
    _put(org, pid, "/approval/change_request", {"roles": [{"kind": "project", "key": "stakeholder"}], "only_these_may_approve": True})
    _put(
        org, pid, "/approval/requirement",
        {"subtype": "Business Requirement", "groups": [{"kind": "org_group", "id": group_id}], "only_these_may_approve": True},
    )
    _put(org, pid, "/review/requirement", {"interval_days": 90, "lead_days": 14, "default_owner": {"type": "org_group", "id": group_id}})
    _put(org, pid, "/link-review", {"rules": [{"artefact_type": "requirement", "review_required": True, "not_valid": True, "notify": False}]})
    _put(
        org, pid, "/configuration",
        {"rows": [{
            "kind": "setting", "key": "core:terminology", "sub_component": None, "level": "required",
            "enforcement": "lock", "value": {"stage": "Horizon"},
        }, {
            "kind": "type", "key": "requirement", "sub_component": "Business Requirement", "level": "warning", "enforcement": "lock",
        }]},
    )
    _put(
        org, pid, "/baseline",
        {
            "applies_to_stage": True, "applies_to_manual": True, "approval_checks": "manual", "applies_to_moves": True,
            "notify_managers": False, "checks": ["traceability:required_fields"],
            "required_fields": [{"artefact_type": "requirement", "field_key": "description", "subtype": "Business Requirement"}],
        },
    )
    stale = {"artefact_type": "requirement", "remind_after_days": 10, "abandon_after_days": 30, "post_comment": True}
    assert reason.status_code == 200, reason.text
    stale["abandon_reason_id"] = next(r["id"] for r in reason.json() if r.get("end_kind") == "abandoned")
    _put(org, pid, "/lifecycle-stale", stale, method="post")
    for body in (
        {
            "name": "Linked", "description": "Every requirement links.", "source_type": "requirement", "source_subtype": "Business Requirement",
            "level": "required", "enabled": False, "enforce_at": ["manual_approval"], "refuse_link": False,
            "refuse_move": True, "refuse_move_states": ["approved"],
            "requires": {
            "op": "link", "direction": "outgoing", "min": 1, "link_types": {"mode": "untyped"},
            "targets": [{"artefact_type": "requirement"}],
        },
        },
    ):
        _put(org, pid, "/rules", body, method="post")
    _put(
        org, pid, "/matrices",
        {
            "name": "Derivation", "description": "Each business requirement and what derives from it.",
            "definition": {
                "rows": {"artefact_type": "requirement", "subtype": "Business Requirement"},
                "levels": [{"targets": [{"artefact_type": "requirement", "subtype": "Stakeholder Requirement"}]}],
            },
        },
        method="post",
    )
    _put(
        org, pid, "/required-groups", {"group_name": "Review board", "roles": [{"kind": "project", "key": "member"}]}, method="post",
    )
    return profile


def test_a_profile_with_a_value_in_every_column_comes_back_from_its_file_unchanged(org):
    profile = _full_profile(org)
    before = _fingerprint(profile["id"])
    empty = [table for table in _profile_tables() if table != "governance_profile_choices" and not before[table]]
    assert not empty, f"the profile holds no row of {empty}"
    file = org.export(profile["id"])
    assert org.client.delete(org.url(f"/profiles/{profile['id']}"), headers=org.headers).status_code == 204
    org.import_file(file)
    restored = org.profiles()["Full"]
    after = _fingerprint(restored["id"])
    assert after == before
    assert org.export(restored["id"]) == file


def test_the_database_still_has_no_row_a_profile_owns_after_the_profile_is_deleted(org):
    profile = _full_profile(org)
    assert org.client.delete(org.url(f"/profiles/{profile['id']}"), headers=org.headers).status_code == 204
    with SessionLocal() as db:
        for table in _profile_tables():
            assert db.execute(text(f'SELECT count(*) FROM "{table}" WHERE profile_id = :p'), {"p": profile["id"]}).scalar() == 0


PROJECT = "/api/v1/projects/{project}/modules/traceability"


def _own_policy(org: Org, project_id: str) -> None:
    """A project's own policy with a value in every column of every kind a project can own."""
    base = PROJECT.format(project=project_id)

    def send(method: str, tail: str, body: dict) -> None:
        resp = getattr(org.client, method)(base + tail, json=body, headers=org.headers)
        assert resp.status_code in (200, 201), f"{method} {tail}: {resp.status_code} {resp.text}"

    group = org.client.post(f"/api/v1/orgs/{org.org_id}/groups", json={"name": "Own assurance"}, headers=org.headers)
    assert group.status_code == 201, group.text
    send("put", "/approval-policies/requirement", {
        "subtype": "Business Requirement", "roles": [{"kind": "project", "key": "stakeholder"}],
        "groups": [{"kind": "org_group", "id": group.json()["id"]}], "only_these_may_approve": True,
    })
    send("put", "/review-policies/requirement", {"settings": {
        "interval_days": 45, "lead_days": 7, "default_owner": {"type": "org_group", "id": group.json()["id"]},
    }})
    send("put", "/link-review-policies", {"rules": [{"artefact_type": "requirement", "review_required": True, "not_valid": True, "notify": False}]})
    send("put", "/baseline-policy", {"settings": {
        "applies_to_stage": True, "applies_to_manual": True, "approval_checks": "manual", "applies_to_moves": True,
        "notify_managers": False, "checks": ["traceability:required_fields"],
        "required_fields": [{"artefact_type": "requirement", "field_key": "description", "subtype": "Business Requirement"}],
    }})
    send("put", "/configuration-requirements", {"rows": [{
        "kind": "module", "key": "traceability", "sub_component": None, "level": "required",
    }]})
    send("post", "/rules", {
        "name": "Own linked", "description": "Every requirement links.", "source_type": "requirement",
        "source_subtype": "Business Requirement", "level": "required", "enabled": False, "enforce_at": ["manual_approval"],
        "refuse_link": False, "refuse_move": True, "refuse_move_states": ["approved"],
        "requires": {
            "op": "link", "direction": "outgoing", "min": 1, "link_types": {"mode": "untyped"},
            "targets": [{"artefact_type": "requirement"}],
        },
    })
    send("post", "/matrices", {
        "name": "Own derivation", "description": "What derives from each business requirement.",
        "definition": {
            "rows": {"artefact_type": "requirement", "subtype": "Business Requirement"},
            "levels": [{"targets": [{"artefact_type": "requirement", "subtype": "Stakeholder Requirement"}]}],
        },
    })


def test_a_projects_own_policy_with_a_value_in_every_column_reaches_another_project_unchanged(org):
    _own_policy(org, org.parent["id"])
    before = _own_fingerprint(org.parent["id"])
    empty = [table for table in _own_tables() if not before[table]]
    assert set(empty) <= {"governance_lifecycle_requirements", "governance_lifecycle_skip_policies", "governance_stale_policies",
                          "governance_stage_workflow_policies", "governance_required_groups", "governance_profile_targets",
                          "governance_profile_exemptions", "governance_profile_choices"}, empty
    resp = org.client.get(PROJECT.format(project=org.parent["id"]) + "/policy-files/export", headers=org.headers)
    assert resp.status_code == 200, resp.text
    file = resp.json()
    assert set(file["own_policies"]) == {f"traceability:{key}" for key in (
        "approval", "review", "link_review", "baseline", "configuration_requirements", "traceability_rules", "traceability_matrices",
    )}
    plan = org.client.post(
        PROJECT.format(project=org.other["id"]) + "/policy-files/preview", json={"file": file}, headers=org.headers,
    ).json()
    applied = org.client.post(
        PROJECT.format(project=org.other["id"]) + "/policy-files/apply",
        json={"file": file, "preview_digest": plan["digest"]}, headers=org.headers,
    )
    assert applied.status_code == 200, applied.text
    assert _own_fingerprint(org.other["id"]) == before
