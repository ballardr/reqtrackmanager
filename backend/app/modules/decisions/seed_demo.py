"""
Module: modules.decisions.seed_demo

Seeds the Decisions, their links and the decision summary lines for the demonstration script (`scripts/seed_demo_data.py`).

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
    ARCHITECTURE_DIAGRAM,
    BASE,
    attach_picture,
    create_artefact_link,
    enable_module,
    set_review_date,
    tag_record,
    web,
)

# The dual flight controller Decision's long-form document: Markdown with a table and a Mermaid diagram.
FLIGHT_CONTROLLER_DECISION_DOCUMENT = """## Summary

Falcon-3 flies with **two flight controllers** in an active/standby arrangement. The standby board takes over
automatically when the active board stops sending a heartbeat.

## Failover sequence

```mermaid
flowchart LR
    A[Active controller] -->|heartbeat| W[Watchdog]
    W -->|heartbeat missed twice| S[Standby controller]
    S --> T[Takes over the actuator bus]
    T --> L[Logs the event for the post-flight review]
```

## Options compared

| Option | Mass added | Unit cost | In-flight recovery |
|---|---|---|---|
| Single controller, cold spare | 0 g | Lowest | None |
| Dual, automatic failover | 45 g | Moderate | Yes |
| Triple modular redundancy | 110 g | Highest | Yes, with voting |

## Open questions

