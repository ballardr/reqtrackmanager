"""
Module: seeding.e2e_api

The HTTP helpers and fixed names shared by the browser-test seed script and the modules' browser-test seed steps.

Responsibilities:
- `BASE`, the project creation call and the fixed project and persona names more than one step uses.

Design decisions:
- Every call goes through `app.seeding.http.web`, so a test routes the whole seed to the in-process application.
- A helper only the script uses stays in `scripts/seed_e2e_dataset.py`; one only a module uses is in its `seed_e2e.py`.

External dependencies: `httpx` through `app.seeding.http`.
"""

from __future__ import annotations

from app.seeding.http import web

BASE = "http://localhost:8000/api/v1"


def create_project(
    headers: dict, org_id: str, name: str, summary: str,
    *, parent_project_id: str | None = None, role_inheritance_mode: str | None = None,
    role_inheritance_filter_role: str | None = None, can_be_parent: bool = False,
) -> dict:
    payload: dict = {"organization_id": org_id, "name": name, "summary": summary}
    if parent_project_id is not None:
        payload["parent_project_id"] = parent_project_id
    if role_inheritance_mode is not None:
        payload["role_inheritance_mode"] = role_inheritance_mode
    if role_inheritance_filter_role is not None:
        payload["role_inheritance_filter_role"] = role_inheritance_filter_role
    if can_be_parent:
        payload["can_be_parent"] = True
    r = web.post(f"{BASE}/projects", json=payload, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


# Fixed hierarchy fixture for project-hierarchy.spec.ts: Gamma-4 mirrors all roles from Gamma-3 (forward) and Gamma-3
# consumes members from Gamma-4 (reverse, member source); docs/decisions.md, hierarchical projects. No other spec may
# depend on this pair's configuration.
GAMMA3_NAME = "Gamma-3 Hierarchy Parent"


GAMMA4_NAME = "Gamma-4 Hierarchy Child"


# Stakeholders & Personas. The module is default-off and enabled for Gamma only, so Alpha and Beta keep the nav and module
# list their specs assert. The persona Playwright spec builds its own organisation rather than using these names.
PERSONA_ORG_WEIGHTED_NAME = "E2E Field Inspector"


PERSONA_PROJECT_NAME = "E2E Hierarchy Operator"


def enable_module(headers: dict, org_id: str, module_key: str) -> None:
    r = web.put(f"{BASE}/orgs/{org_id}/modules/{module_key}", json={"enabled": True}, headers=headers, timeout=30)
    r.raise_for_status()
