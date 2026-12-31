"""A small generated performance dataset for tests, built by the application's own generator (`app.services.perf_dataset`).

Responsibilities: the profile the datasets are built from (`SMALL`), building one (`generate_small`)
and emptying the database before another (`reset_database`).

Design decisions: the profile is kept here, not read from `perf/datasets/profiles.yaml`, so a test does not change with a
measured size and runs where `perf/` is absent.

Dependencies: `app.services.perf_dataset`.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from app.database import Base, SessionLocal, engine
from app.services.bootstrap import run_bootstrap
from app.services.perf_dataset.build import generate_dataset
from app.services.perf_dataset.spec import build_spec

SMALL: dict[str, Any] = {
    "version": 1,
    "tiers": {"T0": 30, "T1": 100},
    "ratios": {
        "actions": 0.3, "comments": 1.5, "tags_per_requirement": 1.2, "versions_per_requirement": 2.0, "tag_vocabulary": 8,
        "placements_per_record": 1.0, "references_per_record": 1.0,
        "records": {
            "change_request": 0.3, "risk": 0.4, "decision": 0.3, "pain_point": 0.4, "strategy": 0.4,
            "guiding_principle": 0.2, "open_question": 0.2, "persona": 0.2, "stakeholder": 0.3, "stakeholder_need": 0.3,
            "stakeholder_group": 0.2, "engagement": 0.3, "research_finding": 0.4, "compliance_evidence": 0.2,
            "enhancement_request": 0.3, "architecture_element": 0.3, "architecture_connection": 0.4,
            "architecture_diagram": 0.3, "architecture_state_machine_diagram": 0.3, "architecture_state": 0.9,
            "traceability_exception": 0.1, "options_comparison": 0.2, "workflow": 0.1, "workflow_step": 0.4,
        },
    },
    "compliance": {"standards_per_org": 2, "requirements_per_standard": 6, "required_action_fraction": 0.5, "standards_per_project": 1},
    "link_density": {"sparse": {"mean_degree": 1}, "typical": {"mean_degree": 3}},
    "hub_exponent": 0.6,
    "cross_level_link_fraction": 0.1,
    "dormant_link_fraction": 0.2,
    "hub_max_degree": 10,
    "users_per_org": 3,
    "breadth": {
        "single": {"organisations": 1, "projects_per_org": 1},
        "two": {"organisations": 1, "projects_per_org": 2},
        "nested": {"organisations": 1, "nesting": {"depth": 2, "fanout": 2}},
    },
}


def generate_small(
    client, breadth: str, *, density: str = "typical", seed: int = 1, profiles: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generates tier T0 of `profiles` (`SMALL` when omitted) through the test client.

    Args:
        client: The test client the generator creates organisations and projects through.
        breadth: The breadth profile.
        density: The link density profile.
        seed: The random seed.
        profiles: The profiles to build from.

    Returns:
        The dataset's manifest.
    """
    spec = build_spec(profiles or SMALL, tier="T0", breadth=breadth, density=density, seed=seed)
    db = SessionLocal()
    try:
        return generate_dataset(
            db, client, spec, admin_email="admin@example.com", admin_password="ChangeMe123!", user_password="Password123!",
            say=lambda _line: None, enforce_guard=False,
        )
    finally:
        db.close()


def reset_database() -> None:
    """Empties the test database and recreates the server administrator: a dataset is generated once per database."""
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE " + ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables) + " CASCADE"))
    db = SessionLocal()
    try:
        run_bootstrap(db)
    finally:
        db.close()