- Handover time must stay below the **200 ms** the autopilot tolerates.
- The standby board needs its own power rail.
"""


def list_decision_types(headers: dict, project_id: str) -> dict[str, dict]:
    r = web.get(f"{BASE}/projects/{project_id}/modules/decisions/decision-types", headers=headers, timeout=30)
    r.raise_for_status()
    return {t["name"]: t for t in r.json()}


def create_decision(
    headers: dict, project_id: str, *, title: str, decision_statement: str, decision_type_id: str,
    owner_id: str | None = None, decision_maker_id: str | None = None, owner_group_id: str | None = None,
    context: str = "", options_considered: str = "", chosen_option: str = "", rationale: str = "",
    consequences: str = "", decision_date: str | None = None, document: str = "",
) -> dict:
    """Creates a Decision. The owner is a user (`owner_id`) or an organisation group (`owner_group_id`);
    the decision maker is a user."""
    owner = {"type": "org_group", "id": owner_group_id} if owner_group_id else {"type": "user", "id": owner_id}
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/decisions",
        json={
            "title": title, "decision_statement": decision_statement, "decision_type_id": decision_type_id,
            "owner": owner,
            "decision_maker": {"type": "user", "id": decision_maker_id} if decision_maker_id else None,
            "decision_date": decision_date,
            "context": context,
            "options_considered": options_considered, "chosen_option": chosen_option, "rationale": rationale,
            "consequences": consequences, "document": document or None,
        },
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def advance_decision_to_review(headers: dict, project_id: str, decision_id: str, *, submit_for_review: bool = True) -> None:
    """Moves a Decision to `Under review` for demo Decisions meant to read as waiting for a verdict (the Approval ageing
    report); `submit_for_review` false leaves it a Draft."""
    if submit_for_review:
        web.post(
            f"{BASE}/projects/{project_id}/modules/decisions/{decision_id}/submit-for-review", headers=headers, timeout=30,
        ).raise_for_status()


def propose_and_approve_decision(headers: dict, project_id: str, decision_id: str, *, approval_comment: str = "") -> dict:
    """Walks a Decision through its full lifecycle to `Approved` in one
    call — `Draft -> Under review -> Approved` (§13/10.4) — for demo Decisions meant to already read as settled."""
    web.post(
        f"{BASE}/projects/{project_id}/modules/decisions/{decision_id}/submit-for-review", headers=headers, timeout=30
    ).raise_for_status()
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/decisions/{decision_id}/approve",
        json={"comment": approval_comment}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_decision_supersession(headers: dict, project_id: str, new_decision_id: str, old_decision_id: str) -> dict:
    """`new_decision_id` supersedes `old_decision_id` — both must already be
    `Approved` for the old one to flip to `Superseded` immediately (§13/10.6; see `service.py`'s own `_maybe_supersede`)."""
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/decisions/{new_decision_id}/supersessions",
        json={"old_decision_id": old_decision_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def seed_records(ctx: SeedContext) -> None:
    """Seeds the decisions module's own records in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    architecture_board = ctx.architecture_board
    demo_admin = ctx.demo_admin
    demo_engineer = ctx.demo_engineer
    drone = ctx.drone
    h_pm = ctx.h_pm
    org = ctx.org

    print("Seeding Decision Management — enabling the module, then a superseded pair on Falcon-3...")
    # default_enabled=False — an org must opt in explicitly, same as a real admin would
    # from Org Admin's Modules tab.
    enable_module(h_pm, org["id"], "decisions")
    # The Decision register is only a known report once the module is on for the organisation.
    print("Arranging the Reports list: the organisation files the Decision register under Governance/Decisions...")
    r = web.put(
        f"{BASE}/orgs/{org['id']}/report-placements", json={"report_key": "report:decisions.d1", "folder": "Governance/Decisions"},
        headers=h_pm, timeout=30,
    )
    r.raise_for_status()
    drone_decision_types = list_decision_types(h_pm, drone["id"])
    single_fc_decision = create_decision(
        h_pm, drone["id"], title="Use a single flight controller with hot-swap failover",
        decision_statement="Falcon-3 will ship with one primary flight controller board and a cold-spare"
        " swapped in by ground crew between flights, rather than dual-redundant boards flying together.",
        decision_type_id=drone_decision_types["Architecture"]["id"], owner_id=demo_admin["user_id"],
        decision_maker_id=demo_admin["user_id"], decision_date=(date.today() - timedelta(days=75)).isoformat(),
        context="Early Falcon-3 prototypes carried a single flight controller with no in-flight redundancy.",
        options_considered="(1) Single controller, cold-spare swapped between flights. (2) Dual-redundant"
        " controllers flying together with in-flight failover.",
        chosen_option="Option 1 — single controller with a cold-spare.",
        rationale="Dual-redundant hardware wasn't available within the initial flight-test budget or"
        " schedule; a cold-spare gets most of the reliability benefit for ground-based utility inspection"
        " flights, where an in-flight failure can safely abort to a landing.",
        consequences="Loses in-flight recovery from a controller failure; acceptable for the initial"
        " operating envelope but revisit once flights move over populated areas.",
    )
    propose_and_approve_decision(
        h_pm, drone["id"], single_fc_decision["id"],
        approval_comment="Approved for the initial flight-test campaign; revisit before BVLOS operations.",
    )
    dual_fc_decision = create_decision(
        h_pm, drone["id"], title="Adopt dual-redundant flight controller architecture for Falcon-3",
        decision_statement="Falcon-3 will fly with two flight controller boards in an active/standby"
        " arrangement, with automatic in-flight failover, superseding the earlier single-controller design.",
        decision_type_id=drone_decision_types["Architecture"]["id"], owner_id=demo_engineer["user_id"],
        decision_maker_id=demo_admin["user_id"], decision_date=(date.today() - timedelta(days=12)).isoformat(),
        context="Planned operations now include inspection routes over populated infrastructure corridors,"
        " where a single controller failure could mean an uncontrolled descent rather than a safe abort.",
        options_considered="(1) Keep the single-controller/cold-spare design. (2) Dual-redundant controllers"
        " with automatic failover. (3) Triple modular redundancy.",
        chosen_option="Option 2 — dual-redundant with automatic failover.",
        rationale="Matches the reliability bar for flight over populated areas without the cost/weight"
        " penalty of full triple modular redundancy, which the airframe's payload budget can't absorb.",
        consequences="Adds airframe weight (\\(\\Delta m = 45\\) g) and BOM cost per unit; avionics firmware needs an"
        " active/standby handover path that didn't exist before (tracked as its own firmware requirement).",
        document=FLIGHT_CONTROLLER_DECISION_DOCUMENT,
    )
    propose_and_approve_decision(
        h_pm, drone["id"], dual_fc_decision["id"],
        approval_comment="Approved ahead of the populated-corridor inspection contract; supersedes the"
        " single-controller decision.",
    )
    create_decision_supersession(h_pm, drone["id"], dual_fc_decision["id"], single_fc_decision["id"])
    print("  Leaving a third Decision in Draft (undecided) — demonstrates the list's mixed-status filtering...")
    ota_decision = create_decision(
        h_pm, drone["id"], title="Migrate firmware OTA update channel to signed images",
        decision_statement="Not yet decided — evaluating whether to require cryptographically signed"
        " firmware images for over-the-air updates before the next fleet-wide rollout.",
        decision_type_id=drone_decision_types["Engineering"]["id"], owner_group_id=architecture_board.json()["id"],
        context="Current OTA channel accepts unsigned images verified only by a checksum, adequate for an"
        " internal test fleet but not for a customer-operated one.",
    )
    # A picture inside a Decision's text is one of the Decision's own attachments, drawn on its page and in reports.
    diagram = attach_picture(h_pm, drone["id"], f"modules/decisions/{ota_decision['id']}", ARCHITECTURE_DIAGRAM)
    web.put(
        f"{BASE}/projects/{drone['id']}/modules/decisions/{ota_decision['id']}",
        json={
            **ota_decision,
            "options_considered": "(1) Keep checksum-only images. (2) Sign every image and verify on the flight controller.\n\n"
            f"![Flight controller architecture](attachment:{diagram['id']} \"Figure 1: where an image is verified\")",
        },
        headers=h_pm, timeout=30,
    ).raise_for_status()
    print("  Two Decisions waiting for a verdict (one with no decision maker) — feeds the Approval ageing report...")
    modem_decision = create_decision(
        h_pm, drone["id"], title="Select the cellular modem vendor for Falcon-3 telemetry",
        decision_statement="Falcon-3 will standardise on one cellular modem vendor for its telemetry uplink.",
        decision_type_id=drone_decision_types["Engineering"]["id"], owner_id=demo_engineer["user_id"],
        context="Two vendors are qualified; field trials finished last month.",
    )
    advance_decision_to_review(h_pm, drone["id"], modem_decision["id"])
    gimbal_decision = create_decision(
        h_pm, drone["id"], title="Adopt a 3-axis gimbal as the standard inspection payload mount",
        decision_statement="Falcon-3 inspection payloads will mount on a 3-axis gimbal.",
        decision_type_id=drone_decision_types["Design"]["id"], owner_id=demo_engineer["user_id"],
        decision_maker_id=demo_admin["user_id"],
    )
    advance_decision_to_review(h_pm, drone["id"], gimbal_decision["id"], submit_for_review=False)

    print("  Giving the dual-controller Decision a review date and the modem Decision one that is due today...")
    set_review_date(
        h_pm, f"projects/{drone['id']}", "decision", dual_fc_decision["id"], (date.today() + timedelta(days=60)).isoformat(),
        {"type": "user", "id": demo_admin["user_id"]},
    )
    set_review_date(h_pm, f"projects/{drone['id']}", "decision", modem_decision["id"], date.today().isoformat())

    ctx.drone_decision_types = drone_decision_types
    ctx.dual_fc_decision = dual_fc_decision
    ctx.single_fc_decision = single_fc_decision


def seed_links(ctx: SeedContext) -> None:
    """Seeds the decisions module's links to records of other modules in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    avionics = ctx.avionics
    avionics_reqs = ctx.avionics_reqs
    chain_link_types = ctx.chain_link_types
    demo_engineer = ctx.demo_engineer
    drone = ctx.drone
    drone_decision_types = ctx.drone_decision_types
    dual_fc_decision = ctx.dual_fc_decision
    gps_req = ctx.gps_req
    h_pm = ctx.h_pm
    pp_accepted = ctx.pp_accepted
    return_to_home_req = ctx.return_to_home_req
    single_fc_decision = ctx.single_fc_decision

    print("Linking a Pain Point -> Decision -> Requirement chain on Falcon-3 through the generic link endpoint...")
    create_artefact_link(
        h_pm, drone["id"], "pain_point", pp_accepted["id"], link_type_id=chain_link_types["Addresses"]["id"],
        other_type="decision", other_id=single_fc_decision["id"], direction="incoming",
    )
    create_artefact_link(
        h_pm, drone["id"], "requirement", gps_req["id"], link_type_id=chain_link_types["Implements"]["id"],
        other_type="decision", other_id=single_fc_decision["id"], direction="incoming",
    )
    print("Linking across Falcon-3 and its Avionics sub-project: the parent's dual-redundant Decision"
          " 'Implements' an Avionics requirement, and an Avionics Decision 'Addresses' the parent's Pain Point"
          " (the seeded 'Addresses' type keeps the upstream Pain Point in the same or a parent project)...")
    avionics_requirement = next(iter(avionics_reqs.values()))
    create_artefact_link(
        h_pm, drone["id"], "decision", dual_fc_decision["id"], link_type_id=chain_link_types["Implements"]["id"],
        other_type="requirement", other_id=avionics_requirement["id"], other_project_id=avionics["id"],
    )
    avionics_decision = create_decision(
        h_pm, avionics["id"], title="Fuse IMU and GPS with a dual-redundant estimator",
        decision_statement="Avionics will run two independent sensor-fusion estimators and vote on their output.",
        decision_type_id=drone_decision_types["Architecture"]["id"], owner_id=demo_engineer["user_id"],
        context="Sub-project-level consequence of the Falcon-3 dual-redundancy decision.",
    )
    create_artefact_link(
        h_pm, avionics["id"], "decision", avionics_decision["id"], link_type_id=chain_link_types["Addresses"]["id"],
        other_type="pain_point", other_id=pp_accepted["id"], other_project_id=drone["id"],
    )
    create_artefact_link(
        h_pm, drone["id"], "decision", dual_fc_decision["id"], link_type_id=chain_link_types["Affects"]["id"],
        other_type="requirement", other_id=return_to_home_req["id"],
    )


def seed_summary(ctx: SeedContext) -> None:
    """Seeds the decisions module's summary lines in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    print("  Decision Management (enabled org-wide): 5 Decisions on Falcon-3 (two more wait for a verdict, so the"
          " Decision register, Approval ageing, Decision log and Rationale coverage reports all have content) — the single-flight-controller"
          " decision (Approved, then Superseded), the dual-redundant decision that supersedes it (Approved),"
          " and an OTA-signing decision left in Draft; the single-flight-controller decision also addresses the"
          " accepted Pain Point and implements the GPS requirement through the generic link endpoint (a Pain Point ->"
          " Decision -> Requirement chain, readable as a link graph from any of the three), and the org has a"
          " restricted link type ('Is validated in simulation by', requirement -> action only)")
    print("  Options comparisons on Falcon-3: 6 (architecture elements with one ruled out, concluded with a Decision; products in"
          " progress with a value proposed by AI; Pain Points weighted in pairs with an inconsistent answer; a tender in moderation with"
          " three evaluators; a tablet comparison whose scores are sealed, for demo.admin to score; and an approved one), with two"
          " further architecture elements as options")


def seed_repo_records(ctx: SeedContext) -> None:
    """Creates the decisions of this product's own records and walks each to the state its attribution implies.

    Args:
        ctx: The run's shared values: `headers`, `project`, `fixture` and `owner_id`; sets `counts["decisions"]`.
    """
    headers, project_id, fixture, owner_id = ctx.headers, ctx.project["id"], ctx.fixture, ctx.owner_id
    types = list_decision_types(headers, project_id)
    for decision in fixture["decisions"]:
        record = create_decision(
            headers, project_id, title=decision["title"], decision_statement=decision["statement"],
            decision_type_id=types[decision["type"]]["id"], owner_id=owner_id, rationale=decision["rationale"],
            context=f"Recorded in docs/decisions.md under \"{decision['section']}\".",
        )
        attribution = decision["decided_by"]
        if attribution:
            tag_record(headers, project_id, "decision", record["id"], [f"Decided by {attribution}"])
        if attribution == "Agent":
            advance_decision_to_review(headers, project_id, record["id"])
        else:
            propose_and_approve_decision(headers, project_id, record["id"], approval_comment="Recorded in the decisions log.")
    ctx.counts["decisions"] = len(fixture["decisions"])


def seed_repo_prepare(ctx: SeedContext) -> None:
    """Switches the module on for the organisation before the project of this product's own records is created.

    Args:
        ctx: The run's shared values: `headers` and `org`.
    """
    enable_module(ctx.headers, ctx.org["id"], "decisions")

