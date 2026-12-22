"""
Module: scripts.seed_demo_data

Seeds a presentable demo dataset: a fictional engineering company ("Solstice Robotics") with three working projects (one a
sub-project, showing hierarchy), two template projects and one project created from a template, requirements at varied
lifecycle stages, an in-review and an approved change request, comments, custom fields and a report look. For screenshots
and demos.

Design decisions:
- Every object is created through the real HTTP API, as in `seed_e2e_dataset.py`, so the real code paths run.
- The script creates the organisation, people, projects and requirements; each module's own records, links and summary lines come
  from its `seed_demo.py` through `ModuleDefinition.seed_hooks` (`app.seeding.context.run_phase`), so a module needs no edit here.
- Separate from `seed_e2e_dataset.py`, whose names exist to give the Playwright suite fixed anchors (docs/e2e-workflows.md).
- Idempotent by skipping: if "Solstice Robotics" exists it exits unchanged. `demo_setup.py` (through `scripts/demo.sh`)
  removes the organisation and seeds again (docs/development.md).

Run via (from tests/container):
    docker compose exec backend python scripts/seed_demo_data.py
    docker compose exec backend python scripts/seed_demo_data.py --for-testing   # only what tests and screenshots use

Log in as demo.admin@example.com / DemoDemo123! (org admin, project manager); the printed summary lists every persona and role.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the application package, when run as `python scripts/<name>.py`
from app.seeding.context import SeedContext, run_phase  # noqa: E402
from app.seeding.demo_api import (  # noqa: E402
    BASE,
    PASSWORD,
    create_artefact_link,
    create_org_workflow,
    create_requirement,
    h,
    login,
    reference_record,
    require_separate_approver,
    tag_record,
    transition_stage,
    web,
)

ADMIN_EMAIL = os.environ.get("DEMO_ADMIN_EMAIL", "admin@example.com")


ADMIN_PASSWORD = os.environ.get("DEMO_ADMIN_PASSWORD") or os.environ.get("SERVER_ADMIN_PASSWORD", "ChangeMe123!")


ORG_NAME = "Solstice Robotics"


def create_org(headers: dict, name: str) -> dict:
    r = web.post(f"{BASE}/orgs", json={"name": name}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def create_org_user(headers: dict, org_id: str, email: str, display_name: str, role: str) -> dict:
    """Creates a demonstration account in the organisation, or re-joins one that outlived a reset.

    An organisation's removal never deletes accounts, so a second seed finds the account already there; it is
    then given its role in the new organisation instead.

    Args:
        headers: Server administrator headers.
        org_id: The organisation.
        email: Sign-in name.
        display_name: Shown name.
        role: Organisation role.

    Returns:
        The user, with at least `user_id`.

    Raises:
        httpx.HTTPStatusError: On any failure other than "email already in use".
    """
    r = web.post(
        f"{BASE}/orgs/{org_id}/users",
        json={"email": email, "display_name": display_name, "password": PASSWORD, "role": role},
        headers=headers, timeout=30,
    )
    if r.status_code == httpx.codes.CONFLICT:
        found = web.get(f"{BASE}/system/users", params={"search": email}, headers=headers, timeout=30)
        found.raise_for_status()
        user = next(u for u in found.json() if u["email"].lower() == email.lower())
        joined = web.post(
            f"{BASE}/orgs/{org_id}/users/{user['user_id']}/roles",
            json={"user_id": user["user_id"], "role": role}, headers=headers, timeout=30,
        )
        joined.raise_for_status()
        return {"user_id": user["user_id"], "email": email, "display_name": user["display_name"], "roles": [role]}
    r.raise_for_status()
    return r.json()


def create_project(
    headers: dict, org_id: str, name: str, summary: str,
    *, parent_project_id: str | None = None, role_inheritance_mode: str | None = None, can_be_parent: bool = False,
    report_name: str | None = None, template_project_id: str | None = None, is_template: bool = False,
) -> dict:
    payload: dict = {"organization_id": org_id, "name": name, "summary": summary}
    if template_project_id is not None:
        payload["template_project_id"] = template_project_id
    if is_template:
        payload["is_template"] = True
    if report_name is not None:
        payload["report_name"] = report_name
    if parent_project_id is not None:
        payload["parent_project_id"] = parent_project_id
    if role_inheritance_mode is not None:
        payload["role_inheritance_mode"] = role_inheritance_mode
    if can_be_parent:
        payload["can_be_parent"] = True
    r = web.post(f"{BASE}/projects", json=payload, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def add_member_source(
    headers: dict, project_id: str, source_project_id: str,
    mirror_mode: str | None = None, mirror_filter_role: str | None = None,
) -> None:
    """See seed_e2e_dataset.py's identical helper: adds `source_project_id` to `project_id`'s member-source list.
    The source may be any project in the same organisation; `mirror_mode`/`mirror_filter_role` default to
    member_only/None when omitted."""
    payload: dict = {"source_project_id": source_project_id}
    if mirror_mode is not None:
        payload["mirror_mode"] = mirror_mode
    if mirror_filter_role is not None:
        payload["mirror_filter_role"] = mirror_filter_role
    r = web.post(f"{BASE}/projects/{project_id}/member-sources", json=payload, headers=headers, timeout=30)
    r.raise_for_status()


def create_project_group(headers: dict, project_id: str, name: str, role: str) -> dict:
    """Creates a project group, then grants it `role`.

    A project has no default groups, so every group the script demonstrates is created explicitly. A group is
    created bare and each role is a separate grant (as `create_org_group` does); this helper takes one `role`,
    which every seeded group needs, and grants it through the per-group-role endpoint."""
    r = web.post(f"{BASE}/projects/{project_id}/groups", json={"name": name}, headers=headers, timeout=30)
    r.raise_for_status()
    group = r.json()
    r = web.post(
        f"{BASE}/projects/{project_id}/groups/{group['id']}/roles", json={"role": role}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    group["roles"] = [role]
    return group


def add_project_group_source_reference(headers: dict, project_id: str, group_id: str, source_project_id: str) -> None:
    """Adds "this group's members = source_project_id's own direct members"
    to a project group — the second, structurally simpler cross-project
    RBAC mechanism alongside `add_member_source` above (docs/decisions.md)."""
    r = web.post(
        f"{BASE}/projects/{project_id}/groups/{group_id}/members", json={"source_project_id": source_project_id},
        headers=headers, timeout=30,
    )
    r.raise_for_status()


def assign_project_role(headers: dict, project_id: str, user_id: str, role: str) -> None:
    r = web.post(
        f"{BASE}/projects/{project_id}/roles", json={"user_id": user_id, "role": role},
        headers=headers, timeout=30,
    )
    r.raise_for_status()


def place_requirement_in_component(headers: dict, project_id: str, requirement: dict, component_id: str) -> dict:
    """Also places `requirement` in the first category of `component_id` (a further place with an alias code of its
    own) and returns the requirement as the server now holds it."""
    categories = web.get(f"{BASE}/projects/{project_id}/categories", headers=headers, timeout=30).json()
    target = next(c for c in categories if c["component_id"] == component_id and c["id"] != requirement["category_id"])
    r = web.put(
        f"{BASE}/projects/{project_id}/requirements/{requirement['id']}/aliases",
        json={"places": [{"component_id": component_id, "category_id": target["id"]}]}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_component(headers: dict, project_id: str, name: str, prefix: str | None = None) -> dict:
    """Creates a component; a prefix left out is suggested from the name by the server."""
    body = {"name": name} if prefix is None else {"name": name, "prefix": prefix}
    r = web.post(f"{BASE}/projects/{project_id}/components", json=body, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def create_category(headers: dict, project_id: str, component_id: str, name: str, prefix: str | None = None) -> dict:
    """Creates a category; a prefix left out is suggested from the name by the server."""
    body = {"name": name, "component_id": component_id}
    if prefix is not None:
        body["prefix"] = prefix
    r = web.post(f"{BASE}/projects/{project_id}/categories", json=body, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


# Shared category name/prefix vocabulary, reused across a project's components (C-G-07: prefix uniqueness is per
# component, so "Performance"/"PERF" can exist under more than one component).
CATEGORY_DEFS: dict[str, tuple[str, str]] = {
    "FN": ("Functional", "FN"),
    "PERF": ("Performance", "PERF"),
    "SAF": ("Safety", "SAF"),
    "REG": ("Regulatory", "REG"),
    "SEC": ("Security", "SEC"),
    "REL": ("Reliability", "REL"),
}


def create_categories_for_components(
    headers: dict, project_id: str, components: dict[str, dict], component_categories: dict[str, list[str]]
) -> dict[str, dict[str, dict]]:
    """Creates each component's own categories (tree, not a project-wide
    flat list) — `component_categories` maps a component key to the list of
    `CATEGORY_DEFS` keys that component actually uses."""
    return {
        comp_key: {
            cat_key: create_category(headers, project_id, components[comp_key]["id"], *CATEGORY_DEFS[cat_key])
            for cat_key in cat_keys
        }
        for comp_key, cat_keys in component_categories.items()
    }


def create_stage(headers: dict, project_id: str, name: str, workflow_id: str | None = None) -> dict:
    body = {"name": name, **({"workflow_id": workflow_id} if workflow_id else {})}
    r = web.post(f"{BASE}/projects/{project_id}/stages", json=body, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def enable_component_phases(headers: dict, project_id: str) -> None:
    """Turns component phases on, so each component follows its own workflow per stage."""
    r = web.put(f"{BASE}/projects/{project_id}/component-phases-settings", json={"mode": "on"}, headers=headers, timeout=30)
    r.raise_for_status()


def move_component_track(headers: dict, project_id: str, component_id: str, stage_id: str, phase_name: str) -> None:
    """Moves one component's track in a stage to the phase called `phase_name` in the track's own workflow."""
    tracks = web.get(f"{BASE}/projects/{project_id}/component-stages", headers=headers, timeout=30).json()["tracks"]
    track = next(t for t in tracks if t["component_id"] == component_id and t["stage_id"] == stage_id)
    workflow = next(
        w for w in web.get(f"{BASE}/projects/{project_id}/stage-workflows", headers=headers, timeout=30).json()
        if w["id"] == track["workflow_id"]
    )
    phase = next(p for p in workflow["phases"] if p["name"].lower() == phase_name.lower())
    r = web.post(
        f"{BASE}/projects/{project_id}/components/{component_id}/stages/{stage_id}/transition",
        json={"phase_id": phase["id"], "cascade_to_requirements": False}, headers=headers, timeout=30,
    )
    r.raise_for_status()


def schedule_phase(
    headers: dict, project_id: str, stage_id: str, phase_name: str, start: date | None, end: date | None,
    component_id: str | None = None,
) -> None:
    """Sets the expected range of the phase called `phase_name` in the workflow that applies to the stage,
    or to the component's track within it."""
    stage = next(
        st for st in web.get(f"{BASE}/projects/{project_id}/stages", headers=headers, timeout=30).json() if st["id"] == stage_id
    )
    workflow_id = stage["workflow_id"]
    if component_id is not None:
        tracks = web.get(f"{BASE}/projects/{project_id}/component-stages", headers=headers, timeout=30).json()["tracks"]
        workflow_id = next(t for t in tracks if t["component_id"] == component_id and t["stage_id"] == stage_id)["workflow_id"]
    workflow = next(
        w for w in web.get(f"{BASE}/projects/{project_id}/stage-workflows", headers=headers, timeout=30).json() if w["id"] == workflow_id
    )
    phase = next(p for p in workflow["phases"] if p["name"].lower() == phase_name.lower())
    r = web.put(
        f"{BASE}/projects/{project_id}/stages/{stage_id}/phase-plan",
        json={
            "phase_id": phase["id"], "component_id": component_id,
            "expected_from": start.isoformat() if start else None, "expected_to": end.isoformat() if end else None,
        },
        headers=headers, timeout=30,
    )
    r.raise_for_status()


def mark_component_track_not_applicable(headers: dict, project_id: str, component_id: str, stage_id: str) -> None:
    """Marks a stage as not applicable to one component."""
    r = web.patch(
        f"{BASE}/projects/{project_id}/components/{component_id}/stages/{stage_id}/track",
        json={"not_applicable": True}, headers=headers, timeout=30,
    )
    r.raise_for_status()


