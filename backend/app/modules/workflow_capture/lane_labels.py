"""
Module: modules.workflow_capture.lane_labels

What a drawing writes on a lane, from the lane's name, its actor and the workflow's `LaneLabel`.

Design decisions:
- A lane with no actor, or one the reader may not be told of, is written by its name whatever the setting.
- The screen applies the same rule (`frontend/src/modules/workflow_capture/laneLabels.ts`); both read
  `laneLabelCases.json`.

Dependencies: `enums`.
"""

from __future__ import annotations

from app.modules.workflow_capture.enums import LaneLabel


def lane_label(mode: str, name: str, actor: str | None) -> str:
    """The words on a lane.

    Args:
        mode: A `LaneLabel` value.
        name: The lane's own name.
        actor: What to call the lane's actor, or `None` when there is nothing to show.

    Returns:
        The name, the name with the actor in brackets, or the actor.
    """
    if not actor or mode == LaneLabel.NAME.value:
        return name
    if mode == LaneLabel.ACTOR.value:
        return actor
    return f"{name} ({actor})"
