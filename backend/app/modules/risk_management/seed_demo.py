"""
Module: modules.risk_management.seed_demo

Seeds the Risks, their treatments, links and decorations for the demonstration script (`scripts/seed_demo_data.py`).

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
    DATA_DIR,
    attach_picture,
    create_artefact_link,
    enable_module,
    place_record,
    reference_record,
    set_project_scoring_cell_ratings,
    tag_record,
    web,
)

BENCH_RIG_PICTURE = (DATA_DIR / "gust-rig.jpg", "bench-test-rig.jpg", "image/jpeg")


def list_effective_risk_types(headers: dict, project_id: str) -> dict[str, dict]:
    """Returns a project's effective Risk types, keyed by name."""
    r = web.get(f"{BASE}/projects/{project_id}/modules/risk_management/risk-types", headers=headers, timeout=30)
    r.raise_for_status()
    return {t["name"]: t for t in r.json()}


def get_risk_levels(headers: dict, project_id: str) -> dict[str, dict[str, str]]:
    """Returns the `risk` scoring scheme's level ids as axis key -> level name -> id."""
    r = web.get(f"{BASE}/projects/{project_id}/scoring-schemes/risk", headers=headers, timeout=30)
    r.raise_for_status()
    return {a["key"]: {lvl["name"]: lvl["id"] for lvl in a["levels"]} for a in r.json()["axes"]}


