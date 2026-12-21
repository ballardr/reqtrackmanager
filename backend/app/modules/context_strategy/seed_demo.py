"""
Module: modules.context_strategy.seed_demo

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
    accept_pain_point,
    create_artefact_link,
    create_pain_point,
    create_project_pain_point_relationship,
    enable_module,
    get_pain_point_levels,
    place_record,
    reference_record,
    score_entry,
    set_pain_point_scores,
    set_review_date,
    tag_record,
    triage_pain_point,
    web,
)


def create_org_strategy(headers: dict, org_id: str, **fields) -> dict:
    r = web.post(f"{BASE}/orgs/{org_id}/modules/context_strategy/strategies", json=fields, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def create_project_strategy(headers: dict, project_id: str, **fields) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/strategies", json=fields, headers=headers, timeout=30
    )
    r.raise_for_status()
    return r.json()


def propose_and_approve_org_strategy(headers: dict, org_id: str, strategy_id: str, *, approval_comment: str = "") -> dict:
    """Walks an org-scoped Strategy through `Draft -> Proposed -> Under
    Review -> Approved -> Active` in one call, for a demo Strategy meant to
    already read as settled and in force."""
    base = f"{BASE}/orgs/{org_id}/modules/context_strategy/strategies/{strategy_id}"
    web.post(f"{base}/propose", headers=headers, timeout=30).raise_for_status()
    web.post(f"{base}/submit-for-review", headers=headers, timeout=30).raise_for_status()
    web.post(f"{base}/approve", json={"comment": approval_comment}, headers=headers, timeout=30).raise_for_status()
    r = web.post(f"{base}/activate", json={}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def propose_and_approve_project_strategy(
    headers: dict, project_id: str, strategy_id: str, *, approval_comment: str = ""
) -> dict:
    """Project-scoped sibling of `propose_and_approve_org_strategy`."""
    base = f"{BASE}/projects/{project_id}/modules/context_strategy/strategies/{strategy_id}"
    web.post(f"{base}/propose", headers=headers, timeout=30).raise_for_status()
    web.post(f"{base}/submit-for-review", headers=headers, timeout=30).raise_for_status()
    web.post(f"{base}/approve", json={"comment": approval_comment}, headers=headers, timeout=30).raise_for_status()
    r = web.post(f"{base}/activate", json={}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def _future_state_type_id(headers: dict, base: str) -> str:
    """The id of the "Future state" Strategy type in the list at `base` (an organisation's or a project's)."""
    r = web.get(f"{base}/strategy-types", headers=headers, timeout=30)
    r.raise_for_status()
    return next(t["id"] for t in r.json() if t["name"] == "Future state")


def create_org_future_state(headers: dict, org_id: str, **fields) -> dict:
    """Creates an organisation Strategy of the type "Future state"."""
    base = f"{BASE}/orgs/{org_id}/modules/context_strategy"
    r = web.post(
        f"{base}/strategies", json={**fields, "strategy_type_id": _future_state_type_id(headers, base)},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_project_future_state(headers: dict, project_id: str, **fields) -> dict:
    """Creates a project Strategy of the type "Future state"."""
    base = f"{BASE}/projects/{project_id}/modules/context_strategy"
    r = web.post(
        f"{base}/strategies", json={**fields, "strategy_type_id": _future_state_type_id(headers, base)},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def propose_and_approve_org_future_state(
    headers: dict, org_id: str, future_state_id: str, *, approval_comment: str = ""
) -> dict:
    """Walks an org-scoped Future State through `Draft -> Proposed -> Under
    Review -> Approved -> Active` in one call — sibling of `propose_and_
    approve_org_strategy`."""
    base = f"{BASE}/orgs/{org_id}/modules/context_strategy/strategies/{future_state_id}"
    web.post(f"{base}/propose", headers=headers, timeout=30).raise_for_status()
    web.post(f"{base}/submit-for-review", headers=headers, timeout=30).raise_for_status()
    web.post(f"{base}/approve", json={"comment": approval_comment}, headers=headers, timeout=30).raise_for_status()
    r = web.post(f"{base}/activate", json={}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def propose_and_approve_project_future_state(
    headers: dict, project_id: str, future_state_id: str, *, approval_comment: str = ""
) -> dict:
    """Project-scoped sibling of `propose_and_approve_org_future_state`."""
    base = f"{BASE}/projects/{project_id}/modules/context_strategy/strategies/{future_state_id}"
    web.post(f"{base}/propose", headers=headers, timeout=30).raise_for_status()
    web.post(f"{base}/submit-for-review", headers=headers, timeout=30).raise_for_status()
    web.post(f"{base}/approve", json={"comment": approval_comment}, headers=headers, timeout=30).raise_for_status()
    r = web.post(f"{base}/activate", json={}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def list_effective_pain_point_types(headers: dict, project_id: str) -> dict[str, dict]:
    """Returns this project's effective Pain Point type list
    keyed by name — mirrors `list_decision_types`'s identical shape."""
    r = web.get(f"{BASE}/projects/{project_id}/modules/context_strategy/pain-point-types", headers=headers, timeout=30)
    r.raise_for_status()
    return {t["name"]: t for t in r.json()}


