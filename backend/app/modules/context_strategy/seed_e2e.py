"""
Module: modules.context_strategy.seed_e2e

Seeds the per-persona Pain point scoring fixtures for the browser-test script (`scripts/seed_e2e_dataset.py`).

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
    PERSONA_ORG_WEIGHTED_NAME,
    PERSONA_PROJECT_NAME,
    enable_module,
    web,
)

# Per-persona Pain point scoring. Context &
# Strategy is default-off, so it is enabled for Gamma only. Fixed titles a spec may rely on; the scoring
# Playwright spec itself builds its own disposable org rather than depending on these.
PAIN_POINT_MULTI_PERSONA_NAME = "E2E Scored Across Personas"


PAIN_POINT_ALL_PERSONAS_NAME = "E2E Scored For All Personas"


PAIN_POINT_INTENTIONAL_NAME = "E2E Intentional Limitation"


PAIN_POINT_UNSCORED_NAME = "E2E Unscored Pain Point"


def require_lifecycle_states(headers: dict, org_id: str, artefact_type: str, states: list[str]) -> None:
    """Makes the organisation require these optional states of a record type in every project."""
    web.put(
        f"{BASE}/orgs/{org_id}/lifecycles/{artefact_type}", json={"required_states": states}, headers=headers, timeout=30
    ).raise_for_status()


def create_pain_point(headers: dict, project_id: str, type_id: str, title: str, **fields) -> dict:
    """Creates a Pain Point in `project_id` (Submitted)."""
    r = web.post(
        f"{BASE}/projects/{project_id}/modules/context_strategy/pain-points",
        json={"pain_point_type_id": type_id, "title": title, **fields}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def set_pain_point_scores(headers: dict, project_id: str, pain_point_id: str, scores: list[dict]) -> dict:
    """Replaces a Pain Point's scores; each entry's levels are given by name via `score_entry`."""
    r = web.put(
        f"{BASE}/projects/{project_id}/modules/context_strategy/pain-points/{pain_point_id}/scores",
        json={"scores": scores}, headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


def pain_point_levels(headers: dict, project_id: str) -> dict[str, dict[str, str]]:
    """The org's Pain point scoring levels as `{axis_key: {level_name: level_id}}`."""
    r = web.get(f"{BASE}/projects/{project_id}/scoring-schemes/pain_point", headers=headers, timeout=30)
    r.raise_for_status()
    return {a["key"]: {lvl["name"]: lvl["id"] for lvl in a["levels"]} for a in r.json()["axes"]}


def score_entry(levels: dict[str, dict[str, str]], target_id: str | None = None, **chosen: str) -> dict:
    """One score row from level names (`severity="Major"`, ...); `target_id=None` = the General row."""
    return {"target_id": target_id, "levels": {axis: levels[axis][name] for axis, name in chosen.items()}}


def seed_records(ctx: SeedContext) -> None:
    """Seeds the context strategy module's own records in the browser-test dataset.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    field_inspector = ctx.field_inspector
    gamma = ctx.gamma
    gamma3 = ctx.gamma3
    h_g = ctx.h_g
    line_operator = ctx.line_operator

    print("Seeding per-persona Pain point scoring on Gamma-3 (Context & Strategy enabled for Gamma only): one Pain"
          " Point scored across two weighted personas, one scored for all personas, one intentional, one unscored...")
    enable_module(h_g, gamma["id"], "context_strategy")
    pp_types = web.get(
        f"{BASE}/projects/{gamma3['id']}/modules/context_strategy/pain-point-types", headers=h_g, timeout=30,
    ).json()
    pp_type_id = next(t["id"] for t in pp_types if t["name"] == "Operator")
    # The Operator type carries a definition so the Type picker's hint is exercised against seeded data.
    web.patch(
        f"{BASE}/orgs/{gamma['id']}/modules/context_strategy/pain-point-types/{pp_type_id}",
        json={"definition": "People who run, deploy or maintain the product."}, headers=h_g, timeout=30,
    ).raise_for_status()
    # Gamma requires Under review on Guiding Principles, so the Lifecycles settings show a required state; no seeded record
    # of that type exists, so no existing specification depends on it.
    require_lifecycle_states(h_g, gamma["id"], "guiding_principle", ["under_review"])
    pp_levels = pain_point_levels(h_g, gamma3["id"])
    multi = create_pain_point(
        h_g, gamma3["id"], pp_type_id, PAIN_POINT_MULTI_PERSONA_NAME, description="Hits personas differently.",
        priority="high", date_identified="2026-09-01",
    )
    set_pain_point_scores(h_g, gamma3["id"], multi["id"], [
        score_entry(pp_levels, field_inspector["id"], severity="Major", frequency="Constant", confidence="High"),
        score_entry(pp_levels, line_operator["id"], severity="Blocker", frequency="Rare", confidence="Medium"),
    ])
    everyone = create_pain_point(
        h_g, gamma3["id"], pp_type_id, PAIN_POINT_ALL_PERSONAS_NAME, priority="medium", date_identified="2026-09-02",
    )
    set_pain_point_scores(h_g, gamma3["id"], everyone["id"], [
        score_entry(pp_levels, None, severity="Moderate", frequency="Frequent", confidence="Medium"),
    ])
    intentional = create_pain_point(
        h_g, gamma3["id"], pp_type_id, PAIN_POINT_INTENTIONAL_NAME, priority="low", date_identified="2026-09-03",
        is_intentional=True,
    )
    set_pain_point_scores(h_g, gamma3["id"], intentional["id"], [
        score_entry(pp_levels, line_operator["id"], severity="Major", frequency="Constant", confidence="High"),
    ])
    create_pain_point(h_g, gamma3["id"], pp_type_id, PAIN_POINT_UNSCORED_NAME, priority="medium", date_identified="2026-09-04")


def seed_summary(ctx: SeedContext) -> None:
    """Seeds the context strategy module's summary lines in the browser-test dataset.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    print(f"Pain Points on {GAMMA3_NAME!r} (Context & Strategy enabled for Gamma only): {PAIN_POINT_MULTI_PERSONA_NAME!r}"
          f" (scored by {PERSONA_ORG_WEIGHTED_NAME!r} and {PERSONA_PROJECT_NAME!r}, a Blocker for the latter),"
          f" {PAIN_POINT_ALL_PERSONAS_NAME!r} (all personas), {PAIN_POINT_INTENTIONAL_NAME!r} (intentional) and"
          f" {PAIN_POINT_UNSCORED_NAME!r} (unscored).")
