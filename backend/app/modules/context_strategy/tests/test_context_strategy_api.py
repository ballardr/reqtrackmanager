"""
Tests for the Strategy API (organisation and project scope) through the real
HTTP endpoints (`router.py`/`project_router.py`).

Covers CRUD, the content lock past `UNDER_REVIEW` (409), the full lifecycle
(including mandatory send-back comment and illegal-transition 409), version
history, RBAC (owner/approver roles, permission grants, disabled module 404 vs
wrong role 403), comments, file attachments and cross-tenant 404s.
"""

from __future__ import annotations

import uuid

from app.models.custom_role import CustomRoleDefinition, CustomRolePermission, UserCustomRoleGrant
from app.modules.registry import ModuleNavEntry, NavGroup, get_frontend_manifest
from app.services.permissions import encode_permission
from tests.conftest import auth_headers, create_org_admin_in, create_org_user, create_project, login

MODULE_KEY = "context_strategy"


# --- Small API helpers -------------------------------------------------------


def _enable_module(client, org_admin_token, org_id) -> None:
    resp = client.put(
        f"/api/v1/orgs/{org_id}/modules/{MODULE_KEY}", json={"enabled": True}, headers=auth_headers(org_admin_token)
    )
    assert resp.status_code == 200, resp.text


def _org_base(org_id: str) -> str:
    return f"/api/v1/orgs/{org_id}/modules/context_strategy"


def _project_base(project_id: str) -> str:
    return f"/api/v1/projects/{project_id}/modules/context_strategy"


def _setup(client, admin_token, org_name: str):
    """Creates an org (with a real org_admin), a project (the org_admin
    becomes its `PROJECT_MANAGER`), and enables Context & Strategy for the
    organisation. Returns (org, project, org_admin_token)."""
    org, org_admin_token = create_org_admin_in(client, admin_token, org_name)
    _enable_module(client, org_admin_token, org["id"])
    project = create_project(client, org_admin_token, org["id"], f"{org_name} Project")
    return org, project, org_admin_token


