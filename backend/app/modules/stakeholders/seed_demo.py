"""
Module: modules.stakeholders.seed_demo

Seeds the Stakeholders, Personas, engagements and their links and decorations for the demonstration script (`scripts/seed_demo_data.py`).

Responsibilities:
- One function per phase of the script (`app.seeding.context.PHASES`), registered in `ModuleDefinition.seed_hooks`.
- Reads the projects, people and records the script created from the `SeedContext`, and publishes what a later step needs.

Design decisions:
- Every record is created through the HTTP API (`app.seeding.demo_api`), so the real create paths run.
- The script never imports this file; the registry names it and `run_phase` imports it when the phase runs.

External dependencies: `app.seeding.demo_api`, `app.seeding.context`.
"""

from __future__ import annotations

from app.seeding.context import SeedContext
from app.seeding.demo_api import (
    ARCHITECTURE_DIAGRAM,
    BASE,
    DATA_DIR,
    accept_pain_point,
    attach_picture,
    close_pain_point,
    create_pain_point,
    create_project_pain_point_relationship,
    enable_module,
    get_pain_point_levels,
    place_record,
    score_entry,
    set_pain_point_scores,
    set_project_scoring_cell_ratings,
    tag_record,
    web,
)

TRIAL_SITE_PICTURE = (DATA_DIR / "test-site.png", "bvlos-trial-site.png", "image/png")


