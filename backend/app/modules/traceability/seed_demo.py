"""
Module: modules.traceability.seed_demo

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

from app.modules.traceability.seed_policy import (
    import_product_policy,
    seed_product_policy_records,
)
from app.seeding.context import SeedContext
from app.seeding.demo_api import (
    BASE,
    create_artefact_link,
    create_org_workflow,
    create_requirement,
    enable_module,
    h,
    login,
    transition_stage,
    web,
)


def seed_governance_profiles(
    headers: dict, org_id: str, exempt_project_id: str, offered_project_id: str, checks_runner_id: str,
    restricted_project_id: str,
) -> None:
    """Switches on Traceability & Governance and creates one profile of each mode: an Enforced profile reaching every
    project with one named exemption, a Default profile and an Opt-in profile offered to one project. The Enforced
    profile requires the Reviewed step of a requirement, lets Stakeholders decide change requests, lets Safety Assurance
    also approve requirements of the Business Requirement type, sends a requirement's
    review reminder 14 days ahead with a 90-day review interval and refuses a stage baseline that holds a requirement
    with no description or one the person taking the baseline may not approve; the Opt-in profile forbids skipping steps
    and makes new stages start in a safety-critical workflow. Its Blocking rule expects every requirement to have a
    verifying action, refused at approval and at a stage baseline only in a project that chooses the profile; a second
    Blocking rule refuses to complete an Open Question with no Architecture decision linked, and its required setup adds a
    Safety Requirement type to such a project. The Enforced
    profile expects every Project Requirement to link to a Stakeholder Requirement (a warning) and the Default profile every
    Stakeholder Requirement to link to a Business Requirement (informational).
    The Enforced profile requires the organisation group Safety Assurance (with `checks_runner_id` as its member) as a
    member of every project it reaches, and the Default profile gives every project an Engineering review board group of
    its own.
    The organisation keeps governance health as a snapshot refreshed every 12 hours, and the offered project keeps its own
    as a snapshot recomputed after a change, with `checks_runner_id` as the person its baseline checks run as, so their
    results show without anyone pressing Refresh now. The project `restricted_project_id` is not allowed to define its
    own traceability rules, by a named exemption from the project policy control, which also gives governance profiles a rule
    of their own beside the general rule. The offered project owns a Default
    profile of its own, reaching it and the projects nested in it, with a 60-day review interval for requirements."""
    enable_module(headers, org_id, "traceability")
    web.put(
        f"{BASE}/orgs/{org_id}/modules/traceability/definition-control",
        json={"settings": [{"kind": "governance_profile", "allowed": True}], "exemptions": [{
            "project_id": restricted_project_id, "allows": False, "include_children": False, "inherit": False,
            "kinds": ["traceability_rule"], "reason": "Traceability for this platform is set by the organisation.",
        }]},
        headers=headers, timeout=60,
    ).raise_for_status()
    base = f"{BASE}/orgs/{org_id}/modules/traceability/profiles"
    owned = web.post(
        f"{BASE}/projects/{offered_project_id}/modules/traceability/own-profiles",
        json={
            "name": "Programme review cadence", "description": "A shorter review interval for the programme's requirements.",
            "mode": "default", "target_kind": "all_projects",
        },
        headers=headers, timeout=30,
    )
    owned.raise_for_status()
    web.put(
        f"{base}/{owned.json()['id']}/review/requirement", json={"interval_days": 60, "lead_days": 7},
        headers=headers, timeout=30,
    ).raise_for_status()
    enforced = web.post(
        base, json={
            "name": "Regulated programmes", "description": "Policy every project of the organisation follows.",
            "mode": "enforced", "target_kind": "all_projects",
        }, headers=headers, timeout=30,
    )
    enforced.raise_for_status()
    web.post(
        f"{base}/{enforced.json()['id']}/exemptions",
        json={"project_id": exempt_project_id, "include_children": False, "reason": "Covered by the parent project's own controls."},
        headers=headers, timeout=30,
    ).raise_for_status()
    web.put(
        f"{base}/{enforced.json()['id']}/lifecycle/requirement", json={"required": ["under_review"]}, headers=headers, timeout=30,
    ).raise_for_status()
    web.put(
        f"{base}/{enforced.json()['id']}/approval/change_request",
        json={"roles": [{"kind": "project", "key": "stakeholder"}]}, headers=headers, timeout=30,
    ).raise_for_status()
    web.put(
        f"{base}/{enforced.json()['id']}/review/requirement", json={"interval_days": 90, "lead_days": 14},
        headers=headers, timeout=30,
    ).raise_for_status()
    web.put(
        f"{base}/{enforced.json()['id']}/baseline",
        json={
            "applies_to_stage": True, "applies_to_manual": False, "notify_managers": True,
            "checks": ["traceability:required_fields", "traceability:required_approvals"],
            "required_fields": [{"artefact_type": "requirement", "field_key": "description"}],
        },
        headers=headers, timeout=30,
    ).raise_for_status()
    web.post(
        f"{base}/{enforced.json()['id']}/rules",
        json={
            "name": "Project requirements derive from stakeholder requirements",
            "description": "Every Project Requirement links to at least one Stakeholder Requirement.",
            "source_type": "requirement", "source_subtype": "Project Requirement", "level": "warning",
            "requires": {
                "op": "link", "direction": "outgoing", "min": 1,
                "targets": [{"artefact_type": "requirement", "subtype": "Stakeholder Requirement"}],
            },
        },
        headers=headers, timeout=30,
    ).raise_for_status()
    engineering = web.post(
        base, json={
            "name": "Engineering baseline", "description": "Shared practice a project may leave.",
            "mode": "default", "target_kind": "all_projects",
        }, headers=headers, timeout=30,
    )
    engineering.raise_for_status()
    web.post(
        f"{base}/{engineering.json()['id']}/rules",
        json={
            "name": "Stakeholder requirements trace to a business requirement",
            "description": "Every Stakeholder Requirement links to a Business Requirement.",
            "source_type": "requirement", "source_subtype": "Stakeholder Requirement", "level": "informational",
            "requires": {
                "op": "link", "direction": "outgoing", "min": 1,
                "targets": [{"artefact_type": "requirement", "subtype": "Business Requirement"}],
            },
        },
        headers=headers, timeout=30,
    ).raise_for_status()
    web.post(
        f"{base}/{engineering.json()['id']}/rules",
        json={
            "name": "Approved requirements link only to approved requirements",
            "description": "Once a requirement is approved, none of its links reaches a requirement that is not approved.",
            "source_type": "requirement", "level": "required", "enforce_at": ["manual_approval", "automated_approval"],
            "requires": {
                "op": "link", "direction": "outgoing", "min": 0, "max": 0, "label": "Links to requirements that are not approved",
                "targets": [{"artefact_type": "requirement", "approval": "not_approved"}],
            },
        },
        headers=headers, timeout=30,
    ).raise_for_status()
    web.post(
        f"{base}/{engineering.json()['id']}/rules",
        json={
            "name": "Requirements use organisation strategy only",
            "description": "A requirement may link to the organisation's strategies and never to a strategy a project owns.",
            "source_type": "requirement", "level": "warning",
            "requires": {
                "op": "link", "direction": "outgoing", "min": 0, "max": 0, "label": "Links to a project strategy",
                "targets": [{"artefact_type": "strategy", "owner_scope": "project"}],
            },
        },
        headers=headers, timeout=30,
    ).raise_for_status()
    web.put(
        f"{base}/{engineering.json()['id']}/configuration",
        json={"rows": [{
            "kind": "setting", "key": "core:allow_ai_approvals", "sub_component": None, "level": "warning",
            "enforcement": "check", "value": "not_allowed",
        }]},
        headers=headers, timeout=30,
    ).raise_for_status()
    assurance = web.post(
        f"{BASE}/orgs/{org_id}/groups", json={"name": "Safety Assurance"}, headers=headers, timeout=30,
    )
    assurance.raise_for_status()
    web.post(
        f"{BASE}/orgs/{org_id}/groups/{assurance.json()['id']}/members", json={"user_id": checks_runner_id},
        headers=headers, timeout=30,
    ).raise_for_status()
    web.post(
        f"{base}/{enforced.json()['id']}/required-groups",
        json={"org_group_id": assurance.json()["id"], "roles": [{"kind": "project", "key": "member"}]},
        headers=headers, timeout=60,
    ).raise_for_status()
    # The group may also approve requirements of one type, Business Requirement, beside the usual approvers.
    web.put(
        f"{base}/{enforced.json()['id']}/approval/requirement",
        json={"subtype": "Business Requirement", "groups": [{"kind": "org_group", "id": assurance.json()["id"]}]},
        headers=headers, timeout=30,
    ).raise_for_status()
    # The group may accept risks beside the Risk Acceptors.
    web.put(
        f"{base}/{enforced.json()['id']}/approval/risk",
        json={"groups": [{"kind": "org_group", "id": assurance.json()["id"]}]}, headers=headers, timeout=30,
    ).raise_for_status()
    web.post(
        f"{base}/{engineering.json()['id']}/required-groups",
        json={"group_name": "Engineering review board", "roles": [{"kind": "project", "key": "member"}]},
        headers=headers, timeout=60,
    ).raise_for_status()
    safety = web.post(
        base, json={
            "name": "Safety case", "description": "Extra policy a project may choose.", "mode": "opt_in",
            "target_kind": "selected_projects", "targets": [{"project_id": offered_project_id, "include_children": True}],
        }, headers=headers, timeout=30,
    )
    safety.raise_for_status()
    web.put(
        f"{base}/{safety.json()['id']}/lifecycle/skip", json={"forbidden": True}, headers=headers, timeout=30,
    ).raise_for_status()
    # Where a project takes up the safety case, only Safety Assurance may approve its decisions.
    web.put(
        f"{base}/{safety.json()['id']}/approval/decision",
        json={"groups": [{"kind": "org_group", "id": assurance.json()["id"]}], "only_these_may_approve": True},
        headers=headers, timeout=30,
    ).raise_for_status()
    web.post(
        f"{base}/{safety.json()['id']}/rules",
        json={
            "name": "Safety requirements are verified",
            "description": "Every requirement of the safety case has a requirement action that verifies it.",
            "source_type": "requirement", "level": "required",
            "requires": {
                "op": "link", "direction": "incoming", "min": 1, "link_types": {"mode": "untyped"},
                "targets": [{"artefact_type": "requirement_action"}],
            },
        },
        headers=headers, timeout=30,
    ).raise_for_status()
    # A question of the safety case is completed only once a Decision of the Architecture type is linked to it.
    web.post(
        f"{base}/{safety.json()['id']}/rules",
        json={
            "name": "Completed questions have an architecture decision",
            "description": "An Open Question is completed by a decision, so the change to Completed is refused until one is linked.",
            "source_type": "open_question", "level": "required",
            "refuse_move": True, "refuse_move_states": ["completed"],
            "applies_when": {"op": "condition", "field": "status", "operator": "equals", "value": "completed"},
            "requires": {
                "op": "link", "min": 1, "link_types": {"mode": "any"},
                "targets": [{"artefact_type": "decision", "subtype": "Architecture"}],
            },
        },
        headers=headers, timeout=30,
    ).raise_for_status()
    # An architecture decision of the safety case follows a review meeting run by Safety Assurance that has taken place.
    web.post(
        f"{base}/{safety.json()['id']}/rules",
        json={
            "name": "Architecture decisions follow a safety review",
            "description": "Safety Assurance reviews the decision with the people it affects before it is approved.",
            "source_type": "decision", "source_subtype": "Architecture", "level": "required",
            "refuse_move": True, "refuse_move_states": ["approved"],
            "requires": {
                "op": "link", "min": 1, "link_types": {"mode": "any"},
                "targets": [{"artefact_type": "engagement", "conditions": [
                    {"key": "engagement_facilitated_by", "references": [{"type": "org_group", "id": assurance.json()["id"]}]},
                    {"key": "engagement_has_taken_place"},
                ]}],
            },
        },
        headers=headers, timeout=30,
    ).raise_for_status()
    web.put(
        f"{base}/{safety.json()['id']}/configuration",
        json={"rows": [{
            "kind": "type", "key": "requirement", "sub_component": "Safety Requirement", "level": "warning",
            "enforcement": "apply",
        }]},
        headers=headers, timeout=30,
    ).raise_for_status()
    web.put(
        f"{base}/{safety.json()['id']}/baseline",
        json={
            "applies_to_stage": True, "applies_to_manual": False, "approval_checks": "manual", "notify_managers": True,
            "checks": ["traceability:traceability_rules"], "required_fields": [],
        },
        headers=headers, timeout=30,
    ).raise_for_status()
    safety_workflow = create_org_workflow(
        headers, org_id, "Safety-critical delivery",
        [("Hazard analysis", "open"), ("Safety review", "review"), ("Safety case accepted", "locked"), ("Released", "closed")],
    )
    web.put(
        f"{base}/{safety.json()['id']}/stage-workflow", json={"workflow_id": safety_workflow["id"], "mode": "default"},
        headers=headers, timeout=30,
    ).raise_for_status()
    web.put(
        f"{BASE}/orgs/{org_id}/modules/traceability/health-defaults", json={"mode": "snapshot_interval", "interval_hours": 12},
        headers=headers, timeout=30,
    ).raise_for_status()
    web.put(
        f"{BASE}/projects/{offered_project_id}/modules/traceability/health/settings",
        json={"mode": "snapshot_on_change", "interval_hours": None, "checks_runner_id": checks_runner_id},
        headers=headers, timeout=30,
    ).raise_for_status()


def add_required_group_member(headers: dict, project_id: str, group_name: str, user_id: str) -> None:
    """Adds a person to a project group a governance profile defines in the project."""
    groups = web.get(f"{BASE}/projects/{project_id}/groups", headers=headers, timeout=30)
    groups.raise_for_status()
    group = next(g for g in groups.json() if g["name"] == group_name)
    web.post(
        f"{BASE}/projects/{project_id}/groups/{group['id']}/members", json={"user_id": user_id}, headers=headers, timeout=30,
    ).raise_for_status()


def seed_project_baseline_policy(headers: dict, project_id: str) -> None:
    """Gives a project its own baseline policy beside its profiles': a stage baseline is also refused when a requirement
    has no owner, and so is any requirement's move forward along its status path."""
    web.put(
        f"{BASE}/projects/{project_id}/modules/traceability/baseline-policy",
        json={"settings": {
            "applies_to_stage": True, "applies_to_manual": False, "applies_to_moves": True, "notify_managers": True,
            "checks": ["traceability:required_fields"],
            "required_fields": [{"artefact_type": "requirement", "field_key": "owner"}],
        }},
        headers=headers, timeout=30,
    ).raise_for_status()


