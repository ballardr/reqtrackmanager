"""
Module: modules.compliance.seed_demo

Seeds the module's demonstration data for `scripts/seed_demo_data.py`.

Responsibilities:
- One function per phase of the script (`app.seeding.context.PHASES`), registered in `ModuleDefinition.seed_hooks`.
- Reads the projects, people and records the script created from the `SeedContext`, and publishes what a later step needs.

Design decisions:
- Every record is created through the HTTP API (`app.seeding.demo_api`), so the real create paths run.
- The script never imports this file; the registry names it and `run_phase` imports it when the phase runs.

External dependencies: `app.seeding.demo_api`, `app.seeding.context`.
"""

from __future__ import annotations

from datetime import date, timedelta

from app.seeding.context import SeedContext
from app.seeding.demo_api import (
    BASE,
    create_artefact_link,
    create_auditor_role,
    grant_custom_role,
    web,
)


def create_compliance_standard(
    headers: dict, org_id: str, *, reference: str, name: str, description: str = "",
    issuing_organisation: str | None = None, owner: dict | None = None,
    initial_version_label: str = "1.0", initial_version_effective_date: str | None = None,
    initial_version_change_note: str = "",
) -> dict:
    """Creates a standard together with its mandatory first version (§2/§4)
    in one request — the standard's `POST .../standards` endpoint now
    always creates version 1 alongside the standard itself, matching the
    combined create-standard-with-first-version frontend flow. Use
    `list_compliance_versions` to fetch that first version's id rather than
    a separate `create_compliance_version` call, which would create a
    redundant second version. `owner` is `{"type": "user" | "org_group", "id": ...}` (the creator when omitted)."""
    r = web.post(
        f"{BASE}/orgs/{org_id}/modules/compliance/standards",
        json={"reference": reference, "name": name, "description": description,
              "issuing_organisation": issuing_organisation, "owner": owner,
              "initial_version_label": initial_version_label,
              "initial_version_effective_date": initial_version_effective_date,
              "initial_version_change_note": initial_version_change_note},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def list_compliance_versions(headers: dict, org_id: str, standard_id: str) -> list[dict]:
    r = web.get(f"{BASE}/orgs/{org_id}/modules/compliance/standards/{standard_id}/versions", headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def create_compliance_requirement(
    headers: dict, org_id: str, standard_id: str, version_id: str, *, name: str, reference: str | None = None,
    description: str = "", reasoning: str = "", parent_requirement_id: str | None = None,
) -> dict:
    r = web.post(
        f"{BASE}/orgs/{org_id}/modules/compliance/standards/{standard_id}/versions/{version_id}/requirements",
        json={"name": name, "reference": reference, "description": description, "reasoning": reasoning,
              "parent_requirement_id": parent_requirement_id},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_compliance_required_action(
    headers: dict, org_id: str, standard_id: str, version_id: str, requirement_id: str, action_type_id: str, *,
    name: str, description: str = "", is_mandatory: bool = True,
) -> dict:
    r = web.post(
        f"{BASE}/orgs/{org_id}/modules/compliance/standards/{standard_id}/versions/{version_id}/requirements/"
        f"{requirement_id}/required-actions",
        json={"action_type_id": action_type_id, "name": name, "description": description, "is_mandatory": is_mandatory},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def publish_compliance_version(headers: dict, org_id: str, standard_id: str, version_id: str) -> dict:
    r = web.post(
        f"{BASE}/orgs/{org_id}/modules/compliance/standards/{standard_id}/versions/{version_id}/publish",
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def update_compliance_version_summary(headers: dict, org_id: str, standard_id: str, version_id: str, summary: str) -> dict:
    """A version's own current-standing `summary` — editable at
    any lifecycle stage, `standards_manager`-or-override only once
    published/retired."""
    r = web.patch(
        f"{BASE}/orgs/{org_id}/modules/compliance/standards/{standard_id}/versions/{version_id}",
        json={"summary": summary}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def clarify_compliance_requirement(
    headers: dict, org_id: str, standard_id: str, version_id: str, requirement_id: str, *,
    name: str, reference: str | None = None, description: str = "", reasoning: str = "", clarification_note: str,
) -> dict:
    """A non-substantive correction to a requirement already on a
    `PUBLISHED` version — `standards_manager`-or-override only."""
    r = web.patch(
        f"{BASE}/orgs/{org_id}/modules/compliance/standards/{standard_id}/versions/{version_id}/requirements/"
        f"{requirement_id}/clarify",
        json={"name": name, "reference": reference, "description": description, "reasoning": reasoning,
              "clarification_note": clarification_note},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def assign_compliance_standard(headers: dict, org_id: str, project_id: str, standard_id: str, version_id: str) -> dict:
    r = web.post(
        f"{BASE}/orgs/{org_id}/modules/compliance/projects/{project_id}/project-compliance",
        json={"standard_id": standard_id, "standard_version_id": version_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def grant_compliance_officer(headers: dict, project_id: str, user_id: str) -> None:
    r = web.post(
        f"{BASE}/projects/{project_id}/members/{user_id}/module-roles",
        json={"module_key": "compliance", "role_key": "compliance_officer"}, headers=headers, timeout=30,
    )
    r.raise_for_status()


def grant_standard_role(headers: dict, org_id: str, standard_id: str, user_id: str, role_key: str) -> None:
    """Grants a direct, standard-scoped `standards_manager`/`standards_
    contributor` role — distinct from
    `grant_compliance_officer`'s project-scoped grant above; a demo user can
    hold both at once (a project's assessor and a specific standard's own
    working-group contributor are unrelated capabilities)."""
    r = web.post(
        f"{BASE}/orgs/{org_id}/modules/compliance/standards/{standard_id}/members/{user_id}/roles",
        json={"role_key": role_key}, headers=headers, timeout=30,
    )
    r.raise_for_status()


def update_standard_applicability_default(headers: dict, org_id: str, standard_id: str, applicability_default: str) -> dict:
    """Switches a standard between `opt_in` (default) and
    `applies_to_all_projects`. Switching to the latter immediately
    reconciles a real `ProjectCompliance` row into existence for every
    current, non-archived, non-excluded project in the organisation
    against the standard's latest published version — so this must be
    called after the standard has a published version and after any
    exclusions are already in place (`exclude_project_from_standard_
    default`), not before."""
    r = web.patch(
        f"{BASE}/orgs/{org_id}/modules/compliance/standards/{standard_id}/applicability-default",
        json={"applicability_default": applicability_default}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def exclude_project_from_standard_default(headers: dict, org_id: str, standard_id: str, project_id: str, *, reason: str) -> dict:
    """Excepts `project_id` out of a standard's `applies_to_all_
    projects` default. `reason` is mandatory. Call before flipping the
    standard's applicability default so reconciliation skips this project
    from the start, rather than assigning and then re-archiving it."""
    r = web.post(
        f"{BASE}/orgs/{org_id}/modules/compliance/standards/{standard_id}/exclusions",
        json={"project_id": project_id, "reason": reason}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def list_compliance_requirements(headers: dict, project_id: str, project_compliance_id: str) -> list[dict]:
    r = web.get(
        f"{BASE}/projects/{project_id}/modules/compliance/project-compliance/{project_compliance_id}/requirements",
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def update_compliance_assessment(
    headers: dict, project_id: str, project_compliance_id: str, pcr_id: str, *,
    compliance_status: str, justification: str = "", notes: str = "",
) -> dict:
    r = web.patch(
        f"{BASE}/projects/{project_id}/modules/compliance/project-compliance/{project_compliance_id}/requirements/"
        f"{pcr_id}/assessment",
        json={"compliance_status": compliance_status, "justification": justification, "notes": notes},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def submit_compliance_for_approval(headers: dict, project_id: str, project_compliance_id: str, pcr_id: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/compliance/project-compliance/{project_compliance_id}/requirements/"
        f"{pcr_id}/submit-for-approval",
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def approve_compliance_requirement(headers: dict, project_id: str, project_compliance_id: str, pcr_id: str, *, note: str = "") -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/compliance/project-compliance/{project_compliance_id}/requirements/"
        f"{pcr_id}/approve",
        json={"decision_note": note}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def list_required_action_assessments(headers: dict, project_id: str, project_compliance_id: str, pcr_id: str) -> list[dict]:
    r = web.get(
        f"{BASE}/projects/{project_id}/modules/compliance/project-compliance/{project_compliance_id}/requirements/"
        f"{pcr_id}/required-action-assessments",
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def update_required_action_assessment(
    headers: dict, project_id: str, project_compliance_id: str, pcr_id: str, assessment_id: str, *,
    assignee: dict | None = None, due_date: str | None = None, notes: str = "",
) -> dict:
    """Updates a required action's assignee (`{"type": "user" | "org_group" | "project_group", "id": ...}`), due date and notes."""
    r = web.patch(
        f"{BASE}/projects/{project_id}/modules/compliance/project-compliance/{project_compliance_id}/requirements/"
        f"{pcr_id}/required-action-assessments/{assessment_id}",
        json={"assignee": assignee, "due_date": due_date, "notes": notes}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def complete_required_action_assessment(headers: dict, project_id: str, project_compliance_id: str, pcr_id: str, assessment_id: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/compliance/project-compliance/{project_compliance_id}/requirements/"
        f"{pcr_id}/required-action-assessments/{assessment_id}/complete",
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_compliance_evidence(
    headers: dict, project_id: str, *, title: str, issuing_organisation: str | None = None,
    issued_date: str | None = None, expiry_date: str | None = None, notes: str = "",
    pcr_ids: list[str] | None = None, assessment_ids: list[str] | None = None,
) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/compliance/evidence",
        json={
            "title": title, "issuing_organisation": issuing_organisation, "issued_date": issued_date,
            "expiry_date": expiry_date, "notes": notes,
            "project_compliance_requirement_ids": pcr_ids or [], "required_action_assessment_ids": assessment_ids or [],
        },
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_compliance_review(
    headers: dict, project_id: str, project_compliance_id: str, *, frequency_label: str, next_due_date: str,
    recurrence_days: int | None = None, owner: dict | None = None, notes: str = "",
) -> dict:
    """Schedules a project review; `owner` is `{"type": "user" | "org_group" | "project_group", "id": ...}`."""
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/compliance/project-compliance/{project_compliance_id}/reviews",
        json={"frequency_label": frequency_label, "next_due_date": next_due_date, "recurrence_days": recurrence_days,
              "owner": owner, "notes": notes},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_standard_review(
    headers: dict, org_id: str, standard_id: str, *, frequency_label: str, next_due_date: str,
    recurrence_days: int | None = None, owner: dict | None = None, notes: str = "",
) -> dict:
    """Schedules a review of a standard itself; `owner` is a user or an organisation group."""
    r = web.post(
        f"{BASE}/orgs/{org_id}/modules/compliance/standards/{standard_id}/reviews",
        json={"frequency_label": frequency_label, "next_due_date": next_due_date, "recurrence_days": recurrence_days,
              "owner": owner, "notes": notes},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def link_review_evidence(headers: dict, project_id: str, review_id: str, evidence_id: str) -> dict:
    """Links a piece of the project's evidence to one of its assignment's reviews."""
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/compliance/reviews/{review_id}/evidence-links",
        json={"evidence_id": evidence_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def seed_records(ctx: SeedContext) -> None:
    """Seeds the compliance module's own records in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    avionics = ctx.avionics
    default_link_types = ctx.default_link_types
    demo_admin = ctx.demo_admin
    demo_engineer = ctx.demo_engineer
    demo_stakeholder = ctx.demo_stakeholder
    drone = ctx.drone
    h_pm = ctx.h_pm
    org = ctx.org
    remote_id_req = ctx.remote_id_req
    verification_squad = ctx.verification_squad

    print("Seeding Compliance Module data on Falcon-3 Inspection Drone...")
    # A standard on the same Part 107 and flight-logging themes as DRONE_REQUIREMENTS (remote_id_req, flight_log_req): a
    # compliance standard is an organisation-level resource (§31: "A Compliance Standard is not a Project"), not a
    # requirement. "Document Review" and "Test" are every organisation's default compliance action types, so they are
    # looked up, as `drone_action_types` and `cloud_action_types` are.
    compliance_action_types = {
        t["name"]: t
        for t in web.get(f"{BASE}/orgs/{org['id']}/modules/compliance/action-types", headers=h_pm, timeout=30).json()
    }
    review_action_type = compliance_action_types["Document Review"]
    test_action_type = compliance_action_types["Test"]
    # A team can own a standard and be assigned its work (users-and-groups parity): an organisation group
    # owns ASA-1 and its annual review, and a project group takes the logging required action below.
    compliance_office = web.post(f"{BASE}/orgs/{org['id']}/groups", json={"name": "Compliance Office"}, headers=h_pm, timeout=30)
    compliance_office.raise_for_status()
    web.post(
        f"{BASE}/orgs/{org['id']}/groups/{compliance_office.json()['id']}/members",
        json={"user_id": demo_admin["user_id"]}, headers=h_pm, timeout=30,
    ).raise_for_status()
    airworthiness_standard = create_compliance_standard(
        h_pm, org["id"], reference="ASA-1", name="Aerospace Safety & Airworthiness Standard",
        description="Solstice's internal airworthiness and regulatory-compliance standard for commercial "
        "drone platforms, incorporating FAA Part 107 remote-ID obligations.",
        issuing_organisation="Solstice Compliance Board", owner={"type": "org_group", "id": compliance_office.json()["id"]},
        initial_version_label="1.0", initial_version_change_note="Initial release.",
    )
    airworthiness_version = list_compliance_versions(h_pm, org["id"], airworthiness_standard["id"])[0]
    remote_id_section = create_compliance_requirement(
        h_pm, org["id"], airworthiness_standard["id"], airworthiness_version["id"],
        name="Remote Identification", reference="1",
        description="Requirements ensuring continued compliance with FAA Part 107 remote-ID obligations.",
    )
    remote_id_compliance_req = create_compliance_requirement(
        h_pm, org["id"], airworthiness_standard["id"], airworthiness_version["id"],
        name="Broadcast Part 107 remote identification per FAA rule text", reference="1.1",
        reasoning="Non-negotiable for the fleet to remain airworthy past the compliance deadline.",
        parent_requirement_id=remote_id_section["id"],
    )
    remote_id_action = create_compliance_required_action(
        h_pm, org["id"], airworthiness_standard["id"], airworthiness_version["id"],
        remote_id_compliance_req["id"], review_action_type["id"],
        name="Review broadcast module against FAA rule text",
        description="Line-by-line review of the broadcast module against the published rule text.",
    )
    logging_compliance_req = create_compliance_requirement(
        h_pm, org["id"], airworthiness_standard["id"], airworthiness_version["id"],
        name="Flight Data Logging", reference="2",
        reasoning="Investigators expect a retrievable flight log independent of the telemetry uplink.",
    )
    create_compliance_required_action(
        h_pm, org["id"], airworthiness_standard["id"], airworthiness_version["id"],
        logging_compliance_req["id"], test_action_type["id"],
        name="Verify flight log retrieval from non-volatile storage on the updated firmware",
    )
    # demo_engineer also holds this standard's `standards_contributor` role (a working-group grant, distinct from her
    # project-scoped `compliance_officer` grant below), granted before publishing since a contributor edits only a draft.
    grant_standard_role(h_pm, org["id"], airworthiness_standard["id"], demo_engineer["user_id"], "standards_contributor")
    publish_compliance_version(h_pm, org["id"], airworthiness_standard["id"], airworthiness_version["id"])
    # The always-editable version summary and a post-publish clarification, both `standards_manager`-or-override only
    # (demo_admin, through her org admin override) once a version is not a draft.
    update_compliance_version_summary(
        h_pm, org["id"], airworthiness_standard["id"], airworthiness_version["id"],
        "Current release; supersedes no earlier version. Remote-ID broadcast wording clarified post-publish.",
    )
    remote_id_compliance_req = clarify_compliance_requirement(
        h_pm, org["id"], airworthiness_standard["id"], airworthiness_version["id"], remote_id_compliance_req["id"],
        name="Broadcast Part 107 remote identification per the FAA rule text published in 14 CFR 89",
        reference=remote_id_compliance_req["reference"],
        reasoning=remote_id_compliance_req["reasoning"],
        clarification_note="Added the specific CFR citation for clarity; the underlying obligation is unchanged.",
    )
    drone_compliance = assign_compliance_standard(h_pm, org["id"], drone["id"], airworthiness_standard["id"], airworthiness_version["id"])
    grant_compliance_officer(h_pm, drone["id"], demo_engineer["user_id"])
    # The seeded "Link editor" preset (View + Link on every record type) lets Priya trace the Drone project's
    # records without being a manager.
    grant_custom_role(h_pm, org["id"], "Link editor", demo_engineer["user_id"], drone["id"])
    create_auditor_role(h_pm, org["id"], demo_stakeholder["user_id"])
    # A requirement traces to the standard clause it derives from as an ordinary link:
    # visible in the requirement's Links panel, found with the "Add a link" finder.
    create_artefact_link(
        h_pm, drone["id"], "requirement", remote_id_req["id"], link_type_id=default_link_types["Derives from"]["id"],
        other_type="compliance_requirement", other_id=remote_id_compliance_req["id"],
    )
    compliance_pcrs = list_compliance_requirements(h_pm, drone["id"], drone_compliance["id"])
    remote_id_pcr = next(p for p in compliance_pcrs if p["requirement_id"] == remote_id_compliance_req["id"])
    logging_pcr = next(p for p in compliance_pcrs if p["requirement_id"] == logging_compliance_req["id"])
    print("  Assessing and approving the remote-ID compliance requirement...")
    update_compliance_assessment(
        h_pm, drone["id"], drone_compliance["id"], remote_id_pcr["id"], compliance_status="compliant",
        notes="Verified against current rule text in firmware rev 2.3.1 (see the linked action review).",
    )
    submit_compliance_for_approval(h_pm, drone["id"], drone_compliance["id"], remote_id_pcr["id"])
    approve_compliance_requirement(
        h_pm, drone["id"], drone_compliance["id"], remote_id_pcr["id"],
        note="Verified against FAA rule text; approved for continued operation.",
    )
    remote_id_assessments = list_required_action_assessments(h_pm, drone["id"], drone_compliance["id"], remote_id_pcr["id"])
    remote_id_assessment = next(a for a in remote_id_assessments if a["required_action_id"] == remote_id_action["id"])
    complete_required_action_assessment(h_pm, drone["id"], drone_compliance["id"], remote_id_pcr["id"], remote_id_assessment["id"])
    print("  Flagging the flight-data-logging requirement Non-Compliant (outstanding action, demonstrates the gap)...")
    update_compliance_assessment(
        h_pm, drone["id"], drone_compliance["id"], logging_pcr["id"], compliance_status="non_compliant",
        justification="New logging firmware not yet verified to retain logs across a hard power cycle.",
    )
    logging_assessments = list_required_action_assessments(h_pm, drone["id"], drone_compliance["id"], logging_pcr["id"])
    logging_assessment = logging_assessments[0]
    update_required_action_assessment(
        h_pm, drone["id"], drone_compliance["id"], logging_pcr["id"], logging_assessment["id"],
        assignee={"type": "project_group", "id": verification_squad.json()["id"]},
        due_date=(date.today() + timedelta(days=14)).isoformat(), notes="Blocked on the new logging firmware build.",
    )
    print("  Attaching compliance evidence and scheduling the annual review...")
    remote_id_evidence = create_compliance_evidence(
        h_pm, drone["id"], title="Firmware 2.3.1 Remote-ID Review Report",
        issuing_organisation="Solstice Compliance Team", issued_date=date.today().isoformat(),
        expiry_date=(date.today() + timedelta(days=300)).isoformat(),
        notes="Supports the remote-ID requirement's compliant assessment above.",
        pcr_ids=[remote_id_pcr["id"]], assessment_ids=[remote_id_assessment["id"]],
    )
    annual_review = create_compliance_review(
        h_pm, drone["id"], drone_compliance["id"], frequency_label="Annual", recurrence_days=365,
        next_due_date=(date.today() + timedelta(days=330)).isoformat(),
        owner={"type": "org_group", "id": compliance_office.json()["id"]},
        notes="Annual review of continued Part 107 remote-ID compliance.",
    )
    link_review_evidence(h_pm, drone["id"], annual_review["id"], remote_id_evidence["id"])
    create_standard_review(
        h_pm, org["id"], airworthiness_standard["id"], frequency_label="Annual audit of the standard", recurrence_days=365,
        next_due_date=(date.today() + timedelta(days=200)).isoformat(),
        owner={"type": "org_group", "id": compliance_office.json()["id"]},
        notes="Annual audit that the standard still matches the regulator's published rule text.",
    )
    print("Seeding default reference standards — EN 60529 and ISO/IEC 27001...")
    # Demo labels built on each real standard's public section structure (IEC 60529's IP-Code digits, ISO 27001's Annex
    # A control domains), not a reproduction of their copyrighted requirement text; ASA-1 above is an invented standard.
    ip_rating_standard = create_compliance_standard(
        h_pm, org["id"], reference="EN 60529", name="EN 60529 — Degrees of Protection Provided by Enclosures (IP Code)",
        description="Solstice's internal reference standard for enclosure ingress-protection ratings on "
        "outdoor-operated hardware, based on the IEC/EN 60529 IP Code structure.",
        issuing_organisation="International Electrotechnical Commission (IEC)", owner={"type": "user", "id": demo_admin["user_id"]},
        initial_version_label="1.0", initial_version_change_note="Initial release.",
    )
    ip_rating_version = list_compliance_versions(h_pm, org["id"], ip_rating_standard["id"])[0]
    solids_section = create_compliance_requirement(
        h_pm, org["id"], ip_rating_standard["id"], ip_rating_version["id"],
        name="First Digit — Protection Against Solid Objects", reference="1",
        description="Requirements covering the IP Code's first (solid-particle ingress) digit.",
    )
    dust_req = create_compliance_requirement(
        h_pm, org["id"], ip_rating_standard["id"], ip_rating_version["id"],
        name="Achieve a minimum ingress rating of IP5X (dust-protected) for the primary electronics enclosure",
        reference="1.1", reasoning="Coastal and desert inspection sites expose the airframe to fine dust and sand; "
        "a dust-protected primary enclosure prevents particulate ingress into flight-critical electronics between "
        "scheduled maintenance.", parent_requirement_id=solids_section["id"],
    )
    create_compliance_required_action(
        h_pm, org["id"], ip_rating_standard["id"], ip_rating_version["id"], dust_req["id"], test_action_type["id"],
        name="Dust-chamber ingress test at IP5X",
        description="Bench validation of the primary electronics enclosure in a dust chamber against the IP5X threshold.",
    )
    liquids_section = create_compliance_requirement(
        h_pm, org["id"], ip_rating_standard["id"], ip_rating_version["id"],
        name="Second Digit — Protection Against Water", reference="2",
        description="Requirements covering the IP Code's second (liquid ingress) digit.",
    )
    splash_req = create_compliance_requirement(
        h_pm, org["id"], ip_rating_standard["id"], ip_rating_version["id"],
        name="Achieve a minimum ingress rating of IPX4 (splashing water) for the primary electronics enclosure",
        reference="2.1", reasoning="Several contracted inspection sites operate in light rain conditions; IPX4 "
        "keeps the airframe airworthy through a typical shift without grounding for weather.",
        parent_requirement_id=liquids_section["id"],
    )
    create_compliance_required_action(
        h_pm, org["id"], ip_rating_standard["id"], ip_rating_version["id"], splash_req["id"], review_action_type["id"],
        name="Review enclosure seal design against the IPX4 test method",
    )
    create_compliance_requirement(
        h_pm, org["id"], ip_rating_standard["id"], ip_rating_version["id"],
        name="Achieve an IPX6K rating for connectors exposed during post-flight rinse-down maintenance",
        reference="2.2", reasoning="Field crews rinse airframes with a pressure washer after dusty sites; "
        "connectors not rated for powerful water jets have been a recurring source of post-maintenance "
        "electrical faults.", parent_requirement_id=liquids_section["id"],
    )
    publish_compliance_version(h_pm, org["id"], ip_rating_standard["id"], ip_rating_version["id"])
    # An edited, always-editable version summary on the first
    # published version.
    update_compliance_version_summary(
        h_pm, org["id"], ip_rating_standard["id"], ip_rating_version["id"],
        "Current release, based on the IEC/EN 60529 IP Code structure. Description clarified post-publish to "
        "note this standard covers the primary electronics enclosure and exposed connectors only, not the "
        "full airframe.",
    )
    infosec_standard = create_compliance_standard(
        h_pm, org["id"], reference="ISO/IEC 27001", name="ISO/IEC 27001 — Information Security Management System",
        description="Solstice's internal reference standard for information-security management controls, "
        "based on the ISO/IEC 27001 Annex A control-domain structure.",
        issuing_organisation="International Organization for Standardization (ISO)", owner={"type": "user", "id": demo_admin["user_id"]},
        initial_version_label="1.0", initial_version_change_note="Initial release.",
    )
    infosec_version = list_compliance_versions(h_pm, org["id"], infosec_standard["id"])[0]
    org_controls_section = create_compliance_requirement(
        h_pm, org["id"], infosec_standard["id"], infosec_version["id"],
        name="Annex A.5 — Organizational Controls", reference="A.5",
        description="Requirements covering Annex A's organizational-control domain.",
    )
    create_compliance_requirement(
        h_pm, org["id"], infosec_standard["id"], infosec_version["id"],
        name="Maintain a documented information security policy approved by senior management", reference="A.5.1",
        reasoning="A policy without documented senior-management approval carries no organisational weight when "
        "it conflicts with a delivery deadline — approval is what makes it enforceable.",
        parent_requirement_id=org_controls_section["id"],
    )
    tech_controls_section = create_compliance_requirement(
        h_pm, org["id"], infosec_standard["id"], infosec_version["id"],
        name="Annex A.8 — Technology Controls", reference="A.8",
        description="Requirements covering Annex A's technology-control domain.",
    )
    mfa_req = create_compliance_requirement(
        h_pm, org["id"], infosec_standard["id"], infosec_version["id"],
        name="Enforce multi-factor authentication for all privileged system access", reference="A.8.5",
        reasoning="Account takeover of a privileged account was the top risk flagged in the most recent "
        "customer security review of the platform.", parent_requirement_id=tech_controls_section["id"],
    )
    create_compliance_required_action(
        h_pm, org["id"], infosec_standard["id"], infosec_version["id"], mfa_req["id"], test_action_type["id"],
        name="Verify MFA enforcement against every privileged role in the production identity provider",
    )
    encryption_req = create_compliance_requirement(
        h_pm, org["id"], infosec_standard["id"], infosec_version["id"],
        name="Encrypt sensitive data at rest and in transit", reference="A.8.24",
        reasoning="Flight telemetry can reveal customer site layouts and operating patterns; encryption at rest "
        "and in transit is a standing commitment in the current data processing addendum template.",
        parent_requirement_id=tech_controls_section["id"],
    )
    create_compliance_required_action(
        h_pm, org["id"], infosec_standard["id"], infosec_version["id"], encryption_req["id"], review_action_type["id"],
        name="Review current encryption configuration against the data processing addendum",
    )
    publish_compliance_version(h_pm, org["id"], infosec_standard["id"], infosec_version["id"])
    # A post-publish clarification on an already-published
    # requirement.
    clarify_compliance_requirement(
        h_pm, org["id"], infosec_standard["id"], infosec_version["id"], mfa_req["id"],
        name="Enforce multi-factor authentication for all privileged system access, including break-glass accounts",
        reference=mfa_req["reference"], reasoning=mfa_req["reasoning"],
        clarification_note="Clarified to explicitly include break-glass/emergency-access accounts, which were "
        "ambiguous under the original wording; the underlying obligation is unchanged.",
    )
    # Exclude the avionics sub-project *before* flipping the
    # standard to apply to all projects, so reconciliation skips it from
    # the start rather than assigning and then re-archiving it.
    exclude_project_from_standard_default(
        h_pm, org["id"], infosec_standard["id"], avionics["id"],
        reason="Internal avionics subsystem project with no independent customer data handling or external "
        "network access; covered under the parent Falcon-3 project's own ISO/IEC 27001 assessment instead.",
    )
    update_standard_applicability_default(h_pm, org["id"], infosec_standard["id"], "applies_to_all_projects")


def seed_summary(ctx: SeedContext) -> None:
    """Seeds the compliance module's summary lines in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    print("  Compliance standards: ASA-1 (assigned to Falcon-3 only), EN 60529 (opt-in, unassigned),"
          " ISO/IEC 27001 (applies to all projects — auto-assigned to Falcon-3 and Solstice Cloud,"
          " Falcon-3 Avionics Subsystem excepted)")


def seed_repo_records(ctx: SeedContext) -> None:
    """Creates the SOC 2 standard, assigns it to the project, assesses each criterion and records the policies as evidence.

    Args:
        ctx: The run's shared values: `headers`, `org`, `project` and `fixture`; sets `counts["criteria"]`.
    """
    headers, org_id, project_id, fixture = ctx.headers, ctx.org["id"], ctx.project["id"], ctx.fixture
    standard_spec = fixture["standard"]
    standard = create_compliance_standard(
        headers, org_id, reference=standard_spec["reference"], name=standard_spec["name"],
        description=standard_spec["description"], issuing_organisation="AICPA",
    )
    version = list_compliance_versions(headers, org_id, standard["id"])[0]
    reference_ids: dict[str, str] = {}
    for group in standard_spec["groups"]:
        parent = create_compliance_requirement(
            headers, org_id, standard["id"], version["id"], name=group["name"], reference=group["reference"],
            reasoning=f"Criteria group {group['reference']} of the Trust Services Criteria.",
        )
        reference_ids[group["reference"]] = parent["id"]
        for criterion in group["criteria"]:
            child = create_compliance_requirement(
                headers, org_id, standard["id"], version["id"], name=criterion["name"], reference=criterion["reference"],
                description=f"{criterion['control']}\n\nEvidence: {criterion['evidence']}",
                reasoning=f"Criterion {criterion['reference']} of the Trust Services Criteria.",
                parent_requirement_id=parent["id"],
            )
            reference_ids[criterion["reference"]] = child["id"]
    publish_compliance_version(headers, org_id, standard["id"], version["id"])
    assignment = assign_compliance_standard(headers, org_id, project_id, standard["id"], version["id"])
    by_requirement = {pcr["requirement_id"]: pcr["id"] for pcr in list_compliance_requirements(headers, project_id, assignment["id"])}
    assessed = 0
    pcr_by_policy: dict[str, list[str]] = {}
    for group in standard_spec["groups"]:
        for criterion in group["criteria"]:
            pcr_id = by_requirement[reference_ids[criterion["reference"]]]
            update_compliance_assessment(
                headers, project_id, assignment["id"], pcr_id, compliance_status=criterion["status"],
                justification=criterion["status_note"] if criterion["status"] == "non_compliant" else "",
                notes=criterion["status_note"],
            )
            assessed += 1
            for policy in criterion["policies"]:
                pcr_by_policy.setdefault(policy, []).append(pcr_id)
    for policy in fixture["policies"]:
        create_compliance_evidence(
            headers, project_id, title=policy["title"],
            notes=f"docs/soc2/policies/{policy['file']}.md", pcr_ids=pcr_by_policy.get(policy["file"], []),
        )
    ctx.counts["criteria"] = assessed
