"""
Module: scripts.seed_e2e_dataset

Seeds a fixed, multi-org, multi-persona dataset for the Playwright suite under tests/playwright/tests/e2e-workflows/
(docs/e2e-workflows.md has the persona and workflow catalogue).

Design decisions:
- Every org, user, project, requirement and change request is created through the real HTTP API, including the zero-org
  server-admin persona's departure (`DELETE /orgs/{id}/membership` on itself, the self-service "leave organisation").
- The records of a module are created by its `seed_e2e.py` through `ModuleDefinition.seed_hooks` (`app.seeding.context.run_phase`),
  so a module needs no edit here.
- Ordering is shaped by RBAC: creating an organisation grants its creator (a server admin) no role in it, only
  `create_org_user` has a server-admin carve-out, and `assign_org_role` needs an existing org_admin of that organisation.
  A persona needing a role in a second organisation therefore relies on a throwaway "bootstrap helper" user created as
  that organisation's first org_admin, which then grants the role.

Run via (from tests/container):
    docker compose exec backend python scripts/seed_e2e_dataset.py

Idempotent: exits unchanged if "E2E Alpha Robotics" exists. Intended for a freshly migrated database.
"""

from __future__ import annotations

import base64
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the application package, when run as `python scripts/<name>.py`
sys.path.insert(0, str(Path(__file__).resolve().parent))
from seed_notification_samples import seed_notification_samples  # noqa: E402
from seed_service_users import seed_service_users  # noqa: E402
from seed_stale_samples import seed_stale_sample  # noqa: E402

from app.seeding.context import SeedContext, run_phase  # noqa: E402
from app.seeding.e2e_api import BASE, GAMMA3_NAME, GAMMA4_NAME, create_project  # noqa: E402
from app.seeding.http import web  # noqa: E402

ADMIN_EMAIL = "admin@example.com"


ADMIN_PASSWORD = "ChangeMe123!"


PASSWORD = "E2ePass123!"


REQUIREMENT_NAMES = [
    "Must respond to input within 50ms",
    "Must support configuration via file",
    "Must log all state transitions",
    "Must recover automatically after a fault",
    "Must expose a health-check endpoint",
    "Must support role-based access control",
    "Must validate all external input",
    "Must run on the target hardware profile",
]


