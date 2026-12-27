"""
Module: seeding.demo_api

The HTTP helpers shared by the demonstration seed script and the modules' demonstration seed steps.

Responsibilities:
- Sign-in, organisation, project, requirement and link calls the script and several modules both make.
- The `BASE` address and the shared demonstration `PASSWORD`, read from the environment.

Design decisions:
- Every call goes through `app.seeding.http.web`, so a test routes the whole seed to the in-process application.
- A helper only the script itself uses stays in `scripts/seed_demo_data.py`; a helper only one module uses is in that module's `seed_demo.py`.

External dependencies: `httpx` through `app.seeding.http`.
"""

# module-ownership-ok: the Pain Point calls are shared by the seed steps of Context & Strategy, Stakeholders and the example templates

from __future__ import annotations

import os
from pathlib import Path

from app.seeding.http import web

BASE = os.environ.get("DEMO_API_BASE", "http://localhost:8000/api/v1")


# Shared by every demonstration account; `demo_setup.py` replaces it when it rotates the password.
PASSWORD = os.environ.get("DEMO_PASSWORD", "DemoDemo123!")


def login(email: str, password: str) -> str:
    r = web.post(f"{BASE}/auth/login", json={"email": email, "password": password}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def create_org_workflow(headers: dict, org_id: str, name: str, phases: list[tuple[str, str]]) -> dict:
    """Creates an organisation stage workflow from `(phase name, kind)` pairs, in order."""
    r = web.post(
        f"{BASE}/orgs/{org_id}/stage-workflows",
        json={"name": name, "phases": [{"name": phase, "kind": kind} for phase, kind in phases]},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def transition_stage(headers: dict, project_id: str, stage_id: str, phase_name: str) -> None:
    """Moves a stage to the phase called `phase_name` (case-insensitive) in its own workflow."""
    stage = next(
        st for st in web.get(f"{BASE}/projects/{project_id}/stages", headers=headers, timeout=30).json() if st["id"] == stage_id
    )
    workflow = next(
        w for w in web.get(f"{BASE}/projects/{project_id}/stage-workflows", headers=headers, timeout=30).json()
        if w["id"] == stage["workflow_id"]
    )
    phase = next(p for p in workflow["phases"] if p["name"].lower() == phase_name.lower())
    r = web.post(
        f"{BASE}/projects/{project_id}/stages/{stage_id}/transition",
        json={"phase_id": phase["id"], "cascade_to_requirements": False}, headers=headers, timeout=30,
    )
    r.raise_for_status()


_REQUIREMENT_TYPES: dict[str, list[dict]] = {}


_REQUIREMENTS_CREATED: dict[str, int] = {}


def create_requirement(
    headers: dict, project_id: str, *, name: str, reasoning: str, component_id: str, category_id: str,
    description: str = "", custom_fields: dict | None = None, type_name: str | None = None,
) -> dict:
    """Creates a requirement; without `type_name` the project's requirement types are given out in turn (Business,
    Stakeholder, Project), so the demo shows the type column, filter and sort."""
    known = {t["name"] for t in _REQUIREMENT_TYPES.get(project_id, [])}
    # A governance profile can add a type to the project after the list was read, so an unknown name reads it again.
    if project_id not in _REQUIREMENT_TYPES or (type_name is not None and type_name not in known):
        listed = web.get(f"{BASE}/projects/{project_id}/requirement-types", headers=headers, timeout=30)
        listed.raise_for_status()
        _REQUIREMENT_TYPES[project_id] = [t for t in listed.json() if t["is_enabled"]]
    types = _REQUIREMENT_TYPES[project_id]
    position = _REQUIREMENTS_CREATED.get(project_id, 0)
    _REQUIREMENTS_CREATED[project_id] = position + 1
    chosen = next((t for t in types if t["name"] == type_name), None) if type_name else (types[position % len(types)] if types else None)
    r = web.post(
        f"{BASE}/projects/{project_id}/requirements",
        json={
            "name": name, "reasoning": reasoning, "description": description, "component_id": component_id, "category_id": category_id,
            "keywords": [], "custom_fields": custom_fields or {}, "type_id": chosen["id"] if chosen else None,
        },
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def tag_record(headers: dict, project_id: str, artefact_type: str, artefact_id: str, names: list[str]) -> dict:
    """Makes a record carry exactly `names` (any registered artefact type; new names are created in a free project)."""
    r = web.put(
        f"{BASE}/projects/{project_id}/artefacts/{artefact_type}/{artefact_id}/tags", json={"tags": names},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def reference_record(
    headers: dict, project_id: str, artefact_type: str, artefact_id: str, system_id: str, key: str, *,
    role: str | None = None,
) -> dict:
    """Adds an external reference (a key in an outside system; any registered artefact type) to a record."""
    r = web.post(
        f"{BASE}/projects/{project_id}/artefacts/{artefact_type}/{artefact_id}/external-references",
        json={"system_id": system_id, "key": key, "role": role}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def set_review_date(
    headers: dict, owner_path: str, artefact_type: str, artefact_id: str, review_date: str, reviewer: dict | None = None,
) -> dict:
    """Gives a record a review date (`YYYY-MM-DD`) and optionally a reviewer (`{"type", "id"}`).

    Args:
        headers: The caller's headers (a manager of the record).
        owner_path: `projects/<id>` for a project record, `orgs/<id>` for an organisation-owned one.
        artefact_type: The record's registered type, which must have a review date.
        artefact_id: The record's id.
        review_date: The next review date.
        reviewer: The person or group that reviews it, or `None`.
    """
    r = web.put(
        f"{BASE}/{owner_path}/artefacts/{artefact_type}/{artefact_id}/review",
        json={"review_date": review_date, "reviewer": reviewer}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def place_record(
    headers: dict, project_id: str, artefact_type: str, artefact_id: str, places: list[tuple[dict, dict | None]],
) -> dict:
    """Places a record (any type but a requirement, which has its own component) in `(component, category)` pairs."""
    body = {"placements": [
        {"component_id": component["id"], "category_id": category["id"] if category else None} for component, category in places
    ]}
    r = web.put(
        f"{BASE}/projects/{project_id}/artefacts/{artefact_type}/{artefact_id}/placements", json=body, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


#: Small bundled pictures the demo attaches to records (illustrations drawn for the demo, not photographs of real equipment).
DATA_DIR = Path(__file__).parent / "data"


ARCHITECTURE_DIAGRAM = (DATA_DIR / "flight-controller-architecture.svg", "flight-controller-architecture.svg", "image/svg+xml")


def attach_picture(headers: dict, project_id: str, record_path: str, picture: tuple[Path, str, str]) -> dict:
    """Attaches one of the bundled pictures to a record. `record_path` is the record's own route below `/projects/{id}`
    (`modules/context_strategy/pain-points/{record id}`); the record must still accept attachments (a Pain Point at a
    terminal outcome, or an approved requirement, does not)."""
    source, filename, content_type = picture
    r = web.post(
        f"{BASE}/projects/{project_id}/{record_path}/files", files={"file": (filename, source.read_bytes(), content_type)},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_artefact_link(
    headers: dict, project_id: str, artefact_type: str, artefact_id: str, *, link_type_id: str, other_type: str,
    other_id: str, direction: str = "outgoing", other_project_id: str | None = None,
) -> dict:
    """Links any two artefacts through the generic endpoint, read from `artefact_id`'s side
    (`direction` "outgoing" = it is the link's source). `other_project_id` is the other record's project when it
    is a parent or child of `project_id` (a cross-level link)."""
    body = {"link_type_id": link_type_id, "direction": direction, "other_type": other_type, "other_id": other_id}
    if other_project_id is not None:
        body["other_project_id"] = other_project_id
    r = web.post(
        f"{BASE}/projects/{project_id}/artefacts/{artefact_type}/{artefact_id}/links", json=body, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def grant_custom_role(headers: dict, org_id: str, role_name: str, user_id: str, project_id: str) -> None:
    """Grants an organisation's project-scoped custom role (looked up by name, e.g. the seeded
    "Link editor" preset) to a user on one project."""
    roles = web.get(f"{BASE}/orgs/{org_id}/custom-roles", headers=headers, timeout=30)
    roles.raise_for_status()
    role = next(r for r in roles.json() if r["name"] == role_name)
    r = web.post(
        f"{BASE}/orgs/{org_id}/custom-roles/{role['id']}/users/{user_id}", json={"project_id": project_id},
        headers=headers, timeout=30,
    )
    r.raise_for_status()


def enable_module(headers: dict, org_id: str, module_key: str) -> None:
    """`default_enabled=False` modules (Decision Management) need this;
    `default_enabled=True` ones (Compliance) never call it — see `docs/
    modules.md`'s "Effective enabled" formula."""
    r = web.put(f"{BASE}/orgs/{org_id}/modules/{module_key}", json={"enabled": True}, headers=headers, timeout=30)
    r.raise_for_status()


def require_separate_approver(headers: dict, project_id: str, artefact_type: str) -> None:
    """Makes the project require a separate approver (not the creator) for a record type."""
    r = web.put(
        f"{BASE}/projects/{project_id}/approval-separation/{artefact_type}", json={"separate_approver": True},
        headers=headers, timeout=30,
    )
    r.raise_for_status()


def create_pain_point(headers: dict, project_id: str, **fields) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/pain-points", json=fields, headers=headers, timeout=30
    )
    r.raise_for_status()
    return r.json()


def accept_pain_point(headers: dict, project_id: str, pain_point_id: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/pain-points/{pain_point_id}/accept",
        json={}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def close_pain_point(headers: dict, project_id: str, pain_point_id: str) -> dict:
    """Completes an accepted Pain Point, which locks its scores."""
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/pain-points/{pain_point_id}/close",
        json={}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def get_pain_point_levels(headers: dict, project_id: str) -> dict[str, dict[str, str]]:
    """Returns the org's Pain point scoring levels as `{axis_key: {level_name: level_id}}`."""
    r = web.get(f"{BASE}/projects/{project_id}/scoring-schemes/pain_point", headers=headers, timeout=30)
    r.raise_for_status()
    return {a["key"]: {lvl["name"]: lvl["id"] for lvl in a["levels"]} for a in r.json()["axes"]}


def score_entry(levels: dict[str, dict[str, str]], target_id: str | None = None, **chosen: str) -> dict:
    """Builds one Pain Point score row from level names, e.g. `severity="Major", frequency="Constant"`;
    `target_id=None` is the General row (every criterion, including those scored for the whole Pain Point)."""
    return {"target_id": target_id, "levels": {axis: levels[axis][name] for axis, name in chosen.items()}}


def set_pain_point_scores(headers: dict, project_id: str, pain_point_id: str, scores: list[dict]) -> dict:
    """Replaces a Pain Point's scores (the General row and the personas that differ)."""
    r = web.put(
        f"{BASE}/projects/{project_id}/modules/context_strategy/pain-points/{pain_point_id}/scores",
        json={"scores": scores}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def set_project_scoring_cell_ratings(headers: dict, project_id: str, scheme: str, model: str, cells: list[dict]) -> dict:
    """Overrides a project's per-cell ratings for a two-axis model (generic
    scoring-matrix core)."""
    r = web.put(
        f"{BASE}/projects/{project_id}/scoring-schemes/{scheme}/models/{model}/cell-ratings", json={"cells": cells},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_project_pain_point_relationship(
    headers: dict, project_id: str, pain_point_id: str, *, kind: str, target_id: str
) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/pain-points/{pain_point_id}/relationships",
        json={"kind": kind, "target_id": target_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_auditor_role(headers: dict, org_id: str, user_id: str) -> None:
    """Creates the "Auditor" organisation role (View Organisation Audit Log) and grants it to one person, so the
    organisation audit log can be read without an administrator role."""
    role = web.post(
        f"{BASE}/orgs/{org_id}/custom-roles",
        json={
            "name": "Auditor", "description": "Reads and exports the organisation audit log.", "scope": "org",
            "permissions": ["view_org_audit_log"],
        },
        headers=headers, timeout=30,
    )
    role.raise_for_status()
    r = web.post(
        f"{BASE}/orgs/{org_id}/custom-roles/{role.json()['id']}/users/{user_id}", json={}, headers=headers, timeout=30,
    )
    r.raise_for_status()
