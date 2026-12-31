"""
Module: modules.traceability.baseline_check_keys

The namespaced key of the check that refuses a record holding links marked for review, kept apart from `baseline_checks` so
`baseline_policy` (which switches the check on) and `baseline_checks` (which runs it) need not import each other.
"""

from __future__ import annotations

from app.modules.traceability._shared import TRACEABILITY_MODULE_KEY

LINKS_REVIEWED_KEY = "links_reviewed"
LINKS_REVIEWED_CHECK = f"{TRACEABILITY_MODULE_KEY}:{LINKS_REVIEWED_KEY}"
