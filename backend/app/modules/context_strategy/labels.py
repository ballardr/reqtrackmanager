"""
Module: modules.context_strategy.labels

Human-readable labels for this module's enum wire values, read by
`reports.py` when rendering PDF/CSV/JSON reports. Mirrors the frontend's
equivalent maps in `frontend/src/modules/context_strategy/types.ts` by hand
(the two run in different languages), the same split `modules.compliance.
labels` uses. Lookups fall back to the raw value so a newly added enum value
renders rather than crashing a report.
"""

from __future__ import annotations

PRIORITY_LABEL: dict[str, str] = {"low": "Low", "medium": "Medium", "high": "High"}

# Strategy and Guiding Principle share their lifecycle wording.
LIFECYCLE_STATUS_LABEL: dict[str, str] = {
    "draft": "Draft",
    "under_review": "Under review",
    "active": "Active",
    "withdrawn": "Withdrawn",
    "abandoned": "Abandoned",
}

# Badge tones, mirroring the `*_STATUS_TONE` maps in `frontend/src/modules/context_strategy/types.ts` by hand (a test
# pins them). Strategy and Guiding Principle share one set.
LIFECYCLE_STATUS_TONE: dict[str, str] = {
    "draft": "muted",
    "under_review": "info",
    "active": "accent",
    "withdrawn": "muted",
    "abandoned": "muted",
}

PAIN_POINT_STATUS_LABEL: dict[str, str] = {
    "under_review": "Under review",
    "rejected": "Rejected",
    "accepted": "Accepted",
    "completed": "Completed",
    "withdrawn": "Withdrawn",
    "abandoned": "Abandoned",
}

PAIN_POINT_STATUS_TONE: dict[str, str] = {
    "under_review": "info",
    "rejected": "danger",
    "accepted": "info",
    "completed": "accent",
    "withdrawn": "muted",
    "abandoned": "muted",
}

OPEN_QUESTION_STATUS_LABEL: dict[str, str] = {
    "open": "Open",
    "investigating": "Investigating",
    "completed": "Completed",
    "abandoned": "Abandoned",
}

OPEN_QUESTION_STATUS_TONE: dict[str, str] = {
    "open": "muted",
    "investigating": "info",
    "completed": "accent",
    "abandoned": "muted",
}

SCOPE_LABEL: dict[str, str] = {"organization": "Organisation", "project": "Project"}

ROLLUP_LABEL: dict[str, str] = {
    "weighted_average": "Weighted average",
    "worst_case": "Worst case",
    "average": "Plain average",
}

SCORE_TARGET_STATUS_LABEL: dict[str, str] = {
    "general": "General",
    "active": "Active",
    "inactive": "Retired (not counted)",
    "unavailable": "Persona unavailable",
}


def label(mapping: dict[str, str], value: str | None) -> str:
    """Returns `mapping[value]`, the raw `value` if unmapped, or `""` for `None`."""
    if value is None:
        return ""
    return mapping.get(value, value)