def seed_project_configuration_requirements(headers: dict, project_id: str) -> None:
    """Gives a project its own configuration requirement: a compliance standard is assigned (a warning), so governance health
    counts it and the status table shows how it stands."""
    web.put(
        f"{BASE}/projects/{project_id}/modules/traceability/configuration-requirements",
        json={"rows": [
            {"kind": "check", "key": "compliance:standard_assigned", "sub_component": None, "level": "warning"},
        ]},
        headers=headers, timeout=30,
    ).raise_for_status()


def seed_requirement_failing_checks(headers: dict, project_id: str, component_id: str, category_id: str) -> dict:
    """Adds a draft requirement with no description, which the required-fields baseline check fails: governance health
    counts it and the baseline preview names it. It is added after the last stage baseline of the project, which it
    would refuse."""
    return create_requirement(
        headers, project_id, name="Report the remaining flight time to the ground station",
        reasoning="Operators plan the return from the time left, not from the battery voltage. The wording of the statement "
        "is still to be agreed with the field teams.",
        component_id=component_id, category_id=category_id,
    )


def seed_cross_project_rule(headers: dict, child_project_id: str) -> None:
    """Adds a rule to a sub-project that only its parent can satisfy: each of its Decisions addresses a Pain Point of a
    parent project, which the seeded cross-project link from the sub-project's Decision meets."""
    web.post(
        f"{BASE}/projects/{child_project_id}/modules/traceability/rules",
        json={
            "name": "Subsystem decisions address a programme pain point",
            "description": "A decision taken in the subsystem names the problem of the parent project it answers.",
            "source_type": "decision", "level": "warning",
            "requires": {"op": "link", "targets": [{"artefact_type": "pain_point"}], "projects": ["parent_project"]},
        },
        headers=headers, timeout=30,
    ).raise_for_status()