# What belongs under each default Pain Point type; shown under the Type picker on a new Pain Point.
PAIN_POINT_TYPE_DEFINITIONS: dict[str, str] = {
    "Market": "A problem in how the product competes or sells: pricing, positioning, the competitors' offer, buyers' expectations.",
    "User": "A problem for the people who use the product directly: tasks that are slow, confusing or error-prone.",
    "Operator": "A problem for the people who run, deploy or maintain the product: setup, monitoring, support, upgrades.",
}


def hide_pain_point_types(headers: dict, project_id: str, names: list[str]) -> None:
    """Hides the organisation's default Pain point types of these names in one project."""
    effective = list_effective_pain_point_types(headers, project_id)
    for name in names:
        r = web.delete(
            f"{BASE}/projects/{project_id}/modules/context_strategy/pain-point-types/{effective[name]['id']}", headers=headers, timeout=30,
        )
        r.raise_for_status()


def add_pain_point_types(headers: dict, project_id: str, definitions: dict[str, str]) -> None:
    """Adds project-only Pain point types, each with its definition (the text shown under the Type picker)."""
    for name, definition in definitions.items():
        r = web.post(
            f"{BASE}/projects/{project_id}/modules/context_strategy/pain-point-types",
            json={"name": name, "definition": definition}, headers=headers, timeout=30,
        )
        r.raise_for_status()


def set_pain_point_type_definitions(headers: dict, org_id: str, types_by_name: dict[str, dict], definitions: dict[str, str]) -> None:
    """Writes the organisation-level definition of each named default Pain Point type. `types_by_name` is a project's
    effective list; an organisation type with no override has the organisation type's own id."""
    for name, definition in definitions.items():
        r = web.patch(
            f"{BASE}/orgs/{org_id}/modules/context_strategy/pain-point-types/{types_by_name[name]['id']}",
            json={"definition": definition}, headers=headers, timeout=30,
        )
        r.raise_for_status()


def set_record_code_prefix(headers: dict, project_id: str, artefact_type: str, prefix: str) -> None:
    """Gives one project its own record code prefix for a type (`PAIN-001` where the built-in is `PP-001`);
    it applies to records created afterwards, so call it before creating them."""
    r = web.put(
        f"{BASE}/projects/{project_id}/code-prefixes/{artefact_type}", json={"prefix": prefix}, headers=headers, timeout=30
    )
    r.raise_for_status()


def require_lifecycle_states(headers: dict, org_id: str, artefact_type: str, states: list[str]) -> None:
    """Makes the organisation require these optional states of a record type in every project."""
    r = web.put(
        f"{BASE}/orgs/{org_id}/lifecycles/{artefact_type}", json={"required_states": states}, headers=headers, timeout=30
    )
    r.raise_for_status()


def exempt_project_from_lifecycle(headers: dict, org_id: str, artefact_type: str, project_id: str) -> None:
    """Exempts one project from the organisation's required states of a record type."""
    r = web.post(
        f"{BASE}/orgs/{org_id}/lifecycles/{artefact_type}/exemptions",
        json={"project_id": project_id, "include_children": False}, headers=headers, timeout=30,
    )
    r.raise_for_status()


def turn_off_lifecycle_states(headers: dict, project_id: str, artefact_type: str, states: list[str]) -> None:
    """Turns optional states of a record type off for one project (a record then moves past them)."""
    r = web.put(
        f"{BASE}/projects/{project_id}/lifecycles/{artefact_type}", json={"disabled_states": states}, headers=headers,
        timeout=30,
    )
    r.raise_for_status()


def allow_skipping_steps(headers: dict, project_id: str) -> None:
    """Lets a person move one record of the project past steps of its lifecycle, with a reason."""
    r = web.put(f"{BASE}/projects/{project_id}/lifecycles/skip", json={"allowed": True}, headers=headers, timeout=30)
    r.raise_for_status()


