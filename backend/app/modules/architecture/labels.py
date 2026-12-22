"""
Module: modules.architecture.labels

Human-readable labels for the module's enum wire values, for reports, search results and API
consumers. Mirrors the frontend's label maps in `frontend/src/modules/architecture/types.ts` by
hand. Lookups fall back to the raw value so a newly added member renders rather than crashing.
"""

from __future__ import annotations

RECORD_STATUS_LABEL: dict[str, str] = {
    "draft": "Draft",
    "under_review": "Under review",
    "active": "Active",
    "withdrawn": "Withdrawn",
    "rejected": "Rejected",
    "abandoned": "Abandoned",
}

PORT_DIRECTION_LABEL: dict[str, str] = {
    "in": "In",
    "out": "Out",
    "both": "Both",
}

STATE_KIND_LABEL: dict[str, str] = {
    "initial": "Initial state",
    "state": "State",
    "final": "Final state",
    "choice": "Choice",
}

LABEL_POSITION_LABEL: dict[str, str] = {
    "inside": "Inside",
    "left": "Left",
    "right": "Right",
    "above": "Above",
    "below": "Below",
}

NOTE_ALIGN_LABEL: dict[str, str] = {
    "left": "Left",
    "center": "Centre",
    "right": "Right",
}

NOTE_SIZE_MODE_LABEL: dict[str, str] = {
    "automatic": "Automatic",
    "manual": "Manual",
}

#: Statuses that mean a record is no longer in force, for "Open only" filters and the inactive style.
INACTIVE_STATUSES: tuple[str, ...] = ("withdrawn", "abandoned", "rejected")


def record_status_label(value: str) -> str:
    """The display label for a `RecordStatus` value (the raw value if unmapped)."""
    return RECORD_STATUS_LABEL.get(value, value)
