"""
Module: modules.traceability.seed_policy

Puts the product traceability policy in force in seeded data and creates records that meet and fail its rules.

Responsibilities:
- `product_policy_file` and `import_product_policy`: the policy, kept once as a governance policy file
  (`app/seeding/data/product-traceability-policy.json`), read for the projects given and imported as a person would.
- `seed_product_policy_records`: the records and links of the demonstration, which meet at least 95% of the policy's checks.

Design decisions:
- The file names no project, because a project code belongs to one data set; the caller says which projects it reaches.
- The import previews and then applies through the same routes the screens use, so a file the product would refuse stops
  the seed, and a second import of the same file finds nothing to change.
- A link requirement counts one direction, so each rule asks for the direction in which the seeded link types run (a Persona
  experiences a Pain Point), and for a link made from the judged record where only a general link type joins the two.
- Two records fail on purpose, so the status screens, the filters and a refused status change have something to show.
- Records of other modules are created with those modules' own seed helpers (`module_seed`).

External dependencies: `app.seeding.demo_api`, `app.seeding.context`.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from typing import Any

from app.seeding.context import SeedContext, module_seed
from app.seeding.demo_api import BASE, DATA_DIR, create_artefact_link, create_pain_point, create_requirement, web

POLICY_PATH = DATA_DIR / "product-traceability-policy.json"
#: The sub-type the policy names for Decisions and Strategies, and for Requirements.
PRODUCT, PRODUCT_REQUIREMENT = "Product", "Product Requirement"


def product_policy_file(project_codes: Sequence[str]) -> dict[str, Any]:
    """The policy file, reaching the projects given and the projects nested in them.

    Args:
        project_codes: The codes of the projects, in the organisation the file is imported into.
    """
    file = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    for profile in file["profiles"]:
        profile["targets"] = [{"project_code": code, "include_children": True} for code in sorted(project_codes)]
    return file


def import_product_policy(headers: dict, org_id: str, project_codes: Sequence[str]) -> dict[str, Any]:
    """Imports the policy into an organisation's profiles, or does nothing when it already holds the same policy.

    Args:
        headers: The headers of an organisation administrator.
        org_id: The organisation.
        project_codes: The projects the profile reaches.

    Returns:
        The import's plan (`policy_file_schemas.PlanOut`).

    Raises:
        RuntimeError: When any part of the file cannot be imported, so a seed never runs with half the policy.
    """
    url = f"{BASE}/orgs/{org_id}/modules/traceability/policy-files"
    body = {"file": product_policy_file(project_codes)}
    preview = web.post(f"{url}/preview", json=body, headers=headers, timeout=60)
    preview.raise_for_status()
    plan = preview.json()
    problems = plan["warnings"] + [warning for profile in plan["profiles"] for warning in profile["warnings"]]
    if problems:
        raise RuntimeError(f"The product traceability policy cannot be imported: {'; '.join(problems)}")
    if not plan["can_apply"]:
        return plan
    applied = web.post(f"{url}/apply", json={**body, "preview_digest": plan["digest"]}, headers=headers, timeout=60)
    applied.raise_for_status()
    return applied.json()


def _move(headers: dict, project_id: str, record_path: str, *actions: str) -> dict:
    """Moves a module's record along its status path.

    Args:
        headers: The caller's headers.
        project_id: The record's project.
        record_path: The record's route below `/projects/{id}/modules/`.
        actions: The moves, in order.

    Returns:
        The record after the last move.
    """
    record: dict = {}
    for action in actions:
        moved = web.post(f"{BASE}/projects/{project_id}/modules/{record_path}/{action}", json={}, headers=headers, timeout=30)
        moved.raise_for_status()
        record = moved.json()
    return record


def _named(headers: dict, path: str, name: str, key: str = "name") -> dict:
    """The row of a list whose `key` is `name`.

    Raises:
        StopIteration: When the list has no such row.
    """
    listed = web.get(f"{BASE}/{path}", headers=headers, timeout=30)
    listed.raise_for_status()
    return next(row for row in listed.json() if row[key] == name)


def seed_product_policy_records(ctx: SeedContext) -> None:
    """Creates and links the Falcon-3 and Avionics records that follow the policy, and two that do not: a Product
    Requirement with no source, and an Architecture decision in review whose engagement is still planned.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    headers, project_id, owner_id = ctx.h_pm, ctx.drone["id"], ctx.demo_engineer["user_id"]
    links = ctx.chain_link_types
    decisions, strategies = module_seed("decisions"), module_seed("context_strategy")
    engagements = module_seed("stakeholders")
    place = {"component_id": ctx.drone_components["AV"]["id"], "category_id": ctx.drone_categories["AV"]["FN"]["id"]}
    decision_types = decisions.list_decision_types(headers, project_id)

    def link(source: tuple[str, dict], link_type: str, target: tuple[str, dict]) -> None:
        create_artefact_link(
            headers, project_id, source[0], source[1]["id"], link_type_id=links[link_type]["id"], other_type=target[0],
            other_id=target[1]["id"],
        )

    def decision(kind: str, title: str, statement: str, rationale: str) -> dict:
        return decisions.create_decision(
            headers, project_id, title=title, decision_statement=statement, decision_type_id=decision_types[kind]["id"],
            owner_id=owner_id, decision_maker_id=owner_id, rationale=rationale,
        )

    def pain_point(title: str) -> dict:
        return _named(headers, f"projects/{project_id}/modules/context_strategy/pain-points", title, "title")

    glare = ctx.pp_scored
    alert = create_requirement(
        headers, project_id, name="Signal a degraded flight channel by sound and a full-width banner",
        description="The ground station **shall** sound an alert and show a full-width banner within 1 second of a channel degrading.",
        reasoning="Pilots miss the present warning in direct sunlight.", type_name=PRODUCT_REQUIREMENT, **place,
    )
    link(("pain_point", glare), "Motivates", ("requirement", alert))
    create_requirement(
        headers, project_id, name="Export the flight log as a signed document",
        description="The ground station **shall** export the flight log as a digitally signed document.",
        reasoning="Suggested during a design review; the need it answers is still to be recorded.",
        type_name=PRODUCT_REQUIREMENT, **place,
    )

    banner = decision(
        PRODUCT, "Use sound and a banner for a degraded channel", "A degraded channel is signalled by sound and a banner.",
        "Either one alone was missed by at least one pilot in the focus group.",
    )
    link(("stakeholder", ctx.stakeholder_fleet), "Consulted on", ("decision", banner))
    link(("decision", banner), "Affects", ("requirement", alert))
    tablets = decision(
        PRODUCT, "Offer the operator app on tablets only", "The operator app supports tablets and not telephones.",
        "The status display does not fit a telephone screen.",
    )
    on_site = decision(
        PRODUCT, "Issue the inspection report from the operator app", "The operator app issues the inspection report on site.",
        "Inspectors re-key paper reports in the office, days after the flight.",
    )
    by_cell = decision(
        PRODUCT, "Report battery condition cell by cell", "The operator sees the condition of each battery cell, not only the pack.",
        "One weak cell ends a flight early while the pack still reads as healthy.",
    )
    for made in (tablets, on_site, by_cell):
        link(("stakeholder", ctx.stakeholder_fleet), "Consulted on", ("decision", made))
    cells = create_requirement(
        headers, project_id, name="Report the voltage of each battery cell during flight",
        description="The aircraft **shall** report the voltage of each battery cell at least once every 5 seconds during flight.",
        reasoning="A weak cell is found before it shortens a flight.", type_name=PRODUCT_REQUIREMENT, **place,
    )
    link(("decision", by_cell), "Affects", ("requirement", cells))
    in_command = create_requirement(
        headers, project_id, name="Show which flight controller is in command",
        description="The ground station **shall** show which flight controller is in command within 1 second of a change.",
        reasoning="A failover in flight goes unnoticed until the next status poll.", type_name=PRODUCT_REQUIREMENT, **place,
    )
    link(("pain_point", glare), "Motivates", ("requirement", in_command))

    type_id = _named(headers, f"projects/{project_id}/modules/context_strategy/strategy-types", PRODUCT)["id"]
    display = strategies.create_project_strategy(
        headers, project_id, strategy_type_id=type_id, title="A status display that pilots trust at a glance",
        objective="Make the state of the aircraft readable in under one second, in any light.",
    )
    link(("decision", banner), "Supports", ("strategy", display))
    reports = strategies.create_project_strategy(
        headers, project_id, strategy_type_id=type_id, title="Reports that need no office work",
        objective="Issue the inspection report before the crew leaves the site.",
    )
    link(("decision", on_site), "Supports", ("strategy", reports))

    create_pain_point(
        headers, project_id, pain_point_type_id=ctx.drone_pain_point_types["Operator"]["id"],
        title="Spare propellers are not labelled with their direction of rotation",
        description="Crews fit a propeller the wrong way round and lose time at the launch site.",
    )
    _seed_people_behind_pain_points(ctx, link, pain_point)

    past, planned = (
        engagements.create_engagement(
            headers, project_id, title=title, channel="meeting", engagement_date=day.isoformat(), purpose=purpose,
            persona_ids=[ctx.persona_inspector["id"]],
        )
        for title, day, purpose in (
            ("Alerting design review with field inspectors", date.today() - timedelta(days=14), "How inspectors notice an alert."),
            ("Data link design review with field inspectors", date.today() + timedelta(days=21), "What a lost data link means on site."),
        )
    )
    alerting = decision(
        "Architecture", "Raise alerts in the ground station, not on the aircraft",
        "The ground station decides when an alert is raised, from the channel state the aircraft reports.",
        "The aircraft software stays unchanged when an alert is reworded.",
    )
    data_link = decision(
        "Architecture", "Carry the channel state on the telemetry link",
        "The channel state is sent with the telemetry and not on a separate link.",
        "A separate link adds a radio and its certification.",
    )
    for made, engagement in ((alerting, past), (data_link, planned)):
        link(("decision", made), "Affects", ("requirement", alert))
        link(("decision", made), "Related to", ("engagement", engagement))
    decisions.propose_and_approve_decision(
        headers, project_id, alerting["id"], approval_comment="Approved after the design review with the field inspectors.",
    )
    decisions.advance_decision_to_review(headers, project_id, data_link["id"])

    question = strategies.create_open_question(
        headers, project_id, question="Is a visual warning alone enough in direct sunlight?",
        context="Raised in the pilot focus group.", evidence="Four of five pilots missed the banner outdoors.", priority="high",
    )
    link(("decision", banner), "Resolves", ("open_question", question))
    _move(headers, project_id, f"context_strategy/open-questions/{question['id']}", "investigate", "resolve")

    architecture = f"projects/{project_id}/modules/architecture"
    diagrams = web.get(f"{BASE}/{architecture}/diagrams", headers=headers, timeout=30)
    diagrams.raise_for_status()
    diagram = min(diagrams.json(), key=lambda d: d["unique_code"])
    machine = _named(headers, f"{architecture}/state-machine-diagrams", "Flight controller modes")
    link(("architecture_diagram", diagram), "Related to", ("decision", alerting))
    battery = _named(headers, f"{architecture}/diagrams", "Battery monitoring (proposed)")
    link(("architecture_diagram", battery), "Related to", ("requirement", cells))
    link(("architecture_state_machine_diagram", machine), "Related to", ("architecture_diagram", diagram))

    regulators = _named(headers, f"orgs/{ctx.org['id']}/modules/stakeholders/stakeholder-groups", "Regulators")
    redundancy = engagements.create_engagement(
        headers, project_id, title="Flight controller redundancy briefing with the regulators", channel="meeting",
        engagement_date="2026-07-14", purpose="What evidence a dual-redundant flight controller needs.",
        summary="The regulators accept two controllers when the operator can see which one is in command.",
        group_ids=[regulators["id"]],
    )
    link(("decision", ctx.dual_fc_decision), "Affects", ("requirement", in_command))
    link(("decision", ctx.dual_fc_decision), "Related to", ("engagement", redundancy))
    avionics_id = ctx.avionics["id"]
    estimator = _named(
        headers, f"projects/{avionics_id}/modules/decisions", "Fuse IMU and GPS with a dual-redundant estimator", "title",
    )
    for link_type, other_type, other in (("Affects", "requirement", in_command), ("Related to", "engagement", redundancy)):
        create_artefact_link(
            headers, avionics_id, "decision", estimator["id"], link_type_id=links[link_type]["id"], other_type=other_type,
            other_id=other["id"], other_project_id=project_id,
        )