def seed_traceability_matrix(headers: dict, project_id: str) -> None:
    """Saves a project's own traceability matrix: each Business Requirement, the Stakeholder Requirements linked to it and
    the Project Requirements linked to those."""
    web.post(
        f"{BASE}/projects/{project_id}/modules/traceability/matrices",
        json={
            "name": "Business to project requirements",
            "description": "How each business requirement is carried down to project requirements.",
            "definition": {
                "rows": {"artefact_type": "requirement", "subtype": "Business Requirement"},
                "levels": [
                    {"targets": [{"artefact_type": "requirement", "subtype": "Stakeholder Requirement"}], "direction": "either"},
                    {"targets": [{"artefact_type": "requirement", "subtype": "Project Requirement"}], "direction": "either"},
                ],
            },
        },
        headers=headers, timeout=30,
    ).raise_for_status()


def seed_link_to_rejected_pain_point(headers: dict, project_id: str, requirement_id: str, link_type_id: str) -> None:
    """Links a requirement to the project's rejected Pain Point, so its Links panel shows a link marked for review (the
    record at the other end left force) and the project's health counts it. The mark is made when the link is created,
    as the Pain Point is already rejected."""
    pain_points = web.get(f"{BASE}/projects/{project_id}/modules/context_strategy/pain-points", headers=headers, timeout=30)
    pain_points.raise_for_status()
    rejected = next(p for p in pain_points.json() if p["status"] == "rejected")
    create_artefact_link(
        headers, project_id, "requirement", requirement_id, link_type_id=link_type_id, other_type="pain_point",
        other_id=rejected["id"],
    )


