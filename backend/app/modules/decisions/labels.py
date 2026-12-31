"""
Module: modules.decisions.labels

Human-readable labels for Decision Management's enum wire values, read by
`reports.py` when rendering PDF/CSV/JSON reports. Mirrors the frontend's
`DECISION_STATUS_LABEL` (`frontend/src/modules/decisions/types.ts`) by hand,
the same split `modules.context_strategy.labels` uses. Lookups fall back to
the raw value so a newly added status renders rather than crashing a report.
"""

from __future__ import annotations

DECISION_STATUS_LABEL: dict[str, str] = {
    "draft": "Draft",
    "under_review": "Under review",
    "approved": "Approved",
    "rejected": "Rejected",
    "withdrawn": "Withdrawn",
    "abandoned": "Abandoned",
}

# Badge tone per status, mirroring `DECISION_STATUS_TONE` in `frontend/src/modules/decisions/types.ts` by hand (a test pins the two).
DECISION_STATUS_TONE: dict[str, str] = {
    "draft": "muted",
    "under_review": "info",
    "approved": "accent",
    "rejected": "danger",
    "withdrawn": "muted",
    "abandoned": "muted",
}


def decision_status_label(value: str) -> str:
    """Returns the display label for a `DecisionStatus` value (the raw value if unmapped)."""
    return DECISION_STATUS_LABEL.get(value, value)


COMPARISON_STATUS_LABEL: dict[str, str] = {
    "draft": "Draft",
    "in_progress": "In progress",
    "concluded": "Concluded",
    "approved": "Approved",
    "withdrawn": "Withdrawn",
    "abandoned": "Abandoned",
}

# The badge tone of each state in reports and exports.
COMPARISON_STATUS_TONE: dict[str, str] = {
    "draft": "muted",
    "in_progress": "info",
    "concluded": "accent",
    "approved": "accent",
    "withdrawn": "muted",
    "abandoned": "muted",
}