def _seed_people_behind_pain_points(
    ctx: SeedContext, link: Callable[[tuple[str, dict], str, tuple[str, dict]], None], pain_point: Callable[[str], dict],
) -> None:
    """Links each Falcon-3 Pain Point to the Persona that experiences it and the Engagement that raised it, and the one
    Enhancement Request without a stakeholder to the customer who asked for it.

    Args:
        ctx: The run's shared records.
        link: Links a source record to a target record by link type name.
        pain_point: Returns the Pain Point with a title.
    """
    headers, project_id = ctx.h_pm, ctx.drone["id"]
    pilot, inspector, auditor = ctx.drone_operator_persona, ctx.persona_inspector, ctx.persona_auditor
    competitor = pain_point("Competitor offers a lower-cost single-controller platform for unpopulated-corridor routes")
    delayed = pain_point("Field reports are delayed reaching the compliance record")
    tier = pain_point("Standard tier limits flights to line-of-sight")
    checklist = pain_point("Pre-flight checklist is not available offline")
    propellers = pain_point("Spare propellers are not labelled with their direction of rotation")
    for persona, experienced in (
        (inspector, competitor), (auditor, delayed), (pilot, ctx.pp_scored), (auditor, ctx.pp_all_personas), (pilot, tier),
        (pilot, checklist), (inspector, propellers),
    ):
        link(("persona", persona), "Experiences", ("pain_point", experienced))
    for title, channel, day, purpose, personas, raised in (
        ("Lost-deal debriefs with inspection customers", "interview", "2026-07-20", "Why customers chose another platform.",
         (inspector,), (competitor,)),
        ("Follow-up of support ticket #492", "email", "2026-08-18", "Why reports reach the compliance record late.",
         (auditor,), (delayed,)),
        ("Launch-site interviews with crews", "interview", "2026-09-10", "What slows a crew down before take-off.",
         (pilot, inspector), (tier, checklist, propellers)),
    ):
        module_seed("stakeholders").create_engagement(
            headers, project_id, title=title, channel=channel, engagement_date=day, purpose=purpose,
            persona_ids=[persona["id"] for persona in personas],
            outcomes=tuple(("raised", "pain_point", found["id"]) for found in raised),
        )
    request = _named(
        headers, f"projects/{project_id}/modules/product_feedback/requests", "Show which flight controller is in command", "title",
    )
    link(("enhancement_request", request), "Requested by", ("stakeholder", ctx.stakeholder_fleet))
