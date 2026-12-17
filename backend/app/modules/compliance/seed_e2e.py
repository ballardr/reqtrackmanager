"""
Module: modules.compliance.seed_e2e

Seeds the Compliance standard the role-management specs pick from for the browser-test script (`scripts/seed_e2e_dataset.py`).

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
    web,
)


def create_compliance_standard(headers: dict, org_id: str, *, reference: str, name: str) -> dict:
    """Creates a `ComplianceStandard` together with its mandatory first
    version (§2/§4) — mirrors `backend/scripts/seed_demo_data.py`'s own
    `create_compliance_standard` helper, trimmed to only the fields this
    file's own single seeded standard needs (see FGAC_STANDARD_NAME's own
    comment below for why this file needs one at all)."""
    r = web.post(
        f"{BASE}/orgs/{org_id}/modules/compliance/standards",
        json={"reference": reference, "name": name, "initial_version_label": "1.0"},
        headers=headers, timeout=30,
    )
    r.raise_for_status()
    return r.json()


# A standing compliance standard for Alpha: role-management.spec.ts's entity-picker coverage needs one registered
# `"standard"` entity-scope entity to select.
FGAC_STANDARD_REFERENCE = "FGAC-1"


FGAC_STANDARD_NAME = "FGAC Demo Standard"


def seed_records(ctx: SeedContext) -> None:
    """Seeds the compliance module's own records in the browser-test dataset.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    alpha = ctx.alpha
    h_ab = ctx.h_ab

    print(f"Creating {FGAC_STANDARD_NAME!r} (compliance standard for Alpha, role-management.spec.ts's entity-picker fixture)...")
    fgac_standard = create_compliance_standard(h_ab, alpha["id"], reference=FGAC_STANDARD_REFERENCE, name=FGAC_STANDARD_NAME)

    ctx.fgac_standard = fgac_standard


def seed_summary(ctx: SeedContext) -> None:
    """Seeds the compliance module's summary lines in the browser-test dataset.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    fgac_standard = ctx.fgac_standard

    print(f"Compliance standard {FGAC_STANDARD_NAME!r} (id {fgac_standard['id']}) on Alpha — Role Management page's"
          " entity-scope picker fixture.")