def create_risk(
    headers: dict, project_id: str, levels: dict[str, dict[str, str]], *, inherent: tuple[str, str] | None = None,
    residual: tuple[str, str] | None = None, **fields,
) -> dict:
    """Creates a project Risk (it starts Identified). `inherent`/`residual` are `(likelihood, consequence)` level names
    from the `risk` scoring scheme, turned into the matching level ids. `owner` is
    `{"type": "user" | "org_group" | "project_group", "id": ...}`."""
    for prefix, chosen in (("inherent", inherent), ("residual", residual)):
        if chosen is not None:
            fields[f"{prefix}_likelihood_level_id"] = levels["likelihood"][chosen[0]]
            fields[f"{prefix}_consequence_level_id"] = levels["consequence"][chosen[1]]
    r = web.post(f"{BASE}/projects/{project_id}/modules/risk_management/risks", json=fields, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def move_risk_through(headers: dict, project_id: str, risk_id: str, *statuses: str) -> dict:
    """Moves a Risk through the given lifecycle statuses in order and returns the last response."""
    out: dict = {}
    for status in statuses:
        r = web.post(
            f"{BASE}/projects/{project_id}/modules/risk_management/risks/{risk_id}/transition",
            json={"status": status}, headers=headers, timeout=30,
        )
        r.raise_for_status()
        out = r.json()
    return out


def seed_records(ctx: SeedContext) -> None:
    """Seeds the risk management module's own records in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    architecture_board = ctx.architecture_board
    demo_admin = ctx.demo_admin
    drone = ctx.drone
    flight_log_req = ctx.flight_log_req
    h_pm = ctx.h_pm
    org = ctx.org
    preflight_req = ctx.preflight_req
    return_to_home_req = ctx.return_to_home_req

    print("Seeding Risk Management — enabling the module, then a small Falcon-3 risk register."
          " Falcon-3 pins the Likelihood x Consequence cell Rare x Catastrophic to High (its score alone would only earn"
          " Medium): a catastrophe is never a minor risk, however unlikely...")
    enable_module(h_pm, org["id"], "risk_management")
    risk_types = list_effective_risk_types(h_pm, drone["id"])
    risk_levels = get_risk_levels(h_pm, drone["id"])
    # Falcon-3 is an airframe project: the organisation's "Environmental" Risk type is hidden here (Project admin ->
    # Risk types shows "Add organisation defaults (1)"); other projects still see it and no risk below uses it.
    r = web.delete(
        f"{BASE}/projects/{drone['id']}/modules/risk_management/risk-types/{risk_types['Environmental']['id']}",
        headers=h_pm, timeout=30,
    )
    r.raise_for_status()
    set_project_scoring_cell_ratings(h_pm, drone["id"], "risk", "lxc", [{
        "first_level_id": risk_levels["likelihood"]["Rare"], "second_level_id": risk_levels["consequence"]["Catastrophic"],
        "band_label": "High",
    }])
    risk_single_controller = create_risk(
        h_pm, drone["id"], risk_levels, risk_type_id=risk_types["Safety"]["id"],
        owner={"type": "org_group", "id": architecture_board.json()["id"]},  # a team owns the safety risk (users-and-groups parity)
        title="Flight controller fails in flight",
        statement="If the flight controller fails during a flight over people, the drone falls uncontrolled.",
        cause="Single flight controller board with no in-flight redundancy.", risk_event="Loss of flight control.",
        consequence="**Injury** to bystanders and loss of the airframe.", treatment_strategy="mitigate",
        acceptance_criteria="Accepted when both hold:\n\n- A dual-redundant architecture is certified.\n- No single fault leads to loss of control.",
        inherent=("Possible", "Catastrophic"), residual=("Unlikely", "Major"), review_date=(date.today() + timedelta(days=60)).isoformat(),
    )
    for picture in (BENCH_RIG_PICTURE, ARCHITECTURE_DIAGRAM):
        attach_picture(h_pm, drone["id"], f"modules/risk_management/risks/{risk_single_controller['id']}", picture)
    risk_modem = create_risk(
        h_pm, drone["id"], risk_levels, risk_type_id=risk_types["Supply chain"]["id"], owner={"type": "user", "id": demo_admin["user_id"]},
        title="Cellular modem supplier misses delivery",
        statement="If the single-sourced modem arrives late, integration testing slips and the certification date is at risk.",
        risk_event="Late delivery of the telemetry modem.", consequence="Integration slips by several weeks.",
        treatment_strategy="mitigate", inherent=("Likely", "Moderate"), residual=("Possible", "Minor"),
    )
    risk_regulator = create_risk(
        h_pm, drone["id"], risk_levels, risk_type_id=risk_types["Compliance"]["id"], owner={"type": "user", "id": demo_admin["user_id"]},
        title="Regulator withdraws BVLOS approval",
        statement="If the regulator withdraws beyond-visual-line-of-sight approval, populated-corridor contracts cannot be flown.",
        consequence="The core commercial route is lost.", inherent=("Rare", "Catastrophic"), residual=("Rare", "Catastrophic"),
        treatment_strategy="accept", acceptance_criteria="Approval conditions are tracked quarterly; contracts allow a re-route.",
    )
    # Spread the register across the lifecycle: one in treatment, one assessed, one formally accepted (the project
    # manager satisfies the Risk Acceptor role), and the unscored one left Identified.
    move_risk_through(h_pm, drone["id"], risk_single_controller["id"], "assessed", "treatment_planned", "treatment_in_progress")
    move_risk_through(h_pm, drone["id"], risk_modem["id"], "assessed")
    move_risk_through(h_pm, drone["id"], risk_regulator["id"], "assessed", "accepted")
    risk_unscored = create_risk(
        h_pm, drone["id"], risk_levels, risk_type_id=risk_types["Performance"]["id"], title="Gimbal vibration degrades imagery",
        statement="Rotor vibration may blur inspection imagery at the gimbal's maximum zoom.",
    )
    # Treatment links and their verdicts. A link alone only "proposes" a treatment; the project manager
    # (a Risk Manager) attests the pre-flight diagnostics are effective, leaves the return-to-home link proposed, and
    # the modem risk is treated by a dual-sourcing action that is linked but not yet assessed.
    risk_link_types = {lt["forward_name"]: lt for lt in web.get(f"{BASE}/orgs/{org['id']}/link-types", headers=h_pm, timeout=30).json()}
    risk_url = f"{BASE}/projects/{drone['id']}/modules/risk_management/risks"
    effective_link = create_artefact_link(
        h_pm, drone["id"], "risk", risk_single_controller["id"], link_type_id=risk_link_types["Mitigates"]["id"],
        other_type="requirement", other_id=preflight_req["id"], direction="incoming",
    )
    web.put(
        f"{risk_url}/{risk_single_controller['id']}/treatments/{effective_link['id']}",
        json={"status": "effective", "rationale": "Diagnostics detect a degraded controller on the ground, before launch."},
        headers=h_pm, timeout=30,
    ).raise_for_status()
    create_artefact_link(
        h_pm, drone["id"], "risk", risk_single_controller["id"], link_type_id=risk_link_types["Mitigates"]["id"],
        other_type="requirement", other_id=return_to_home_req["id"], direction="incoming",
    )
    modem_action_types = web.get(f"{BASE}/projects/{drone['id']}/action-types", headers=h_pm, timeout=30).json()
    # A standalone action: every Falcon-3 requirement is approved by now, so none accepts a direct attachment.
    modem_action_response = web.post(
        f"{BASE}/projects/{drone['id']}/actions",
        json={
            "title": "Qualify a second cellular modem supplier",
            "description": "Dual-source the telemetry modem so one late delivery cannot stall integration.",
            "action_type_id": modem_action_types[0]["id"],
        },
        headers=h_pm, timeout=30,
    )
    modem_action_response.raise_for_status()
    modem_action = modem_action_response.json()
    create_artefact_link(
        h_pm, drone["id"], "risk", risk_modem["id"], link_type_id=risk_link_types["Treated by"]["id"],
        other_type="requirement_action", other_id=modem_action["id"],
    )
    create_artefact_link(
        h_pm, drone["id"], "risk", risk_single_controller["id"], link_type_id=risk_link_types["Impacts"]["id"],
        other_type="requirement", other_id=flight_log_req["id"],
    )
    # The single-controller risk has been reviewed (its next review is a month out); the modem risk's
    # scheduled review date has passed, so it shows as overdue and the review-due sweep has something to notify about.
    web.post(
        f"{risk_url}/{risk_single_controller['id']}/reviews",
        json={
            "outcome": "confirmed", "notes": "Diagnostics still cover the failure mode; the residual rating stands.",
            "next_review_date": (date.today() + timedelta(days=30)).isoformat(),
        },
        headers=h_pm, timeout=30,
    ).raise_for_status()
    web.put(
        f"{risk_url}/{risk_modem['id']}", json={"review_date": (date.today() - timedelta(days=5)).isoformat()},
        headers=h_pm, timeout=30,
    ).raise_for_status()
    print(f"  Risks: {risk_single_controller['unique_code']} {risk_single_controller['title']!r}"
          f" (inherent {risk_single_controller['inherent_rating']['label']}, residual {risk_single_controller['residual_rating']['label']}),"
          f" {risk_regulator['unique_code']} {risk_regulator['title']!r} (inherent {risk_regulator['inherent_rating']['label']}"
          f" from its pinned cell), plus {risk_unscored['unique_code']} captured with no assessment yet and a modem supply-chain risk")

    ctx.risk_link_types = risk_link_types
    ctx.risk_single_controller = risk_single_controller


def seed_links(ctx: SeedContext) -> None:
    """Seeds the risk management module's links to records of other modules in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    drone = ctx.drone
    gps_req = ctx.gps_req
    h_pm = ctx.h_pm
    return_to_home_req = ctx.return_to_home_req
    risk_link_types = ctx.risk_link_types
    risk_single_controller = ctx.risk_single_controller

    for requirement in (return_to_home_req, gps_req):
        create_artefact_link(
            h_pm, drone["id"], "risk", risk_single_controller["id"], link_type_id=risk_link_types["Impacts"]["id"],
            other_type="requirement", other_id=requirement["id"],
        )


def seed_decorations(ctx: SeedContext) -> None:
    """Seeds the risk management module's tags, external references and component placements in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    drone = ctx.drone
    drone_categories = ctx.drone_categories
    drone_components = ctx.drone_components
    external_systems = ctx.external_systems
    h_pm = ctx.h_pm
    risk_single_controller = ctx.risk_single_controller

    tag_record(h_pm, drone["id"], "risk", risk_single_controller["id"], ["Safety-critical"])
    reference_record(h_pm, drone["id"], "risk", risk_single_controller["id"], external_systems["Jira"], "FAL-350")
    place_record(h_pm, drone["id"], "risk", risk_single_controller["id"], [
        (drone_components["AV"], drone_categories["AV"]["SAF"]),
    ])


def seed_summary(ctx: SeedContext) -> None:
    """Seeds the risk management module's summary lines in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    print("  Risk Management (enabled org-wide): 4 Risks on Falcon-3 (RSK-001 flight controller failure — High inherent,"
          " Medium residual; a supply-chain risk; the regulator risk, whose Rare x Catastrophic cell is pinned to High; and one"
          " Identified risk with no assessment), with the Likelihood x Consequence matrix and 12 default Risk types")


def seed_repo_records(ctx: SeedContext) -> None:
    """Creates a risk for each open known gap of this product's own records.

    Args:
        ctx: The run's shared values: `headers`, `project`, `fixture`, `owner_id` and `include_gaps`; sets `counts["risks"]`.
    """
    headers, project_id, fixture, owner_id = ctx.headers, ctx.project["id"], ctx.fixture, ctx.owner_id
    risks = 0
    if ctx.include_gaps:
        risk_types = list_effective_risk_types(headers, project_id)
        levels = get_risk_levels(headers, project_id)
        for gap in fixture["gaps"]:
            create_risk(
                headers, project_id, levels, risk_type_id=risk_types[gap["type"]]["id"],
                owner={"type": "user", "id": owner_id}, title=gap["title"], statement=gap["statement"],
                risk_event=f"Known gap in docs/soc2/policies/{gap['policy']}.md",
            )
            risks += 1
    ctx.counts["risks"] = risks


def seed_repo_prepare(ctx: SeedContext) -> None:
    """Switches the module on for the organisation before the project of this product's own records is created.

    Args:
        ctx: The run's shared values: `headers` and `org`.
    """
    enable_module(ctx.headers, ctx.org["id"], "risk_management")

