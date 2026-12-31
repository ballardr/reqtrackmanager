"""
Module: modules.stakeholders.seed_e2e

Seeds the personas, stakeholders, groups, needs and engagements for the browser-test script (`scripts/seed_e2e_dataset.py`).

Responsibilities:
- One function per phase of the script (`app.seeding.context.PHASES`), registered in `ModuleDefinition.seed_hooks`.
- Reads the organisations, projects and people the script created from the `SeedContext`.

Design decisions:
- Every record is created through the HTTP API (`app.seeding.e2e_api`), so the real create paths run.
- The names are fixed: the Playwright specs look the records up by them (docs/e2e-workflows.md).

External dependencies: `app.seeding.e2e_api`, `app.seeding.context`.
"""

from __future__ import annotations

from app.seeding.context import SeedContext
from app.seeding.e2e_api import (
    BASE,
    GAMMA3_NAME,
    GAMMA4_NAME,
    PERSONA_ORG_WEIGHTED_NAME,
    PERSONA_PROJECT_NAME,
    enable_module,
    web,
)

PERSONA_ORG_UNWEIGHTED_NAME = "E2E Compliance Auditor"


def create_persona(headers: dict, *, org_id: str | None = None, project_id: str | None = None, activate: bool = False, **fields) -> dict:
    """Creates an org- or project-scoped Persona (exactly one of `org_id`/`project_id`), optionally activating it."""
    base = f"{BASE}/orgs/{org_id}/modules/stakeholders" if org_id else f"{BASE}/projects/{project_id}/modules/stakeholders"
    r = web.post(f"{base}/personas", json=fields, headers=headers, timeout=30)
    r.raise_for_status()
    persona = r.json()
    if activate:
        r = web.post(f"{base}/personas/{persona['id']}/activate", json={}, headers=headers, timeout=30)
        r.raise_for_status()
        persona = r.json()
    return persona