def _add_plain_member(client, org_admin_token, org_id, project_id, email) -> tuple[str, str]:
    user_id = create_org_user(client, org_admin_token, org_id, email)
    resp = client.post(
        f"/api/v1/projects/{project_id}/roles", json={"user_id": user_id, "role": "member"},
        headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 204, resp.text
    return user_id, login(client, email, "Password123!")


def _grant_project_module_role(client, org_admin_token, project_id, user_id, role_key) -> None:
    resp = client.post(
        f"/api/v1/projects/{project_id}/members/{user_id}/module-roles",
        json={"module_key": MODULE_KEY, "role_key": role_key},
        headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 204, resp.text


def _grant_org_module_role(client, org_admin_token, org_id, user_id, role_key) -> None:
    resp = client.post(
        f"/api/v1/orgs/{org_id}/users/{user_id}/module-roles",
        json={"module_key": MODULE_KEY, "role_key": role_key},
        headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 204, resp.text


_PAYLOAD = {
    "title": "Become the market leader in requirements traceability",
    "objective": "Grow market share through a best-in-class traceability offering.",
    "current_state": "Third in market share.",
    "desired_future_state": "First in market share within three years.",
    "rationale": "Traceability is our strongest differentiator.",
    "expected_outcomes": "Increased win rate on competitive deals.",
    "constraints": "Limited engineering headcount.",
    "measures_of_success": "Win-rate percentage, NPS.",
    "priority": "high",
    "time_horizon": "long_term",
}


def _create_org_strategy(client, token, org_id, **extra) -> dict:
    resp = client.post(_org_base(org_id) + "/strategies", json={**_PAYLOAD, **extra}, headers=auth_headers(token))
    assert resp.status_code == 201, resp.text
    return resp.json()


def _create_project_strategy(client, token, project_id, **extra) -> dict:
    resp = client.post(
        _project_base(project_id) + "/strategies", json={**_PAYLOAD, **extra}, headers=auth_headers(token)
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _future_state_type_id(client, token, base: str) -> str:
    """The id of the Future state type in the Strategy type list at `base` (an organisation's or a project's)."""
    rows = client.get(base + "/strategy-types", headers=auth_headers(token)).json()
    return next(row["id"] for row in rows if row["name"] == "Future state")


_FUTURE_STATE_PAYLOAD = {
    "title": "Populated-corridor inspection contracts, certified and won",
    "current_state": "Single-controller platform flying test routes over unpopulated terrain only.",
    "desired_future_state": "Dual-redundant platform certified and contracted for populated-corridor routes.",
    "target_date": "2027-06-30",
    "expected_outcomes": "Signed populated-corridor inspection contract within the next fiscal year.",
    "measures_of_success": "Certification sign-off date; contract value signed.",
    "constraints": "Airframe payload budget limits redundancy to dual, not triple, modular redundancy.",
    "assumptions": "Regulatory approval timelines do not materially worsen from current guidance.",
}


def _create_org_future_state(client, token, org_id, **extra) -> dict:
    """Creates an organisation Strategy of the type Future state."""
    body = {**_FUTURE_STATE_PAYLOAD, "strategy_type_id": _future_state_type_id(client, token, _org_base(org_id)), **extra}
    resp = client.post(_org_base(org_id) + "/strategies", json=body, headers=auth_headers(token))
    assert resp.status_code == 201, resp.text
    return resp.json()


def _create_project_future_state(client, token, project_id, **extra) -> dict:
    """Creates a project Strategy of the type Future state."""
    body = {**_FUTURE_STATE_PAYLOAD, "strategy_type_id": _future_state_type_id(client, token, _project_base(project_id)), **extra}
    resp = client.post(_project_base(project_id) + "/strategies", json=body, headers=auth_headers(token))
    assert resp.status_code == 201, resp.text
    return resp.json()


def _advance_project_strategy_to_under_review(client, token, project_id, strategy_id) -> dict:
    resp = client.post(f"{_project_base(project_id)}/strategies/{strategy_id}/propose", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    resp = client.post(
        f"{_project_base(project_id)}/strategies/{strategy_id}/submit-for-review", headers=auth_headers(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


# --- Create / list / get / update -------------------------------------------


def test_create_and_get_project_strategy(client, admin_token):
    _, project, org_admin_token = _setup(client, admin_token, "CtxStrategy Create Co")
    strategy = _create_project_strategy(client, org_admin_token, project["id"])

    assert strategy["scope"] == "project"
    assert strategy["project_id"] == project["id"]
    assert strategy["organization_id"] is None
    assert strategy["status"] == "draft"
    assert strategy["version_number"] == 1
    assert strategy["is_locked"] is False
    assert strategy["priority"] == "high"
    assert strategy["time_horizon"] == "long_term"

    resp = client.get(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}", headers=auth_headers(org_admin_token)
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["id"] == strategy["id"]


def test_create_and_get_org_strategy(client, admin_token):
    org, _, org_admin_token = _setup(client, admin_token, "CtxStrategy Org Create Co")
    strategy = _create_org_strategy(client, org_admin_token, org["id"])

    assert strategy["scope"] == "organization"
    assert strategy["organization_id"] == org["id"]
    assert strategy["project_id"] is None
    assert strategy["status"] == "draft"


def test_any_project_member_may_create_a_strategy_no_owner_role_required(client, admin_token):
    org, project, org_admin_token = _setup(client, admin_token, "CtxStrategy Any Member Co")
    _, member_token = _add_plain_member(
        client, org_admin_token, org["id"], project["id"], "plain_member@example.com"
    )
    resp = client.post(
        _project_base(project["id"]) + "/strategies", json=_PAYLOAD, headers=auth_headers(member_token)
    )
    assert resp.status_code == 201, resp.text


def test_update_project_strategy_creates_a_new_version(client, admin_token):
    _, project, org_admin_token = _setup(client, admin_token, "CtxStrategy Update Co")
    strategy = _create_project_strategy(client, org_admin_token, project["id"])

    payload = {**_PAYLOAD, "title": "Revised objective", "change_note": "Refined after stakeholder feedback."}
    resp = client.put(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}", json=payload,
        headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 200, resp.text
    updated = resp.json()
    assert updated["title"] == "Revised objective"
    assert updated["version_number"] == 2

    resp = client.get(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/versions", headers=auth_headers(org_admin_token)
    )
    assert resp.status_code == 200, resp.text
    versions = resp.json()
    assert len(versions) == 2
    assert versions[0]["valid_to"] is not None
    assert versions[1]["valid_to"] is None


def test_plain_member_cannot_edit_a_strategy(client, admin_token):
    org, project, org_admin_token = _setup(client, admin_token, "CtxStrategy Edit RBAC Co")
    strategy = _create_project_strategy(client, org_admin_token, project["id"])
    _, member_token = _add_plain_member(
        client, org_admin_token, org["id"], project["id"], "editor_denied@example.com"
    )
    resp = client.put(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}", json=_PAYLOAD,
        headers=auth_headers(member_token),
    )
    assert resp.status_code == 403, resp.text


# --- Lifecycle ---------------------------------------------------------------


def test_full_lifecycle_project_strategy_propose_through_active(client, admin_token):
    org, project, org_admin_token = _setup(client, admin_token, "CtxStrategy Lifecycle Co")
    user_id, approver_token = _add_plain_member(
        client, org_admin_token, org["id"], project["id"], "strategy_approver@example.com"
    )
    _grant_project_module_role(client, org_admin_token, project["id"], user_id, "strategy_approver")

    strategy = _create_project_strategy(client, org_admin_token, project["id"])
    _advance_project_strategy_to_under_review(client, org_admin_token, project["id"], strategy["id"])

    resp = client.post(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/approve", json={"comment": "Looks good."},
        headers=auth_headers(approver_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "approved"
    assert resp.json()["is_locked"] is True

    resp = client.post(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/activate", json={},
        headers=auth_headers(approver_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "active"

    resp = client.post(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/retire", json={"comment": "Superseded by a new plan."},
        headers=auth_headers(approver_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "withdrawn"


def test_send_back_requires_a_comment_and_returns_to_draft(client, admin_token):
    org, project, org_admin_token = _setup(client, admin_token, "CtxStrategy SendBack Co")
    user_id, approver_token = _add_plain_member(
        client, org_admin_token, org["id"], project["id"], "sendback_approver@example.com"
    )
    _grant_project_module_role(client, org_admin_token, project["id"], user_id, "strategy_approver")
    strategy = _create_project_strategy(client, org_admin_token, project["id"])
    _advance_project_strategy_to_under_review(client, org_admin_token, project["id"], strategy["id"])

    resp = client.post(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/send-back", json={"comment": ""},
        headers=auth_headers(approver_token),
    )
    assert resp.status_code == 400, resp.text

    resp = client.post(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/send-back",
        json={"comment": "Needs more detail on measures of success."}, headers=auth_headers(approver_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "draft"


def test_illegal_transition_is_409(client, admin_token):
    _, project, org_admin_token = _setup(client, admin_token, "CtxStrategy Illegal Co")
    strategy = _create_project_strategy(client, org_admin_token, project["id"])

    # DRAFT cannot go straight to APPROVED.
    resp = client.post(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/approve", json={},
        headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 409, resp.text


def test_owner_role_cannot_approve_without_approver_role_or_permission(client, admin_token):
    org, project, org_admin_token = _setup(client, admin_token, "CtxStrategy Owner Not Approver Co")
    user_id, owner_token = _add_plain_member(
        client, org_admin_token, org["id"], project["id"], "strategy_owner_only@example.com"
    )
    _grant_project_module_role(client, org_admin_token, project["id"], user_id, "strategy_owner")
    strategy = _create_project_strategy(client, org_admin_token, project["id"])
    _advance_project_strategy_to_under_review(client, org_admin_token, project["id"], strategy["id"])

    resp = client.post(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/approve", json={},
        headers=auth_headers(owner_token),
    )
    assert resp.status_code == 403, resp.text


def test_approve_reachable_via_custom_role_grant_of_approve_baseline_permission(client, admin_token):
    org, project, org_admin_token = _setup(client, admin_token, "CtxStrategy Custom Role Co")
    user_id, member_token = _add_plain_member(
        client, org_admin_token, org["id"], project["id"], "custom_role_approver@example.com"
    )
    strategy = _create_project_strategy(client, org_admin_token, project["id"])
    _advance_project_strategy_to_under_review(client, org_admin_token, project["id"], strategy["id"])

    resp = client.post(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/approve", json={},
        headers=auth_headers(member_token),
    )
    assert resp.status_code == 403, resp.text

    from app.database import SessionLocal

    db = SessionLocal()
    try:
        role = CustomRoleDefinition(
            organization_id=uuid.UUID(org["id"]), name="Strategy Approver (Custom)", description="Custom test role.",
            scope="project",
        )
        db.add(role)
        db.flush()
        db.add(
            CustomRolePermission(
                custom_role_id=role.id, permission=encode_permission("strategy", "approve_baseline"),
            )
        )
        db.add(
            UserCustomRoleGrant(
                custom_role_id=role.id, user_id=uuid.UUID(user_id), organization_id=uuid.UUID(org["id"]),
                project_id=uuid.UUID(project["id"]),
            )
        )
        db.commit()
    finally:
        db.close()

    resp = client.post(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/approve", json={},
        headers=auth_headers(member_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "approved"


def test_org_scoped_lifecycle_requires_org_strategy_approver_role(client, admin_token):
    org, _, org_admin_token = _setup(client, admin_token, "CtxStrategy Org Lifecycle Co")
    user_id = create_org_user(client, org_admin_token, org["id"], "org_approver@example.com")
    approver_token = login(client, "org_approver@example.com", "Password123!")
    _grant_org_module_role(client, org_admin_token, org["id"], user_id, "org_strategy_approver")

    strategy = _create_org_strategy(client, org_admin_token, org["id"])
    resp = client.post(f"{_org_base(org['id'])}/strategies/{strategy['id']}/propose", headers=auth_headers(org_admin_token))
    assert resp.status_code == 200, resp.text
    resp = client.post(
        f"{_org_base(org['id'])}/strategies/{strategy['id']}/submit-for-review", headers=auth_headers(org_admin_token)
    )
    assert resp.status_code == 200, resp.text

    resp = client.post(
        f"{_org_base(org['id'])}/strategies/{strategy['id']}/approve", json={}, headers=auth_headers(approver_token)
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "approved"


# --- Disabled module / cross-tenant isolation -------------------------------


def test_disabled_module_is_404_not_403(client, admin_token):
    org, org_admin_token = create_org_admin_in(client, admin_token, "CtxStrategy Disabled Co")
    project = create_project(client, org_admin_token, org["id"], "CtxStrategy Disabled Co Project")
    # Module never enabled for this org.
    resp = client.get(_project_base(project["id"]) + "/strategies", headers=auth_headers(org_admin_token))
    assert resp.status_code == 404, resp.text


def test_disabled_strategy_subcomponent_is_404_project_scoped(client, admin_token):
    """The real end-to-end consumer of sub-component enablement:
    disabling the org's default for the `"strategy"` sub-component of
    `context_strategy` (with the whole module still enabled) 404s the
    project-scoped Strategy endpoints, same posture as the whole module
    being disabled."""
    org, project, org_admin_token = _setup(client, admin_token, "CtxStrategy Subcomponent Disabled Co")
    resp = client.put(
        f"/api/v1/orgs/{org['id']}/modules/{MODULE_KEY}/subcomponents/strategy",
        json={"enabled": False}, headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 200, resp.text

    resp = client.get(_project_base(project["id"]) + "/strategies", headers=auth_headers(org_admin_token))
    assert resp.status_code == 404, resp.text


def test_project_override_re_enables_strategy_subcomponent_over_org_default(client, admin_token):
    """With Strategy available but off by default for new projects, a
    project created afterwards starts without it (404) and its admin can
    opt in — exercised against the real Strategy endpoints."""
    org, _, org_admin_token = _setup(client, admin_token, "CtxStrategy Subcomponent Override Co")
    resp = client.put(
        f"/api/v1/orgs/{org['id']}/modules/{MODULE_KEY}/subcomponents/strategy",
        json={"enabled": True, "default_project_enabled": False}, headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 200, resp.text
    project = create_project(client, org_admin_token, org["id"], "CtxStrategy Opt In Project")
    resp = client.get(_project_base(project["id"]) + "/strategies", headers=auth_headers(org_admin_token))
    assert resp.status_code == 404, resp.text

    resp = client.put(
        f"/api/v1/projects/{project['id']}/modules/{MODULE_KEY}/subcomponents/strategy",
        json={"enabled": True}, headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["effective_enabled"] is True
    assert body["org_default_enabled"] is False

    resp = client.get(_project_base(project["id"]) + "/strategies", headers=auth_headers(org_admin_token))
    assert resp.status_code == 200, resp.text


def test_disabled_strategy_subcomponent_is_404_org_scoped(client, admin_token):
    """Org-scoped sibling of the project-scoped test above — an org-scoped
    Strategy has no project tier at all, so the org default alone is the
    effective gate (`require_org_subcomponent_enabled`)."""
    org, org_admin_token = create_org_admin_in(client, admin_token, "CtxStrategy Org Subcomponent Disabled Co")
    _enable_module(client, org_admin_token, org["id"])
    resp = client.put(
        f"/api/v1/orgs/{org['id']}/modules/{MODULE_KEY}/subcomponents/strategy",
        json={"enabled": False}, headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 200, resp.text

    resp = client.get(_org_base(org["id"]) + "/strategies", headers=auth_headers(org_admin_token))
    assert resp.status_code == 404, resp.text


def test_strategy_from_another_project_is_404(client, admin_token):
    _, project_a, org_admin_token = _setup(client, admin_token, "CtxStrategy Isolation A Co")
    strategy = _create_project_strategy(client, org_admin_token, project_a["id"])

    org_b, org_b_admin_token = create_org_admin_in(client, admin_token, "CtxStrategy Isolation B Co")
    _enable_module(client, org_b_admin_token, org_b["id"])
    project_b = create_project(client, org_b_admin_token, org_b["id"], "CtxStrategy Isolation B Project")

    resp = client.get(
        f"{_project_base(project_b['id'])}/strategies/{strategy['id']}", headers=auth_headers(org_b_admin_token)
    )
    assert resp.status_code == 404, resp.text


# --- Comments and files ------------------------------------------------------


def test_comment_add_list_and_author_only_edit(client, admin_token):
    org, project, org_admin_token = _setup(client, admin_token, "CtxStrategy Comments Co")
    strategy = _create_project_strategy(client, org_admin_token, project["id"])
    _, other_token = _add_plain_member(
        client, org_admin_token, org["id"], project["id"], "commenter_two@example.com"
    )

    resp = client.post(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/comments", json={"body": "Initial thoughts."},
        headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 201, resp.text
    comment = resp.json()
    assert comment["edited_at"] is None

    resp = client.get(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/comments", headers=auth_headers(org_admin_token)
    )
    assert resp.status_code == 200, resp.text
    assert len(resp.json()) == 1

    # Non-author cannot edit.
    resp = client.patch(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/comments/{comment['id']}",
        json={"body": "Edited by someone else"}, headers=auth_headers(other_token),
    )
    assert resp.status_code == 403, resp.text

    resp = client.patch(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/comments/{comment['id']}",
        json={"body": "Edited by the author"}, headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["edited_at"] is not None


def test_direct_file_attachment_upload_list_unlink_and_lock(client, admin_token):
    org, project, org_admin_token = _setup(client, admin_token, "CtxStrategy Files Co")
    user_id, approver_token = _add_plain_member(
        client, org_admin_token, org["id"], project["id"], "file_approver@example.com"
    )
    _grant_project_module_role(client, org_admin_token, project["id"], user_id, "strategy_approver")
    strategy = _create_project_strategy(client, org_admin_token, project["id"])

    resp = client.post(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/files",
        files={"file": ("plan.txt", b"strategy content", "text/plain")}, headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 201, resp.text
    file_id = resp.json()["id"]

    resp = client.get(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/files", headers=auth_headers(org_admin_token)
    )
    assert resp.status_code == 200, resp.text
    assert len(resp.json()) == 1

    resp = client.delete(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/files/{file_id}",
        headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 204, resp.text

    # Lock check: once approved, new attachments are rejected.
    _advance_project_strategy_to_under_review(client, org_admin_token, project["id"], strategy["id"])
    resp = client.post(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/approve", json={},
        headers=auth_headers(approver_token),
    )
    assert resp.status_code == 200, resp.text

    resp = client.post(
        f"{_project_base(project['id'])}/strategies/{strategy['id']}/files",
        files={"file": ("plan2.txt", b"more content", "text/plain")}, headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 409, resp.text


# --- Frontend manifest -------------------------------------------


def test_frontend_manifest_registers_the_strategy_nav_entry():
    """This module's `frontend_manifest` — Strategy's own primary nav entry,
    followed by Future State, Pain Point, Guiding Principle and Open
    Question via `additional_nav_entries` — the five top-level nav-rail
    entries (see `module.py`'s own docstring and `docs/decisions.md`'s
    nav-manifest-extension entry)."""
    manifest = get_frontend_manifest(MODULE_KEY)
    assert manifest is not None
    assert manifest.tier == "installed"
    assert manifest.nav_label == "Strategies"
    assert manifest.nav_path == f"/projects/{{project_id}}/modules/{MODULE_KEY}/strategies"
    assert manifest.nav_icon == "compass"
    assert manifest.additional_nav_entries == (
        ModuleNavEntry(
            nav_label="Pain points",
            nav_path=f"/projects/{{project_id}}/modules/{MODULE_KEY}/pain-points",
            nav_icon="alert-triangle",
            sub_component="pain_point",
        ),
        ModuleNavEntry(
            nav_label="Guiding principles",
            nav_path=f"/projects/{{project_id}}/modules/{MODULE_KEY}/guiding-principles",
            nav_icon="anchor",
            sub_component="guiding_principle",
            group=NavGroup(key="strategy", label="Strategy", order=1),
        ),
        ModuleNavEntry(
            nav_label="Open questions",
            nav_path=f"/projects/{{project_id}}/modules/{MODULE_KEY}/open-questions",
            nav_icon="circle-help",
            sub_component="open_question",
            group=NavGroup(key="decisions", label="Decisions", order=1),
        ),
    )
    assert manifest.nav_group == NavGroup(key="strategy", label="Strategy", order=0)


def test_enabled_modules_reports_each_nav_entrys_sub_component_and_the_disabled_ones(client, admin_token):
    """The nav rail hides an entry whose sub-component is off for the project: `enabled-modules` names each
    entry's `sub_component` and lists the module's disabled ones, flipping as the project admin toggles."""
    _, project, org_admin_token = _setup(client, admin_token, "CtxStrategy Nav Sub Co")
    url = f"/api/v1/projects/{project['id']}/enabled-modules"

    def entry():
        resp = client.get(url, headers=auth_headers(org_admin_token))
        assert resp.status_code == 200, resp.text
        return next(m for m in resp.json() if m["module_key"] == MODULE_KEY)

    before = entry()
    manifest = before["frontend_manifest"]
    assert manifest["nav_sub_component"] == "strategy"
    assert [e["sub_component"] for e in manifest["additional_nav_entries"]] == [
        "pain_point", "guiding_principle", "open_question",
    ]
    assert before["disabled_sub_components"] == []

    sub_url = f"/api/v1/projects/{project['id']}/modules/{MODULE_KEY}/subcomponents/pain_point"
    assert client.put(sub_url, json={"enabled": False}, headers=auth_headers(org_admin_token)).status_code == 200
    assert entry()["disabled_sub_components"] == ["pain_point"]
    # The page behind the hidden entry is unreachable too: the nav and the routes share one source of truth.
    resp = client.get(_project_base(project["id"]) + "/pain-points", headers=auth_headers(org_admin_token))
    assert resp.status_code == 404, resp.text

    assert client.put(sub_url, json={"enabled": True}, headers=auth_headers(org_admin_token)).status_code == 200
    assert entry()["disabled_sub_components"] == []
