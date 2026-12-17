"""
Module: modules.workflow_capture.content_copy

Giving a copy of a workflow's content records of its own: the id rewriting that publishing and deriving share.

Responsibilities:
- `new_ids`: an id for every lane, area, stage and step of some content.
- `remap`: rewrites the content to those ids, so lanes, areas, stages, steps, flows, parents and the default failure
  handler refer to the copy's records.

Design decisions:
- The content is a snapshot as `versions.content_of` holds it, so no record is read or written here.
- A step is given no code, so `restore.apply_content` numbers it afresh, and it is created by the person making the copy.
- A call to a workflow is left as it is; the caller decides what becomes of it.

Dependencies: `drawing_places`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, MutableMapping
from datetime import UTC, datetime
from typing import Any

from app.modules.workflow_capture import drawing_places

#: Chooses the id of a copied record from its kind (`lanes`, `areas`, `stages`, `steps`) and its entry.
IdChooser = Callable[[str, Mapping[str, Any]], str]

_KINDS = ("lanes", "areas", "stages", "steps")


def _fresh(_kind: str, _entry: Mapping[str, Any]) -> str:
    return str(uuid.uuid4())


def new_ids(content: Mapping[str, Any], choose: IdChooser = _fresh) -> dict[str, str]:
    """`{id in the content: id in the copy}` for every lane, area, stage and step of `content`.

    Args:
        content: The content, as `versions.content_of` holds it.
        choose: Picks each id; the default is a new one.
    """
    ids: dict[str, str] = {}
    for kind in _KINDS:
        for entry in content[kind]:
            ids[entry["id"]] = choose(kind, entry)
    return ids


def _mapped(ids: Mapping[str, str], value: str | None) -> str | None:
    return ids[value] if value else None


def remap(content: MutableMapping[str, Any], ids: Mapping[str, str], creator_id: uuid.UUID) -> None:
    """Rewrites `content`, in place, to the ids in `ids`. Steps lose their code and are created now by `creator_id`.

    Args:
        content: A copy of the content that may be changed.
        ids: `new_ids`.
        creator_id: Who the copy's steps are created by.
    """
    now = datetime.now(UTC).isoformat()
    for kind in ("areas", "stages"):
        for entry in content[kind]:
            entry["id"] = ids[entry["id"]]
    for lane in content["lanes"]:
        lane.update(
            id=ids[lane["id"]], pool_id=_mapped(ids, lane.get("pool_id")), area_id=_mapped(ids, lane.get("area_id")),
        )
    for step in content["steps"]:
        step.update(
            id=ids[step["id"]], code=None, creator_id=str(creator_id), created_at=now,
            parent_id=_mapped(ids, step.get("parent_id")), lane_id=_mapped(ids, step["lane_id"]),
            stage_id=_mapped(ids, step["stage_id"]),
        )
    for flow in content["flows"]:
        flow["source_step_id"] = ids[flow["source_step_id"]]
        flow["target_step_id"] = ids[flow["target_step_id"]]
    content["drawing_places"] = drawing_places.translate(content.get("drawing_places") or {}, ids)
    handler = content["default_failure_step_id"]
    content["default_failure_step_id"] = ids.get(handler) if handler else None