def set_persona_weight_override(headers: dict, project_id: str, persona_id: str, weight: float) -> dict:
    r = web.put(
        f"{BASE}/projects/{project_id}/modules/stakeholders/personas/{persona_id}/weight",
        json={"weight": weight}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


# Stakeholders — enabled with the rest of the module on Gamma only.
# Fixed names a spec may rely on; the stakeholder Playwright spec itself builds
# its own disposable org rather than depending on these.
STAKEHOLDER_ORG_NAME = "E2E Safety Regulator"


STAKEHOLDER_PROJECT_NAME = "E2E Plant Manager"


# An org stakeholder hidden from Gamma-3 (and so from its child Gamma-4).
STAKEHOLDER_HIDDEN_NAME = "E2E Hidden Stakeholder"


PERSONA_HIDDEN_NAME = "E2E Hidden Persona"


# Stakeholder Needs — one on the Gamma-3 hierarchy parent, held by the
# project stakeholder; the need Playwright spec builds its own disposable data.
NEED_PROJECT_NAME = "E2E Keep the line running"


# Engagements on Gamma-3: a quick email log, and a focus group with anonymous participants and a finding.
ENGAGEMENT_EMAIL_NAME = "E2E Email follow-up"


ENGAGEMENT_FOCUS_GROUP_NAME = "E2E Focus group"


# Stakeholder groups on Gamma: an org taxonomy (a Client root whose children are mutually exclusive, and a
# Business group root), the regulator in two groups, and a Gamma-3 project group nested under an org group.
GROUP_CLIENT_NAME = "E2E Client"


GROUP_CLIENT_CHILD_NAME = "E2E Northern Utilities"


GROUP_CLIENT_OTHER_CHILD_NAME = "E2E Coastal Water"


GROUP_BUSINESS_NAME = "E2E Business group"


GROUP_BUSINESS_CHILD_NAME = "E2E Operations"


GROUP_PROJECT_NAME = "E2E Pilot plant"


def create_stakeholder(
    headers: dict, *, org_id: str | None = None, project_id: str | None = None, activate: bool = False,
    represents: tuple[str, ...] = (), **fields,
) -> dict:
    """Creates an org- or project-scoped Stakeholder (exactly one of `org_id`/`project_id`), optionally activating it
    and linking it to the given Persona ids."""
    base = f"{BASE}/orgs/{org_id}/modules/stakeholders" if org_id else f"{BASE}/projects/{project_id}/modules/stakeholders"
    r = web.post(f"{base}/stakeholders", json=fields, headers=headers, timeout=30)
    r.raise_for_status()
    stakeholder = r.json()
    if activate:
        r = web.post(f"{base}/stakeholders/{stakeholder['id']}/activate", json={}, headers=headers, timeout=30)
        r.raise_for_status()
        stakeholder = r.json()
    for persona_id in represents:
        r = web.post(
            f"{base}/stakeholders/{stakeholder['id']}/personas", json={"persona_id": persona_id}, headers=headers, timeout=30,
        )
        r.raise_for_status()
    return stakeholder


def create_stakeholder_group(
    headers: dict, *, org_id: str | None = None, project_id: str | None = None, **fields
) -> dict:
    """Creates an org- or project-scoped Stakeholder group (exactly one of `org_id`/`project_id`); `fields` are
    `name`, `parent_group_id`, `exclusive_children`, `description`."""
    base = f"{BASE}/orgs/{org_id}/modules/stakeholders" if org_id else f"{BASE}/projects/{project_id}/modules/stakeholders"
    r = web.post(f"{base}/stakeholder-groups", json=fields, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def add_stakeholder_to_group(
    headers: dict, group_id: str, stakeholder_id: str, *, org_id: str | None = None, project_id: str | None = None
) -> None:
    """Puts a stakeholder directly into a group of the same tier (`org_id` for an org group, `project_id` for a project one)."""
    base = f"{BASE}/orgs/{org_id}/modules/stakeholders" if org_id else f"{BASE}/projects/{project_id}/modules/stakeholders"
    r = web.post(
        f"{base}/stakeholder-groups/{group_id}/members", json={"stakeholder_id": stakeholder_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()


def set_persona_visibility(headers: dict, project_id: str, persona_id: str, hidden: bool) -> dict:
    """Hides an org Persona from a project (`hidden=True`), or shows it again where a parent project hides it."""
    r = web.put(
        f"{BASE}/projects/{project_id}/modules/stakeholders/personas/{persona_id}/visibility",
        json={"hidden": hidden}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def set_stakeholder_visibility(headers: dict, project_id: str, stakeholder_id: str, hidden: bool) -> dict:
    """Hides an org Stakeholder from a project (`hidden=True`), or shows it again where a parent project hides it."""
    r = web.put(
        f"{BASE}/projects/{project_id}/modules/stakeholders/stakeholders/{stakeholder_id}/visibility",
        json={"hidden": hidden}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_need(
    headers: dict, project_id: str, *, activate: bool = False, holders: tuple[tuple[str, str], ...] = (),
    requirement_ids: tuple[str, ...] = (), **fields,
) -> dict:
    """Creates a project Stakeholder Need, optionally activating it, linking the given `(kind, id)` Stakeholder/Persona
    holders ("has need") and the given Requirement ids ("gives rise to")."""
    base = f"{BASE}/projects/{project_id}/modules/stakeholders/needs"
    r = web.post(base, json=fields, headers=headers, timeout=30)
    r.raise_for_status()
    need = r.json()
    if activate:
        r = web.post(f"{base}/{need['id']}/activate", json={}, headers=headers, timeout=30)
        r.raise_for_status()
        need = r.json()
    for kind, holder_id in holders:
        r = web.post(f"{base}/{need['id']}/holders", json={"kind": kind, "id": holder_id}, headers=headers, timeout=30)
        r.raise_for_status()
    for requirement_id in requirement_ids:
        r = web.post(f"{base}/{need['id']}/requirements", json={"requirement_id": requirement_id}, headers=headers, timeout=30)
        r.raise_for_status()
    return need


def enable_research_extras(headers: dict, org_id: str) -> None:
    """Turns the Stakeholders module's `research_extras` sub-component (session prompts, anonymous participants,
    findings; off by default) on for an organisation."""
    r = web.put(
        f"{BASE}/orgs/{org_id}/modules/stakeholders/subcomponents/research_extras", json={"enabled": True},
        headers=headers, timeout=30,
    )
    r.raise_for_status()


def create_engagement(
    headers: dict, project_id: str, *, outcomes: tuple[tuple[str, str, str], ...] = (), prompts: tuple[tuple[str, str], ...] = (),
    anonymous: tuple[tuple[str, str | None], ...] = (), findings: tuple[dict, ...] = (), **fields,
) -> dict:
    """Logs a project Engagement. `fields` are the create payload (title, channel, engagement_date,
    stakeholder_ids, persona_ids, group_ids, ...). `outcomes` are `(kind, target_type, target_id)` raised/answered links,
    `prompts` `(prompt, response_notes)`, `anonymous` `(label, persona_id)` and `findings` `{title, description,
    outcomes}` dicts; the last three need the `research_extras` sub-component."""
    base = f"{BASE}/projects/{project_id}/modules/stakeholders"
    r = web.post(f"{base}/engagements", json=fields, headers=headers, timeout=30)
    r.raise_for_status()
    engagement = r.json()
    url = f"{base}/engagements/{engagement['id']}"
    for kind, target_type, target_id in outcomes:
        body = {"kind": kind, "target_type": target_type, "target_id": target_id}
        web.post(f"{url}/outcomes", json=body, headers=headers, timeout=30).raise_for_status()
    for prompt, response_notes in prompts:
        web.post(f"{url}/prompts", json={"prompt": prompt, "response_notes": response_notes}, headers=headers, timeout=30).raise_for_status()
    for label, persona_id in anonymous:
        web.post(f"{url}/anonymous-participants", json={"label": label, "persona_id": persona_id}, headers=headers, timeout=30).raise_for_status()
    for finding in findings:
        body = {"title": finding["title"], "description": finding.get("description", "")}
        r = web.post(f"{url}/findings", json=body, headers=headers, timeout=30)
        r.raise_for_status()
        for kind, target_type, target_id in finding.get("outcomes", ()):
            body = {"kind": kind, "target_type": target_type, "target_id": target_id}
            web.post(f"{base}/findings/{r.json()['id']}/outcomes", json=body, headers=headers, timeout=30).raise_for_status()
    return engagement


def add_stakeholder_relationship(
    headers: dict, project_id: str, holder_kind: str, holder_id: str, kind: str, target_type: str, target_id: str,
) -> dict:
    """Adds a §10.5 relationship from a Stakeholder/Persona (`holder_kind` `"stakeholder"`/`"persona"`) to a
    record of `project_id`."""
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/stakeholders/{holder_kind}s/{holder_id}/relationships",
        json={"kind": kind, "target_type": target_type, "target_id": target_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def get_stakeholder_levels(headers: dict, org_id: str) -> dict[str, dict[str, str]]:
    """`{axis: {level name: level id}}` of the org's `stakeholder` scoring scheme."""
    r = web.get(f"{BASE}/orgs/{org_id}/scoring-schemes/stakeholder", headers=headers, timeout=30)
    r.raise_for_status()
    return {a["key"]: {lvl["name"]: lvl["id"] for lvl in a["levels"]} for a in r.json()["axes"]}


def seed_records(ctx: SeedContext) -> None:
    """Seeds the stakeholders module's own records in the browser-test dataset.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    gamma = ctx.gamma
    gamma3 = ctx.gamma3
    h_g = ctx.h_g

    print("Seeding Stakeholders & Personas on Gamma (module enabled for Gamma only): two org personas (one weighted,"
          " one not), a project persona on the Gamma-3 hierarchy parent, and a weight override there that"
          " Gamma-4 inherits...")
    enable_module(h_g, gamma["id"], "stakeholders")
    field_inspector = create_persona(
        h_g, org_id=gamma["id"], activate=True, name=PERSONA_ORG_WEIGHTED_NAME, role_title="Field inspector",
        goals="Finish each inspection in one visit.", needs="Offline access to instrument manuals.",
        behaviours="Works in short bursts between sites.", context_environment="Outdoors, gloves on.",
        skills_proficiency="Expert with the instruments, novice with software.", frequency_of_use="Daily",
        constraints="No reliable network.", weight=3.0,
    )
    create_persona(
        h_g, org_id=gamma["id"], name=PERSONA_ORG_UNWEIGHTED_NAME, role_title="Compliance auditor",
        goals="Verify evidence without chasing the team.",
    )
    line_operator = create_persona(
        h_g, project_id=gamma3["id"], activate=True, name=PERSONA_PROJECT_NAME, role_title="Line operator",
        goals="Keep the pipeline running.", weight=1.5,
    )
    set_persona_weight_override(h_g, gamma3["id"], field_inspector["id"], 5.0)
    hidden_persona = create_persona(
        h_g, org_id=gamma["id"], activate=True, name=PERSONA_HIDDEN_NAME, role_title="Out-of-scope archetype",
    )
    set_persona_visibility(h_g, gamma3["id"], hidden_persona["id"], True)

    ctx.field_inspector = field_inspector
    ctx.line_operator = line_operator


def seed_links(ctx: SeedContext) -> None:
    """Seeds the stakeholders module's links to records of other modules in the browser-test dataset.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    field_inspector = ctx.field_inspector
    gamma = ctx.gamma
    gamma1 = ctx.gamma1
    gamma1_reqs = ctx.gamma1_reqs
    gamma3 = ctx.gamma3
    h_g = ctx.h_g

    print("Seeding Stakeholders on Gamma: an org Stakeholder (rated, with a cadence, representing the org Field"
          " Inspector persona) and a project Stakeholder on the Gamma-3 hierarchy parent...")
    levels = get_stakeholder_levels(h_g, gamma["id"])
    org_regulator = create_stakeholder(
        h_g, org_id=gamma["id"], activate=True, represents=(field_inspector["id"],), name=STAKEHOLDER_ORG_NAME,
        role="Safety regulator", organisation_group="National Safety Board", interests="Compliance evidence.",
        contact_info="regulator@e2e.example.com", target_cadence="quarterly",
        influence_level_id=levels["influence"]["High"], interest_level_id=levels["interest"]["Medium"],
    )
    hidden_stakeholder = create_stakeholder(
        h_g, org_id=gamma["id"], activate=True, name=STAKEHOLDER_HIDDEN_NAME, role="Out-of-scope supplier contact",
    )
    set_stakeholder_visibility(h_g, gamma3["id"], hidden_stakeholder["id"], True)
    plant_manager = create_stakeholder(
        h_g, project_id=gamma3["id"], activate=True, name=STAKEHOLDER_PROJECT_NAME, role="Plant manager",
        goals_needs="Keep the line running.", target_cadence="monthly",
        influence_level_id=levels["influence"]["Medium"], interest_level_id=levels["interest"]["High"],
    )
    print("Seeding Stakeholder groups on Gamma: a Client taxonomy with exclusive children, a Business group, and a"
          " Gamma-3 project group nested under an org group...")
    client_root = create_stakeholder_group(h_g, org_id=gamma["id"], name=GROUP_CLIENT_NAME, exclusive_children=True)
    northern = create_stakeholder_group(
        h_g, org_id=gamma["id"], name=GROUP_CLIENT_CHILD_NAME, parent_group_id=client_root["id"],
    )
    create_stakeholder_group(h_g, org_id=gamma["id"], name=GROUP_CLIENT_OTHER_CHILD_NAME, parent_group_id=client_root["id"])
    business_root = create_stakeholder_group(h_g, org_id=gamma["id"], name=GROUP_BUSINESS_NAME)
    operations = create_stakeholder_group(
        h_g, org_id=gamma["id"], name=GROUP_BUSINESS_CHILD_NAME, parent_group_id=business_root["id"],
    )
    add_stakeholder_to_group(h_g, northern["id"], org_regulator["id"], org_id=gamma["id"])
    add_stakeholder_to_group(h_g, operations["id"], org_regulator["id"], org_id=gamma["id"])
    pilot_group = create_stakeholder_group(
        h_g, project_id=gamma3["id"], name=GROUP_PROJECT_NAME, parent_group_id=operations["id"],
    )
    add_stakeholder_to_group(h_g, pilot_group["id"], plant_manager["id"], project_id=gamma3["id"])
    print("Seeding a Stakeholder Need on Gamma-3, held by the project Stakeholder and the org Field Inspector persona...")
    project_need = create_need(
        h_g, gamma3["id"], activate=True, holders=(("stakeholder", plant_manager["id"]), ("persona", field_inspector["id"])),
        name=NEED_PROJECT_NAME, description="Unplanned stoppages must be diagnosed within minutes.",
        rationale="Each stoppage costs an hour of line output.",
    )
    print("Seeding Engagements on Gamma-3: a quick email log with the project Stakeholder, and a focus group aimed at the"
          " pilot-plant group with anonymous participants, a prompt and a finding...")
    enable_research_extras(h_g, gamma["id"])
    create_engagement(
        h_g, gamma3["id"], title=ENGAGEMENT_EMAIL_NAME, channel="email", engagement_date="2026-08-14",
        summary="Confirmed the shutdown window.", stakeholder_ids=[plant_manager["id"]],
        outcomes=(("raised", "stakeholder_need", project_need["id"]),),
    )
    create_engagement(
        h_g, gamma3["id"], title=ENGAGEMENT_FOCUS_GROUP_NAME, channel="focus_group", engagement_date="2026-09-09",
        consent_recorded=True, retain_until="2027-09-09", persona_ids=[field_inspector["id"]], group_ids=[pilot_group["id"]],
        prompts=(("What stops the line most often?", "Sensor faults, mostly."),),
        anonymous=(("Participant 1", field_inspector["id"]), ("Participant 2", None)),
        findings=({"title": "Sensor faults dominate", "description": "Mentioned by every participant.",
                   "outcomes": (("raised", "stakeholder_need", project_need["id"]),)},),
    )
    print("Seeding Stakeholder/Persona relationships on Gamma-1: the org regulator reviews, and the org Field"
          " Inspector persona is affected by, its first requirement...")
    add_stakeholder_relationship(
        h_g, gamma1["id"], "stakeholder", org_regulator["id"], "reviews", "requirement", gamma1_reqs[0]["id"],
    )
    add_stakeholder_relationship(
        h_g, gamma1["id"], "persona", field_inspector["id"], "affected_by_requirement", "requirement", gamma1_reqs[0]["id"],
    )


def seed_summary(ctx: SeedContext) -> None:
    """Seeds the stakeholders module's summary lines in the browser-test dataset.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    print(f"Personas on Gamma (Stakeholders & Personas enabled for Gamma only): org personas {PERSONA_ORG_WEIGHTED_NAME!r}"
          f" (Active, weight 3) and {PERSONA_ORG_UNWEIGHTED_NAME!r} (Draft, unweighted); project persona"
          f" {PERSONA_PROJECT_NAME!r} on {GAMMA3_NAME!r}; Gamma-3's weight override of 5 on {PERSONA_ORG_WEIGHTED_NAME!r}"
          f" is inherited by {GAMMA4_NAME!r}; org {PERSONA_HIDDEN_NAME!r} is hidden from {GAMMA3_NAME!r} (and so {GAMMA4_NAME!r}).")
    print(f"Stakeholders on Gamma: org {STAKEHOLDER_ORG_NAME!r} (Active, High/Medium, quarterly, represents"
          f" {PERSONA_ORG_WEIGHTED_NAME!r}) and project {STAKEHOLDER_PROJECT_NAME!r} on {GAMMA3_NAME!r} (Active, monthly);"
          f" org {STAKEHOLDER_HIDDEN_NAME!r} is hidden from {GAMMA3_NAME!r} (and so {GAMMA4_NAME!r}).")
    print(f"Stakeholder groups on Gamma: {GROUP_CLIENT_NAME!r} (exclusive children {GROUP_CLIENT_CHILD_NAME!r} and"
          f" {GROUP_CLIENT_OTHER_CHILD_NAME!r}) and {GROUP_BUSINESS_NAME!r} > {GROUP_BUSINESS_CHILD_NAME!r}; {STAKEHOLDER_ORG_NAME!r}"
          f" is in {GROUP_CLIENT_CHILD_NAME!r} and {GROUP_BUSINESS_CHILD_NAME!r}; project group {GROUP_PROJECT_NAME!r} on"
          f" {GAMMA3_NAME!r} holds {STAKEHOLDER_PROJECT_NAME!r}.")
    print(f"Engagements on {GAMMA3_NAME!r}: {ENGAGEMENT_EMAIL_NAME!r} (email, {STAKEHOLDER_PROJECT_NAME!r}) and"
          f" {ENGAGEMENT_FOCUS_GROUP_NAME!r} (focus group aimed at {GROUP_PROJECT_NAME!r}, with anonymous participants, a prompt and a"
          " finding); the research extras are on for Gamma.")