def create_org_persona(headers: dict, org_id: str, **fields) -> dict:
    r = web.post(f"{BASE}/orgs/{org_id}/modules/stakeholders/personas", json=fields, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def create_project_persona(headers: dict, project_id: str, **fields) -> dict:
    r = web.post(f"{BASE}/projects/{project_id}/modules/stakeholders/personas", json=fields, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def activate_org_persona(headers: dict, org_id: str, persona_id: str) -> dict:
    r = web.post(
        f"{BASE}/orgs/{org_id}/modules/stakeholders/personas/{persona_id}/activate", json={}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def activate_project_persona(headers: dict, project_id: str, persona_id: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/stakeholders/personas/{persona_id}/activate", json={}, headers=headers,
        timeout=30,
    )
    r.raise_for_status()
    return r.json()


def set_project_persona_weight_override(headers: dict, project_id: str, persona_id: str, weight: float) -> dict:
    r = web.put(
        f"{BASE}/projects/{project_id}/modules/stakeholders/personas/{persona_id}/weight", json={"weight": weight},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def get_stakeholder_levels(headers: dict, org_id: str) -> dict[str, dict[str, str]]:
    """`{axis: {level name: level id}}` of the org's `stakeholder` scoring scheme."""
    r = web.get(f"{BASE}/orgs/{org_id}/scoring-schemes/stakeholder", headers=headers, timeout=30)
    r.raise_for_status()
    return {a["key"]: {lvl["name"]: lvl["id"] for lvl in a["levels"]} for a in r.json()["axes"]}


def get_stakeholder_type_id(headers: dict, *, org_id: str | None = None, project_id: str | None = None, name: str) -> str:
    """The id of the org (or a project's effective) Stakeholder type called `name`."""
    base = f"{BASE}/orgs/{org_id}/modules/stakeholders" if org_id else f"{BASE}/projects/{project_id}/modules/stakeholders"
    r = web.get(f"{base}/stakeholder-types", headers=headers, timeout=30)
    r.raise_for_status()
    return next(t["id"] for t in r.json() if t["name"] == name)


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


def set_persona_visibility(headers: dict, project_id: str, persona_id: str, hidden: bool) -> dict:
    """Hides an org Persona from a project (`hidden=True`), or shows it again where a parent project hides it."""
    r = web.put(
        f"{BASE}/projects/{project_id}/modules/stakeholders/personas/{persona_id}/visibility",
        json={"hidden": hidden}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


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
    """Adds a §10.5 relationship from a Stakeholder (`holder_kind="stakeholder"`) or Persona
    (`"persona"`) to a record of `project_id`, e.g. kind `experiences_pain_point` with target type `pain_point`."""
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/stakeholders/{holder_kind}s/{holder_id}/relationships",
        json={"kind": kind, "target_type": target_type, "target_id": target_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def seed_records(ctx: SeedContext) -> None:
    """Seeds the stakeholders module's own records in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    architecture_board = ctx.architecture_board
    demo_engineer = ctx.demo_engineer
    drone = ctx.drone
    drone_pain_point_types = ctx.drone_pain_point_types
    drone_reqs = ctx.drone_reqs
    flight_log_req = ctx.flight_log_req
    h_pm = ctx.h_pm
    org = ctx.org
    pp_accepted = ctx.pp_accepted

    print("Seeding Stakeholders & Personas — enabling the module, then two org personas (one"
          " weighted, one not) and a project persona on Falcon-3, plus a Falcon-3 weight override that its"
          " Avionics sub-project inherits...")
    enable_module(h_pm, org["id"], "stakeholders")
    persona_inspector = create_org_persona(
        h_pm, org["id"], name="Field Inspector", role_title="Utility field inspector",
        description="Walks infrastructure corridors capturing inspection findings.",
        goals="Capture every finding once, at the point of inspection, without re-keying.",
        needs="Offline-first data capture; a degraded-connectivity indicator that is hard to miss.",
        behaviours="Works in short bursts between sites; avoids anything needing a signal.",
        context_environment="Outdoors, gloves on, often no network coverage.",
        skills_proficiency="Expert in the infrastructure, comfortable but not enthusiastic with software.",
        frequency_of_use="Daily", constraints="Intermittent connectivity; one hand often occupied.", weight=3.0,
    )
    activate_org_persona(h_pm, org["id"], persona_inspector["id"])
    persona_auditor = create_org_persona(
        h_pm, org["id"], name="Compliance Auditor", role_title="Regulatory auditor",
        description="Reviews certification evidence on behalf of the regulator; not yet validated with a real auditor.",
        goals="Verify evidence quickly without having to chase the engineering team.",
    )
    drone_operator_persona = create_project_persona(
        h_pm, drone["id"], name="BVLOS Remote Pilot", role_title="Remote pilot",
        description="Flies Falcon-3 beyond visual line of sight from an operations centre.",
        goals="Keep every flight within the certified envelope.", needs="Unambiguous status for the redundant"
        " flight controllers.", frequency_of_use="Several flights per shift", weight=2.0,
        # A team can own a Persona (users-and-groups parity): the Architecture Board owns this one.
        owner={"type": "org_group", "id": architecture_board.json()["id"]},
    )
    activate_project_persona(h_pm, drone["id"], drone_operator_persona["id"])
    set_project_persona_weight_override(h_pm, drone["id"], persona_inspector["id"], 5.0)
    persona_harbour = create_org_persona(
        h_pm, org["id"], name="Harbour Pilot", role_title="Marine pilot",
        description="Guides vessels into port; relevant to the org's marine products, not to the drone programme.",
        goals="Bring each vessel alongside safely.", weight=1.0,
    )
    activate_org_persona(h_pm, org["id"], persona_harbour["id"])
    set_persona_visibility(h_pm, drone["id"], persona_harbour["id"], True)
    print(f"  Personas: {persona_inspector['name']!r} (org, Active, weight 3), {persona_harbour['name']!r} (org, Active,"
          f" hidden from Falcon-3), {persona_auditor['name']!r} (org,"
          f" Draft, unweighted), {drone_operator_persona['name']!r} (Falcon-3, Active, weight 2); Falcon-3 weights"
          f" {persona_inspector['name']!r} at 5, which Falcon-3 Avionics Subsystem inherits")
    print("Seeding per-persona Pain point scoring on Falcon-3 — per-persona scores across"
          " personas of different weights (one persona left unscored), an all-personas Blocker, an intentional"
          " limitation, and an unscored Pain Point...")
    pp_levels = get_pain_point_levels(h_pm, drone["id"])
    print("  Falcon-3 pins the Severity × Frequency cell Blocker × Rare to High (its score alone would only earn"
          " Medium): a blocker is never a minor problem, however rare (cell ratings)...")
    set_project_scoring_cell_ratings(h_pm, drone["id"], "pain_point", "sxf", [{
        "first_level_id": pp_levels["severity"]["Blocker"], "second_level_id": pp_levels["frequency"]["Rare"],
        "band_label": "High",
    }])
    set_pain_point_scores(h_pm, drone["id"], pp_accepted["id"], [
        # General: Cost of Delay's criteria (the whole Pain Point) and the default for the per-persona ones.
        score_entry(
            pp_levels, None, severity="Moderate", frequency="Frequent", confidence="High", value="High",
            time_criticality="Moderate", risk_reduction="Substantial", job_size="Medium",
        ),
        score_entry(pp_levels, persona_inspector["id"], severity="Major", frequency="Frequent", confidence="High"),
        score_entry(pp_levels, drone_operator_persona["id"], severity="Moderate", frequency="Constant", confidence="Medium"),
    ])
    pp_scored = create_pain_point(
        h_pm, drone["id"], pain_point_type_id=drone_pain_point_types["User"]["id"],
        title="Pilots cannot tell which redundant flight controller is in command",
        description="The ground-station display shows both flight controllers as 'healthy' without indicating"
        " which one is currently flying the aircraft.",
        source="Pilot debrief — BVLOS trial", impact="A failover mid-flight is not noticed until the next scheduled"
        " status poll.", evidence="Observed in 3 of 10 BVLOS trial flights.",
        priority="high", date_identified="2026-09-02",
    )
    accept_pain_point(h_pm, drone["id"], pp_scored["id"])
    # Evidence pictures on a Pain Point that is still open (a Pain Point at a terminal outcome takes no more attachments).
    for picture in (TRIAL_SITE_PICTURE, ARCHITECTURE_DIAGRAM):
        attach_picture(h_pm, drone["id"], f"modules/context_strategy/pain-points/{pp_scored['id']}", picture)
    set_pain_point_scores(h_pm, drone["id"], pp_scored["id"], [
        score_entry(pp_levels, drone_operator_persona["id"], severity="Blocker", frequency="Occasional", confidence="High"),
        score_entry(pp_levels, persona_inspector["id"], severity="Minor", frequency="Rare", confidence="Medium"),
    ])
    pp_all_personas = create_pain_point(
        h_pm, drone["id"], pain_point_type_id=drone_pain_point_types["Operator"]["id"],
        title="Flight logs cannot be exported for audit", priority="medium", date_identified="2026-09-05",
        description="There is no way to export a flight's log for an external audit.",
        impact="Every audit request needs an engineer to extract the logs by hand.",
    )
    set_pain_point_scores(h_pm, drone["id"], pp_all_personas["id"], [
        score_entry(pp_levels, None, severity="Moderate", frequency="Occasional", confidence="Low"),
    ])
    create_project_pain_point_relationship(
        h_pm, drone["id"], pp_all_personas["id"], kind="motivates_requirement",
        target_id=drone_reqs["Log all flight-critical state transitions to onboard non-volatile storage"]["id"],
    )
    pp_intentional = create_pain_point(
        h_pm, drone["id"], pain_point_type_id=drone_pain_point_types["Market"]["id"],
        title="Standard tier limits flights to line-of-sight", priority="low", date_identified="2026-09-08",
        description="BVLOS operation is only available on the Pro tier.", is_intentional=True,
        impact="Customers needing BVLOS must upgrade — a deliberate differentiator.",
    )
    set_pain_point_scores(h_pm, drone["id"], pp_intentional["id"], [
        score_entry(pp_levels, drone_operator_persona["id"], severity="Major", frequency="Constant", confidence="High"),
    ])
    create_pain_point(
        h_pm, drone["id"], pain_point_type_id=drone_pain_point_types["User"]["id"],
        title="Pre-flight checklist is not available offline", priority="medium", date_identified="2026-09-10",
        description="The checklist app needs a connection, which remote launch sites rarely have.",
    )
    close_pain_point(h_pm, drone["id"], pp_accepted["id"])
    print(f"  Scored: {pp_accepted['title']!r} (2 personas, then completed), {pp_scored['title']!r} (Blocker for the BVLOS pilot),"
          f" {pp_all_personas['title']!r} (all personas), {pp_intentional['title']!r} (intentional); one Pain Point"
          " left unscored.")
    print("Seeding Stakeholders — an org Regulator stakeholder rated High influence/Medium"
          " interest that represents the Compliance Auditor persona, and a Falcon-3 Customer stakeholder with a"
          " monthly cadence that represents the BVLOS Remote Pilot persona...")
    levels = get_stakeholder_levels(h_pm, org["id"])
    stakeholder_authority = create_stakeholder(
        h_pm, org_id=org["id"], activate=True, represents=(persona_auditor["id"],), name="Pat Okafor",
        owner={"type": "user", "id": demo_engineer["user_id"]},
        stakeholder_type_id=get_stakeholder_type_id(h_pm, org_id=org["id"], name="Regulator"),
        role="Certification auditor", organisation_group="Civil Aviation Authority",
        interests="Evidence that the airworthiness case is complete and traceable.",
        responsibilities="Signs off the type certificate.", goals_needs="Traceable evidence without chasing engineers.",
        priorities="Safety of flight above schedule.", constraints="Only available for two audit windows a year.",
        workflows_scenarios="Desk review of the certification evidence, then an on-site audit.",
        contact_info="pat.okafor@authority.example.com", target_cadence="quarterly",
        availability_constraints="Prefers email; unavailable in Q1.",
        influence_level_id=levels["influence"]["High"], interest_level_id=levels["interest"]["Medium"],
    )
    stakeholder_fleet = create_stakeholder(
        h_pm, project_id=drone["id"], activate=True, represents=(drone_operator_persona["id"],), name="Dana Whitfield",
        stakeholder_type_id=get_stakeholder_type_id(h_pm, project_id=drone["id"], name="Customer"),
        role="Fleet operations manager", organisation_group="Skyline Logistics",
        interests="Maximum flight hours per airframe.", goals_needs="A status display her pilots can trust at a glance.",
        contact_info="dana.whitfield@skyline.example.com", target_cadence="monthly",
        availability_constraints="Weekday mornings only.",
        influence_level_id=levels["influence"]["Medium"], interest_level_id=levels["interest"]["High"],
    )
    stakeholder_harbour = create_stakeholder(
        h_pm, org_id=org["id"], activate=True, name="Lee Harbour",
        stakeholder_type_id=get_stakeholder_type_id(h_pm, org_id=org["id"], name="Regulator"),
        role="Port authority liaison", organisation_group="Harbour Authority",
        interests="Marine safety inspections of vessels.", target_cadence="yearly",
        influence_level_id=levels["influence"]["Low"], interest_level_id=levels["interest"]["Low"],
    )
    set_stakeholder_visibility(h_pm, drone["id"], stakeholder_harbour["id"], True)
    print(f"  Stakeholders: {stakeholder_authority['name']!r} (org, Regulator, Active, High/Medium, quarterly),"
          f" {stakeholder_fleet['name']!r} (Falcon-3, Customer, Active, Medium/High, monthly),"
          f" {stakeholder_harbour['name']!r} (org, Regulator, Active) — hidden from Falcon-3, which has no marine dealings")
    print("Seeding Stakeholder groups — an org Client taxonomy whose children are mutually exclusive,"
          " a Regulator group, and a Falcon-3 project group nested under an org group...")
    group_client = create_stakeholder_group(h_pm, org_id=org["id"], name="Client", exclusive_children=True)
    group_skyline = create_stakeholder_group(
        h_pm, org_id=org["id"], name="Skyline Logistics", parent_group_id=group_client["id"],
    )
    group_regulators = create_stakeholder_group(h_pm, org_id=org["id"], name="Regulators")
    group_aviation = create_stakeholder_group(
        h_pm, org_id=org["id"], name="Aviation", parent_group_id=group_regulators["id"],
    )
    add_stakeholder_to_group(h_pm, group_aviation["id"], stakeholder_authority["id"], org_id=org["id"])
    add_stakeholder_to_group(h_pm, group_regulators["id"], stakeholder_harbour["id"], org_id=org["id"])
    group_pilot_customers = create_stakeholder_group(
        h_pm, project_id=drone["id"], name="Launch-site customers", parent_group_id=group_skyline["id"],
    )
    add_stakeholder_to_group(h_pm, group_pilot_customers["id"], stakeholder_fleet["id"], project_id=drone["id"])
    print("  Groups: Client > Skyline Logistics > (Falcon-3) Launch-site customers; Regulators > Aviation (Pat Okafor),"
          " Regulators (Lee Harbour)")
    print("Seeding Stakeholder Needs — Falcon-3's fleet manager needs a trustworthy status display,"
          " which gave rise to its first requirement; the BVLOS Remote Pilot persona has the same need...")
    need_status_display = create_need(
        h_pm, drone["id"], activate=True, holders=(("stakeholder", stakeholder_fleet["id"]), ("persona", drone_operator_persona["id"])),
        requirement_ids=(flight_log_req["id"],), name="Trust the flight status at a glance",
        owner={"type": "org_group", "id": architecture_board.json()["id"]},
        description="My pilots must be able to tell, in under a second, whether the redundant flight controllers agree.",
        rationale="Two incidents last year where a pilot misread a degraded-channel warning.",
    )
    create_need(
        h_pm, drone["id"], holders=(("stakeholder", stakeholder_authority["id"]),), name="Evidence without chasing engineers",
        description="Certification evidence should be traceable to the requirement it supports without a meeting.",
    )
    print(f"  Needs: {need_status_display['name']!r} (Active, held by Dana Whitfield and the BVLOS Remote Pilot persona,"
          f" gave rise to {flight_log_req['name']!r}), plus a Draft need held by Pat Okafor")
    print("Seeding Engagements — a quick email log, a focus group with anonymous participants and"
          " findings, and an old briefing that leaves the quarterly regulator overdue...")
    enable_research_extras(h_pm, org["id"])
    engagement_email = create_engagement(
        h_pm, drone["id"], title="Status display feedback", channel="email", engagement_date="2026-10-02",
        summary="Dana wants the degraded-channel warning to be unmissable.", notes="Replied to her 1 Oct email.",
        stakeholder_ids=[stakeholder_fleet["id"]], outcomes=(("raised", "stakeholder_need", need_status_display["id"]),),
    )
    engagement_focus = create_engagement(
        h_pm, drone["id"], title="Launch-site pilot focus group", channel="focus_group", engagement_date="2026-09-18",
        facilitators=[{"type": "user", "id": demo_engineer["user_id"]}, {"type": "org_group", "id": architecture_board.json()["id"]}],
        purpose="How pilots read the status display.",
        summary="Pilots missed the degraded-channel warning in glare.", consent_recorded=True, retain_until="2027-09-18",
        persona_ids=[drone_operator_persona["id"]], group_ids=[group_pilot_customers["id"]],
        outcomes=(("raised", "pain_point", pp_scored["id"]),),
        prompts=(("Talk us through a pre-flight check.", "Three said they skip the checklist app."),
                 ("What would make the warning unmissable?", "Sound, and a full-width banner.")),
        anonymous=(("Participant 1", drone_operator_persona["id"]), ("Participant 2", drone_operator_persona["id"]),
                   ("Participant 3", None)),
        findings=({"title": "The warning is invisible in glare", "description": "Four of five pilots missed it outdoors.",
                   "outcomes": (("raised", "pain_point", pp_scored["id"]),)},),
    )
    engagement_old = create_engagement(
        h_pm, drone["id"], title="Audit window briefing", channel="meeting", engagement_date="2026-03-04",
        summary="Walked Pat through the evidence index.", stakeholder_ids=[stakeholder_authority["id"]],
    )
    print(f"  Engagements: {engagement_email['title']!r} (email, Dana), {engagement_focus['title']!r} (focus group, group"
          f" audience, 3 anonymous participants, 2 prompts, 1 finding), {engagement_old['title']!r} (March: Pat Okafor, whose"
          " quarterly cadence is now overdue)")

    ctx.drone_operator_persona = drone_operator_persona
    ctx.engagement_focus = engagement_focus
    ctx.persona_auditor = persona_auditor
    ctx.persona_inspector = persona_inspector
    ctx.pp_all_personas = pp_all_personas
    ctx.pp_scored = pp_scored
    ctx.stakeholder_authority = stakeholder_authority
    ctx.stakeholder_fleet = stakeholder_fleet


def seed_links(ctx: SeedContext) -> None:
    """Seeds the stakeholders module's links to records of other modules in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    drone = ctx.drone
    flight_log_req = ctx.flight_log_req
    h_pm = ctx.h_pm
    persona_inspector = ctx.persona_inspector
    pp_accepted = ctx.pp_accepted
    single_fc_decision = ctx.single_fc_decision
    stakeholder_authority = ctx.stakeholder_authority
    stakeholder_fleet = ctx.stakeholder_fleet

    print("Seeding Stakeholder/Persona relationships — the Field Inspector persona experiences the"
          " re-keying Pain Point, the fleet manager provides the status-display requirement and was consulted on the"
          " single flight controller Decision, the regulator reviews that requirement...")
    for holder_kind, holder_id, kind, target_type, target_id in (
        ("persona", persona_inspector["id"], "experiences_pain_point", "pain_point", pp_accepted["id"]),
        ("stakeholder", stakeholder_fleet["id"], "provides_requirement", "requirement", flight_log_req["id"]),
        ("stakeholder", stakeholder_fleet["id"], "consulted_on_decision", "decision", single_fc_decision["id"]),
        ("stakeholder", stakeholder_authority["id"], "reviews", "requirement", flight_log_req["id"]),
    ):
        add_stakeholder_relationship(h_pm, drone["id"], holder_kind, holder_id, kind, target_type, target_id)


def seed_decorations(ctx: SeedContext) -> None:
    """Seeds the stakeholders module's tags, external references and component placements in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    drone = ctx.drone
    drone_components = ctx.drone_components
    drone_operator_persona = ctx.drone_operator_persona
    h_pm = ctx.h_pm
    persona_inspector = ctx.persona_inspector

    tag_record(h_pm, drone["id"], "persona", drone_operator_persona["id"], ["Regulatory"])
    tag_record(h_pm, drone["id"], "persona", persona_inspector["id"], ["Strategic"])
    place_record(h_pm, drone["id"], "persona", drone_operator_persona["id"], [(drone_components["PR"], None)])


def seed_summary(ctx: SeedContext) -> None:
    """Seeds the stakeholders module's summary lines in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    print("  Stakeholders & Personas (enabled org-wide): 3 organisation Personas (Field Inspector — Active, weight 3;"
          " Compliance Auditor — Draft, unweighted; Harbour Pilot — Active, hidden from Falcon-3) and 1 project Persona on Falcon-3 (BVLOS Remote"
          " Pilot — Active, weight 2), with a Falcon-3 weight override of 5 on Field Inspector that the Avionics sub-project inherits;"
          " plus 2 organisation Stakeholders (Pat Okafor, Regulator — High influence/Medium interest, quarterly, represents"
          " Compliance Auditor; and Lee Harbour, hidden from Falcon-3 to show per-project visibility) and 1 Falcon-3"
          " Stakeholder (Dana Whitfield, Customer, monthly, represents BVLOS Remote Pilot); plus 3 Falcon-3 Engagements (a"
          " quick email log; a focus group aimed at a Stakeholder group, with anonymous participants, prompts and a finding;"
          " and a March briefing that leaves Pat Okafor overdue on a quarterly cadence)")
