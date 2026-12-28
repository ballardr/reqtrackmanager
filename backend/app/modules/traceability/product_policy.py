"""
Module: modules.traceability.product_policy

The product traceability policy as a policy file, shared by the demonstration data and the performance tooling.

Responsibilities:
- `product_policy_file`: the file, reaching the projects given.

Design decisions:
- It imports nothing of `app.seeding`: the module definition reaches this file through `perf_policy`, and the application
  loads no seed code. The file itself is read when it is asked for.

Dependencies: `seeding/data/product-traceability-policy.json`.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

POLICY_PATH = Path(__file__).parents[2] / "seeding" / "data" / "product-traceability-policy.json"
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