def assign_owner(headers: dict, project_id: str, path: str, record: dict, fields: tuple[str, ...], owner: dict) -> dict:
    """Sets the owner of a Pain Point (`pain-points`) or Open Question (`open-questions`): both are full-replace
    edits, so the record's own `fields` are sent back with the `owner` principal (`{"type", "id"}`)."""
    r = web.put(
        f"{BASE}/projects/{project_id}/modules/context_strategy/{path}/{record['id']}",
        json={**{f: record[f] for f in fields}, "owner": owner}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def address_pain_point(headers: dict, project_id: str, pain_point_id: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/pain-points/{pain_point_id}/address",
        json={}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def reject_pain_point(headers: dict, project_id: str, pain_point_id: str, *, comment: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/pain-points/{pain_point_id}/reject",
        json={"comment": comment}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def mark_pain_point_duplicate(headers: dict, project_id: str, pain_point_id: str, *, comment: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/pain-points/{pain_point_id}/mark-duplicate",
        json={"comment": comment}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def set_project_scoring_default_model(headers: dict, project_id: str, scheme: str, model: str) -> dict:
    """Overrides a project's default scoring model (generic scoring-matrix
    core)."""
    r = web.put(
        f"{BASE}/projects/{project_id}/scoring-schemes/{scheme}/default-model", json={"model": model},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_org_guiding_principle(headers: dict, org_id: str, **fields) -> dict:
    r = web.post(
        f"{BASE}/orgs/{org_id}/modules/context_strategy/guiding-principles", json=fields, headers=headers, timeout=30
    )
    r.raise_for_status()
    return r.json()


def create_project_guiding_principle(headers: dict, project_id: str, **fields) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/guiding-principles", json=fields, headers=headers,
        timeout=30,
    )
    r.raise_for_status()
    return r.json()


def propose_and_approve_org_guiding_principle(
    headers: dict, org_id: str, guiding_principle_id: str, *, approval_comment: str = ""
) -> dict:
    """Walks an org-scoped Guiding Principle through `Draft -> Proposed ->
    Approved -> Active` in one call — sibling of `propose_and_approve_org_
    strategy`, minus the `submit-for-review` step (Guiding Principle's
    lifecycle has no `Under Review` state — see `enums.
    GuidingPrincipleStatus`'s own docstring)."""
    base = f"{BASE}/orgs/{org_id}/modules/context_strategy/guiding-principles/{guiding_principle_id}"
    web.post(f"{base}/propose", headers=headers, timeout=30).raise_for_status()
    web.post(f"{base}/approve", json={"comment": approval_comment}, headers=headers, timeout=30).raise_for_status()
    r = web.post(f"{base}/activate", json={}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def propose_and_approve_project_guiding_principle(
    headers: dict, project_id: str, guiding_principle_id: str, *, approval_comment: str = ""
) -> dict:
    """Project-scoped sibling of `propose_and_approve_org_guiding_principle`."""
    base = f"{BASE}/projects/{project_id}/modules/context_strategy/guiding-principles/{guiding_principle_id}"
    web.post(f"{base}/propose", headers=headers, timeout=30).raise_for_status()
    web.post(f"{base}/approve", json={"comment": approval_comment}, headers=headers, timeout=30).raise_for_status()
    r = web.post(f"{base}/activate", json={}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def create_open_question(headers: dict, project_id: str, **fields) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/open-questions", json=fields, headers=headers,
        timeout=30,
    )
    r.raise_for_status()
    return r.json()


def investigate_open_question(headers: dict, project_id: str, open_question_id: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/open-questions/{open_question_id}/investigate",
        json={}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def mark_open_question_ready_for_decision(headers: dict, project_id: str, open_question_id: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/open-questions/{open_question_id}"
        "/mark-ready-for-decision",
        json={}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def cancel_open_question(headers: dict, project_id: str, open_question_id: str, *, comment: str) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/open-questions/{open_question_id}/cancel",
        json={"comment": comment}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_org_strategy_relationship(headers: dict, org_id: str, strategy_id: str, *, kind: str, target_id: str) -> dict:
    r = web.post(
        f"{BASE}/orgs/{org_id}/modules/context_strategy/strategies/{strategy_id}/relationships",
        json={"kind": kind, "target_id": target_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_project_strategy_relationship(
    headers: dict, project_id: str, strategy_id: str, *, kind: str, target_id: str
) -> dict:
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/strategies/{strategy_id}/relationships",
        json={"kind": kind, "target_id": target_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def create_org_guiding_principle_relationship(
    headers: dict, org_id: str, guiding_principle_id: str, *, kind: str, target_id: str
) -> dict:
    r = web.post(
        f"{BASE}/orgs/{org_id}/modules/context_strategy/guiding-principles/{guiding_principle_id}/relationships",
        json={"kind": kind, "target_id": target_id}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def seed_records(ctx: SeedContext) -> None:
    """Seeds the context strategy module's own records in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    architecture_board = ctx.architecture_board
    demo_engineer = ctx.demo_engineer
    drone = ctx.drone
    h_pm = ctx.h_pm
    org = ctx.org
    remote_id_req = ctx.remote_id_req

    print("Seeding Context & Strategy — enabling the module, then an org Strategy and a project Strategy...")
    # default_enabled=False — an org must opt in explicitly, same as Decision Management above.
    enable_module(h_pm, org["id"], "context_strategy")
    org_strategy = create_org_strategy(
        h_pm, org["id"], title="Lead the market in autonomous aerial inspection",
        objective="Become the preferred aerial-inspection platform for critical infrastructure operators.",
        current_state="A capable but early-stage entrant with:\n\n- two live product lines\n- a small install base",
        desired_future_state="The default choice for utility/infrastructure operators evaluating autonomous"
        " inspection within three years.",
        rationale="Infrastructure operators are moving from manual to autonomous inspection faster than"
        " expected; being the default choice compounds through data/training-set advantages over time.",
        expected_outcomes="Majority market share among utility-scale inspection contracts within three years.",
        constraints="Regulatory approval timelines for BVLOS operations vary significantly by jurisdiction.",
        measures_of_success="Contracted inspection routes under management; win rate on competitive RFPs.",
        priority="high", time_horizon="long_term",
    )
    propose_and_approve_org_strategy(
        h_pm, org["id"], org_strategy["id"],
        approval_comment="Approved at the organisation's strategy review; supersedes no prior strategy.",
    )
    set_review_date(
        h_pm, f"orgs/{org['id']}", "strategy", org_strategy["id"], (date.today() + timedelta(days=180)).isoformat(),
    )
    drone_strategy = create_project_strategy(
        h_pm, drone["id"], title="Falcon-3: win the populated-corridor inspection contract",
        objective="Deliver a dual-redundant inspection platform certified for flight over populated"
        " infrastructure corridors.",
        current_state="Single-controller platform flying test routes over unpopulated terrain only.",
        desired_future_state="Dual-redundant platform certified and contracted for populated-corridor routes.",
        rationale="Directly implements the organisation's Strategy above — populated-corridor contracts are"
        " the largest near-term source of the market share that Strategy targets.",
        expected_outcomes="Signed populated-corridor inspection contract within the next fiscal year.",
        constraints="Airframe payload budget limits redundancy to dual, not triple, modular redundancy.",
        measures_of_success="Certification sign-off date; contract value signed.",
        priority="high", time_horizon="medium_term",
    )
    propose_and_approve_project_strategy(
        h_pm, drone["id"], drone_strategy["id"],
        approval_comment="Approved — directly traces to the dual-redundant flight controller Decision above.",
    )
    print("Seeding Future State — an org and a project Strategy of the type Future state, each linked"
          " to the Strategy it elaborates via a real 'Defines' relationship...")
    org_future_state = create_org_future_state(
        h_pm, org["id"], title="Default choice for utility-scale autonomous inspection",
        current_state="A capable but early-stage entrant with two live product lines and a small install base.",
        desired_state="The default choice for utility/infrastructure operators evaluating autonomous inspection,"
        " with the majority of contracted inspection routes under management across the sector.",
        target_date="2029-06-30",
        outcomes="Majority market share among utility-scale inspection contracts; the organisation's autonomous"
        " inspection data/training-set advantage compounds faster than any single competitor can close it.",
        success_measures="Contracted inspection routes under management; win rate on competitive RFPs; unaided"
        " brand recall among utility-scale procurement teams.",
        constraints="Regulatory approval timelines for BVLOS operations vary significantly by jurisdiction and"
        " cannot be accelerated unilaterally.",
        assumptions="Utility/infrastructure operators continue migrating from manual to autonomous inspection at"
        " roughly the current pace, rather than stalling on regulatory uncertainty.",
    )
    propose_and_approve_org_future_state(
        h_pm, org["id"], org_future_state["id"],
        approval_comment="Approved at the organisation's strategy review, alongside the Strategy it elaborates.",
    )
    drone_future_state = create_project_future_state(
        h_pm, drone["id"], title="Falcon-3 certified and contracted for populated-corridor routes",
        current_state="Single-controller platform flying test routes over unpopulated terrain only.",
        desired_state="Dual-redundant Falcon-3 platform certified for flight over populated infrastructure"
        " corridors, with a signed populated-corridor inspection contract in place.",
        target_date="2027-09-30",
        outcomes="Signed populated-corridor inspection contract; certification sign-off enabling further"
        " populated-corridor contracts without re-certifying the airframe.",
        success_measures="Certification sign-off date; contract value signed; number of populated-corridor routes"
        " flown without incident in the first two quarters post-certification.",
        constraints="Airframe payload budget limits redundancy to dual, not triple, modular redundancy.",
        assumptions="The dual-redundant flight controller Decision above is not itself superseded again before"
        " certification testing completes.",
    )
    propose_and_approve_project_future_state(
        h_pm, drone["id"], drone_future_state["id"],
        approval_comment="Approved — this is the future state the dual-redundant flight controller Decision and"
        " the Falcon-3 Strategy above are both driving toward.",
    )
    # A Draft Future State whose target date has already passed and which names no success measures, so the
    # roadmap report (R5) demonstrates both of its gap lists.
    create_project_future_state(
        h_pm, drone["id"], title="Falcon-3 type-certified in the home market",
        current_state="Certification test campaign planned but not yet scheduled with the regulator.",
        desired_state="Falcon-3 holds a home-market type certificate covering the single-controller airframe.",
        target_date=(date.today() - timedelta(days=45)).isoformat(),
    )
    create_org_strategy_relationship(
        h_pm, org["id"], org_strategy["id"], kind="defines_future_state", target_id=org_future_state["id"],
    )
    create_project_strategy_relationship(
        h_pm, drone["id"], drone_strategy["id"], kind="defines_future_state", target_id=drone_future_state["id"],
    )
    create_project_strategy_relationship(
        h_pm, drone["id"], drone_strategy["id"], kind="drives_requirement", target_id=remote_id_req["id"],
    )
    print("Seeding Pain Points — one per branch outcome (Accepted->Addressed, Rejected,"
          " Duplicate) on the Falcon-3 project, using the org's default Market/User/Operator types...")
    # `default_enabled` sub-components need no enable-subcomponent call beyond the `enable_module` call above.
    # This project names its Pain Points its own way (PAIN-001), to show a project's record code prefix.
    set_record_code_prefix(h_pm, drone["id"], "pain_point", "PAIN")
    drone_pain_point_types = list_effective_pain_point_types(h_pm, drone["id"])
    set_pain_point_type_definitions(h_pm, org["id"], drone_pain_point_types, PAIN_POINT_TYPE_DEFINITIONS)
    drone_pain_point_types = list_effective_pain_point_types(h_pm, drone["id"])
    pp_accepted = create_pain_point(
        h_pm, drone["id"], pain_point_type_id=drone_pain_point_types["Operator"]["id"],
        title="Field inspectors re-key paper reports days after each flight",
        description="Inspection reports are recorded on paper in the field, then manually re-keyed into the"
        " reporting system by an office administrator, often 2-3 days after the flight itself.",
        source="Ops incident report — Q3 field review", impact="SLA-breach risk on every populated-corridor"
        " contract; re-keying also introduces transcription errors into the compliance record.",
        evidence="14 SLA-breach support tickets in the last quarter, all citing report delay as root cause.",
        priority="high", date_identified="2026-08-15",
    )
    # A team can own a Pain Point (users-and-groups parity): a project group, since a Pain Point is project-scoped.
    field_ops = web.post(f"{BASE}/projects/{drone['id']}/groups", json={"name": "Field Operations Squad"}, headers=h_pm, timeout=30)
    field_ops.raise_for_status()
    web.post(
        f"{BASE}/projects/{drone['id']}/groups/{field_ops.json()['id']}/members",
        json={"user_id": demo_engineer["user_id"]}, headers=h_pm, timeout=30,
    ).raise_for_status()
    assign_owner(
        h_pm, drone["id"], "pain-points", pp_accepted,
        ("pain_point_type_id", "title", "description", "source", "impact", "evidence", "priority", "date_identified", "is_intentional"),
        {"type": "project_group", "id": field_ops.json()["id"]},
    )
    triage_pain_point(h_pm, drone["id"], pp_accepted["id"])
    accept_pain_point(h_pm, drone["id"], pp_accepted["id"])
    address_pain_point(h_pm, drone["id"], pp_accepted["id"])
    print(f"  Accepted -> Addressed: {pp_accepted['title']!r}")
    pp_rejected = create_pain_point(
        h_pm, drone["id"], pain_point_type_id=drone_pain_point_types["Market"]["id"],
        title="Competitor offers a lower-cost single-controller platform for unpopulated-corridor routes",
        description="A competitor's cheaper, single-controller platform has started winning unpopulated-corridor"
        " inspection contracts on price alone.",
        source="Customer interview — lost-deal debrief", impact="Some unpopulated-corridor deals lost on price.",
        evidence="Two lost-deal debriefs citing price as the deciding factor.",
        priority="low", date_identified="2026-07-20",
    )
    triage_pain_point(h_pm, drone["id"], pp_rejected["id"])
    reject_pain_point(
        h_pm, drone["id"], pp_rejected["id"],
        comment="Out of scope — Falcon-3's own strategy explicitly targets populated-corridor contracts, where"
        " dual-redundancy is a certification requirement competitors can't easily match on price alone.",
    )
    create_project_pain_point_relationship(
        h_pm, drone["id"], pp_rejected["id"], kind="drives_strategy", target_id=drone_strategy["id"],
    )
    print(f"  Rejected: {pp_rejected['title']!r} (real 'Drives' relationship to the Falcon-3 Strategy, not just the"
          " rejection comment's own prose)")
    pp_duplicate = create_pain_point(
        h_pm, drone["id"], pain_point_type_id=drone_pain_point_types["Operator"]["id"],
        title="Field reports are delayed reaching the compliance record",
        description="Same underlying delay as the paper re-keying Pain Point above, reported separately by a"
        " different operator team before the two reports were compared.",
        source="Support ticket #492", impact="Duplicate of the accepted paper-re-keying Pain Point above.",
        evidence="Support ticket #492.", priority="medium", date_identified="2026-08-18",
    )
    triage_pain_point(h_pm, drone["id"], pp_duplicate["id"])
    create_project_pain_point_relationship(
        h_pm, drone["id"], pp_duplicate["id"], kind="duplicate_of", target_id=pp_accepted["id"],
    )
    mark_pain_point_duplicate(
        h_pm, drone["id"], pp_duplicate["id"],
        comment=f"Duplicate of {pp_accepted['title']!r} (id {pp_accepted['id']}) — same root cause, reported"
        " independently by a different operator team.",
    )
    print(f"  Duplicate: {pp_duplicate['title']!r} (real 'Duplicate of' relationship to the canonical Pain Point,"
          " not just the mandatory comment's own prose)")
    print("Seeding Pain point scoring config — org keeps the seeded Severity/Frequency/"
          "Confidence levels and module-default model; Falcon-3 overrides its default model to S×F...")
    set_project_scoring_default_model(h_pm, drone["id"], "pain_point", "sxf")
    print("Seeding Guiding Principles — an org Guiding Principle and a project Guiding"
          " Principle, both walked to Active and linked to the Strategy they support...")
    # `default_enabled` sub-components mean no
    # separate enable-subcomponent call is needed beyond the whole-module
    # `enable_module` call already made above for Strategy/Future State/Pain Point.
    org_guiding_principle = create_org_guiding_principle(
        h_pm, org["id"], name="Operate safely under degraded connectivity",
        principle_statement="Every product must keep operating safely, with a clear degraded-mode indicator to"
        " the operator, when connectivity back to fleet/cloud services is lost.",
        rationale="Utility/infrastructure inspection sites the organisation's Strategy above targets frequently"
        " have unreliable or absent network coverage; a platform that fails unsafely offline cannot win"
        " populated-corridor contracts regardless of its certification status.",
        priority="high", owner={"type": "org_group", "id": architecture_board.json()["id"]},
    )
    propose_and_approve_org_guiding_principle(
        h_pm, org["id"], org_guiding_principle["id"],
        approval_comment="Approved at the organisation's strategy review, alongside the Strategy/Future State"
        " it constrains.",
    )
    create_org_guiding_principle_relationship(
        h_pm, org["id"], org_guiding_principle["id"], kind="supports_strategy", target_id=org_strategy["id"],
    )
    drone_guiding_principle = create_project_guiding_principle(
        h_pm, drone["id"], name="Field reports are captured once, at the point of inspection",
        principle_statement="Inspection findings must be captured directly in the system of record at the point"
        " of inspection — never on an intermediate paper form re-keyed later.",
        rationale="Directly addresses the accepted 'field inspectors re-key paper reports' Pain Point above —"
        " re-keying is both an SLA-breach risk and a transcription-error risk in the compliance record, so this"
        " principle exists to stop new features from reintroducing the same failure mode.",
        priority="high", owner={"type": "user", "id": demo_engineer["user_id"]},
    )
    propose_and_approve_project_guiding_principle(
        h_pm, drone["id"], drone_guiding_principle["id"],
        approval_comment="Approved — directly checked against the accepted paper-re-keying Pain Point above.",
    )
    print("Seeding Open Questions — one walked partway through investigation, one withdrawn"
          " (no ArtefactLink relationship to a Decision yet, and no 'Create Decision"
          " from Open Question' workflow yet)...")
    oq_battery_vendor = create_open_question(
        h_pm, drone["id"], question="Should the Falcon-3 drone fleet standardise on a single battery vendor?",
        context="Falcon-3 currently qualifies battery packs from two vendors. A single-vendor policy would"
        " simplify spares logistics and field-technician training, directly supporting the 'field reports"
        " captured once' Guiding Principle above by reducing the number of distinct part numbers inspectors"
        " must record — but it increases exposure to a single supply-chain disruption.",
        evidence="Procurement flagged a 6-week lead-time gap for the secondary vendor last quarter; the"
        " primary vendor has never missed a delivery window in 18 months.",
        priority="high", due_date=(date.today() + timedelta(days=21)).isoformat(),
    )
    assign_owner(
        h_pm, drone["id"], "open-questions", oq_battery_vendor,
        ("question", "context", "evidence", "priority", "due_date"),
        {"type": "org_group", "id": architecture_board.json()["id"]},
    )
    investigate_open_question(h_pm, drone["id"], oq_battery_vendor["id"])
    mark_open_question_ready_for_decision(h_pm, drone["id"], oq_battery_vendor["id"])
    print(f"  Ready for decision: {oq_battery_vendor['question']!r} (awaiting a Decision to resolve it)")
    oq_offline_ui = create_open_question(
        h_pm, drone["id"], question="Should the degraded-connectivity indicator (per the org Guiding Principle"
        " above) be a persistent banner or a modal interrupt?",
        context="Raised during UI design review; the org's 'Operate safely under degraded connectivity'"
        " Guiding Principle requires a clear indicator, but not a specific presentation.",
        evidence="", priority="medium",
    )
    investigate_open_question(h_pm, drone["id"], oq_offline_ui["id"])
    cancel_open_question(
        h_pm, drone["id"], oq_offline_ui["id"],
        comment="Cancelled — already settled as part of the platform-wide UX style guide's alert-tier"
        " patterns; no separate decision needed for this product.",
    )
    print(f"  Cancelled: {oq_offline_ui['question']!r}")
    # Still open, past its due date and unowned, so the register report (R4) demonstrates its Overdue and
    # Unowned gap lists.
    create_open_question(
        h_pm, drone["id"], question="Which destination markets require Remote ID broadcast at launch?",
        context="Sales has quoted two markets that have not yet confirmed their Remote ID rules.",
        evidence="", priority="medium", due_date=(date.today() - timedelta(days=12)).isoformat(),
    )
    print("  Open and overdue: 'Which destination markets require Remote ID broadcast at launch?'")

    ctx.drone_pain_point_types = drone_pain_point_types
    ctx.pp_accepted = pp_accepted


def seed_links(ctx: SeedContext) -> None:
    """Seeds the context strategy module's links to records of other modules in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    chain_link_types = ctx.chain_link_types
    drone = ctx.drone
    flight_log_req = ctx.flight_log_req
    h_pm = ctx.h_pm
    pp_accepted = ctx.pp_accepted
    pp_scored = ctx.pp_scored
    video_req = ctx.video_req

    for pain_point, requirement in ((pp_scored, flight_log_req), (pp_scored, video_req), (pp_accepted, flight_log_req)):
        create_artefact_link(
            h_pm, drone["id"], "pain_point", pain_point["id"], link_type_id=chain_link_types["Motivates"]["id"],
            other_type="requirement", other_id=requirement["id"],
        )


def seed_template_projects(ctx: SeedContext) -> None:
    """Seeds the context strategy module's settings on the template projects in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    h_pm = ctx.h_pm
    product_design = ctx.product_design
    project_management = ctx.project_management

    hide_pain_point_types(h_pm, product_design["id"], ["Market", "Operator"])
    add_pain_point_types(h_pm, product_design["id"], {
        "Usability": "A task is slow, confusing or error-prone for the people who use the product.",
        "Accessibility": "A person cannot use the product because of a disability, a device or a setting.",
    })
    # Pain Points on this template are ranked by Cost of Delay divided by job size (WSJF) instead of the platform default.
    set_project_scoring_default_model(h_pm, product_design["id"], "pain_point", "wsjf")
    hide_pain_point_types(h_pm, project_management["id"], ["Market", "User", "Operator"])
    add_pain_point_types(h_pm, project_management["id"], {
        "Schedule": "Work is late, or its dates cannot be trusted.",
        "Budget": "Spending is above plan, or the cost of the work is not known.",
        "Resourcing": "The people or suppliers the work needs are not available.",
    })


def seed_template_children(ctx: SeedContext) -> None:
    """Seeds the context strategy module's settings on the project created from a template in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    h_pm = ctx.h_pm
    operator_app = ctx.operator_app
    org = ctx.org

    # The organisation requires Triage for every project; this small team is exempt and goes from Submitted to Accepted.
    require_lifecycle_states(h_pm, org["id"], "pain_point", ["triaged"])
    exempt_project_from_lifecycle(h_pm, org["id"], "pain_point", operator_app["id"])
    turn_off_lifecycle_states(h_pm, operator_app["id"], "pain_point", ["triaged"])
    allow_skipping_steps(h_pm, operator_app["id"])
    app_pain_point_types = list_effective_pain_point_types(h_pm, operator_app["id"])
    app_levels = get_pain_point_levels(h_pm, operator_app["id"])
    for title, description, point_type, scores in (
        ("Pilots cannot read the status screen in direct sunlight",
         "The tablet's status screen washes out at the launch site, so pilots shade it with a hand or guess.", "Usability",
         {"value": "High", "time_criticality": "Substantial", "risk_reduction": "High", "job_size": "Small"}),
        ("Colour alone separates a warning from a fault on the status screen",
         "A pilot who cannot tell red from amber cannot tell a warning from a fault.", "Accessibility",
         {"value": "Substantial", "time_criticality": "Low", "risk_reduction": "Moderate", "job_size": "Large"}),
    ):
        pain_point = create_pain_point(
            h_pm, operator_app["id"], pain_point_type_id=app_pain_point_types[point_type]["id"], title=title,
            description=description, source="Pilot debrief — launch-site trial", priority="medium",
        )
        accept_pain_point(h_pm, operator_app["id"], pain_point["id"])
        set_pain_point_scores(h_pm, operator_app["id"], pain_point["id"], [score_entry(app_levels, None, **scores)])


def seed_decorations(ctx: SeedContext) -> None:
    """Seeds the context strategy module's tags, external references and component placements in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    drone = ctx.drone
    drone_categories = ctx.drone_categories
    drone_components = ctx.drone_components
    external_systems = ctx.external_systems
    h_pm = ctx.h_pm
    pp_accepted = ctx.pp_accepted

    tag_record(h_pm, drone["id"], "pain_point", pp_accepted["id"], ["Safety-critical", "Needs review"])
    reference_record(h_pm, drone["id"], "pain_point", pp_accepted["id"], external_systems["ServiceNow"], "INC0020001", role="origin")
    place_record(h_pm, drone["id"], "pain_point", pp_accepted["id"], [
        (drone_components["FW"], drone_categories["FW"]["SAF"]), (drone_components["AV"], None),
    ])


def seed_summary(ctx: SeedContext) -> None:
    """Seeds the context strategy module's summary lines in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    print("  Context & Strategy (enabled org-wide): 1 organisation Strategy (Active) and 1 project Strategy on"
          " Falcon-3 (Active), tracing the org's market-share objective down to the dual-redundant contract win;"
          " 1 organisation Future State and 1 Active project Future State on Falcon-3 (plus a Draft one with a"
          " passed target date and no success measures), each Active one linked to the"
          " Strategy it elaborates via a real 'Defines' relationship; 7 Pain Points on Falcon-3"
          " (Accepted->Addressed, Rejected with a real 'Drives' link back to the Falcon-3 Strategy, and Duplicate"
          " with a real 'Duplicate of' link to the canonical Pain Point, plus four demonstrating per-persona"
          " scoring: scored across personas with a BVLOS-pilot Blocker, scored for all personas, an intentional"
          " limitation, and one unscored; Falcon-3 defaults to the Severity x Frequency model); 1 organisation Guiding Principle (Active,"
          " linked to the org Strategy via a real 'Supports' relationship) and 1 project Guiding Principle (Active)"
          " on Falcon-3; and 3 Open Questions on Falcon-3 (one Ready for decision, one Withdrawn, one open and overdue — the 'resolved by"
          " Decision' relationship stays reserved, see docs/decisions.md)")


def seed_repo_records(ctx: SeedContext) -> None:
    """Creates a guiding principle for each architecture principle of this product's own records.

    Args:
        ctx: The run's shared values: `headers`, `project`, `fixture` and `owner_id`; sets `counts["principles"]`.
    """
    headers, project_id, fixture, owner_id = ctx.headers, ctx.project["id"], ctx.fixture, ctx.owner_id
    for principle in fixture["principles"]:
        record = create_project_guiding_principle(
            headers, project_id, name=principle["name"], principle_statement=principle["statement"],
            rationale="Core Architecture Principles in docs/solution-architecture.md.", priority="high",
            owner={"type": "user", "id": owner_id},
        )
        propose_and_approve_project_guiding_principle(
            headers, project_id, record["id"], approval_comment="Recorded in the architecture document.",
        )
    ctx.counts["principles"] = len(fixture["principles"])


def seed_repo_prepare(ctx: SeedContext) -> None:
    """Switches the module on for the organisation before the project of this product's own records is created.

    Args:
        ctx: The run's shared values: `headers` and `org`.
    """
    enable_module(ctx.headers, ctx.org["id"], "context_strategy")