def seed_traceability_exceptions(requester: dict, approver: dict, project_id: str) -> None:
    """Requests two traceability exceptions on requirements that do not meet a rule and approves the first, so one record
    reads Excepted and one exception awaits a decision.

    Raises:
        RuntimeError: When fewer than two requirements fail the rule, so the demonstration cannot show both.
    """
    base = f"{BASE}/projects/{project_id}/modules/traceability"
    listed = web.get(f"{base}/rules", headers=approver, timeout=30)
    listed.raise_for_status()
    rule = next(r for r in listed.json()["rules"] if r["source_type"] == "requirement" and r["enabled"] and not r["hidden"])
    statuses = web.get(f"{base}/status/requirement", headers=approver, timeout=30)
    statuses.raise_for_status()
    unmet: list[str] = []
    for record in sorted(statuses.json()["records"], key=lambda r: r["code"]):
        if record["status"] != "incomplete":
            continue
        detail = web.get(f"{base}/status/requirement/{record['record_id']}", headers=approver, timeout=30)
        detail.raise_for_status()
        if any(r["rule_id"] == rule["id"] and r["state"] == "unmet" for r in detail.json()["rules"]):
            unmet.append(record["record_id"])
    if len(unmet) < 2:
        raise RuntimeError(f"Two requirements must fail the rule {rule['name']!r} to demonstrate exceptions.")
    for requirement_id, title, reason, approve in (
        (
            unmet[0], "Traceability deferred to the flight test programme",
            "The upstream requirement is agreed in principle and will be recorded after the **flight test** review.", True,
        ),
        (
            unmet[1], "Upstream requirement still being drafted",
            "The stakeholder requirement this derives from is not yet written.", False,
        ),
    ):
        made = web.post(
            f"{base}/exceptions", json={
                "artefact_type": "requirement", "artefact_id": requirement_id, "rule_id": rule["id"], "title": title,
                "reason": reason, "expires_on": (date.today() + timedelta(days=180)).isoformat() if approve else None,
                "review_date": (date.today() + timedelta(days=90)).isoformat() if approve else None,
            }, headers=requester, timeout=30,
        )
        made.raise_for_status()
        if approve:
            web.post(
                f"{base}/exceptions/{made.json()['id']}/approve", json={"comment": "Accepted until the review."},
                headers=approver, timeout=30,
            ).raise_for_status()