def create_custom_field(headers: dict, project_id: str, entity_kind: str, name: str, field_type: str, options: list | None = None) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/custom-fields",
        json={"entity_kind": entity_kind, "name": name, "field_type": field_type, "options": options},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def set_requirement_status(
    headers: dict, project_id: str, requirement: dict, status_value: str,
    *, review_date: str | None = None, reviewer_id: str | None = None,
    owner: dict | None = None, reviewer: dict | None = None,
) -> dict:
    """Direct edit setting `status` (and optionally a review schedule) on a
    still-unlocked requirement — mirrors what a PM moving a requirement
    through draft -> reviewed -> approved would actually click through.
    `owner` / `reviewer` are `{"type": "user" | "org_group" | "project_group", "id": ...}`; `reviewer_id` is the
    shorthand for a user reviewer. The owner is carried over from the requirement when omitted."""
    body = {
        "name": requirement["name"], "reasoning": requirement["reasoning"], "description": requirement.get("description", ""),
        "clarification": requirement.get("clarification", ""),
        "component_id": requirement["component_id"], "category_id": requirement["category_id"],
        "owner": owner or requirement.get("owner") or {"type": "user", "id": requirement["creator_id"]},
        "status": status_value,
        "custom_fields": requirement.get("custom_fields", {}),
        "change_note": f"Marked {status_value} during scoping.",
    }
    if review_date is not None:
        body["review_date"] = review_date
    if reviewer_id is not None:
        body["reviewer"] = {"type": "user", "id": reviewer_id}
    if reviewer is not None:
        body["reviewer"] = reviewer
    r = web.put(f"{BASE}/projects/{project_id}/requirements/{requirement['id']}", json=body, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def create_tag(headers: dict, project_id: str, name: str, colour: str | None = None) -> dict:
    """Adds a tag to a project's own vocabulary."""
    r = web.post(f"{BASE}/projects/{project_id}/tags", json={"name": name, "colour": colour}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def complete_requirement(headers: dict, project_id: str, requirement_id: str) -> dict:
    """Marks an already-approved requirement completed (C-G-11 overlay
    marker) — returns the updated requirement so callers can refresh their
    local copy's `is_completed`/`completed_at`/`completed_by` rather than
    hand-patching a stale `status` field, now that completing no longer
    changes `status` at all."""
    r = web.post(f"{BASE}/projects/{project_id}/requirements/{requirement_id}/complete", headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def archive_requirement(headers: dict, project_id: str, requirement_id: str) -> None:
    """Ends a requirement (soft-delete, C-A-06). Left ended rather than
    reinstated in the demo dataset so a reviewer has a concrete example
    to click "Reinstate" on."""
    r = web.delete(f"{BASE}/projects/{project_id}/requirements/{requirement_id}", headers=headers, timeout=30)
    r.raise_for_status()


def add_requirement_comment(headers: dict, project_id: str, requirement_id: str, body: str) -> dict:
    r = web.post(f"{BASE}/projects/{project_id}/requirements/{requirement_id}/comments", json={"body": body}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def upload_requirement_attachment(
    headers: dict, project_id: str, requirement_id: str, filename: str, content: bytes,
    content_type: str = "text/plain",
) -> dict:
    """Direct requirement attachment (C-M-02) — one of the three sources
    `GET /projects/{id}/files` (ProjectFilesPage) combines into a
    project-wide file list."""
    r = web.post(
        f"{BASE}/projects/{project_id}/requirements/{requirement_id}/files",
        files={"file": (filename, content, content_type)}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def upload_action_attachment(
    headers: dict, project_id: str, action_id: str, filename: str, content: bytes,
    content_type: str = "application/pdf",
) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/actions/{action_id}/files",
        files={"file": (filename, content, content_type)}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def upload_comment_attachment(
    headers: dict, project_id: str, requirement_id: str, comment_id: str, filename: str,
    content: bytes, content_type: str = "text/plain",
) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/requirements/{requirement_id}/comments/{comment_id}/files",
        files={"file": (filename, content, content_type)}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_change_request(
    headers: dict, project_id: str, *, kind: str, requirement_id: str | None, proposed_name: str,
    proposed_reasoning: str, reason: str, component_id: str | None = None, category_id: str | None = None,
    proposed_links: list[dict] | None = None,
) -> dict:
    """Creates a change request. `proposed_links` are links to create on approval, each
    `{"link_type_id", "direction", "other_type", "other_id"}` read from the requirement's side."""
    body = {
        "kind": kind, "requirement_id": requirement_id, "proposed_name": proposed_name,
        "proposed_reasoning": proposed_reasoning, "reason": reason,
    }
    if proposed_links:
        body["proposed_links"] = proposed_links
    if kind == "modify_requirement":
        # changed_fields records what a MODIFY_REQUIREMENT change request proposes to change (docs/decisions.md, change
        # request field-level tracking); a NEW_REQUIREMENT has no existing version to diff against, so it ignores it.
        body["changed_fields"] = ["name", "reasoning"]
    if component_id:
        body["proposed_component_id"] = component_id
    if category_id:
        body["proposed_category_id"] = category_id
    r = web.post(f"{BASE}/projects/{project_id}/change-requests", json=body, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def create_add_action_change_request(
    headers: dict, project_id: str, requirement_id: str, *,
    action_title: str, action_description: str, action_type_id: str, reason: str, assignee: dict | None = None,
) -> dict:
    """An ADD_ACTION change request —
    only valid once `requirement_id` is already locked (status APPROVED,
    completed or not — C-G-11 completion no longer changes `status`); see
    `create_change_request`'s sibling helpers, which each already require
    the same, for a requirement to target with this."""
    body = {
        "kind": "add_action", "requirement_id": requirement_id, "reason": reason,
        "proposed_action_title": action_title, "proposed_action_description": action_description,
        "proposed_action_type_id": action_type_id, "proposed_action_assignee": assignee,
    }
    r = web.post(f"{BASE}/projects/{project_id}/change-requests", json=body, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def submit_change_request(headers: dict, project_id: str, cr_id: str) -> dict:
    r = web.post(f"{BASE}/projects/{project_id}/change-requests/{cr_id}/submit", headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def decide_change_request(headers: dict, project_id: str, cr_id: str, approve: bool, note: str = "") -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/change-requests/{cr_id}/decide",
        json={"approve": approve, "note": note}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def add_cr_comment(headers: dict, project_id: str, cr_id: str, body: str) -> dict:
    r = web.post(f"{BASE}/projects/{project_id}/change-requests/{cr_id}/comments", json={"body": body}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def cast_vote(headers: dict, project_id: str, cr_id: str, vote: str, comment: str = "") -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/change-requests/{cr_id}/votes",
        json={"vote": vote, "comment": comment}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_cr_task(headers: dict, project_id: str, cr_id: str, description: str, assignee: dict | None = None, due_date: str | None = None) -> dict:
    """Adds a task to a change request; `assignee` is `{"type": "user" | "org_group" | "project_group", "id": ...}`."""
    r = web.post(
        f"{BASE}/projects/{project_id}/change-requests/{cr_id}/tasks",
        json={"description": description, "assignee": assignee, "due_date": due_date},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def set_project_status(headers: dict, project_id: str, status_id: str) -> dict:
    r = web.patch(f"{BASE}/projects/{project_id}", json={"status_id": status_id}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def set_project_terminology(headers: dict, project_id: str, terminology: dict[str, str]) -> dict:
    """Sets a project's per-project terminology overrides (C-C-03) via
    Project Admin's Terminology tab endpoint — demonstrates the feature in
    the manual-demo dataset the same way every other admin-settable field
    here does, rather than leaving every seeded project on the English
    defaults that would otherwise hide it entirely."""
    r = web.put(f"{BASE}/projects/{project_id}/terminology", json={"terminology": terminology}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def set_project_nav_labels(headers: dict, project_id: str, names: dict[str, str]) -> dict:
    """Sets a project's own navigation names (Project Admin's Navigation names panel), keyed by stable navigation
    key, so the manual-demo dataset shows a renamed entry in the navigation, page title and back link."""
    r = web.put(f"{BASE}/projects/{project_id}/nav-labels", json={"names": names}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def set_member_role_visibility(headers: dict, project_id: str, visibility: str | None) -> dict:
    """Sets who may see the project's members' roles (`managers` or `members`; `None` follows the organisation), so the
    manual-demo dataset shows a project whose viewers read the members' roles in its settings."""
    r = web.put(f"{BASE}/projects/{project_id}/member-role-visibility", json={"visibility": visibility}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def add_overview_widgets(headers: dict, project_id: str, widgets: list[dict]) -> dict:
    """Puts widgets ahead of the built-in overview layout (Customise overview), so the manual-demo dataset shows a
    configured gauge and a filtered record count beside the standard tiles and charts."""
    layout = web.get(f"{BASE}/projects/{project_id}/overview-layout", headers=headers, timeout=30)
    layout.raise_for_status()
    r = web.put(
        f"{BASE}/projects/{project_id}/overview-layout",
        json={"scope": layout.json()["scope"], "widgets": [*widgets, *layout.json()["widgets"]]}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_announcement(
    headers: dict, org_id: str, *, title: str, body: str, severity: str = "information", show_on_login: bool = False,
) -> dict:
    """Creates an organisation message (Organisation Admin's Messages group), so the manual-demo dataset shows the
    banner every member sees after signing in. Plain text only, with no web address."""
    r = web.post(
        f"{BASE}/orgs/{org_id}/announcements",
        json={"title": title, "body": body, "severity": severity, "show_on_login": show_on_login},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def publish_org_policy(headers: dict, org_id: str, title: str, paragraphs: list[str]) -> None:
    """Writes and publishes an organisation policy (Organisation Admin's Policies group), so the manual-demo dataset shows
    the organisation's section on the Policies page to every member. No audience: every member reads it."""
    body = {"type": "doc", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": text}]} for text in paragraphs
    ]}
    created = web.post(f"{BASE}/orgs/{org_id}/policies", json={"title": title, "body": body}, headers=headers, timeout=30)
    created.raise_for_status()
    web.post(
        f"{BASE}/orgs/{org_id}/policies/{created.json()['id']}/publish", json={"change_note": "Demonstration text"}, headers=headers,
        timeout=30,
    ).raise_for_status()


def publish_server_policy(headers: dict, key: str, heading: str, paragraphs: list[str]) -> None:
    """Writes and publishes a built-in server policy (Server Management's Policies group), so the manual-demo dataset
    shows the Policies page and the login-page link. A policy that already exists is left as it is."""
    body = {"type": "doc", "content": [
        {"type": "heading", "attrs": {"level": 1}, "content": [{"type": "text", "text": heading}]},
        *({"type": "paragraph", "content": [{"type": "text", "text": text}]} for text in paragraphs),
    ]}
    created = web.post(f"{BASE}/system/policies", json={"key": key, "body": body}, headers=headers, timeout=30)
    if created.status_code == 409:
        return
    created.raise_for_status()
    web.post(
        f"{BASE}/system/policies/{created.json()['id']}/publish", json={"change_note": "Demonstration text"}, headers=headers, timeout=30,
    ).raise_for_status()


def create_org_dashboard(
    headers: dict, org_id: str, name: str, widgets: list[dict], viewer_user_ids: list[str] | None = None,
) -> dict:
    """Adds an organisation dashboard page with the given widgets, optionally limited to some users (an organisation
    administrator always sees every page), so the manual-demo dataset shows a second page and a restricted one."""
    created = web.post(f"{BASE}/orgs/{org_id}/dashboards", json={"name": name}, headers=headers, timeout=30)
    created.raise_for_status()
    page_id = created.json()["dashboard"]["id"]
    saved = web.put(
        f"{BASE}/orgs/{org_id}/dashboards/{page_id}/layout", json={"scope": "this", "widgets": widgets}, headers=headers, timeout=30,
    )
    saved.raise_for_status()
    if viewer_user_ids:
        limited = web.put(
            f"{BASE}/orgs/{org_id}/dashboards/{page_id}",
            json={"viewers": [{"type": "user", "id": user_id} for user_id in viewer_user_ids]}, headers=headers, timeout=30,
        )
        limited.raise_for_status()
    return saved.json()


def create_link_type(
    headers: dict, org_id: str, *, forward_name: str, reverse_name: str, flow: str = "none",
    allowed_source_types: list[str] | None = None, allowed_target_types: list[str] | None = None,
) -> dict:
    """`flow` says where the link's target sits in a traceability chain: "forward_is_upstream",
    "forward_is_downstream" or "none" (see `models.enums.LinkFlow`). `allowed_source_types` /
    `allowed_target_types` restrict which artefact types the link may run from / to (`None` = any)."""
    r = web.post(
        f"{BASE}/orgs/{org_id}/link-types",
        json={
            "forward_name": forward_name, "reverse_name": reverse_name, "flow": flow,
            "allowed_source_types": allowed_source_types, "allowed_target_types": allowed_target_types,
        },
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


REQUIREMENTS_BY_COMPONENT_AND_CATEGORY_LAYOUT = {
    "schema_version": 1, "family": "document", "orientation": "portrait",
    "nodes": [
        {"type": "heading", "text": "{{report_title}}"},
        {
            "type": "group", "source": {"record_type": "requirement"}, "by": "component", "as": "comp",
            "children": [
                {
                    "type": "group", "source": {"group": "comp"}, "by": "category", "as": "cat",
                    "children": [
                        {"type": "heading", "level": 2, "text": "{{comp.value}} - {{cat.value}} ({{cat.count}})"},
                        {
                            "type": "table", "source": {"group": "cat", "sort": [{"field": "title"}]},
                            "columns": [{"field": "code", "label": "Code"}, {"field": "title", "label": "Requirement"}],
                        },
                    ],
                },
            ],
        },
    ],
}


REQUIREMENTS_BY_COMPONENT_LAYOUT = {
    "schema_version": 1, "family": "document", "orientation": "portrait",
    "nodes": [
        {"type": "heading", "text": "{{report_title}}"},
        {"type": "text", "text": "Requirements of **{{project_name}}** by component, generated {{generated_on}}."},
        {
            "type": "group", "source": {"record_type": "requirement"}, "by": "component", "as": "comp",
            "children": [
                {"type": "heading", "level": 2, "text": "{{comp.value}} ({{comp.count}})"},
                {
                    "type": "table", "source": {"group": "comp", "sort": [{"field": "title"}]},
                    "columns": [{"field": "code", "label": "Code"}, {"field": "title", "label": "Requirement"}],
                    "empty_text": "No requirements.",
                },
            ],
        },
    ],
}


REQUIREMENTS_HANDBOOK_LAYOUT = {
    "schema_version": 1, "family": "document", "orientation": "portrait",
    "header": {"left": "{{organisation}}", "right": "{{generated_on}}"},
    "footer": {"left": "{{report_title}}", "right": "Page {{page}} of {{pages}}"},
    "nodes": [
        {"type": "heading", "text": "{{report_title}}"},
        {"type": "text", "text": "Requirements of **{{project_name}}** by component, generated {{generated_on}}."},
        {"type": "contents", "title": "Contents", "levels": 2, "new_page": True},
        {
            "type": "group", "source": {"record_type": "requirement"}, "by": "component", "as": "comp",
            "children": [
                {"type": "heading", "level": 2, "text": "{{comp.value}} ({{comp.count}})"},
                {
                    "type": "table", "source": {"group": "comp", "sort": [{"field": "title"}]},
                    "columns": [{"field": "code", "label": "Code"}, {"field": "title", "label": "Requirement"}],
                    "empty_text": "No requirements.",
                },
            ],
        },
    ],
}


REQUIREMENTS_BY_CATEGORY_LAYOUT = {
    "schema_version": 1, "family": "document", "orientation": "portrait",
    "variables": [
        {
            "name": "categories", "type": "enum", "multiple": True, "label": "Categories",
            "source": {"record_type": "requirement", "field": "category"},
        },
    ],
    "nodes": [
        {"type": "heading", "text": "{{report_title}}"},
        {"type": "text", "text": "Requirements of **{{project_name}}** in the chosen categories: {{var.categories}}."},
        {
            "type": "table",
            "source": {
                "record_type": "requirement", "sort": [{"field": "title"}],
                "where": [{"field": "category", "op": "in", "value": {"var": "categories"}}],
            },
            "columns": [{"field": "code", "label": "Code"}, {"field": "category", "label": "Category"}, {"field": "title", "label": "Requirement"}],
            "empty_text": "No requirements in these categories.",
        },
    ],
}


CONTEXT_OVERVIEW_LAYOUT = {
    "schema_version": 1, "family": "document", "orientation": "landscape",
    "nodes": [
        {"type": "heading", "text": "{{report_title}}"},
        {"type": "text", "text": "Context & Strategy for **{{project_name}}**, built from report widgets."},
        {"type": "heading", "level": 2, "text": "Headline figures"},
        {"type": "widget", "key": "context_strategy.summary.figures", "params": {"stale_months": 12}},
        {"type": "heading", "level": 2, "text": "Pain Points by type and status"},
        {"type": "text", "text": "Open and closed Pain Points, as counted by the Pain Point coverage report."},
        {"type": "widget", "key": "context_strategy.pain-point-coverage.matrix", "empty_text": "No Pain Points yet."},
    ],
}


DESIGN_FORMULAE_LAYOUT = {
    "schema_version": 1, "family": "document", "orientation": "portrait",
    "nodes": [
        {"type": "heading", "text": "{{report_title}}"},
        {"type": "text", "text": "Design formulae for **{{project_name}}**. The stress \\(\\sigma = F / A\\) must stay below the yield strength."},
        {"type": "equation", "tex": "\\sigma = \\frac{F}{A}"},
        {"type": "text", "text": "Fatigue life follows $$N = \\left(\\frac{S_f}{\\sigma_a}\\right)^{1/b}$$"},
        {"type": "equation", "tex": "\\sum_{i=1}^{n} w_i x_i \\leq \\sqrt{\\frac{m}{k}}"},
    ],
}


DECISION_DOCUMENTS_LAYOUT = {
    "schema_version": 1, "family": "document", "orientation": "portrait",
    "nodes": [
        {"type": "heading", "text": "{{report_title}}"},
        {
            "type": "if", "when": {"module": "decisions"}, "children": [
                {
                    "type": "each", "source": {"record_type": "decision", "sort": [{"field": "code"}]}, "as": "decision",
                    "children": [
                        {"type": "heading", "level": 2, "text": "{{decision.code}} {{decision.title}}"},
                        {"type": "text", "text": "{{decision.decision_statement}}"},
                        {"type": "text", "text": "{{decision.rationale}}"},
                        {"type": "text", "text": "{{decision.document}}"},
                    ],
                },
            ],
        },
    ],
}


PAIN_POINTS_WITH_PICTURES_LAYOUT = {
    "schema_version": 1, "family": "document", "orientation": "portrait",
    "nodes": [
        {"type": "heading", "text": "{{report_title}}"},
        {
            "type": "table", "source": {"record_type": "pain_point", "sort": [{"field": "title"}]},
            "columns": [{"field": "code"}, {"field": "title"}, {"images": {"types": ["png", "jpg"], "max_count": 3}, "label": "Pictures"}],
            "empty_text": "No pain points.",
        },
    ],
}


def evidence_nodes() -> list[dict]:
    """The blocks appended to the Business Requirements Document starter to make the demo version: every Pain Point,
    Decision and Risk with the pictures attached to it and the requirements it is linked to, so the document shows links, pictures
    and (through the requirement text in its own tables) equations. Each part sits in an `if` on its module, as the
    starters' module parts do."""
    def traced(record_type: str, alias: str, module_key: str, heading_text: str, requirement_empty: str) -> dict:
        return {
            "type": "if", "when": {"module": module_key}, "children": [
                {"type": "heading", "level": 2, "text": heading_text},
                {
                    "type": "each", "source": {"record_type": record_type, "sort": [{"field": "code"}]}, "as": alias,
                    "children": [
                        {"type": "heading", "level": 3, "text": "{{" + alias + ".code}} {{" + alias + ".title}}"},
                        {
                            "type": "record_images", "types": ["png", "jpg", "svg"], "max_count": 3, "width": 10, "width_unit": "cm",
                            "caption_source": "file_name", "numbering": "auto",
                        },
                        {
                            "type": "table", "source": {"record_type": "requirement", "linked_from": alias, "sort": [{"field": "code"}]},
                            "columns": [
                                {"field": "code", "label": "Code"}, {"field": "title", "label": "Requirement"},
                                {"field": "status", "label": "Status"},
                            ],
                            "empty_text": requirement_empty,
                        },
                    ],
                },
            ],
        }

    return [
        {"type": "heading", "text": "Evidence and traceability"},
        {"type": "text", "text": "The pictures and diagrams attached to each record, with the requirements it is linked to."},
        traced("pain_point", "pp", "context_strategy", "Pain Points", "No requirement is linked to this Pain Point."),
        traced("decision", "dc", "decisions", "Decisions", "No requirement is linked to this Decision."),
        traced("risk", "rk", "risk_management", "Risks", "No requirement is linked to this Risk."),
    ]


def illustrated_brd_tree(starter_tree: dict) -> dict:
    """The Business Requirements Document starter's tree with `evidence_nodes` after its own sections."""
    return {**starter_tree, "nodes": [*starter_tree["nodes"], *evidence_nodes()]}


def create_illustrated_brd(headers: dict, org_id: str) -> dict:
    """Creates the organisation layout 'Business Requirements Document (with evidence)': a copy of the starter Business
    Requirements Document with `evidence_nodes` after its own sections."""
    layouts = web.get(f"{BASE}/orgs/{org_id}/report-layouts", headers=headers, timeout=30)
    layouts.raise_for_status()
    starter = next(layout for layout in layouts.json() if layout["name"] == "Business Requirements Document")
    detail = web.get(f"{BASE}/orgs/{org_id}/report-layouts/{starter['id']}", headers=headers, timeout=30)
    detail.raise_for_status()
    return create_report_layout(
        headers, f"/orgs/{org_id}", "Business Requirements Document (with evidence)",
        "The Business Requirements Document with each Pain Point, Decision and Risk, its attached pictures and diagrams, and the "
        "requirements linked to it.",
        illustrated_brd_tree(detail.json()["current"]["tree"]), folder="Handover",
    )


def create_report_layout(headers: dict, path: str, name: str, description: str, tree: dict, folder: str = "") -> dict:
    """Creates a custom report layout at one tier: `/orgs/{id}` or `/projects/{id}` (followed by `/report-layouts`), filed
    under `folder` in the Reports picker (up to three levels, `A/B`)."""
    r = web.post(
        f"{BASE}{path}/report-layouts",
        json={"name": name, "description": description, "folder": folder, "family": "document", "tree": tree},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def save_report_layout_draft(headers: dict, path: str, layout: dict, tree: dict) -> None:
    """Leaves unpublished work on a layout: writes `tree` into its shared draft (based on the layout's current version), so the
    designer opens on the draft with its notice. `path` is `/orgs/{id}` or `/projects/{id}`."""
    r = web.put(
        f"{BASE}{path}/report-layouts/{layout['id']}/draft",
        json={"tree": tree, "base_version": layout["current_version"], "revision": 0}, headers=headers, timeout=30,
    )
    r.raise_for_status()


#: The product mark: white on transparent, so a report places it on a coloured shape. Kept beside this script (not read from the
#: repository root) so a container build, which copies only `backend/`, finds it.
LOGO_PATH = Path(__file__).parent / "data" / "logo.svg"


def upload_report_image(headers: dict, path: str, file_path: Path, content_type: str) -> dict:
    """Adds a picture to a report image library at one tier: `/orgs/{id}` or `/projects/{id}` (followed by `/report-images`)."""
    r = web.post(
        f"{BASE}{path}/report-images", files={"file": (file_path.name, file_path.read_bytes(), content_type)}, headers=headers,
        timeout=30,
    )
    r.raise_for_status()
    return r.json()


def project_overview_with_logo_layout(logo_file_id: str) -> dict:
    """A cover banner (the product logo, white on transparent, in front of a plate in the layout's own `plate` colour, a shade of
    the report accent) over the project name and a short requirements table. Both pictures are laid over the page beside the
    title, measured from the title's paragraph, so the title stays readable.

    It also shows the fonts and colours settings: its own colour scheme (`plate`, `highlight`; the organisation's `alert` and
    `success` stay available), a serif body, sans headings in the plate colour, an italic footer with the page numbers, and
    a header showing the cell settings: the organisation name in a fixed 30 % cell, the others fitting their content, all top
    aligned but the date at the bottom. Its table headings take the plate colour once, from the layout (`table_header_fill`), with the
    text colour left automatic.
    """
    return {
        "schema_version": 1, "family": "document", "orientation": "portrait",
        "palette": [{"name": "plate", "colour": "accent_dark"}, {"name": "highlight", "colour": "#b45309"}],
        "styles": {"body": {"font": "serif", "size": 11}, "headings": {"font": "sans", "colour": "plate"}},
        "table_header_fill": "plate",
        "header": {
            "left": "{{organisation}}", "centre": "{{report_title}}", "right": "{{generated_on}}",
            "left_width": "30%", "valign": "top", "right_valign": "bottom", "colour": "plate",
        },
        "footer": {"left": "*{{project_report_name}}*", "right": "*Page {{page}} of {{pages}}*", "colour": "plate"},
        "nodes": [
            {
                "type": "shape", "shape": "rounded", "fill": "plate", "width": 5, "height": 2.5, "alt": "",
                "placement": "behind", "anchor": "paragraph", "offset_x": 12, "offset_y": 0,
            },
            {
                "type": "image", "file": logo_file_id, "alt": "Solstice Robotics logo", "height": 1.75, "height_unit": "cm",
                "placement": "front", "anchor": "paragraph", "offset_x": 12.75, "offset_y": 0.375,
            },
            {"type": "heading", "text": "{{project_name}}"},
            {"type": "text", "text": "Requirements overview, generated {{generated_on}}."},
            {"type": "heading", "level": 2, "text": "Requirements"},
            {
                "type": "table", "source": {"record_type": "requirement", "sort": [{"field": "code"}]},
                "columns": [{"field": "code", "label": "Code"}, {"field": "title", "label": "Requirement"}, {"field": "status", "label": "Status"}],
                "empty_text": "No requirements.",
            },
        ],
    }


def with_snippets(headers: dict, path: str, tree: dict, snippets: list[tuple[str, int | None]]) -> dict:
    """The layout tree with built-in report snippets inserted, as the designer's Insert snippet does: each `(key, index)` goes at
    that position in the layout's blocks (`None`: the end). `path` is `/orgs/{id}` or `/projects/{id}`."""
    for key, index in snippets:
        target = {"container": "nodes"} | ({} if index is None else {"index": index})
        r = web.post(
            f"{BASE}{path}/report-layouts/snippets/{key}/apply", json={"tree": tree, "target": target}, headers=headers, timeout=30,
        )
        r.raise_for_status()
        body = r.json()
        if not body["ok"]:
            raise RuntimeError(f"Snippet {key} was refused: {body['errors']}")
        tree = body["tree"]
    return tree


def hide_report_layout(headers: dict, project_id: str, layout_id: str) -> None:
    """Hides an inherited report layout in one project."""
    r = web.put(
        f"{BASE}/projects/{project_id}/report-layouts/{layout_id}/visibility", json={"hidden": True}, headers=headers, timeout=30,
    )
    r.raise_for_status()


def create_report_snippet(
    headers: dict, path: str, name: str, description: str, tree: dict, *, start: int, count: int = 1, category: str = "House style",
) -> dict:
    """Saves blocks `start` to `start + count` of a layout tree as a report snippet at one tier: `/orgs/{id}` or `/projects/{id}`
    (followed by `/report-snippets`)."""
    r = web.post(
        f"{BASE}{path}/report-snippets",
        json={
            "name": name, "description": description, "category": category, "tree": tree,
            "selection": {"container": "nodes", "start": start, "count": count},
        },
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_report_pack(headers: dict, path: str, name: str, description: str, definition: dict, folder: str = "") -> dict:
    """Creates a report pack at one tier: `/orgs/{id}` or `/projects/{id}` (followed by `/report-packs`), filed under `folder`."""
    r = web.post(
        f"{BASE}{path}/report-packs", json={"name": name, "description": description, "folder": folder, "definition": definition},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_report_pack_set(headers: dict, path: str, pack_id: str, name: str, values: dict) -> dict:
    """Saves a variable set with a report pack (`/orgs/{id}` or `/projects/{id}` followed by `/report-packs/{id}/sets`)."""
    r = web.post(f"{BASE}{path}/report-packs/{pack_id}/sets", json={"name": name, "values": values}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def create_project_link_type(
    headers: dict, project_id: str, *, forward_name: str, reverse_name: str, flow: str = "none",
) -> dict:
    """A link type local to one project (usable there and in every sub-project)."""
    r = web.post(
        f"{BASE}/projects/{project_id}/link-types",
        json={"forward_name": forward_name, "reverse_name": reverse_name, "flow": flow}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def set_link_type_visibility(headers: dict, project_id: str, link_type_id: str, hidden: bool) -> dict:
    """Hides (or re-shows) a link type for a project and the sub-projects under it; links already using it keep showing."""
    r = web.put(
        f"{BASE}/projects/{project_id}/link-types/{link_type_id}/visibility", json={"hidden": hidden}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_requirement_link(headers: dict, project_id: str, requirement_id: str, target_requirement_id: str, link_type_id: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/requirements/{requirement_id}/links",
        json={"target_requirement_id": target_requirement_id, "link_type_id": link_type_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_and_link_action(
    headers: dict, project_id: str, requirement_id: str, *, title: str, description: str, action_type_id: str,
    assignee: dict | None = None, due_date: str | None = None,
) -> dict:
    """Creates an action and links it to a requirement; `assignee` is a principal reference (user or group)."""
    r = web.post(
        f"{BASE}/projects/{project_id}/requirements/{requirement_id}/actions/create-and-link",
        json={
            "title": title, "description": description, "action_type_id": action_type_id,
            "assignee": assignee, "due_date": due_date,
        },
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def link_action(headers: dict, project_id: str, requirement_id: str, action_id: str) -> None:
    r = web.post(
        f"{BASE}/projects/{project_id}/requirements/{requirement_id}/actions", json={"action_id": action_id},
        headers=headers, timeout=30,
    )
    r.raise_for_status()


def set_action_outcome(headers: dict, project_id: str, action: dict, outcome_status: str) -> dict:
    """Records the action's result (`completed` as Passed, `failed` as Failed) for every requirement it serves."""
    result = {"completed": "passed", "failed": "failed"}[outcome_status]
    served = web.get(f"{BASE}/projects/{project_id}/actions/{action['id']}/requirements", headers=headers, timeout=30)
    served.raise_for_status()
    uses = [r["id"] for r in served.json()] or [None]
    latest = action
    for requirement_id in uses:
        r = web.put(
            f"{BASE}/projects/{project_id}/actions/{action['id']}/results",
            json={"requirement_id": requirement_id, "result": result}, headers=headers, timeout=30,
        )
        r.raise_for_status()
        latest = r.json()
    return latest


def add_action_comment(headers: dict, project_id: str, action_id: str, body: str) -> dict:
    r = web.post(f"{BASE}/projects/{project_id}/actions/{action_id}/comments", json={"body": body}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def archive_action(headers: dict, project_id: str, action_id: str) -> None:
    """Ends a requirement action. Left ended rather than reinstated in
    the demo dataset so a reviewer has a concrete example to click
    "Reinstate" on."""
    r = web.post(f"{BASE}/projects/{project_id}/actions/{action_id}/archive", headers=headers, timeout=30)
    r.raise_for_status()


def set_report_look(
    headers: dict, org_id: str, *, accent_color_hex: str, footer_text: str, include_cover_page: bool = True,
) -> None:
    """Sets the organisation's one report look: accent colour and logo (Branding), footer and cover page (Configuration).

    The advanced-settings endpoint replaces the settings it is given, so the current ones are read and sent back.
    """
    r = web.put(
        f"{BASE}/orgs/{org_id}/branding",
        json={
            "report_accent_color_hex": accent_color_hex, "report_include_logo": False,
            # The organisation's named report colours: layouts with no scheme of their own resolve a colour name by them.
            "report_colour_scheme": [{"name": "alert", "colour": "#B42318"}, {"name": "success", "colour": "#067647"}],
        },
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    r = web.get(f"{BASE}/orgs/{org_id}/advanced-settings", headers=headers, timeout=30)
    r.raise_for_status()
    current = r.json()
    for read_only in ("report_output_default_retention_days", "report_output_max_retention_days"):
        current.pop(read_only, None)
    current.update(report_footer_text=footer_text, report_include_cover_page=include_cover_page)
    web.put(f"{BASE}/orgs/{org_id}/advanced-settings", json=current, headers=headers, timeout=30).raise_for_status()


def create_compliance_version(headers: dict, org_id: str, standard_id: str, *, version_label: str = "1.0", change_note: str = "") -> dict:
    """Creates an additional (second, third, ...) version of an
    already-existing standard. Not used for a standard's first version —
    that one is created alongside the standard itself by
    `create_compliance_standard` (see its own docstring)."""
    r = web.post(
        f"{BASE}/orgs/{org_id}/modules/compliance/standards/{standard_id}/versions",
        json={"version_label": version_label, "change_note": change_note}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


DRONE_REQUIREMENTS = [
    # (name, reasoning, component_key, category_key, status, extra)
    ("Acquire GPS position lock within 5 seconds of power-on in open-sky conditions",
     "Field operators need to begin a mission almost immediately after power-on; a slow GPS "
     "acquisition directly extends time-on-site for every inspection, which is billed by the hour "
     "on most customer contracts.", "AV", "PERF", "approved", {}),
    ("Autonomously return to launch point when battery charge falls below 15%",
     "Loss-of-aircraft incidents from battery exhaustion are the single largest driver of hull "
     "insurance claims across the fleet to date; an automatic return-to-home at a conservative "
     "threshold removes reliance on the operator noticing in time. The threshold must cover the return energy "
     "\\(E_{rth} = P_{cruise} \\cdot \\frac{d}{v}\\) from the furthest point of the route, plus the reserve.",
     "FW", "SAF", "approved", {}),
    ("Provide a minimum flight time of 42 minutes at an 800g payload",
     "42 minutes covers the median inspection route length (per Q3 fleet telemetry) with enough "
     "margin for a return-to-home from the furthest point on the route without requiring a battery swap. "
     "Hover endurance follows from the battery energy and the hover power draw, \\(t = \\frac{E_{batt}}{P_{hover}}\\), "
     "so the target \\(t \\geq 42\\) min fixes the battery capacity for a given airframe.",
     "PR", "PERF", "approved", {}),
    ("Withstand sustained wind gusts of up to 45 km/h without loss of stability",
     "Coastal and offshore inspection sites regularly see gusts in this range; grounding the fleet "
     "below this threshold would make several existing customer sites unviable. The gust load scales with the "
     "dynamic pressure \\(q = \\tfrac{1}{2}\\rho v^{2}\\), and 45 km/h is \\(v = 12.5\\) m/s.", "AF", "FN", "under_review", {}),
    ("Stream live video telemetry to the ground station at a minimum of 24fps",
     "Below 24fps, operators reported difficulty judging distance to structures during close-approach "
     "inspection manoeuvres in the beta program.", "AV", "FN", "under_review", {}),
    ("Log all flight-critical state transitions to onboard non-volatile storage",
     "Required for post-incident analysis and is also a precondition for the Part 107 remote ID "
     "compliance work below — investigators expect a retrievable flight log independent of the "
     "telemetry uplink.", "FW", "REG", "approved", {}),
    ("Support geofencing with a configurable no-fly boundary",
     "Several customer sites are adjacent to controlled airspace; a configurable boundary lets us "
     "onboard those sites without a bespoke firmware build per customer.", "FW", "SAF", "under_review", {}),
    ("Trigger an audible and visual alert prior to autonomous landing",
     "Ground crew and bystanders need advance warning before an unattended landing, particularly on "
     "sites with pedestrian traffic near the landing pad.", "AV", "SAF", "draft", {}),
    ("Operate in ambient temperatures between -10C and 45C",
     "Covers the full range of currently contracted inspection sites, from northern wind-farm sites "
     "in winter to desert solar sites in summer.", "AF", "FN", "draft", {}),
    ("Support firmware updates over a secure, authenticated wireless connection",
     "Field firmware updates currently require physically retrieving each aircraft; a secure "
     "over-the-air path is the single biggest lever on fleet maintenance cost identified in the "
     "2026 planning review.", "FW", "FN", "draft", {}),
    ("Complete pre-flight diagnostic checks in under 20 seconds",
     "Operator feedback consistently flags pre-flight checks as the most time-pressured part of a "
     "site visit when weather windows are short.", "AV", "PERF", "draft", {"review_in_days": -4}),
    ("Broadcast Part 107 remote identification per FAA requirements",
     "Regulatory requirement for continued commercial operation in U.S. airspace; non-negotiable "
     "for the fleet to remain airworthy past the compliance deadline.", "FW", "REG", "complete", {}),
]


CLOUD_REQUIREMENTS = [
    ("Authenticate all API requests using short-lived, signed access tokens",
     "Long-lived credentials were identified as a risk during the last customer security "
     "questionnaire; short-lived signed tokens bound the blast radius of any single leaked credential.",
     "API", "SEC", "approved", {}),
    ("Respond to authenticated read requests within 200ms at the 95th percentile under nominal load",
     "The live-tracking view in the web dashboard polls this endpoint continuously during an active "
     "flight; anything slower produces visibly stale drone positions on screen.", "API", "PERF", "approved", {}),
    ("Ingest telemetry from up to 500 concurrent drones without data loss",
     "500 concurrent aircraft is 3x current peak fleet utilisation, sized against the sales team's "
     "12-month fleet growth forecast.", "DP", "PERF", "approved", {}),
    ("Display live drone telemetry with end-to-end latency under 2 seconds",
     "Operators use the dashboard as a secondary situational-awareness view during flight; latency "
     "beyond a couple of seconds undermines trust in it as a safety backstop.", "WD", "FN", "under_review", {}),
    ("Retain raw flight telemetry for a minimum of 12 months",
     "Matches the retention period referenced in customer inspection-report contracts and gives a "
     "full seasonal cycle of history for trend analysis.", "DP", "FN", "under_review", {"review_in_days": -2}),
    ("Provide role-based access control scoped to individual fleets",
     "Several customers operate as resellers with their own sub-customers and need to restrict each "
     "sub-customer's users to only their own aircraft.", "API", "SEC", "approved", {}),
    ("Support exporting flight logs in CSV and KML formats",
     "CSV covers most customers' existing spreadsheet-based reporting workflows; KML is the format "
     "requested by name in two active enterprise deals for import into their own GIS tooling.",
     "WD", "FN", "draft", {}),
    ("Maintain 99.9% API availability measured monthly",
     "99.9% is the availability figure already committed to in the current enterprise SLA template; "
     "this requirement exists so engineering is held to the same number sales is quoting.", "API", "REL", "under_review", {}),
    ("Automatically flag telemetry anomalies indicative of sensor failure",
     "Early detection of a degrading sensor lets maintenance schedule a repair before it causes an "
     "in-flight incident, rather than discovering it during post-flight review.", "DP", "FN", "draft", {}),
    ("Encrypt all telemetry data at rest",
     "Flight telemetry can reveal customer site layouts and operating patterns; encryption at rest "
     "is a standing commitment in the current data processing addendum template.", "DP", "SEC", "approved", {}),
    ("Support two-factor authentication for all user accounts",
     "Account takeover was the top risk flagged in the most recent customer security review of the "
     "platform.", "WD", "SEC", "draft", {}),
    ("Provide a status page reflecting real-time system health",
     "Reduces inbound support load during incidents — customers currently have no way to self-serve "
     "check whether an issue is on our side before opening a ticket.", "API", "REL", "draft", {}),
]


AVIONICS_REQUIREMENTS = [
    # (name, reasoning, component_key, category_key, status, extra)
    ("Fuse GPS, IMU, and barometric altitude into a single position estimate at 50Hz",
     "The flight controller consumes a single blended estimate rather than raw sensor feeds — fusing "
     "at 50Hz keeps the control loop within the latency budget the airframe stability model assumes.",
     "SN", "PERF", "approved", {}),
    ("Detect and flag GPS spoofing via cross-check against IMU dead-reckoning",
     "A diverging GPS/IMU solution beyond the expected drift envelope is the leading indicator of "
     "spoofing seen in the fleet's incident reports to date; flagging it lets the flight controller "
     "fall back to dead-reckoning rather than trusting a compromised fix.", "SN", "SAF", "under_review", {}),
    ("Report sensor self-test results to the ground station on every power-on",
     "Field crews currently only discover a degraded sensor mid-flight; surfacing self-test results "
     "at power-on lets them stand down before launch instead.", "SN", "FN", "draft", {}),
]


REQUIREMENT_DESCRIPTIONS: dict[str, str] = {
    # The requirement statement (what the document prints in its Description column), keyed by requirement name. Formulas
    # are written between \\( and \\), as in any record text.
    "Acquire GPS position lock within 5 seconds of power-on in open-sky conditions":
        "The aircraft shall report a valid three-dimensional position fix no later than \\(t_{fix} = 5\\) s after power-on, "
        "with at least 8 satellites in view and an unobstructed sky.",
    "Autonomously return to launch point when battery charge falls below 15%":
        "When the remaining charge \\(C\\) falls below \\(0.15\\,C_{full}\\), the flight controller shall abandon the "
        "mission and fly the aircraft back to the launch point without operator input.",
    "Provide a minimum flight time of 42 minutes at an 800g payload":
        "With an 800 g payload the aircraft shall hover for at least \\(t = \\frac{E_{batt}}{P_{hover}} \\geq 42\\) minutes "
        "at sea level and 20 \u00b0C.",
    "Withstand sustained wind gusts of up to 45 km/h without loss of stability":
        "The aircraft shall hold its position within 1 m in gusts up to \\(v = 12.5\\) m/s (45 km/h), a dynamic pressure of "
        "\\(q = \\tfrac{1}{2}\\rho v^{2} \\approx 96\\) Pa.",
    "Stream live video telemetry to the ground station at a minimum of 24fps":
        "The video link shall deliver at least 24 frames per second to the ground station for the whole flight.",
    "Log all flight-critical state transitions to onboard non-volatile storage":
        "Every change of flight mode, arming state and failsafe shall be written with its time to non-volatile storage "
        "before the change takes effect.",
    "Support geofencing with a configurable no-fly boundary":
        "The operator shall be able to load a polygonal no-fly boundary, and the aircraft shall refuse to cross it.",
    "Trigger an audible and visual alert prior to autonomous landing":
        "The aircraft shall sound a tone and flash its lights for at least 5 s before any landing it starts without operator input.",
    "Operate in ambient temperatures between -10C and 45C":
        "The aircraft shall meet every performance requirement for ambient temperatures \\(T\\) with "
        "\\(-10 \\leq T \\leq 45\\) \u00b0C.",
    "Support firmware updates over a secure, authenticated wireless connection":
        "The aircraft shall accept a firmware image over the wireless link only when the image is signed by the manufacturer.",
    "Complete pre-flight diagnostic checks in under 20 seconds":
        "The pre-flight diagnostic sequence shall finish and report its result within \\(t = 20\\) s of the operator starting it.",
    "Broadcast Part 107 remote identification per FAA requirements":
        "The aircraft shall broadcast its identity, position and control-station location at least once per second, as the "
        "FAA remote identification rule requires.",
    "Authenticate all API requests using short-lived, signed access tokens":
        "Every API request shall carry a signed access token that expires within 15 minutes of issue.",
    "Respond to authenticated read requests within 200ms at the 95th percentile under nominal load":
        "At nominal load, 95% of authenticated read requests shall complete within 200 ms.",
    "Ingest telemetry from up to 500 concurrent drones without data loss":
        "The platform shall accept telemetry from 500 aircraft at once and lose no accepted message.",
    "Display live drone telemetry with end-to-end latency under 2 seconds":
        "A telemetry value shall appear in the web dashboard within 2 s of the aircraft sending it.",
    "Retain raw flight telemetry for a minimum of 12 months":
        "Raw telemetry shall remain retrievable for at least 12 months after the flight.",
    "Provide role-based access control scoped to individual fleets":
        "A user shall see and control only the fleets their role grants.",
    "Support exporting flight logs in CSV and KML formats":
        "A user shall be able to export a flight log as a CSV file or as a KML file.",
    "Maintain 99.9% API availability measured monthly":
        "The API shall be available for at least 99.9% of each calendar month, which allows no more than about 43 minutes of downtime.",
    "Automatically flag telemetry anomalies indicative of sensor failure":
        "The platform shall flag a flight whose sensor readings leave the expected range for the sensor.",
    "Encrypt all telemetry data at rest":
        "All stored telemetry shall be encrypted with keys the organisation manages.",
    "Support two-factor authentication for all user accounts":
        "Every account shall be able to require a second factor at sign-in.",
    "Provide a status page reflecting real-time system health":
        "A public page shall show the current state of each platform service, updated within 1 minute of a change.",
    "Fuse GPS, IMU, and barometric altitude into a single position estimate at 50Hz":
        "The estimator shall publish one fused position and altitude estimate at \\(f = 50\\) Hz, a period of "
        "\\(T = 1/f = 20\\) ms.",
    "Detect and flag GPS spoofing via cross-check against IMU dead-reckoning":
        "The estimator shall flag the GPS fix as suspect when it differs from the dead-reckoned position by more than the "
        "expected drift.",
    "Report sensor self-test results to the ground station on every power-on":
        "At every power-on the aircraft shall send the result of each sensor's self-test to the ground station.",
}


def seed_project(
    headers: dict, project: dict, components: dict[str, dict], categories: dict[str, dict[str, dict]],
    specs: list[tuple], demo_admin_id: str,
) -> dict[str, dict]:
    by_name = {}
    for name, reasoning, comp_key, cat_key, status_value, extra in specs:
        req = create_requirement(
            headers, project["id"], name=name, reasoning=reasoning, description=REQUIREMENT_DESCRIPTIONS.get(name, ""),
            component_id=components[comp_key]["id"], category_id=categories[comp_key][cat_key]["id"],
        )
        if status_value != "draft":
            review_date = None
            reviewer_id = None
            if "review_in_days" in extra:
                review_date = (date.today() + timedelta(days=extra["review_in_days"])).isoformat()
                reviewer_id = demo_admin_id
            target_status = "completed" if status_value == "complete" else status_value
            if target_status == "completed":
                # C-G-11: completion is an overlay on "approved", not its own status, so `req["status"]` stays
                # "approved" and `req["is_completed"]` carries the intent.
                req = set_requirement_status(headers, project["id"], req, "approved")
                req = complete_requirement(headers, project["id"], req["id"])
            else:
                req = set_requirement_status(headers, project["id"], req, target_status, review_date=review_date, reviewer_id=reviewer_id)
        elif "review_in_days" in extra:
            review_date = (date.today() + timedelta(days=extra["review_in_days"])).isoformat()
            req = set_requirement_status(headers, project["id"], req, "draft", review_date=review_date, reviewer_id=demo_admin_id)
        by_name[name] = req
    return by_name


def set_project_module(headers: dict, project_id: str, module_key: str, enabled: bool) -> None:
    """Sets a project's own switch for a module (a project starts with the organisation's defaults)."""
    r = web.put(
        f"{BASE}/projects/{project_id}/modules/{module_key}/enablement", json={"enabled": enabled}, headers=headers, timeout=30,
    )
    r.raise_for_status()


def resolve_open_question(headers: dict, project_id: str, open_question_id: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/open-questions/{open_question_id}/resolve",
        json={}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_project_guiding_principle_relationship(
    headers: dict, project_id: str, guiding_principle_id: str, *, kind: str, target_id: str
) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/guiding-principles/{guiding_principle_id}/relationships",
        json={"kind": kind, "target_id": target_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_project_open_question_relationship(
    headers: dict, project_id: str, open_question_id: str, *, kind: str, target_id: str
) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/open-questions/{open_question_id}/relationships",
        json={"kind": kind, "target_id": target_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def seed_optional_examples(
    headers: dict, org: dict, *, drone_id: str, admin_user_id: str, engineer_user_id: str, stakeholder_user_id: str,
) -> tuple[dict | None, list[str]]:
    """Seeds what a demonstration shows beyond what the tests and screenshots use.

    Args:
        headers: Authorization headers of the organisation administrator.
        org: The demonstration organisation.
        drone_id: The Falcon-3 project, which the sample notifications point into.
        admin_user_id / engineer_user_id / stakeholder_user_id: The three demonstration personas.

    Returns:
        The counts of the project of this product's own records (`None` when it already existed) and the names of the
        further example templates.

    Raises:
        httpx.HTTPStatusError: If any API call is refused.
    """
    # The project of this product's own records (requirements, decisions, SOC 2 assessment); a module of its own
    # because it loads a large fixture generated from the repository's documents.
    import seed_repo_demo

    repo_counts = seed_repo_demo.seed_repo_demo(
        headers, org, admin_user_id=admin_user_id, member_user_ids=[engineer_user_id, stakeholder_user_id],
    )

    # Four further example templates (Software delivery, Compliance readiness, Research and discovery, Hardware design).
    import seed_template_projects

    seed_template_projects.seed_template_projects(headers, org, owner_id=admin_user_id)

    # One notification of every target kind for the engineer (not the admin, so the headline persona's bell stays tidy).
    from seed_notification_samples import seed_notification_samples

    skipped_kinds = seed_notification_samples("demo.engineer@example.com", org["id"], drone_id)
    if skipped_kinds:
        print(f"No record to point a sample notification at for: {', '.join(skipped_kinds)} (not seeded).")

    # One draft requirement that has had no activity for three weeks, under a stale policy of the project.
    from seed_stale_samples import seed_stale_sample

    components = web.get(f"{BASE}/projects/{drone_id}/categories", headers=headers, timeout=30).json()
    stale_draft = create_requirement(
        headers, drone_id, name="Retain flight logs for audit", reasoning="A draft that has not been looked at since it was raised.",
        component_id=components[0]["component_id"], category_id=components[0]["id"],
    )
    seed_stale_sample(BASE, headers, drone_id, stale_draft["id"])

    # Two service users: one with no token yet, one whose token was issued and revoked.
    from seed_service_users import seed_service_users

    seed_service_users(BASE, headers, org["id"], engineer_user_id)
    return repo_counts, [spec.name for spec in seed_template_projects.SPECS]


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """The command line (`--for-testing`)."""
    parser = argparse.ArgumentParser(description="Seed the demonstration organisation.")
    parser.add_argument(
        "--for-testing", action="store_true",
        help="Seed only what the browser tests and the documentation screenshots use (much faster).",
    )
    return parser.parse_args(argv)


def main(*, for_testing: bool = False) -> None:
    """Seeds the demonstration organisation, unless it already exists.

    Args:
        for_testing: Seed only what the browser tests and the documentation screenshots use: not the project of this
            product's own records, the further example templates, the sample notifications or the service users.

    Raises:
        httpx.HTTPStatusError: If any API call is refused.
    """
    ctx = SeedContext(for_testing=for_testing, password=PASSWORD)
    admin_token = login(ADMIN_EMAIL, ADMIN_PASSWORD)
    h_admin = h(admin_token)
    existing_orgs = web.get(f"{BASE}/orgs", headers=h_admin, timeout=30).json()
    if any(o["name"] == ORG_NAME for o in existing_orgs):
        print(f"Demo dataset already seeded (found {ORG_NAME!r}). Exiting without changes.")
        return
    print(f"Creating organisation {ORG_NAME!r}...")
    org = create_org(h_admin, ORG_NAME)
    print("Creating demo personas...")
    demo_admin = create_org_user(h_admin, org["id"], "demo.admin@example.com", "Jordan Alvarez", "org_admin")
    demo_engineer = create_org_user(h_admin, org["id"], "demo.engineer@example.com", "Priya Natarajan", "member")
    demo_stakeholder = create_org_user(h_admin, org["id"], "demo.stakeholder@example.com", "Sam Whitfield", "member")
    h_pm = h(login("demo.admin@example.com", PASSWORD))
    print("Creating the organisation's stage workflows...")
    outsourced_workflow = create_org_workflow(h_pm, org["id"], "Outsourced work", [
        ("Scoping", "open"), ("Technical scoping", "open"), ("Review board", "review"), ("Tendering", "on_hold"),
        ("Awarded", "locked"), ("In progress", "locked"), ("Completion", "closed"),
    ])
    improvement_workflow = create_org_workflow(h_pm, org["id"], "Continuous improvement", [
        ("Scoping", "open"), ("Implementation ready", "locked"), ("Done", "closed"),
    ])
    print("Publishing the server policies...")
    publish_server_policy(h_admin, "privacy", "How personal data is handled", [
        "This is a demonstration service. It holds only the sample data in this organisation.",
        "Replace this text with the privacy policy of your own service before real use.",
    ])
    publish_server_policy(h_admin, "data", "How records are kept", [
        "Records are kept until a project administrator deletes them.",
        "Replace this text with the data policy of your own service before real use.",
    ])
    print("Publishing an organisation policy...")
    publish_org_policy(
        h_pm, org["id"], "Confidentiality agreement", [
            "Information in this organisation is shared for demonstration only.",
            "Replace this text with your own confidentiality agreement before real use.",
        ],
    )
    print("Posting an organisation message...")
    create_announcement(
        h_pm, org["id"], title="Demonstration data",
        body="Everything in this organisation is sample data; edit or delete it freely.",
    )
    print("Adding organisation dashboards...")
    create_org_dashboard(h_pm, org["id"], "Delivery", [
        {"id": "requirements", "type": "metric_tile", "width": 3, "height": 2, "config": {"metric": "org_requirement_count"}},
        {"id": "by-status", "type": "status_chart", "width": 4, "height": 5, "config": {"metric": "org_projects_by_status", "chart": "pie"}},
        {"id": "note", "type": "text", "width": 5, "height": 3, "config": {"markdown": "Delivery figures across every project."}},
    ])
    create_org_dashboard(h_pm, org["id"], "Engineering", [
        {
            "id": "records", "type": "metric_tile", "width": 3, "height": 2,
            "config": {"metric": "org_record_count", "params": {"record_type": "requirement"}},
        },
    ], viewer_user_ids=[demo_engineer["user_id"]])
    print("Setting the organisation's report look...")
    set_report_look(h_pm, org["id"], accent_color_hex="#0F62FE", footer_text="Solstice Robotics — Confidential")
    print("Setting organisation outgoing-email branding...")
    web.put(
        f"{BASE}/orgs/{org['id']}/branding",
        json={
            "accent_color_hex": None, "header_title": None,
            # The band behind the logo on the sign-in page and in email headers (the demo shows a chosen colour).
            "logo_band_color_hex": "#0B2545",
            # The sign-in page footer rests at the bottom of the window (the platform default is below the card).
            "footer_position": "bottom_of_page",
            "email_footer_company_name": "Solstice Robotics, Inc.",
            "email_footer_website": "https://solsticerobotics.example.com",
            "email_footer_address": "400 Aerodrome Way, Suite 210\nAustin, TX 78701",
        },
        headers=h_pm, timeout=30,
    ).raise_for_status()
    print("Adding a custom requirement link type...")
    # Extends the 12 seeded link types (C-G-09) with an organisation-specific one. `flow` makes the artefact link graph
    # read it as upstream (the superseded one is older); a custom type left at "none" shows as merely related.
    supersedes_link_type = create_link_type(
        h_pm, org["id"], forward_name="Supersedes", reverse_name="Is superseded by", flow="forward_is_upstream"
    )
    # A restricted type: only a requirement may start it and only an action may be its target, so the link
    # panel offers it just for that pair ("Can link from"/"Can link to" in Org Admin's Link types).
    create_link_type(
        h_pm, org["id"], forward_name="Is validated in simulation by", reverse_name="Validates in simulation",
        flow="forward_is_downstream", allowed_source_types=["requirement"], allowed_target_types=["requirement_action"],
    )
    default_link_types = {lt["forward_name"]: lt for lt in web.get(f"{BASE}/orgs/{org['id']}/link-types", headers=h_pm, timeout=30).json()}
    project_statuses = {s["name"]: s for s in web.get(f"{BASE}/orgs/{org['id']}/project-statuses", headers=h_pm, timeout=30).json()}
    print("Creating 'Falcon-3 Inspection Drone'...")
    drone = create_project(
        h_pm, org["id"], "Falcon-3 Inspection Drone",
        "Autonomous multirotor platform for utility and infrastructure visual inspection.",
        # Eligible to be a parent (docs/decisions.md): 'Falcon-3 Avionics
        # Subsystem' below is created as its child — a project must opt in
        # to this before another project can be attached under it.
        can_be_parent=True,
        # The short name the 'Project overview with logo' report prints in its footer.
        report_name="Falcon-3",
    )
    set_project_status(h_pm, drone["id"], project_statuses["Active"]["id"])
    # C-C-03 terminology overrides in hardware-programme vocabulary: "stage" is "Phase", "requirement" is "Spec" and
    # "change_request" is "ECR" (Engineering Change Request); "project", "component" and "category" keep their
    # defaults, showing a partial override.
    set_project_terminology(h_pm, drone["id"], {"stage": "Phase", "requirement": "Spec", "change_request": "ECR"})
    # A renamed navigation entry (its name shows in the navigation and as the page title).
    set_project_nav_labels(h_pm, drone["id"], {"reviews-due": "Scheduled reviews"})
    # Viewers of this project read its members' roles in the project settings; every other project keeps the default
    # (project managers only).
    set_member_role_visibility(h_pm, drone["id"], "members")
    # A configured overview: a gauge on how much is complete (warning below 50%, critical below 25%), a count of the
    # Avionics requirements named by component prefix, and a text note.
    add_overview_widgets(h_pm, drone["id"], [
        {
            "id": "demo-completion", "type": "gauge", "title": "Programme completion", "width": 3, "height": 4, "visible": True,
            "config": {
                "metric": "requirement_completed_percent", "minimum": 0, "maximum": 100, "warning": 50, "critical": 25,
                "direction": "below",
            },
        },
        {
            "id": "demo-avionics", "type": "metric_tile", "title": "Avionics specifications", "width": 3, "height": 2, "visible": True,
            "config": {"metric": "record_count", "params": {"record_type": "requirement", "filters": {"component": ["AV"]}}},
        },
        {
            "id": "demo-note", "type": "text", "title": "Reading this overview", "width": 6, "height": 3, "visible": True,
            "config": {"markdown": "Figures cover **this project only**. The gauge turns to a warning below 50% complete and to critical below 25%."},
        },
    ])
    assign_project_role(h_pm, drone["id"], demo_engineer["user_id"], "stakeholder")
    assign_project_role(h_pm, drone["id"], demo_stakeholder["user_id"], "stakeholder")
    drone_components = {
        "AF": create_component(h_pm, drone["id"], "Airframe", "AF"),
        "PR": create_component(h_pm, drone["id"], "Propulsion", "PR"),
        "AV": create_component(h_pm, drone["id"], "Avionics", "AV"),
        "FW": create_component(h_pm, drone["id"], "Firmware", "FW"),
    }
    # Nested under whichever component each actually appears with in
    # DRONE_REQUIREMENTS below — a real tree, not a project-wide flat list.
    drone_categories = create_categories_for_components(
        h_pm, drone["id"], drone_components,
        {"AV": ["PERF", "FN", "SAF"], "FW": ["SAF", "REG", "FN"], "PR": ["PERF"], "AF": ["FN"]},
    )
    # Further components whose prefixes the server suggests: "Avionics Test Rig" takes ATR and "Antenna Tuning Relay"
    # the numbered ATR2; "Spare Parts" stays empty, so the Structure page shows a component with no categories.
    rig = create_component(h_pm, drone["id"], "Avionics Test Rig")
    create_component(h_pm, drone["id"], "Antenna Tuning Relay")
    create_component(h_pm, drone["id"], "Spare Parts")
    create_category(h_pm, drone["id"], rig["id"], "Bench Calibration")
    create_category(h_pm, drone["id"], rig["id"], "Bench Calibration Reports")
    create_custom_field(h_pm, drone["id"], "requirement", "Risk Level", "list", ["Low", "Medium", "High"])
    drone_preliminary = create_stage(h_pm, drone["id"], "Preliminary Design")
    drone_design = create_stage(h_pm, drone["id"], "Detailed Design")
    drone_validation = create_stage(h_pm, drone["id"], "Verification & Validation", outsourced_workflow["id"])
    transition_stage(h_pm, drone["id"], drone_design["id"], "review")
    # Component phases: Airframe is already in review for the design stage, and the firmware has no
    # separate validation stage of its own (its checks run with the avionics).
    enable_component_phases(h_pm, drone["id"])
    move_component_track(h_pm, drone["id"], drone_components["AF"]["id"], drone_design["id"], "review")
    mark_component_track_not_applicable(h_pm, drone["id"], drone_components["FW"]["id"], drone_validation["id"])
    # Phase schedule: the design review has run past its expected end (an overdue reminder), the next phase starts
    # within the lead time (an upcoming reminder), Airframe's own review has a range, and the outsourced
    # validation stage is planned through tendering.
    today = date.today()
    schedule_phase(h_pm, drone["id"], drone_design["id"], "review", today - timedelta(days=14), today - timedelta(days=2))
    schedule_phase(h_pm, drone["id"], drone_design["id"], "approved", today + timedelta(days=3), today + timedelta(days=10))
    airframe = drone_components["AF"]["id"]
    schedule_phase(h_pm, drone["id"], drone_design["id"], "review", today - timedelta(days=7), today + timedelta(days=4), airframe)
    schedule_phase(h_pm, drone["id"], drone_validation["id"], "technical scoping", today, today + timedelta(days=14))
    schedule_phase(h_pm, drone["id"], drone_validation["id"], "tendering", today + timedelta(days=15), today + timedelta(days=45))
    print("Seeding Falcon-3 requirements...")
    drone_reqs = seed_project(h_pm, drone, drone_components, drone_categories, DRONE_REQUIREMENTS, demo_admin["user_id"])
    print("Archiving a descoped Falcon-3 requirement (demonstrates the 'Include ended' filter and Restart)...")
    archive_requirement(h_pm, drone["id"], drone_reqs["Support geofencing with a configurable no-fly boundary"]["id"])
    print("Placing the Falcon-3 return-to-launch requirement in the avionics component too (a requirement alias with a code of its own)...")
    place_requirement_in_component(
        h_pm, drone["id"], drone_reqs["Autonomously return to launch point when battery charge falls below 15%"],
        drone_components["AV"]["id"],
    )
    print("Linking related Falcon-3 requirements (C-G-09)...")
    gps_req = drone_reqs["Acquire GPS position lock within 5 seconds of power-on in open-sky conditions"]
    return_to_home_req = drone_reqs["Autonomously return to launch point when battery charge falls below 15%"]
    preflight_req = drone_reqs["Complete pre-flight diagnostic checks in under 20 seconds"]
    remote_id_req = drone_reqs["Broadcast Part 107 remote identification per FAA requirements"]
    flight_log_req = drone_reqs["Log all flight-critical state transitions to onboard non-volatile storage"]
    create_requirement_link(h_pm, drone["id"], return_to_home_req["id"], gps_req["id"], default_link_types["Depends on"]["id"])
    create_requirement_link(h_pm, drone["id"], preflight_req["id"], gps_req["id"], default_link_types["Depends on"]["id"])
    create_requirement_link(h_pm, drone["id"], remote_id_req["id"], flight_log_req["id"], supersedes_link_type["id"])
    # Multi-hop chain for the artefact link graph: remote ID needs a position fix (depends on GPS), and the
    # return-to-home threshold derives from the flight-time requirement's margin (an upstream of an upstream
    # when read from GPS at depth 2).
    flight_time_req = drone_reqs["Provide a minimum flight time of 42 minutes at an 800g payload"]
    create_requirement_link(h_pm, drone["id"], remote_id_req["id"], gps_req["id"], default_link_types["Depends on"]["id"])
    create_requirement_link(h_pm, drone["id"], return_to_home_req["id"], flight_time_req["id"], default_link_types["Derives from"]["id"])
    print("Creating and linking requirement actions on Falcon-3 (review/test tasks)...")
    drone_action_types = {t["name"]: t for t in web.get(f"{BASE}/projects/{drone['id']}/action-types", headers=h_pm, timeout=30).json()}
    # `remote_id_req` is seeded as "complete" (DRONE_REQUIREMENTS: approved and completed, C-G-11), so it is locked and
    # an action is added through an ADD_ACTION change request; the other actions below use the direct create-and-link
    # call on their draft target requirements.
    firmware_review_title = "Review remote-ID firmware module against FAA rule text"
    firmware_review_cr = create_add_action_change_request(
        h_pm, drone["id"], remote_id_req["id"],
        action_title=firmware_review_title,
        action_description="Line-by-line review of the broadcast module against the published Part 107 remote "
        "identification rule, ahead of the compliance deadline.",
        action_type_id=drone_action_types["Review"]["id"],
        reason="Compliance deadline requires a documented review of the broadcast module, not just informal sign-off.",
        assignee={"type": "user", "id": demo_engineer["user_id"]},
    )
    submit_change_request(h_pm, drone["id"], firmware_review_cr["id"])
    decide_change_request(h_pm, drone["id"], firmware_review_cr["id"], approve=True,
                           note="Approved — compliance review, proceed.")
    firmware_review = next(
        a for a in web.get(f"{BASE}/projects/{drone['id']}/requirements/{remote_id_req['id']}/actions", headers=h_pm, timeout=30).json()
        if a["title"] == firmware_review_title
    )
    set_action_outcome(h_pm, drone["id"], firmware_review, "completed")
    add_action_comment(
        h_pm, drone["id"], firmware_review["id"],
        "Reviewed against the current rule text — one broadcast field was using the wrong units, fixed in "
        "firmware rev 2.3.1. No other gaps found.",
    )
    # Completed and signed off — withdrawn to demonstrate the 'Include
    # ended' filter and Reinstate on ActionDetailPage.
    archive_action(h_pm, drone["id"], firmware_review["id"])
    print("Attaching files across Falcon-3 (direct requirement attachment + action attachment)...")
    # `preflight_req` is still `draft` here, so it accepts a direct attachment; `remote_id_req` is locked from
    # creation (DRONE_REQUIREMENTS), so a direct upload to it returns 409 ("must be added via a change request",
    # `routers/requirements.py`).
    upload_requirement_attachment(
        h_pm, drone["id"], preflight_req["id"], "preflight-diagnostic-checklist.txt",
        b"Standard pre-flight diagnostic checklist referenced by the 20-second timing requirement.",
    )
    upload_action_attachment(
        h_pm, drone["id"], firmware_review["id"], "firmware-2.3.1-compliance-signoff.pdf",
        b"%PDF-fake Compliance sign-off for firmware rev 2.3.1.",
    )
    # A picture in the project's own report image library, so the Files page shows a preview beside it.
    upload_report_image(h_pm, f"/projects/{drone['id']}", LOGO_PATH, "image/svg+xml")
    wind_test = create_and_link_action(
        h_pm, drone["id"], drone_reqs["Withstand sustained wind gusts of up to 45 km/h without loss of stability"]["id"],
        title="Wind tunnel stability test at 45 km/h sustained gust",
        description="Bench validation of airframe stability at the specified sustained gust threshold, "
        "ahead of the Verification & Validation stage.",
        action_type_id=drone_action_types["Test"]["id"], assignee={"type": "user", "id": demo_stakeholder["user_id"]},
        due_date=(date.today() + timedelta(days=3)).isoformat(),
    )
    set_action_outcome(h_pm, drone["id"], wind_test, "failed")
    add_action_comment(
        h_pm, drone["id"], wind_test["id"],
        "Observed noticeable yaw oscillation above 40 km/h in the current airframe revision — re-test "
        "required once the propulsion team's damping fix lands.",
    )
    # A single action shared across two requirements (its own project-scoped
    # identity, not owned by either one — see models.requirement_action).
    link_action(h_pm, drone["id"], preflight_req["id"], wind_test["id"])
    # Teams used by the group-parity demos below. Created (and the requirement edit made) before the Scoping
    # baseline because baselining approves every draft requirement, which locks it against direct edits.
    # A team can own a Decision (users-and-groups parity): the organisation group owns the OTA Decision further down.
    architecture_board = web.post(
        f"{BASE}/orgs/{org['id']}/groups", json={"name": "Architecture Board"}, headers=h_pm, timeout=30,
    )
    architecture_board.raise_for_status()
    for member in (demo_admin, demo_engineer):
        web.post(
            f"{BASE}/orgs/{org['id']}/groups/{architecture_board.json()['id']}/members",
            json={"user_id": member["user_id"]}, headers=h_pm, timeout=30,
        ).raise_for_status()
    verification_squad = web.post(f"{BASE}/projects/{drone['id']}/groups", json={"name": "Verification Squad"}, headers=h_pm, timeout=30)
    verification_squad.raise_for_status()
    web.post(
        f"{BASE}/projects/{drone['id']}/groups/{verification_squad.json()['id']}/members",
        json={"user_id": demo_engineer["user_id"]}, headers=h_pm, timeout=30,
    ).raise_for_status()
    # Delegated group managers: an engineer maintains the Architecture Board's people, and the Architecture Board
    # maintains the Verification Squad's, without either holding an administrative right.
    web.post(
        f"{BASE}/orgs/{org['id']}/groups/{architecture_board.json()['id']}/managers",
        json={"principal": {"type": "user", "id": demo_engineer["user_id"]}, "may_appoint": False}, headers=h_pm, timeout=30,
    ).raise_for_status()
    web.post(
        f"{BASE}/projects/{drone['id']}/groups/{verification_squad.json()['id']}/managers",
        json={"principal": {"type": "org_group", "id": architecture_board.json()["id"]}, "may_appoint": False},
        headers=h_pm, timeout=30,
    ).raise_for_status()
    # Core records can name a team too: the Architecture Board owns a draft requirement and the Verification Squad
    # reviews it (the squad also takes the wind-tunnel test, and the board a change request task, further down).
    set_requirement_status(
        h_pm, drone["id"], drone_reqs["Operate in ambient temperatures between -10C and 45C"], "draft",
        review_date=(date.today() + timedelta(days=21)).isoformat(),
        owner={"type": "org_group", "id": architecture_board.json()["id"]},
        reviewer={"type": "project_group", "id": verification_squad.json()["id"]},
    )
    print("Approving the Scoping stage baseline for Falcon-3...")
    scoping_stage = web.get(f"{BASE}/projects/{drone['id']}/stages", headers=h_pm, timeout=30).json()[0]
    transition_stage(h_pm, drone["id"], scoping_stage["id"], "review")
    transition_stage(h_pm, drone["id"], scoping_stage["id"], "approved")
    print("Discussing a requirement on Falcon-3...")
    flight_time_req = drone_reqs["Provide a minimum flight time of 42 minutes at an 800g payload"]
    flight_time_comment = add_requirement_comment(
        h(login("demo.engineer@example.com", PASSWORD)), drone["id"], flight_time_req["id"],
        "Bench tests with the new obstacle-avoidance sensor payload are showing ~38 minutes, not 42 — "
        "filing a change request to true this up rather than let the two drift apart silently.",
    )
    # Third of the three project-files origins (GET /projects/{id}/files,
    # ProjectFilesPage): a comment attachment, alongside the direct
    # requirement attachment and action attachment seeded above.
    upload_comment_attachment(
        h(login("demo.engineer@example.com", PASSWORD)), drone["id"], flight_time_req["id"], flight_time_comment["id"],
        "bench-test-telemetry.txt", b"Raw bench-test flight-time telemetry backing the ~38 minute reading.",
    )
    add_requirement_comment(
        h_pm, drone["id"], flight_time_req["id"],
        "Agreed — let's capture the sensor payload trade-off explicitly in the change request "
        "reasoning so it's traceable later.",
    )
    print("Opening a change request on Falcon-3...")
    drone_cr = create_change_request(
        h_pm, drone["id"], kind="modify_requirement", requirement_id=flight_time_req["id"],
        proposed_name="Provide a minimum flight time of 38 minutes at an 800g payload",
        proposed_reasoning=flight_time_req["reasoning"] + " Revised downward from 42 minutes to reflect "
        "the additional draw from the obstacle-avoidance sensor payload added in Rev B.",
        reason="Obstacle-avoidance sensor payload (added post-baseline) draws an additional ~4W, "
        "reducing achievable flight time in verified bench testing from 42 to 38 minutes.",
        component_id=drone_components["PR"]["id"], category_id=drone_categories["PR"]["PERF"]["id"],
        # The request also proposes three traceability links, merged only if the
        # approver ticks them. The third is made unmergeable below (linked directly after the request was made),
        # so the approval dialog also shows a link that "can no longer be merged" with its reason.
        proposed_links=[
            {"link_type_id": default_link_types["Related to"]["id"], "direction": "outgoing",
             "other_type": "requirement", "other_id": other["id"]}
            for other in (flight_log_req, gps_req, preflight_req)
        ],
    )
    create_artefact_link(
        h_pm, drone["id"], "requirement", flight_time_req["id"], link_type_id=default_link_types["Related to"]["id"],
        other_type="requirement", other_id=preflight_req["id"],
    )
    submit_change_request(h_pm, drone["id"], drone_cr["id"])
    add_cr_comment(h(login("demo.stakeholder@example.com", PASSWORD)), drone["id"], drone_cr["id"],
                    "38 minutes still clears every current route's return-to-home margin per the Q3 telemetry — no objection from the ops side.")
    cast_vote(h(login("demo.stakeholder@example.com", PASSWORD)), drone["id"], drone_cr["id"], "approve",
              "Confirmed against current route data.")
    drone_cr_task = create_cr_task(h_pm, drone["id"], drone_cr["id"], "Update the customer-facing spec sheet once approved.",
                                   assignee={"type": "user", "id": demo_engineer["user_id"]}, due_date=(date.today() + timedelta(days=7)).isoformat())
    print("Creating 'Falcon-3 Avionics Subsystem' as a sub-project of Falcon-3 (hierarchical projects)...")
    # Both RBAC-cascade directions from one small fixture (docs/decisions.md, hierarchical projects): forward
    # (MIRROR_ALL: everyone with a role on Falcon-3 gets that role here) and reverse (Falcon-3 consumes members from this
    # sub-project, so demo_engineer's direct PROJECT_MANAGER grant here also gives baseline read access on the parent).
    avionics = create_project(
        h_pm, org["id"], "Falcon-3 Avionics Subsystem",
        "Sensor fusion, navigation, and onboard diagnostics for the Falcon-3 flight controller.",
        parent_project_id=drone["id"], role_inheritance_mode="mirror_all",
    )
    add_member_source(h_pm, drone["id"], avionics["id"])
    assign_project_role(h_pm, avionics["id"], demo_engineer["user_id"], "project_manager")
    print("Seeding custom report layouts: an organisation layout every project inherits, Falcon-3's own, and Avionics hiding the organisation's...")
    org_layout = create_report_layout(
        h_pm, f"/orgs/{org['id']}", "Handover requirements", "Every requirement, grouped by component.",
        {**REQUIREMENTS_BY_COMPONENT_LAYOUT, "file_name": "{{project_code}}-{{report_title}}-{{generated_on}}"},
        folder="Handover/Requirements",
    )
    create_report_layout(
        h_pm, f"/projects/{drone['id']}", "Falcon-3 requirements", "Falcon-3's requirements by component.", REQUIREMENTS_BY_COMPONENT_LAYOUT,
    )
    hide_report_layout(h_pm, avionics["id"], org_layout["id"])
    create_report_layout(
        h_pm, f"/orgs/{org['id']}", "Context overview", "Context & Strategy figures and tables, embedded as widgets.", CONTEXT_OVERVIEW_LAYOUT,
        folder="Handover",
    )
    create_report_layout(
        h_pm, f"/orgs/{org['id']}", "Requirements by category (choose)",
        "Pick the categories when running it: one layout for any selection.", REQUIREMENTS_BY_CATEGORY_LAYOUT,
        folder="Handover/Requirements",
    )
    create_report_layout(
        h_pm, f"/orgs/{org['id']}", "Pain points with pictures", "A table of Pain Points with the pictures attached to each.",
        PAIN_POINTS_WITH_PICTURES_LAYOUT,
    )
    create_report_layout(
        h_pm, f"/orgs/{org['id']}", "Requirements handbook (with contents)",
        "Requirements by component, with a table of contents that links to each component.", REQUIREMENTS_HANDBOOK_LAYOUT,
        folder="Handover/Requirements",
    )
    create_report_layout(
        h_pm, f"/orgs/{org['id']}", "Requirements by component and category",
        "A heading above each category's table that names its component and category.",
        REQUIREMENTS_BY_COMPONENT_AND_CATEGORY_LAYOUT, folder="Handover/Requirements",
    )
    create_report_layout(
        h_pm, f"/orgs/{org['id']}", "Decision documents",
        "Each Decision's statement, rationale and long-form document, printed as written with its tables and diagrams.",
        DECISION_DOCUMENTS_LAYOUT, folder="Handover",
    )
    design_formulae = create_report_layout(
        h_pm, f"/orgs/{org['id']}", "Design formulae", "Equations in a text block and as blocks of their own.", DESIGN_FORMULAE_LAYOUT,
    )
    print("Leaving the Design formulae layout with a draft: unpublished work the designer opens on, with its notice...")
    save_report_layout_draft(
        h_pm, f"/orgs/{org['id']}", design_formulae,
        {**DESIGN_FORMULAE_LAYOUT, "nodes": [*DESIGN_FORMULAE_LAYOUT["nodes"], {"type": "heading", "text": "Margins of safety"}]},
    )
    print("Seeding a report with the logo on a shape (the white mark over an accent plate), and making sure the Project Workbook starter is there...")
    web.post(f"{BASE}/orgs/{org['id']}/report-layouts/starters", headers=h_pm, timeout=30).raise_for_status()
    logo = upload_report_image(h_pm, f"/orgs/{org['id']}", LOGO_PATH, "image/svg+xml")
    create_report_layout(
        h_pm, f"/orgs/{org['id']}", "Project overview with logo",
        "A cover banner (the logo on a plate in the report accent colour), the project name, a document-details table, "
        "its requirements and a review and control table.",
        with_snippets(
            h_pm, f"/orgs/{org['id']}", project_overview_with_logo_layout(logo["id"]),
            [("document-details", 4), ("document-control", None)],
        ),
        folder="Handover",
    )
    print("Seeding a saved report snippet: the by-component grouping, kept for the organisation to insert into other layouts...")
    create_report_snippet(
        h_pm, f"/orgs/{org['id']}", "Requirements by component", "A group of the requirements by component, each with a table.",
        REQUIREMENTS_BY_COMPONENT_LAYOUT, start=2,
    )
    print("Seeding a report pack: the requirements by category and by component handed over together, with a saved set...")
    handover = create_report_pack(
        h_pm, f"/orgs/{org['id']}", "Programme handover", "The requirements for an external team, as one zip.",
        {
            "schema_version": 1,
            "variables": [{
                "name": "categories", "type": "enum", "multiple": True, "label": "Categories",
                "source": {"record_type": "requirement", "field": "category"},
            }],
            "entries": [
                {"kind": "layout", "name": "Requirements by category (choose)", "format": "pdf", "filename": "requirements-by-category"},
                {"kind": "layout", "name": "Requirements by component", "format": "docx", "filename": "requirements-by-component"},
            ],
        },
        folder="Handover",
    )
    create_report_pack_set(h_pm, f"/orgs/{org['id']}", handover["id"], "Safety only", {"categories": ["Safety"]})
    avionics_components = {"SN": create_component(h_pm, avionics["id"], "Sensors", "SN")}
    avionics_categories = create_categories_for_components(h_pm, avionics["id"], avionics_components, {"SN": ["PERF", "SAF", "FN"]})
    avionics_reqs = seed_project(
        h_pm, avionics, avionics_components, avionics_categories, AVIONICS_REQUIREMENTS, demo_admin["user_id"]
    )
    print("Creating 'Solstice Cloud Platform'...")
    cloud = create_project(
        h_pm, org["id"], "Solstice Cloud Platform",
        "Fleet telemetry ingestion, live tracking, and reporting backend for the Falcon fleet.",
    )
    assign_project_role(h_pm, cloud["id"], demo_engineer["user_id"], "stakeholder")
    assign_project_role(h_pm, cloud["id"], demo_stakeholder["user_id"], "stakeholder")
    # The opt-in "require a change request to add/remove links on approved requirements" project setting, applied to a
    # project with no direct-link seeding of its own so no earlier link is affected.
    r = web.patch(
        f"{BASE}/projects/{cloud['id']}", json={"require_change_request_for_approved_links": True},
        headers=h_pm, timeout=30,
    )
    r.raise_for_status()
    print("Demonstrating the generalized cross-project RBAC mechanisms (docs/decisions.md) — Falcon-3 and Solstice"
          " Cloud Platform are unrelated projects (no parent/child relationship), unlike Falcon-3/Avionics above...")
    # Member source: Falcon-3 also consumes stakeholders (`mirror_role`, not every role) from the unrelated Solstice Cloud
    # Platform project, so demo_stakeholder's Cloud role reaches Falcon-3 without a duplicate direct grant.
    add_member_source(h_pm, drone["id"], cloud["id"], mirror_mode="mirror_role", mirror_filter_role="stakeholder")
    # Project-referencing group: Solstice Cloud Platform's explicit "Stakeholders" group is defined as "Falcon-3's own
    # direct members", the second cross-project mechanism, reached from the group side.
    cloud_stakeholders_group = create_project_group(h_pm, cloud["id"], "Stakeholders", "stakeholder")
    add_project_group_source_reference(h_pm, cloud["id"], cloud_stakeholders_group["id"], drone["id"])
    cloud_components = {
        "API": create_component(h_pm, cloud["id"], "API", "API"),
        "DP": create_component(h_pm, cloud["id"], "Data Pipeline", "DP"),
        "WD": create_component(h_pm, cloud["id"], "Web Dashboard", "WD"),
    }
    cloud_categories = create_categories_for_components(
        h_pm, cloud["id"], cloud_components,
        {"API": ["SEC", "PERF", "REL"], "DP": ["PERF", "FN", "SEC"], "WD": ["FN", "SEC"]},
    )
    create_custom_field(h_pm, cloud["id"], "requirement", "Compliance Tag", "short_text")
    cloud_dev = create_stage(h_pm, cloud["id"], "Development")
    create_stage(h_pm, cloud["id"], "Hardening", improvement_workflow["id"])
    transition_stage(h_pm, cloud["id"], cloud_dev["id"], "review")
    print("Seeding Solstice Cloud Platform requirements...")
    cloud_reqs = seed_project(h_pm, cloud, cloud_components, cloud_categories, CLOUD_REQUIREMENTS, demo_admin["user_id"])
    print("Opening and approving a change request on Solstice Cloud Platform...")
    # A modify change request can only target a locked requirement; CLOUD_REQUIREMENTS sets this one "approved"
    # (`seed_project`/`set_requirement_status`).
    latency_req = cloud_reqs["Respond to authenticated read requests within 200ms at the 95th percentile under nominal load"]
    cloud_cr = create_change_request(
        h_pm, cloud["id"], kind="modify_requirement", requirement_id=latency_req["id"],
        proposed_name="Respond to authenticated read requests within 150ms at the 95th percentile under nominal load",
        proposed_reasoning=latency_req["reasoning"] + " Tightened from 200ms to 150ms to match the renegotiated enterprise SLA.",
        reason="Customer SLA renegotiation (Contract Amendment 4) commits to a tighter latency guarantee "
        "than the original requirement specified.",
        component_id=cloud_components["API"]["id"], category_id=cloud_categories["API"]["PERF"]["id"],
    )
    submit_change_request(h_pm, cloud["id"], cloud_cr["id"])
    decide_change_request(h_pm, cloud["id"], cloud_cr["id"], approve=True,
                           note="Approved — infra team confirmed headroom for the tighter target in the latest load test.")
    print("Proposing an action on the now-locked latency requirement (add-action change request)...")
    # A locked requirement (`latency_req`) takes an action through an ADD_ACTION change request instead of the direct
    # create-and-link endpoint; it is reused here to demonstrate that gate.
    cloud_action_types = {t["name"]: t for t in web.get(f"{BASE}/projects/{cloud['id']}/action-types", headers=h_pm, timeout=30).json()}
    latency_action_cr = create_add_action_change_request(
        h_pm, cloud["id"], latency_req["id"],
        action_title="Re-run the p95 latency benchmark against the tightened 150ms target",
        action_description="Confirm the renegotiated SLA is actually met under nominal load, not just "
        "theoretically achievable, before the next customer review.",
        action_type_id=cloud_action_types["Test"]["id"], reason="Need evidence against the tightened target "
        "before the next customer review, not just the infra team's headroom estimate.",
        assignee={"type": "user", "id": demo_engineer["user_id"]},
    )
    submit_change_request(h_pm, cloud["id"], latency_action_cr["id"])
    decide_change_request(h_pm, cloud["id"], latency_action_cr["id"], approve=True,
                           note="Approved — good idea to confirm with real numbers.")
    print("Opening a new-requirement change request on Solstice Cloud Platform...")
    audit_cr = create_change_request(
        h_pm, cloud["id"], kind="new_requirement", requirement_id=None,
        proposed_name="Provide audit logging of all administrative actions",
        proposed_reasoning="Administrative actions (role grants, SSO configuration, org settings changes) "
        "currently lack a dedicated, customer-visible audit trail distinct from internal system logs.",
        reason="Identified during the platform's SOC 2 readiness review as a gap against the access-control "
        "and change-management policies' audit-logging expectations.",
        component_id=cloud_components["API"]["id"], category_id=cloud_categories["API"]["SEC"]["id"],
    )
    submit_change_request(h_pm, cloud["id"], audit_cr["id"])
    set_action_outcome(h_pm, drone["id"], {**wind_test, "assignee": {"type": "project_group", "id": verification_squad.json()["id"]}}, "failed")
    web.patch(
        f"{BASE}/projects/{drone['id']}/change-requests/{drone_cr['id']}/tasks/{drone_cr_task['id']}",
        json={"assignee": {"type": "org_group", "id": architecture_board.json()["id"]}}, headers=h_pm, timeout=30,
    ).raise_for_status()
    # The Watching tab shows a group and a user side by side.
    for watcher in ({"type": "org_group", "id": architecture_board.json()["id"]}, {"type": "user", "id": demo_engineer["user_id"]}):
        web.post(
            f"{BASE}/projects/{drone['id']}/requirements/{preflight_req['id']}/watchers",
            json={"principal": watcher}, headers=h_pm, timeout=30,
        ).raise_for_status()
    # Decision-to-Pain-Point links have no per-module endpoint: the org's seeded "Addresses" type (Decision ->
    # Pain point) is used from the Pain Point's side, and the core "Implements" type from the Requirement's
    # side, so the chain can be authored (and read as a graph) from any of the three pages.
    # The shared external systems: Jira gets a link template, so a reference with only a key still opens its ticket.
    org_systems = {
        e["name"]: e["id"] for e in web.get(f"{BASE}/orgs/{org['id']}/external-systems", headers=h_pm, timeout=30).json()
    }
    web.patch(
        f"{BASE}/orgs/{org['id']}/external-systems/{org_systems['Jira']}",
        json={"url_template": "https://tracker.example.com/browse/{key}"}, headers=h_pm, timeout=30,
    ).raise_for_status()
    external_systems = {
        e["name"]: e["id"] for e in web.get(f"{BASE}/projects/{drone['id']}/external-systems", headers=h_pm, timeout=30).json()
    }
    ctx.publish(
        architecture_board=architecture_board, avionics=avionics, cloud=cloud, default_link_types=default_link_types, demo_admin=demo_admin,
        demo_engineer=demo_engineer, demo_stakeholder=demo_stakeholder, drone=drone, drone_preliminary=drone_preliminary, drone_reqs=drone_reqs,
        external_systems=external_systems, flight_log_req=flight_log_req, h_pm=h_pm, org=org, preflight_req=preflight_req,
        remote_id_req=remote_id_req, return_to_home_req=return_to_home_req, verification_squad=verification_squad,
    )
    run_phase(ctx, "demo", "records")
    chain_link_types = {lt["forward_name"]: lt for lt in web.get(f"{BASE}/orgs/{org['id']}/link-types", headers=h_pm, timeout=30).json()}
    print("Seeding a project-level link type on Falcon-3: \"Is verified by\" (a requirement is verified by"
          " another), inherited by the Avionics sub-project, and Falcon-3 hides the organisation's"
          " \"Equivalent to\" (not \"Mitigates\": Risk treatment links need it)...")
    verified_by = create_project_link_type(
        h_pm, drone["id"], forward_name="Is verified by", reverse_name="Verifies", flow="forward_is_downstream",
    )
    create_artefact_link(
        h_pm, drone["id"], "requirement", gps_req["id"], link_type_id=verified_by["id"],
        other_type="requirement", other_id=flight_time_req["id"],
    )
    set_link_type_visibility(h_pm, drone["id"], chain_link_types["Equivalent to"]["id"], True)
    print("Linking Pain Points, a Risk and a Decision to the requirements they drive (Motivates, Impacts, Affects)...")
    video_req = drone_reqs["Stream live video telemetry to the ground station at a minimum of 24fps"]
    ctx.publish(
        avionics=avionics, avionics_reqs=avionics_reqs, chain_link_types=chain_link_types, demo_engineer=demo_engineer, drone=drone,
        flight_log_req=flight_log_req, gps_req=gps_req, h_pm=h_pm, return_to_home_req=return_to_home_req, video_req=video_req,
    )
    run_phase(ctx, "demo", "links")
    print("Seeding the Business Requirements Document with evidence: every Pain Point and Risk with its pictures and linked requirements...")
    create_illustrated_brd(h_pm, org["id"])
    print("Seeding two template projects (Product Design, Project Management) and a project created from one, with Cost of Delay scoring...")
    product_design = create_project(
        h_pm, org["id"], "Product Design template",
        "Starting point for a product design project: feedback, personas and decisions, with Usability and Accessibility Pain Points.",
        is_template=True,
    )
    for module_key, enabled in (("risk_management", False), ("compliance", False)):
        set_project_module(h_pm, product_design["id"], module_key, enabled)
    design_components = {
        "RS": create_component(h_pm, product_design["id"], "Research", "RS"),
        "UI": create_component(h_pm, product_design["id"], "Interface", "UI"),
    }
    design_categories = create_categories_for_components(h_pm, product_design["id"], design_components, {"RS": ["FN"], "UI": ["FN", "PERF"]})
    create_stage(h_pm, product_design["id"], "Discovery")
    create_stage(h_pm, product_design["id"], "Release", improvement_workflow["id"])
    for name, reasoning, comp_key, cat_key in (
        ("Record every usability session with the participant's consent",
         "Sessions that are not recorded cannot be reviewed by people who were not in the room.", "RS", "FN"),
        ("Load the main screen in under 2 seconds on a mid-range phone",
         "A slow first screen is the most common reason a person abandons a task.", "UI", "PERF"),
        ("Offer every action from the keyboard",
         "People who cannot use a pointing device must reach every action.", "UI", "FN"),
    ):
        create_requirement(
            h_pm, product_design["id"], name=name, reasoning=reasoning, component_id=design_components[comp_key]["id"],
            category_id=design_categories[comp_key][cat_key]["id"],
        )
    project_management = create_project(
        h_pm, org["id"], "Project Management template",
        "Starting point for delivering work through suppliers: risks, decisions and compliance, with Schedule, Budget and Resourcing Pain Points.",
        is_template=True,
    )
    for module_key, enabled in (("product_feedback", False), ("stakeholders", False)):
        set_project_module(h_pm, project_management["id"], module_key, enabled)
    delivery_components = {
        "PL": create_component(h_pm, project_management["id"], "Planning", "PL"),
        "DL": create_component(h_pm, project_management["id"], "Delivery", "DL"),
    }
    delivery_categories = create_categories_for_components(
        h_pm, project_management["id"], delivery_components, {"PL": ["FN", "REG"], "DL": ["FN", "PERF"]},
    )
    create_stage(h_pm, project_management["id"], "Initiation")
    create_stage(h_pm, project_management["id"], "Tendering and delivery", outsourced_workflow["id"])
    for name, reasoning, comp_key, cat_key in (
        ("Name an accountable owner for every deliverable",
         "A deliverable with no owner has no one to ask when it is late.", "PL", "FN"),
        ("Agree the acceptance criteria with each supplier before work starts",
         "Criteria agreed after the work starts are argued over, not applied.", "PL", "REG"),
        ("Report progress against the plan every two weeks",
         "A fixed reporting rhythm makes a slipping date visible while it can still be recovered.", "DL", "PERF"),
    ):
        create_requirement(
            h_pm, project_management["id"], name=name, reasoning=reasoning, component_id=delivery_components[comp_key]["id"],
            category_id=delivery_categories[comp_key][cat_key]["id"],
        )
    ctx.publish(h_pm=h_pm, org=org, product_design=product_design, project_management=project_management)
    run_phase(ctx, "demo", "template_projects")
    operator_app = create_project(
        h_pm, org["id"], "Falcon-3 Operator App",
        "The tablet app pilots use at the launch site, created from the Product Design template.",
        template_project_id=product_design["id"],
    )
    # The pilot app's requirements, change requests and decisions need an approver other than their creator; the other
    # projects keep the default, so the Self-approved marker shows on records that their creator approved.
    for gated_type in ("requirement", "change_request", "decision"):
        require_separate_approver(h_pm, operator_app["id"], gated_type)
    ctx.publish(h_pm=h_pm, operator_app=operator_app, org=org)
    run_phase(ctx, "demo", "template_children")
    print("Seeding tags — Falcon-3's own vocabulary (with colours), tags on requirements, a Pain Point, a Risk and"
          " a Persona of different kinds, an organisation tag on an organisation Persona, and the Avionics"
          " sub-project following Falcon-3's list...")
    create_tag(h_pm, drone["id"], "Safety-critical", "#c53030")
    create_tag(h_pm, drone["id"], "Regulatory", "#2b6cb0")
    create_tag(h_pm, drone["id"], "Release 1", "#2f855a")
    create_tag(h_pm, drone["id"], "Needs review")
    drone_req_list = list(drone_reqs.values())
    for index, requirement in enumerate(drone_req_list[:6]):
        names = ["Safety-critical"] if index % 3 == 0 else ["Regulatory", "Release 1"] if index % 3 == 1 else ["Release 1"]
        tag_record(h_pm, drone["id"], "requirement", requirement["id"], names)
    # External references on records of several types, so the record panel, the list column and filter, the export
    # and the look-up by key all have something to show (Jira has a link template; ServiceNow has none).
    for index, requirement in enumerate(drone_req_list[:3]):
        reference_record(h_pm, drone["id"], "requirement", requirement["id"], external_systems["Jira"], f"FAL-{310 + index}")
    create_tag_org = web.post(
        f"{BASE}/orgs/{org['id']}/tags", json={"name": "Strategic", "colour": "#6b46c1"}, headers=h_pm, timeout=30,
    )
    create_tag_org.raise_for_status()
    print("Seeding component placements — a Pain Point and a Risk in more than one component or category, and a Persona"
          " in one component, so the Components column, the component filter and the header chips have content...")
    print("Seeding a restricted tag vocabulary — Solstice Cloud Platform lists its tags and allows no others,"
          " so its tag field only offers the list (Falcon-3 stays free)...")
    for name, colour in (("Security", "#c53030"), ("Performance", "#b7791f"), ("Availability", "#2b6cb0")):
        create_tag(h_pm, cloud["id"], name, colour)
    web.put(
        f"{BASE}/projects/{cloud['id']}/tag-settings", json={"mode": "restricted"}, headers=h_pm, timeout=30,
    ).raise_for_status()
    for index, requirement in enumerate(list(cloud_reqs.values())[:3]):
        tag_record(h_pm, cloud["id"], "requirement", requirement["id"], [("Security", "Performance", "Availability")[index]])
    ctx.publish(drone=drone, drone_categories=drone_categories, drone_components=drone_components, external_systems=external_systems, h_pm=h_pm)
    run_phase(ctx, "demo", "decorations")
    run_phase(ctx, "demo", "late_records")
    repo_counts = template_specs = None
    if not for_testing:
        repo_counts, template_specs = seed_optional_examples(
            h_pm, org, drone_id=drone["id"], admin_user_id=demo_admin["user_id"],
            engineer_user_id=demo_engineer["user_id"], stakeholder_user_id=demo_stakeholder["user_id"],
        )
    ctx.publish(drone=drone, drone_categories=drone_categories, drone_components=drone_components, drone_reqs=drone_reqs, h_pm=h_pm)
    run_phase(ctx, "demo", "finish")
    print()
    print("Done. Demo personas (all share one password: DemoDemo123! unless demo_setup.py rotated it):")
    print("  demo.admin@example.com       - org admin, project manager on all three projects")
    print("  demo.engineer@example.com    - stakeholder on Falcon-3/Solstice Cloud; direct project manager"
          " on Falcon-3 Avionics Subsystem (also reaches Falcon-3 via its member-source consumption)"
          + ("" if for_testing else "; holds one notification of every target kind"))
    print("  demo.stakeholder@example.com - stakeholder on Falcon-3/Solstice Cloud")
    print()
    print(f"Organisation: {ORG_NAME}")
    print(f"  Falcon-3 Inspection Drone  ({len(drone_reqs)} requirements, 1 change request pending, status: Active)")
    print("    - 3 requirement links (2 default 'Depends on', 1 custom 'Supersedes')")
    print("    - 2 requirement actions (1 completed review, 1 failed test, shared across 2 requirements)")
    print("    - Falcon-3 Avionics Subsystem (sub-project, mirror-all inherits from Falcon-3;"
          " Falcon-3 also consumes members from it — see docs/decisions.md's 'Hierarchical projects' entry)")
    print("    - Also consumes stakeholders (mirror_role) from the unrelated Solstice Cloud Platform"
          " project — the generalized (non-parent/child) member-source, see docs/decisions.md")
    print(f"  Solstice Cloud Platform    ({len(cloud_reqs)} requirements, 1 approved + 1 pending change request, status: Proposed)")
    print("    - Its own 'Stakeholders' group is defined as Falcon-3's direct members"
          " (the project-referencing group mechanism, see docs/decisions.md)")
    run_phase(ctx, "demo", "summary")
    print("  Components: on Falcon-3, one Pain Point sits in Firmware / Safety and Avionics, one Risk in Avionics / Safety"
          " and one Persona in Propulsion (a requirement keeps its own component and category)")
    print("  Tags: Falcon-3 has a free vocabulary with colours (inherited by the Avionics sub-project); Solstice Cloud"
          " Platform is restricted to three listed tags")
    print("  Evidence: every Falcon-3 requirement has a statement (six with equations); a Pain Point and the flight-controller Risk"
          " carry pictures and an SVG diagram; Pain Points, a Risk and a Decision are linked to requirements, so the"
          " 'Business Requirements Document (with evidence)' layout prints links, pictures and equations")
    if repo_counts:
        print("  This product's own records: " + ", ".join(f"{count} {name}" for name, count in repo_counts.items())
              + " — loaded from this repository's documents (docs/decisions.md, docs/requirements.md, docs/soc2/)")
    print("  Templates: 'Product Design template' (Usability and Accessibility Pain Point types, Cost of Delay ÷ job size scoring,"
          " no Risk Management or Compliance) and 'Project Management template' (Schedule, Budget and Resourcing Pain Point types,"
          " no Product Feedback or Stakeholders); 'Falcon-3 Operator App' was created from the first, with two Pain Points scored by WSJF")
    if template_specs:
        print("  More templates: " + ", ".join(repr(name) for name in template_specs)
              + " — each with its own stage workflow, vocabularies, overview dashboard and starter drafts")
    if for_testing:
        print("  Seeded for testing: the project of this product's own records, the further example templates, the sample"
              " notifications and the service users are left out")


if __name__ == "__main__":
    arguments = parse_arguments()
    try:
        main(for_testing=arguments.for_testing)
    except httpx.HTTPStatusError as exc:
        print(f"Request failed: {exc.request.method} {exc.request.url} -> {exc.response.status_code} {exc.response.text}", file=sys.stderr)
        raise
