"""
Module: modules.workflow_capture.drawing_places

The places a person gave the shapes of the BPMN view that no record holds: the automatic start and end event of a
process, and the error boundary event of a failure connection.

Responsibilities:
- Name each place (`auto_key`, `boundary_key`), validate a set of them from untrusted input (`clean`) and carry them to
  another set of ids (`translate`), so a copy, a bundle and a restored version keep the places.

Design decisions:
- One dictionary on the workflow, `{key: place}`, because these shapes have no row of their own. A key is built from the
  ids of the records it depends on, so it dies with them (`clean` drops a key whose record is gone) and is rewritten when
  the records are copied under new ids (`translate`).
- An automatic event is keyed by its process (the steps of one parent in one pool), so the key survives a re-layout; its
  place is `{"x", "y"}` in the coordinates of a saved step position (`bpmn_x`, `bpmn_y`).
- A boundary event is keyed by the two steps its failure connection joins, not by the connection's id, because a
  connection is recreated with a new id whenever a version is restored. Its place is `{"side", "offset"}`: the edge of
  its activity it sits on and its centre's distance along that edge from the left (top and bottom) or the top.
- Every number is a bounded integer and every side one of four words, so a place read from a file cannot make a drawing
  unbounded.

Dependencies: none beyond the standard library.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from typing import Any

#: What an automatic event's id begins with, ahead of `start` or `end`.
AUTO_PREFIX = "auto-"
#: The edges of an activity a boundary event may sit on.
SIDES = ("top", "right", "bottom", "left")
#: The largest distance, in either direction, a place may name.
LIMIT = 100_000
#: The most places one workflow keeps.
MAX_PLACES = 2_000

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_UUID_PATTERN = re.compile(_UUID)
_AUTO = re.compile(rf"^auto-(start|end)-(top|{_UUID})-(none|{_UUID})$")
_BOUNDARY = re.compile(rf"^boundary:({_UUID}):({_UUID})$")


def auto_key(kind: str, scope: str | None, pool: str | None) -> str:
    """The key, and the canvas id, of the automatic `start` or `end` event of a process.

    Args:
        kind: `start` or `end`.
        scope: The id of the step whose children the process is, or `None` for the top level.
        pool: The id of the pool the process is in, or `None` for none.
    """
    return f"{AUTO_PREFIX}{kind}-{scope or 'top'}-{pool or 'none'}"


def boundary_key(source_step_id: str, target_step_id: str) -> str:
    """The key of the error boundary event of the failure connection from one step to another."""
    return f"boundary:{source_step_id}:{target_step_id}"


def _number(value: Any) -> int | None:
    """`value` as a bounded integer, or `None` (a boolean is not a number here)."""
    if isinstance(value, bool) or not isinstance(value, int) or abs(value) > LIMIT:
        return None
    return value


def clean(places: Any, ids: Collection[str]) -> dict[str, dict[str, Any]]:
    """The valid places of untrusted input, with only the keys whose records exist.

    Args:
        places: A value read from a request, a file or a stored copy; anything but a dictionary gives nothing.
        ids: The ids of the workflow's steps and pools, lower case.

    Returns:
        `{key: place}` with each place reduced to its known fields. A key that is malformed, names an id not in `ids`,
        or holds an invalid place is left out, and so is every key past `MAX_PLACES`.
    """
    found: dict[str, dict[str, Any]] = {}
    if not isinstance(places, Mapping):
        return found
    known = set(ids)
    for key, place in places.items():
        if len(found) >= MAX_PLACES:
            break
        if not isinstance(key, str) or not isinstance(place, Mapping):
            continue
        if any(token not in known for token in _UUID_PATTERN.findall(key)):
            continue
        if _AUTO.match(key):
            x, y = _number(place.get("x")), _number(place.get("y"))
            if x is not None and y is not None:
                found[key] = {"x": x, "y": y}
        elif _BOUNDARY.match(key):
            offset = _number(place.get("offset"))
            if place.get("side") in SIDES and offset is not None and offset >= 0:
                found[key] = {"side": place["side"], "offset": offset}
    return dict(sorted(found.items()))


def translate(places: Mapping[str, Any], mapping: Mapping[str, str]) -> dict[str, Any]:
    """The places with every id in a key replaced through `mapping`; an id it does not hold is kept.

    Args:
        places: `{key: place}` as `clean` returns it.
        mapping: `{id: replacement}` over steps and pools (a copy's new ids, or a bundle's refs).
    """
    return {_UUID_PATTERN.sub(lambda m: mapping.get(m.group(0), m.group(0)), key): place for key, place in places.items()}


def to_entries(places: Mapping[str, Any], refs: Mapping[str, str]) -> list[dict[str, Any]]:
    """The places as a bundle lists them, each naming its records by bundle ref.

    Args:
        places: `{key: place}` as `clean` returns it.
        refs: `{id: ref}` over the workflow's steps and pools; a place naming an id it lacks is left out.
    """
    entries: list[dict[str, Any]] = []
    for key, place in places.items():
        auto, boundary = _AUTO.match(key), _BOUNDARY.match(key)
        if auto:
            scope, pool = auto.group(2), auto.group(3)
            if (scope != "top" and scope not in refs) or (pool != "none" and pool not in refs):
                continue
            entries.append({
                "kind": "auto", "event": auto.group(1), "scope": None if scope == "top" else refs[scope],
                "pool": None if pool == "none" else refs[pool], "x": place["x"], "y": place["y"],
            })
        elif boundary and boundary.group(1) in refs and boundary.group(2) in refs:
            entries.append({
                "kind": "boundary", "source": refs[boundary.group(1)], "target": refs[boundary.group(2)],
                "side": place["side"], "offset": place["offset"],
            })
    return entries


def from_entries(entries: Any, steps: Mapping[str, str], pools: Mapping[str, str]) -> dict[str, dict[str, Any]]:
    """The places of a bundle's untrusted list, keyed by the new ids of the records it names.

    Args:
        entries: The bundle's list; anything but a list of dictionaries gives nothing.
        steps: `{ref: id}` of the steps.
        pools: `{ref: id}` of the pools and lanes.
    """
    if not isinstance(entries, list):
        return {}
    keyed: dict[str, Any] = {}
    for entry in entries[:MAX_PLACES]:
        if not isinstance(entry, Mapping):
            continue
        if entry.get("kind") == "auto" and entry.get("event") in ("start", "end"):
            scope, pool = entry.get("scope"), entry.get("pool")
            scope_id = None if scope is None else steps.get(str(scope))
            pool_id = None if pool is None else pools.get(str(pool))
            if (scope is not None and scope_id is None) or (pool is not None and pool_id is None):
                continue
            keyed[auto_key(entry["event"], scope_id, pool_id)] = {"x": entry.get("x"), "y": entry.get("y")}
        elif entry.get("kind") == "boundary":
            source, target = steps.get(str(entry.get("source"))), steps.get(str(entry.get("target")))
            if source and target:
                keyed[boundary_key(source, target)] = {"side": entry.get("side"), "offset": entry.get("offset")}
    return clean(keyed, {*steps.values(), *pools.values()})