def login(email: str, password: str) -> str:
    r = web.post(f"{BASE}/auth/login", json={"email": email, "password": password}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def h(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def create_org(admin_headers: dict, name: str) -> dict:
    r = web.post(f"{BASE}/orgs", json={"name": name}, headers=admin_headers, timeout=30)
    r.raise_for_status()
    return r.json()


def create_org_user(admin_headers: dict, org_id: str, email: str, display_name: str, role: str) -> dict:
    r = web.post(
        f"{BASE}/orgs/{org_id}/users",
        json={"email": email, "display_name": display_name, "password": PASSWORD, "role": role},
        headers=admin_headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def assign_org_role(org_admin_headers: dict, org_id: str, user_id: str, role: str) -> None:
    r = web.post(
        f"{BASE}/orgs/{org_id}/users/{user_id}/roles", json={"user_id": user_id, "role": role},
        headers=org_admin_headers, timeout=30,
    )
    r.raise_for_status()


def set_external_user_policy(org_admin_headers: dict, org_id: str, policy: str) -> None:
    """Sets only `external_user_policy`, round-tripping the org's other advanced settings unchanged."""
    r = web.get(f"{BASE}/orgs/{org_id}/advanced-settings", headers=org_admin_headers, timeout=30)
    r.raise_for_status()
    settings = r.json()
    settings["external_user_policy"] = policy
    r = web.put(f"{BASE}/orgs/{org_id}/advanced-settings", json=settings, headers=org_admin_headers, timeout=30)
    r.raise_for_status()


def add_member_source(headers: dict, project_id: str, source_project_id: str) -> None:
    """Adds `source_project_id` (a direct child of `project_id`) to
    `project_id`'s member-source list — the reverse (child -> parent) RBAC
    mechanism, authorized by managing the parent (`project_id`), per
    docs/decisions.md's "Hierarchical projects" entry."""
    r = web.post(
        f"{BASE}/projects/{project_id}/member-sources", json={"source_project_id": source_project_id},
        headers=headers, timeout=30,
    )
    r.raise_for_status()


def assign_project_role(headers: dict, project_id: str, user_id: str, role: str) -> None:
    r = web.post(
        f"{BASE}/projects/{project_id}/roles", json={"user_id": user_id, "role": role},
        headers=headers, timeout=30,
    )
    r.raise_for_status()


def set_project_terminology(headers: dict, project_id: str, terminology: dict[str, str]) -> dict:
    """Sets a project's per-project terminology overrides (C-C-03), the same
    `PUT /projects/{id}/terminology` endpoint Project Admin's Terminology tab
    uses. See TERMINOLOGY_PROJECT_NAME's docstring below for why this is a
    dedicated, 7th seeded project rather than applied to one of the 6
    projects every other spec already reuses."""
    r = web.put(f"{BASE}/projects/{project_id}/terminology", json={"terminology": terminology}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


# Fixed values the terminology-override Playwright spec asserts verbatim (docs/decisions.md, terminology). The project is
# dedicated to that spec, since the Alpha/Beta/Gamma-N projects other specs reuse check default-English button and nav
# text that an override would break. No other spec may depend on its terminology.
TERMINOLOGY_PROJECT_NAME = "Delta-1 Terminology Demo"


TERMINOLOGY_OVERRIDE = {"stage": "Phase", "requirement": "Spec", "change_request": "ECR"}


# A project dedicated to the require-change-request-for-links Playwright coverage (the "dedicated project, not a shared
# one" convention, as TERMINOLOGY_PROJECT_NAME and GAMMA3_NAME/GAMMA4_NAME): Alpha-1's fixed links and actions make it
# unsuitable for a project-level setting change, and Delta-1 is reserved for terminology overrides.
LINK_LOCK_PROJECT_NAME = "Epsilon-1 Link Lock Demo"


# A project holding one submitted modify-requirement change request that proposes three links, the last made unmergeable
# on purpose (its record is linked directly after the request), giving the approval dialog's "cannot be merged, with
# the reason" state a fixed fixture. Read-only: nothing may approve or reject it (change-request-proposed-links.spec.ts
# builds its own organisation for that).
PROPOSED_LINKS_PROJECT_NAME = "Zeta-1 Proposed Links Demo"


ALIASES_PROJECT_NAME = "Eta-1 Requirement Aliases Demo"


ALIASES_DISABLED_PROJECT_NAME = "Theta-1 Aliases Disabled Demo"


# A project with several components and categories whose prefixes were suggested from the names (one collision
# numbered, one long name abbreviated) and one empty component, for the Structure page's tree and suggestion.
STRUCTURE_PROJECT_NAME = "Iota-1 Structure Tree Demo"


# A parent that owns a project-level link type, and a
# child that uses it and inherits its hide of an organisation type. Kept apart from Gamma-3/4 so the hierarchy spec's
# fixture stays untouched.
LINK_TYPES_PARENT_NAME = "Gamma-5 Link Types Parent"


LINK_TYPES_CHILD_NAME = "Gamma-6 Link Types Child"


LINK_TYPES_PARENT_VERB = "E2E Parent verb"


LINK_TYPES_HIDDEN_ORG_TYPE = "Mitigates"


# The same pair carries one cross-level link of each kind — a directional type (the upstream end must be
# in the same or a parent project) and an either-way symmetric one ("Related to").
NESTING_DIRECTIONAL_TYPE = "E2E Derives (nested)"


def create_component(headers: dict, project_id: str, name: str, prefix: str) -> dict:
    r = web.post(f"{BASE}/projects/{project_id}/components", json={"name": name, "prefix": prefix}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def create_category(headers: dict, project_id: str, component_id: str, name: str, prefix: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/categories",
        json={"name": name, "prefix": prefix, "component_id": component_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


_REQUIREMENT_TYPES: dict[str, list[dict]] = {}


_REQUIREMENTS_CREATED: dict[str, int] = {}


def create_requirement(headers: dict, project_id: str, name: str, reasoning: str, component_id: str, category_id: str) -> dict:
    """Creates a requirement; the project's requirement types are given out in turn (Business, Stakeholder, Project)."""
    if project_id not in _REQUIREMENT_TYPES:
        listed = web.get(f"{BASE}/projects/{project_id}/requirement-types", headers=headers, timeout=30)
        listed.raise_for_status()
        _REQUIREMENT_TYPES[project_id] = [t for t in listed.json() if t["is_enabled"]]
    types = _REQUIREMENT_TYPES[project_id]
    position = _REQUIREMENTS_CREATED.get(project_id, 0)
    _REQUIREMENTS_CREATED[project_id] = position + 1
    r = web.post(
        f"{BASE}/projects/{project_id}/requirements",
        json={
            "name": name, "reasoning": reasoning, "component_id": component_id, "category_id": category_id, "keywords": [],
            "type_id": types[position % len(types)]["id"] if types else None,
        },
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_link_type(
    headers: dict, org_id: str, *, forward_name: str, reverse_name: str, flow: str = "none",
    allowed_source_types: list[str] | None = None, allowed_target_types: list[str] | None = None,
    nesting_scope: str = "ancestor_either_way",
) -> dict:
    """`flow` says where the link's target sits in a traceability chain: "forward_is_upstream",
    "forward_is_downstream" or "none" (see `models.enums.LinkFlow`). `allowed_source_types` /
    `allowed_target_types` restrict which artefact types the link may run from / to (`None` = any).
    `nesting_scope` says whether it may join a project and its parent/child ("same_project",
    "upstream_in_ancestor" (needs a flow) or "ancestor_either_way")."""
    r = web.post(
        f"{BASE}/orgs/{org_id}/link-types",
        json={
            "forward_name": forward_name, "reverse_name": reverse_name, "flow": flow,
            "allowed_source_types": allowed_source_types, "allowed_target_types": allowed_target_types,
            "nesting_scope": nesting_scope,
        },
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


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
    "schema_version": 1, "family": "document", "orientation": "portrait", "margins": {"left": 2, "right": 2},
    "page_styles": [{"name": "Wide tables", "page_size": "A3", "orientation": "landscape", "margins": {"left": 1.5, "right": 1.5}}],
    "nodes": [
        {"type": "heading", "text": "{{report_title}}"},
        {"type": "text", "text": "Context & Strategy for **{{project_name}}**, built from report widgets."},
        {"type": "heading", "level": 2, "text": "Headline figures"},
        {"type": "widget", "key": "context_strategy.summary.figures", "params": {"stale_months": 12}},
        {
            "type": "section", "page_style": "Wide tables",
            "children": [
                {"type": "heading", "level": 2, "text": "Pain Points by type and status"},
                {"type": "text", "text": "Open and closed Pain Points, as counted by the Pain Point coverage report."},
                {"type": "widget", "key": "context_strategy.pain-point-coverage.matrix", "empty_text": "No Pain Points yet."},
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


def create_report_layout(headers: dict, path: str, name: str, description: str, tree: dict) -> dict:
    """Creates a custom report layout at one tier: `/orgs/{id}` or `/projects/{id}` (followed by `/report-layouts`)."""
    r = web.post(
        f"{BASE}{path}/report-layouts", json={"name": name, "description": description, "family": "document", "tree": tree},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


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


def create_report_pack(headers: dict, path: str, name: str, description: str, definition: dict) -> dict:
    """Creates a report pack at one tier: `/orgs/{id}` or `/projects/{id}` (followed by `/report-packs`)."""
    r = web.post(
        f"{BASE}{path}/report-packs", json={"name": name, "description": description, "definition": definition},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_org_workflow(headers: dict, org_id: str, name: str, phases: list[tuple[str, str]]) -> dict:
    """An organisation stage workflow (name and ordered `(phase name, kind)` pairs), for a spec that starts from a
    populated Stage workflows list; the first phase is the starting phase."""
    r = web.post(
        f"{BASE}/orgs/{org_id}/stage-workflows",
        json={"name": name, "phases": [{"name": phase, "kind": kind} for phase, kind in phases]}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_project_link_type(
    headers: dict, project_id: str, *, forward_name: str, reverse_name: str, flow: str = "none",
) -> dict:
    """A link type local to one project (usable there and in every nested project)."""
    r = web.post(
        f"{BASE}/projects/{project_id}/link-types",
        json={"forward_name": forward_name, "reverse_name": reverse_name, "flow": flow}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def set_link_type_visibility(headers: dict, project_id: str, link_type_id: str, hidden: bool) -> dict:
    """Hides (or re-shows) a link type the project can reach, for that project and the ones nested under it."""
    r = web.put(
        f"{BASE}/projects/{project_id}/link-types/{link_type_id}/visibility", json={"hidden": hidden}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_artefact_link(
    headers: dict, project_id: str, source_type: str, source_id: str, link_type_id: str, target_type: str, target_id: str,
    other_project_id: str | None = None,
) -> dict:
    """A link between any two artefacts through the generic link-authoring endpoint; `other_project_id` is the
    target's project when it is a parent or child of `project_id` (a cross-level link)."""
    body = {"link_type_id": link_type_id, "direction": "outgoing", "other_type": target_type, "other_id": target_id}
    if other_project_id is not None:
        body["other_project_id"] = other_project_id
    r = web.post(
        f"{BASE}/projects/{project_id}/artefacts/{source_type}/{source_id}/links", json=body, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def get_org_link_type(headers: dict, org_id: str, forward_name: str) -> dict:
    """The organisation's link type with this forward name (a seeded one such as "Related to")."""
    r = web.get(f"{BASE}/orgs/{org_id}/link-types", headers=headers, timeout=30)
    r.raise_for_status()
    return next(t for t in r.json() if t["forward_name"] == forward_name)


def create_requirement_link(headers: dict, project_id: str, requirement_id: str, target_requirement_id: str, link_type_id: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/requirements/{requirement_id}/links",
        json={"target_requirement_id": target_requirement_id, "link_type_id": link_type_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_and_link_action(headers: dict, project_id: str, requirement_id: str, *, title: str, action_type_id: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/requirements/{requirement_id}/actions/create-and-link",
        json={"title": title, "description": "E2E seed action.", "action_type_id": action_type_id},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def upload_requirement_attachment(headers: dict, project_id: str, requirement_id: str, filename: str, content: bytes) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/requirements/{requirement_id}/files",
        files={"file": (filename, content, "text/plain")}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def upload_action_attachment(headers: dict, project_id: str, action_id: str, filename: str, content: bytes) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/actions/{action_id}/files",
        files={"file": (filename, content, "application/pdf")}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def add_comment(headers: dict, project_id: str, requirement_id: str, body: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/requirements/{requirement_id}/comments",
        json={"body": body}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def upload_comment_attachment(headers: dict, project_id: str, requirement_id: str, comment_id: str, filename: str, content: bytes) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/requirements/{requirement_id}/comments/{comment_id}/files",
        files={"file": (filename, content, "text/plain")}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


# A 1x1 transparent PNG: the project's report image library picture on Alpha-1 (the Files page's preview and source filter).
E2E_LIBRARY_PICTURE = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def upload_project_report_image(headers: dict, project_id: str, filename: str, content: bytes) -> dict:
    """Adds a picture to a project's report image library (it appears on the project's Files page as a library picture)."""
    r = web.post(
        f"{BASE}/projects/{project_id}/report-images", files={"file": (filename, content, "image/png")}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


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


def seed_structure_tree(headers: dict, project_id: str) -> None:
    """Gives a project several components and categories, leaving every prefix to the server's suggestion.

    "Power Supply" takes PS and "Pressure Sensors" the numbered PS2; "Power Distribution Unit Controller Board" is
    abbreviated; "Spare Parts" has no categories.
    """
    components = {}
    for name in ("Power Supply", "Pressure Sensors", "Power Distribution Unit Controller Board", "Spare Parts"):
        r = web.post(f"{BASE}/projects/{project_id}/components", json={"name": name}, headers=headers, timeout=30)
        r.raise_for_status()
        components[name] = r.json()
    for component, names in (
        ("Power Supply", ("Fuse Block", "Fan Bay", "Cable Harness")),
        ("Pressure Sensors", ("Calibration", "Housing")),
        ("Power Distribution Unit Controller Board", ("Firmware",)),
    ):
        for name in names:
            r = web.post(
                f"{BASE}/projects/{project_id}/categories",
                json={"name": name, "component_id": components[component]["id"]}, headers=headers, timeout=30,
            )
            r.raise_for_status()


def add_requirement_alias(headers: dict, project: dict, requirement: dict) -> dict:
    """Places `requirement` in the other component and category of a `seed_project_content` project (its Software
    Performance when it sits in Hardware, else Hardware Functional) and returns the requirement with its alias."""
    categories = web.get(f"{BASE}/projects/{project['id']}/categories", headers=headers, timeout=30).json()
    other = next(c for c in categories if c["id"] != requirement["category_id"])
    r = web.put(
        f"{BASE}/projects/{project['id']}/requirements/{requirement['id']}/aliases",
        json={"places": [{"component_id": other["component_id"], "category_id": other["id"]}]}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def seed_project_content(headers: dict, project: dict, req_count: int) -> list[dict]:
    """Adds two components, two categories, and `req_count` requirements to a project."""
    hw = create_component(headers, project["id"], "Hardware", "HW")
    sw = create_component(headers, project["id"], "Software", "SW")
    fn = create_category(headers, project["id"], hw["id"], "Functional", "FN")
    perf = create_category(headers, project["id"], sw["id"], "Performance", "PERF")
    reqs = []
    for i in range(req_count):
        name = REQUIREMENT_NAMES[i % len(REQUIREMENT_NAMES)]
        if i >= len(REQUIREMENT_NAMES):
            name = f"{name} (variant {i // len(REQUIREMENT_NAMES) + 1})"
        component = hw if i % 2 == 0 else sw
        category = fn if i % 2 == 0 else perf
        reqs.append(create_requirement(headers, project["id"], name, f"Reasoning: {name.lower()}.", component["id"], category["id"]))
    return reqs


def main() -> None:
    ctx = SeedContext()
    admin_token = login(ADMIN_EMAIL, ADMIN_PASSWORD)
    h_admin = h(admin_token)
    existing_orgs = web.get(f"{BASE}/orgs", headers=h_admin, timeout=30).json()
    if any(o["name"] == "E2E Alpha Robotics" for o in existing_orgs):
        print("E2E dataset already seeded (found 'E2E Alpha Robotics'). Exiting without changes.")
        return
    print("Creating organisations...")
    alpha = create_org(h_admin, "E2E Alpha Robotics")
    beta = create_org(h_admin, "E2E Beta Software")
    gamma = create_org(h_admin, "E2E Gamma Labs")
    print("Creating persona users...")
    serveradmin = create_org_user(h_admin, alpha["id"], "e2e-serveradmin@example.com", "E2E Server Admin Only", "member")
    orgadmin_ab = create_org_user(h_admin, alpha["id"], "e2e-orgadmin-ab@example.com", "E2E OrgAdmin AlphaBeta", "org_admin")
    create_org_user(h_admin, gamma["id"], "e2e-orgadmin-g@example.com", "E2E OrgAdmin Gamma", "org_admin")
    stakeholder_a = create_org_user(h_admin, alpha["id"], "e2e-stakeholder-a@example.com", "E2E Stakeholder AlphaOnly", "member")
    stakeholder_a2 = create_org_user(h_admin, alpha["id"], "e2e-stakeholder-a2@example.com", "E2E Stakeholder AlphaOnly Two", "member")
    member_ab = create_org_user(h_admin, alpha["id"], "e2e-member-ab@example.com", "E2E Member AlphaBeta", "member")
    create_org_user(h_admin, alpha["id"], "e2e-orphan@example.com", "E2E Orphan Candidate", "member")
    # Server-tier subscription roles: ordinary Alpha members who additionally hold one cross-tenant role each.
    for email, name, role in (
        ("e2e-subscription-manager@example.com", "E2E Platform Subscription Manager", "subscription_manager"),
        ("e2e-removal-authority@example.com", "E2E Subscription Removal Authority", "subscription_removal_authority"),
        ("e2e-module-admin@example.com", "E2E Module Administrator", "module_administrator"),
    ):
        holder = create_org_user(h_admin, alpha["id"], email, name, "member")
        r = web.post(
            f"{BASE}/system/users/{holder['user_id']}/server-roles", json={"role": role}, headers=h_admin, timeout=30,
        )
        r.raise_for_status()
    # No org-level role, for project-hierarchy.spec.ts: it exercises the parent-manage-only child-creation path
    # (docs/decisions.md decision 11), which must work with no org-level standing, and the `parent_required` block that
    # keeps such a manager from detaching what they create.
    projectmgr_g = create_org_user(h_admin, gamma["id"], "e2e-projectmgr-g@example.com", "E2E ProjectMgr Gamma Only", "member")
    # Bootstrap helper: a server admin cannot grant a role in an organisation they do not belong to (`assign_org_role`
    # needs an org_admin caller; only creating a new user has a carve-out). A throwaway user becomes Beta's first
    # org_admin to grant orgadmin_ab and member_ab their second-organisation roles. Not a documented persona; the
    # Playwright suite never signs in as it.
    create_org_user(h_admin, beta["id"], "e2e-bootstrap-beta@example.com", "E2E Bootstrap Helper (Beta)", "org_admin")
    h_beta_bootstrap = h(login("e2e-bootstrap-beta@example.com", PASSWORD))
    # Both already belong to Alpha, so Beta's default policy (no external users) refuses them; open it for
    # the two grants and close it again so the dataset keeps Beta's default.
    set_external_user_policy(h_beta_bootstrap, beta["id"], "anyone")
    assign_org_role(h_beta_bootstrap, beta["id"], orgadmin_ab["user_id"], "org_admin")
    assign_org_role(h_beta_bootstrap, beta["id"], member_ab["user_id"], "member")
    set_external_user_policy(h_beta_bootstrap, beta["id"], "disabled")
    print("Granting server-admin to the zero-org persona...")
    r = web.put(
        f"{BASE}/system/users/{serveradmin['user_id']}/server-admin", json={"is_server_admin": True},
        headers=h_admin, timeout=30,
    )
    r.raise_for_status()
    print("Zero-org persona leaves Alpha through the self-service endpoint...")
    h_serveradmin = h(login("e2e-serveradmin@example.com", PASSWORD))
    r = web.delete(f"{BASE}/orgs/{alpha['id']}/membership", headers=h_serveradmin, timeout=30)
    r.raise_for_status()
    print("Orphan candidate leaves Alpha through the same self-service endpoint, for the user-directory/ban workflow...")
    h_orphan = h(login("e2e-orphan@example.com", PASSWORD))
    r = web.delete(f"{BASE}/orgs/{alpha['id']}/membership", headers=h_orphan, timeout=30)
    r.raise_for_status()
    h_ab = h(login("e2e-orgadmin-ab@example.com", PASSWORD))
    h_g = h(login("e2e-orgadmin-g@example.com", PASSWORD))
    print("Setting Alpha's outgoing-email branding (org-level footer override)...")
    r = web.put(
        f"{BASE}/orgs/{alpha['id']}/branding",
        json={
            "accent_color_hex": None, "header_title": None,
            "email_footer_company_name": "E2E Alpha Robotics",
            "email_footer_website": "https://alpha-robotics.example.com",
            "email_footer_address": "1 Test Fixture Way\nAlpha City, AC 00001",
        },
        headers=h_ab, timeout=30,
    )
    r.raise_for_status()
    print("Creating Alpha's custom stage workflow (Stage workflows, step list, used-by)...")
    create_org_workflow(h_ab, alpha["id"], "Seeded outsourced work", [
        ("Scoping", "open"), ("Review board", "review"), ("Tendering", "on_hold"), ("Awarded", "locked"), ("Completion", "closed"),
    ])
    print("Creating projects (2 per org)...")
    alpha1 = create_project(h_ab, alpha["id"], "Alpha-1 Robotic Arm Controller", "E2E seed project.")
    alpha2 = create_project(h_ab, alpha["id"], "Alpha-2 Sensor Fusion Platform", "E2E seed project.")
    beta1 = create_project(h_ab, beta["id"], "Beta-1 Billing Engine", "E2E seed project.")
    beta2 = create_project(h_ab, beta["id"], "Beta-2 Customer Portal", "E2E seed project.")
    gamma1 = create_project(
        h_g, gamma["id"], "Gamma-1 Lab Instrument Suite", "E2E seed project.",
        # Eligible to be a parent (docs/decisions.md): project-hierarchy.spec.ts's
        # relaxed-creation-path test creates a sub-project of Gamma-1 live.
        can_be_parent=True,
    )
    gamma2 = create_project(h_g, gamma["id"], "Gamma-2 Data Pipeline", "E2E seed project.")
    print(f"Creating {GAMMA3_NAME!r} / {GAMMA4_NAME!r} (fixed project-hierarchy fixture for project-hierarchy.spec.ts)...")
    gamma3 = create_project(
        h_g, gamma["id"], GAMMA3_NAME, "E2E seed project — hierarchy parent fixture.", can_be_parent=True,
    )
    gamma4 = create_project(
        h_g, gamma["id"], GAMMA4_NAME, "E2E seed project — hierarchy child fixture.",
        parent_project_id=gamma3["id"], role_inheritance_mode="mirror_all",
    )
    # Reverse direction (child -> parent), authorized by managing the
    # parent: Gamma-3 consumes members from Gamma-4 too, so the same fixed
    # pair demonstrates both RBAC-cascade mechanisms at once.
    add_member_source(h_g, gamma3["id"], gamma4["id"])
    print(f"Creating {TERMINOLOGY_PROJECT_NAME!r} and setting its terminology override (C-C-03)...")
    delta1 = create_project(
        h_ab, alpha["id"], TERMINOLOGY_PROJECT_NAME,
        "E2E seed project dedicated to the terminology-override Playwright spec.",
    )
    set_project_terminology(h_ab, delta1["id"], TERMINOLOGY_OVERRIDE)
    print(f"Creating {LINK_LOCK_PROJECT_NAME!r} (link-lock fixture for link-and-action-change-request-locking"
          ".spec.ts) — its own dedicated project, per this file's existing"
          " convention (PROJECT_NAMES.delta1/gamma3/gamma4) of a project no other spec may depend on rather than"
          " repurposing a shared one. Given components/categories only (no requirements of its own) — that spec"
          " creates, links, and approves its own throwaway requirements dynamically each run (the same fix"
          " `requirement-actions.spec.ts` already applied after discovering a *fixed* seeded link/action here"
          " would make the spec non-idempotent: unlinking/removing/approving is one-way, so a second run against"
          " the same database would find the seeded fixture already consumed).")
    epsilon1 = create_project(
        h_ab, alpha["id"], LINK_LOCK_PROJECT_NAME,
        "E2E seed project dedicated to the link-lock (require-change-request-for-links) Playwright coverage.",
    )
    r = web.patch(
        f"{BASE}/projects/{epsilon1['id']}", json={"require_change_request_for_approved_links": True},
        headers=h_ab, timeout=30,
    )
    r.raise_for_status()
    seed_project_content(h_ab, epsilon1, 0)
    print(f"Creating {PROPOSED_LINKS_PROJECT_NAME!r} with a submitted change request that proposes three links, the"
          " last made unmergeable...")
    zeta1 = create_project(
        h_ab, alpha["id"], PROPOSED_LINKS_PROJECT_NAME,
        "E2E seed project holding a pending change request with proposed links (read-only fixture).",
    )
    zeta1_reqs = seed_project_content(h_ab, zeta1, 4)
    r = web.post(f"{BASE}/projects/{zeta1['id']}/requirements/{zeta1_reqs[0]['id']}/approve", headers=h_ab, timeout=30)
    r.raise_for_status()
    related_type = get_org_link_type(h_ab, alpha["id"], "Related to")
    r = web.post(
        f"{BASE}/projects/{zeta1['id']}/change-requests",
        json={
            "kind": "modify_requirement", "requirement_id": zeta1_reqs[0]["id"], "changed_fields": ["reasoning"],
            "proposed_reasoning": "Reasoning updated by the proposed-links seed request.",
            "reason": "E2E seed: a request that proposes three links.",
            "proposed_links": [
                {"link_type_id": related_type["id"], "direction": "outgoing", "other_type": "requirement", "other_id": req["id"]}
                for req in zeta1_reqs[1:]
            ],
        },
        headers=h_ab, timeout=30,
    )
    r.raise_for_status()
    zeta1_request = r.json()
    r = web.post(f"{BASE}/projects/{zeta1['id']}/change-requests/{zeta1_request['id']}/submit", headers=h_ab, timeout=30)
    r.raise_for_status()
    # Made after the request: the third record is now linked directly, so that proposed link cannot be merged.
    create_artefact_link(h_ab, zeta1["id"], "requirement", zeta1_reqs[0]["id"], related_type["id"], "requirement", zeta1_reqs[3]["id"])
    print(f"Creating {ALIASES_PROJECT_NAME!r} (a requirement placed in two components, with an alias code) and"
          f" {ALIASES_DISABLED_PROJECT_NAME!r} (new aliases disabled; its existing alias still resolves)...")
    eta1 = create_project(
        h_ab, alpha["id"], ALIASES_PROJECT_NAME, "E2E seed project holding a requirement that sits in two components.",
    )
    eta1_reqs = seed_project_content(h_ab, eta1, 3)
    eta1_aliased = add_requirement_alias(h_ab, eta1, eta1_reqs[0])
    theta1 = create_project(
        h_ab, alpha["id"], ALIASES_DISABLED_PROJECT_NAME, "E2E seed project where new requirement aliases are disabled.",
    )
    theta1_reqs = seed_project_content(h_ab, theta1, 3)
    theta1_aliased = add_requirement_alias(h_ab, theta1, theta1_reqs[0])
    r = web.put(f"{BASE}/projects/{theta1['id']}/requirement-aliases", json={"mode": "disabled"}, headers=h_ab, timeout=30)
    r.raise_for_status()
    print(f"Creating {STRUCTURE_PROJECT_NAME!r} (components and categories with suggested prefixes, one empty component)...")
    iota1 = create_project(
        h_ab, alpha["id"], STRUCTURE_PROJECT_NAME, "E2E seed project holding a component and category tree.",
    )
    seed_structure_tree(h_ab, iota1["id"])
    print("Seeding a stale draft requirement with a project stale policy on the structure project...")
    iota1_category = web.get(f"{BASE}/projects/{iota1['id']}/categories", headers=h_ab, timeout=30).json()[0]
    stale_draft = create_requirement(
        h_ab, iota1["id"], "E2E Stale draft", "Reasoning: a draft nobody has touched.", iota1_category["component_id"], iota1_category["id"],
    )
    seed_stale_sample(BASE, h_ab, iota1["id"], stale_draft["id"])
    ctx.publish(alpha=alpha, gamma=gamma, gamma3=gamma3, h_ab=h_ab, h_g=h_g)
    run_phase(ctx, "e2e", "records")
    print("Assigning project-scoped roles...")
    assign_project_role(h_ab, alpha1["id"], stakeholder_a["user_id"], "stakeholder")
    assign_project_role(h_ab, alpha1["id"], stakeholder_a2["user_id"], "stakeholder")
    assign_project_role(h_ab, alpha1["id"], member_ab["user_id"], "member")
    assign_project_role(h_ab, beta1["id"], member_ab["user_id"], "member")
    assign_project_role(h_g, gamma1["id"], projectmgr_g["user_id"], "project_manager")
    # A direct role on Gamma-3 only, so it appears on Gamma-4 as forward-inherited (mirror_all); orgAdminGamma is already a
    # direct PM on both, so cannot show the "inherited, not direct" provenance case.
    assign_project_role(h_g, gamma3["id"], projectmgr_g["user_id"], "stakeholder")
    print("Seeding requirements (6-8 per project)...")
    alpha1_reqs = seed_project_content(h_ab, alpha1, 8)
    seed_project_content(h_ab, alpha2, 6)
    beta1_reqs = seed_project_content(h_ab, beta1, 7)
    seed_project_content(h_ab, beta2, 6)
    gamma1_reqs = seed_project_content(h_g, gamma1, 7)
    ctx.publish(gamma=gamma, gamma1=gamma1, gamma1_reqs=gamma1_reqs, gamma3=gamma3, h_g=h_g)
    run_phase(ctx, "e2e", "links")
    seed_project_content(h_g, gamma2, 6)
    print(f"Seeding project-level link types: {LINK_TYPES_PARENT_NAME!r} owns {LINK_TYPES_PARENT_VERB!r} and hides"
          f" the organisation's {LINK_TYPES_HIDDEN_ORG_TYPE!r}; its child {LINK_TYPES_CHILD_NAME!r} inherits both and links"
          " two of its requirements with the parent's type. Beta forbids project-level link types (the org switch).")
    gamma5 = create_project(h_g, gamma["id"], LINK_TYPES_PARENT_NAME, "E2E seed project — project-level link types parent.", can_be_parent=True)
    gamma6 = create_project(
        h_g, gamma["id"], LINK_TYPES_CHILD_NAME, "E2E seed project — project-level link types child.",
        parent_project_id=gamma5["id"],
    )
    gamma5_reqs = seed_project_content(h_g, gamma5, 2)
    gamma6_reqs = seed_project_content(h_g, gamma6, 2)
    print("Seeding custom report layouts: a Gamma organisation layout, a Gamma-5 layout its child inherits, and Gamma-6"
          " hiding the organisation's.")
    org_layout = create_report_layout(
        h_g, f"/orgs/{gamma['id']}", "E2E Org layout", "Organisation layout every Gamma project inherits.", REQUIREMENTS_BY_COMPONENT_LAYOUT,
    )
    create_report_layout(
        h_g, f"/projects/{gamma5['id']}", "E2E Gamma-5 layout", "Gamma-5's own layout.", REQUIREMENTS_BY_COMPONENT_LAYOUT,
    )
    hide_report_layout(h_g, gamma6["id"], org_layout["id"])
    create_report_layout(
        h_g, f"/orgs/{gamma['id']}", "E2E Variables layout", "Runs for the categories chosen when it is run.", REQUIREMENTS_BY_CATEGORY_LAYOUT,
    )
    create_report_layout(
        h_g, f"/orgs/{gamma['id']}", "E2E Widget layout", "Embeds Context & Strategy report tables as widgets.", CONTEXT_OVERVIEW_LAYOUT,
    )
    create_report_layout(
        h_g, f"/orgs/{gamma['id']}", "E2E Pictures layout", "A table of Pain Points with an images column.", PAIN_POINTS_WITH_PICTURES_LAYOUT,
    )
    print("Seeding saved report snippets: an organisation one, and Gamma-5's own.")
    create_report_snippet(
        h_g, f"/orgs/{gamma['id']}", "E2E Org snippet", "Organisation snippet every Gamma project inherits.",
        REQUIREMENTS_BY_COMPONENT_LAYOUT, start=2,
    )
    create_report_snippet(
        h_g, f"/projects/{gamma5['id']}", "E2E Gamma-5 snippet", "Gamma-5's own snippet.", REQUIREMENTS_BY_COMPONENT_LAYOUT, start=0,
        category="Gamma-5",
    )
    create_report_pack(
        h_g, f"/orgs/{gamma['id']}", "E2E Pack", "Two layouts handed over as one zip.",
        {
            "schema_version": 1,
            "variables": [{
                "name": "categories", "type": "enum", "multiple": True, "label": "Categories",
                "source": {"record_type": "requirement", "field": "category"},
            }],
            "entries": [
                {"kind": "layout", "name": "E2E Variables layout", "format": "pdf", "filename": "variables"},
                {"kind": "layout", "name": "E2E Org layout", "format": "docx"},
            ],
        },
    )
    parent_type = create_project_link_type(
        h_g, gamma5["id"], forward_name=LINK_TYPES_PARENT_VERB, reverse_name="E2E Parent reverse", flow="forward_is_upstream",
    )
    create_artefact_link(h_g, gamma6["id"], "requirement", gamma6_reqs[0]["id"], parent_type["id"], "requirement", gamma6_reqs[1]["id"])
    gamma_types = {t["forward_name"]: t for t in web.get(f"{BASE}/orgs/{gamma['id']}/link-types", headers=h_g, timeout=30).json()}
    set_link_type_visibility(h_g, gamma5["id"], gamma_types[LINK_TYPES_HIDDEN_ORG_TYPE]["id"], True)
    print("Seeding cross-level links between Gamma-6 (child) and Gamma-5 (parent): one with a directional type"
          f" ({NESTING_DIRECTIONAL_TYPE!r}, the upstream end in the parent) and one either-way symmetric 'Related to'...")
    directional = create_link_type(
        h_g, gamma["id"], forward_name=NESTING_DIRECTIONAL_TYPE, reverse_name="E2E Is source of (nested)",
        flow="forward_is_upstream", nesting_scope="upstream_in_ancestor",
    )
    create_artefact_link(
        h_g, gamma6["id"], "requirement", gamma6_reqs[0]["id"], directional["id"], "requirement", gamma5_reqs[0]["id"],
        other_project_id=gamma5["id"],
    )
    create_artefact_link(
        h_g, gamma5["id"], "requirement", gamma5_reqs[1]["id"], gamma_types["Related to"]["id"], "requirement",
        gamma6_reqs[1]["id"], other_project_id=gamma6["id"],
    )
    r = web.put(
        f"{BASE}/orgs/{beta['id']}/project-customisation", json={"locks": ["link_types"]}, headers=h_ab, timeout=30,
    )
    r.raise_for_status()
    delta1_reqs = seed_project_content(h_ab, delta1, 3)
    print("Locking Delta-1's first requirement so terminology-coverage.spec.ts can reach its 'Make {changeRequest}' link"
          "...")
    r = web.post(f"{BASE}/projects/{delta1['id']}/requirements/{delta1_reqs[0]['id']}/approve", headers=h_ab, timeout=30)
    r.raise_for_status()
    print("Locking one Alpha-1 requirement (approves it directly) for the CR-approval and bypass-attempt workflows...")
    locked_req = alpha1_reqs[0]
    r = web.put(
        f"{BASE}/projects/{alpha1['id']}/requirements/{locked_req['id']}",
        json={
            "name": locked_req["name"], "reasoning": locked_req["reasoning"], "clarification": "",
            "component_id": locked_req["component_id"], "category_id": locked_req["category_id"],
            "owner": locked_req["owner"], "status": "approved",
            "change_note": "E2E seed: locking for change-request workflow testing.",
        },
        headers=h_ab, timeout=30,
    )
    r.raise_for_status()
    print("Seeding a couple of pre-existing change requests for volume...")
    for headers, project, reqs in [(h_ab, beta1, beta1_reqs), (h_g, gamma1, gamma1_reqs)]:
        target = reqs[1]
        # A modify change request can only target an already-locked
        # requirement — approve
        # it directly first.
        r = web.post(f"{BASE}/projects/{project['id']}/requirements/{target['id']}/approve", headers=headers, timeout=30)
        r.raise_for_status()
        r = web.post(
            f"{BASE}/projects/{project['id']}/change-requests",
            json={
                "kind": "modify_requirement", "requirement_id": target["id"],
                "changed_fields": ["name", "reasoning"],
                "proposed_name": target["name"], "proposed_reasoning": target["reasoning"],
                "reason": "E2E seed: pre-existing change request for volume.",
            },
            headers=headers, timeout=30,
        )
        r.raise_for_status()
    print("Adding a custom link type and fixed requirement links/actions on Alpha-1, for the requirement-links "
          "and requirement-actions E2E specs...")
    e2e_link_type = create_link_type(
        h_ab, alpha["id"], forward_name="E2E Supersedes", reverse_name="E2E Is superseded by", flow="forward_is_upstream",
    )
    create_requirement_link(h_ab, alpha1["id"], alpha1_reqs[1]["id"], alpha1_reqs[0]["id"], e2e_link_type["id"])
    # A restricted type (a requirement may start it, only an action may be its target) for the link-type
    # restriction specs; the Pain Point -> Decision -> Requirement chain is covered by the links panel
    # spec, since Alpha has no Decisions module.
    create_link_type(
        h_ab, alpha["id"], forward_name="E2E Validated by action", reverse_name="E2E Validates",
        allowed_source_types=["requirement"], allowed_target_types=["requirement_action"],
    )
    alpha1_action_types = {t["name"]: t for t in web.get(f"{BASE}/projects/{alpha1['id']}/action-types", headers=h_ab, timeout=30).json()}
    e2e_review_action = create_and_link_action(
        h_ab, alpha1["id"], alpha1_reqs[2]["id"], title="E2E Review Action", action_type_id=alpha1_action_types["Review"]["id"],
    )
    set_action_outcome(h_ab, alpha1["id"], e2e_review_action, "completed")
    create_and_link_action(
        h_ab, alpha1["id"], alpha1_reqs[3]["id"], title="E2E Test Action", action_type_id=alpha1_action_types["Test"]["id"],
    )
    print("Seeding files on Alpha-1 across all three project-files origins (project-files.spec.ts)...")
    upload_requirement_attachment(
        h_ab, alpha1["id"], alpha1_reqs[4]["id"], "e2e-direct-attachment.txt", b"E2E direct requirement attachment.",
    )
    upload_action_attachment(
        h_ab, alpha1["id"], e2e_review_action["id"], "e2e-action-attachment.pdf", b"%PDF-fake E2E action attachment.",
    )
    files_comment = add_comment(h_ab, alpha1["id"], alpha1_reqs[5]["id"], "E2E: comment with an attachment.")
    upload_comment_attachment(
        h_ab, alpha1["id"], alpha1_reqs[5]["id"], files_comment["id"], "e2e-comment-attachment.txt", b"E2E comment attachment.",
    )
    upload_project_report_image(h_ab, alpha1["id"], "e2e-library-picture.png", E2E_LIBRARY_PICTURE)
    ctx.publish(gamma=gamma, h_g=h_g)
    run_phase(ctx, "e2e", "late_records")
    print("Seeding one notification of every target kind for the notified persona (notification-targets.spec.ts)...")
    notified = create_org_user(h_admin, alpha["id"], "e2e-notified@example.com", "E2E Notified Member", "member")
    assign_project_role(h_ab, alpha1["id"], notified["user_id"], "project_manager")
    skipped_kinds = seed_notification_samples("e2e-notified@example.com", alpha["id"], alpha1["id"])
    if skipped_kinds:
        print(f"  No record to point at for: {', '.join(skipped_kinds)} (not seeded).")
    print("Seeding two service users on Beta: one with no token, one with a revoked token (service-users.spec.ts)...")
    seed_service_users(BASE, h_ab, beta["id"], member_ab["user_id"])
    print("\nDone. Personas (all password: E2ePass123!):")
    print("  e2e-serveradmin@example.com   - server admin, zero org memberships")
    print("  e2e-orgadmin-ab@example.com   - org_admin of Alpha + Beta; PM on all 4 of those projects")
    print("  e2e-orgadmin-g@example.com    - org_admin of Gamma only; PM on both Gamma projects")
    print("  e2e-stakeholder-a@example.com - stakeholder on Alpha-1 only")
    print("  e2e-stakeholder-a2@example.com - second stakeholder on Alpha-1 only (for vote-tally coverage)")
    print("  e2e-member-ab@example.com     - member on Alpha-1 and Beta-1; no org-admin/project-creator rights anywhere")
    print("  e2e-subscription-manager@example.com - Alpha member holding the Platform subscription manager server role")
    print("  e2e-removal-authority@example.com     - Alpha member holding the Subscription removal authority server role")
    print("  e2e-module-admin@example.com          - Alpha member holding the Module administrator server role")
    print("  e2e-notified@example.com      - Alpha member, project manager on Alpha-1; holds one notification of every target kind")
    print("  e2e-orphan@example.com        - zero org memberships (left Alpha via self-service); for user-directory/ban workflow")
    print("  e2e-projectmgr-g@example.com  - Gamma member only (no org-admin/project-creator); PM on Gamma-1,"
          " stakeholder on Gamma-3 (direct, shows up as forward-inherited on Gamma-4)")
    print(f"\n{GAMMA3_NAME!r} (id {gamma3['id']}) mirror-all-inherits into {GAMMA4_NAME!r} (id {gamma4['id']});"
          f" {GAMMA3_NAME!r} also consumes members from {GAMMA4_NAME!r} (member-source) — fixed project-hierarchy.spec.ts fixture.")
    print(f"\n{LINK_TYPES_PARENT_NAME!r} owns the project-level link type {LINK_TYPES_PARENT_VERB!r} and hides {LINK_TYPES_HIDDEN_ORG_TYPE!r};"
          f" {LINK_TYPES_CHILD_NAME!r} inherits both and has a requirement link using the parent's type. E2E Beta Software"
          " forbids project-level link types (its Link types panel is read-only on every Beta project).")
    print(f"\n{PROPOSED_LINKS_PROJECT_NAME!r} ({zeta1['id']}) holds a submitted change request on {zeta1_reqs[0]['unique_code']}"
          f" proposing links to {', '.join(r['unique_code'] for r in zeta1_reqs[1:])}; the link to {zeta1_reqs[3]['unique_code']}"
          " is unmergeable (already linked), the other two are valid. Read-only fixture.")
    print(f"\n{ALIASES_PROJECT_NAME!r} ({eta1['id']}) holds {eta1_aliased['unique_code']} with the alias "
          f"{eta1_aliased['aliases'][0]['unique_code']}; {ALIASES_DISABLED_PROJECT_NAME!r} ({theta1['id']}) holds "
          f"{theta1_aliased['unique_code']} with the alias {theta1_aliased['aliases'][0]['unique_code']} and new aliases disabled.")
    print(f"\nLocked requirement for CR workflow: {locked_req['unique_code']} ({locked_req['name']}) in Alpha-1 ({alpha1['id']})")
    print(f"Custom link type 'E2E Supersedes' on Alpha, requirement link {alpha1_reqs[1]['unique_code']} -> {alpha1_reqs[0]['unique_code']}")
    print("Requirement actions: 'E2E Review Action' (completed) and 'E2E Test Action' (pending) on Alpha-1")
    print(f"Files on Alpha-1 ({alpha1['id']}): direct attachment on {alpha1_reqs[4]['unique_code']}, action attachment on "
          f"'E2E Review Action', comment attachment on {alpha1_reqs[5]['unique_code']}, and the report image library picture "
          "'e2e-library-picture.png' — one of each project-files origin.")
    run_phase(ctx, "e2e", "summary")


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPStatusError as exc:
        print(f"Seed failed: {exc.request.method} {exc.request.url} -> {exc.response.status_code} {exc.response.text}", file=sys.stderr)
        raise
