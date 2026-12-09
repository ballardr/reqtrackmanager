"""
Module: modules.workflow_capture.content_copy

Giving a copy of a workflow's content records of its own: the id rewriting that publishing and deriving share.

Responsibilities:
- `new_ids`: an id for every diagram, lane, stage and step of some content.
- `remap`: rewrites the content to those ids, so lanes, stages, steps, flows and the default failure handler refer to
  the copy's records and calls between the content's own diagrams follow.

Design decisions:
- The content is a snapshot as `versions.content_of` holds it, so no record is read or written here.
- A step is given no code, so `restore.apply_content` numbers it afresh, and it is created by the person making the copy.
- A call to a diagram outside the content is left as it is; the caller decides what becomes of it.

Dependencies: none beyond the standard library.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, MutableMapping
from datetime import UTC, datetime
from typing import Any

#: Chooses the id of a copied record from its kind (`diagrams`, `lanes`, `stages`, `steps`) and its entry.
IdChooser = Callable[[str, Mapping[str, Any]], str]


def _fresh(_kind: str, _entry: Mapping[str, Any]) -> str:
    return str(uuid.uuid4())


def new_ids(content: Mapping[str, Any], choose: IdChooser = _fresh) -> dict[str, str]:
    """`{id in the content: id in the copy}` for every diagram, lane, stage and step of `content`.

    Args:
        content: The content, as `versions.content_of` holds it.
        choose: Picks each id; the default is a new one.
    """
    ids: dict[str, str] = {}
    for diagram in content["diagrams"]:
        ids[diagram["id"]] = choose("diagrams", diagram)
        for kind in ("lanes", "stages", "steps"):
            for entry in diagram[kind]:
                ids[entry["id"]] = choose(kind, entry)
    return ids


def remap(content: MutableMapping[str, Any], ids: Mapping[str, str], creator_id: uuid.UUID) -> None:
    """Rewrites `content`, in place, to the ids in `ids`. Steps lose their code and are created now by `creator_id`.

    Args:
        content: A copy of the content that may be changed.
        ids: `new_ids`.
        creator_id: Who the copy's steps are created by.
    """
    now = datetime.now(UTC).isoformat()
    for diagram in content["diagrams"]:
        diagram["id"] = ids[diagram["id"]]
        for kind in ("lanes", "stages"):
            for entry in diagram[kind]:
                entry["id"] = ids[entry["id"]]
        for step in diagram["steps"]:
            called = step.get("called_diagram_id")
            step.update(
                id=ids[step["id"]], code=None, creator_id=str(creator_id), created_at=now,
                lane_id=ids[step["lane_id"]] if step["lane_id"] else None,
                stage_id=ids[step["stage_id"]] if step["stage_id"] else None,
                called_diagram_id=ids.get(called, called) if called else None,
            )
        for flow in diagram["flows"]:
            flow["source_step_id"] = ids[flow["source_step_id"]]
            flow["target_step_id"] = ids[flow["target_step_id"]]
    handler = content["default_failure_step_id"]
    content["default_failure_step_id"] = ids.get(handler) if handler else None