def seed_records(ctx: SeedContext) -> None:
    """Seeds the traceability module's own records in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    avionics = ctx.avionics
    cloud = ctx.cloud
    demo_admin = ctx.demo_admin
    demo_engineer = ctx.demo_engineer
    drone = ctx.drone
    drone_preliminary = ctx.drone_preliminary
    h_pm = ctx.h_pm
    org = ctx.org

    print("Seeding governance profiles — one Enforced (with an exemption), one Default and one Opt-in...")
    seed_governance_profiles(
        h_pm, org["id"], exempt_project_id=avionics["id"], offered_project_id=drone["id"],
        checks_runner_id=demo_admin["user_id"], restricted_project_id=cloud["id"],
    )
    add_required_group_member(h_pm, drone["id"], "Engineering review board", demo_engineer["user_id"])
    print("Setting Falcon-3's own baseline policy and taking the Preliminary Design baseline under it...")
    seed_project_baseline_policy(h_pm, drone["id"])
    seed_project_configuration_requirements(h_pm, drone["id"])
    # A baseline that fails a check is refused with a 409, so this stops the seed if the demonstration data does not pass.
    transition_stage(h_pm, drone["id"], drone_preliminary["id"], "review")
    transition_stage(h_pm, drone["id"], drone_preliminary["id"], "approved")
    print("Requesting two traceability exceptions on the Drone project and approving one...")
    seed_traceability_exceptions(h(login("demo.engineer@example.com", ctx.password)), h_pm, drone["id"])
    print("Saving a traceability matrix on the Drone project...")
    seed_traceability_matrix(h_pm, drone["id"])


def seed_links(ctx: SeedContext) -> None:
    """Seeds the traceability module's links to records of other modules in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    avionics = ctx.avionics
    h_pm = ctx.h_pm

    seed_cross_project_rule(h_pm, avionics["id"])


def seed_finish(ctx: SeedContext) -> None:
    """Seeds the traceability module's closing records in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    default_link_types = ctx.default_link_types
    drone = ctx.drone
    drone_categories = ctx.drone_categories
    drone_components = ctx.drone_components
    drone_reqs = ctx.drone_reqs
    h_pm = ctx.h_pm

    print("Adding a Falcon-3 requirement that the baseline checks fail...")
    # Avionics has no component track on Detailed Design, so that stage's preview names this record too.
    unready = seed_requirement_failing_checks(h_pm, drone["id"], drone_components["AV"]["id"], drone_categories["AV"]["FN"]["id"])
    drone_reqs[unready["name"]] = unready
    seed_link_to_rejected_pain_point(h_pm, drone["id"], unready["id"], default_link_types["Depends on"]["id"])
    print("Importing the Product traceability policy for Falcon-3 and creating and linking the records that follow it...")
    import_product_policy(h_pm, ctx.org["id"], [drone["code"]])
    seed_product_policy_records(ctx)


def seed_summary(ctx: SeedContext) -> None:
    """Seeds the traceability module's summary lines in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    print("  Traceability & Governance (enabled org-wide): four organisation governance profiles. The Enforced one requires the"
          " organisation group Safety Assurance (which may also accept risks, and alone approves decisions under the opt-in"
          " Safety case profile) and the Default one gives every project an Engineering review board group."
          " Falcon-3 adds its own baseline policy"
          " to the Enforced profile's, has a Preliminary Design baseline that passed its checks, and one draft requirement"
          " with no description that now fails the Required fields check (the Governance health tab of Project status, and the baseline preview"
          " under Project administration). The Solstice Cloud Platform may not define its own traceability rules"
          " (Organisation administration, Governance, Project policies). Falcon-3 owns a Default profile, Programme review"
          " cadence, which reaches it and its nested projects (Project administration, Governance, Own profiles). The Default"
          " profile Product traceability, imported from a policy file, reaches Falcon-3 and its nested projects with eleven"
          " rules; at least 95% of their checks are met, and a Product Requirement with no source and an Architecture"
          " decision waiting for its engagement are not (Project status, Governance health)")
