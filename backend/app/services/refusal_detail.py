"""
Module: services.refusal_detail

Builds the structured 409 body of a refused governance action (an approval, a status move, a baseline or a link), so every
refusal reaches the person in one shape: the opening sentence, each failure and, with it, the records that stand in the way,
each with what the person needs to open it.

Responsibilities:
- `RecordNamer`: names records only through what the acting person may read.
- `refusal_body`: the body for a list of failures.

Design decisions:
- A blocking record is named only when the acting person may open it, by the rule the link graph applies
  (`services.link_graph.ArtefactResolver`: the record's project is the request project or a related project the person can
  open, its module is enabled there and the person holds `view` on the type). The others are counted in `hidden_blockers`
  and never named, so a refusal discloses no record the person could not already see.
- A failing record keeps the code it always carried (the person acts on that record or on a baseline that holds it); the
  record is added to the failure (`record`) only when the person may open it, so the screen links nothing it cannot reach.
- Records are resolved once per type for the whole response (`RecordNamer`, which the record status view uses too), so the
  statements do not grow with the number of failures.
- A refusal read outside a request (no acting person) names no record.
- A failure that is a fact about the project (`artefact_type == "project"`) has no record.

Dependencies: `services.link_graph`, `services.acting_user`, `modules.registry`, `modules.seams`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules import registry
from app.modules.seams import BlockingRecord
from app.services.acting_user import acting_user_id
from app.services.link_graph import ArtefactResolver

RefusalKind = Literal["approval", "move", "baseline", "link"]

#: The artefact type of a failure that is a fact about the project, not a record.
PROJECT_ARTEFACT_TYPE = "project"

#: The most blocking records named across one refusal; the rest are counted in `hidden_blockers` of their failure.
MAX_NAMED_BLOCKERS = 200


class RefusalFailure(Protocol):
    """What the body reads of one failure (`services.baseline.BaselineFailure` and `RefusalItem` satisfy it)."""

    @property
    def check_key(self) -> str: ...

    @property
    def check_name(self) -> str: ...

    @property
    def artefact_type(self) -> str: ...

    @property
    def artefact_id(self) -> uuid.UUID: ...

    @property
    def code(self) -> str: ...

    @property
    def message(self) -> str: ...

    @property
    def blockers(self) -> tuple[BlockingRecord, ...]: ...


@dataclass(frozen=True)
class RefusalItem:
    """One failure of a refusal that no baseline check produced (a refused link).

    Attributes:
        check_key: Stable key of what refused.
        check_name: Its display name.
        artefact_type: The type of the record judged.
        artefact_id: The record judged.
        message: The sentence naming what is refused.
        code: The record's own code, when known.
        blockers: The records that stand in the way.
    """

    check_key: str
    check_name: str
    artefact_type: str
    artefact_id: uuid.UUID
    message: str
    code: str = ""
    blockers: tuple[BlockingRecord, ...] = field(default=())


class RecordNamer:
    """Names the records a response may show to the acting person: those the person may open, with what a screen needs to
    link them. Records are resolved together, once per type, so the statements do not grow with the number of records.

    Args:
        db: Active session (read only).
        project: The project the response is about.
        keys: The `(type, id)` of every record that may be named.
    """

    def __init__(self, db: Session, project: Project, keys: Iterable[tuple[str, uuid.UUID]]) -> None:
        actor = acting_user_id(db)
        self._resolver = None if actor is None else ArtefactResolver(db, project, actor, include_related=True)
        wanted: dict[str, set[uuid.UUID]] = defaultdict(set)
        for artefact_type, artefact_id in keys:
            if artefact_type != PROJECT_ARTEFACT_TYPE:
                wanted[artefact_type].add(artefact_id)
        if self._resolver is not None and wanted:
            self._resolver.resolve(dict(wanted))

    def record(self, artefact_type: str, artefact_id: uuid.UUID) -> dict[str, Any] | None:
        """The record as a screen links it, or `None` when the person may not open it (or nobody is acting)."""
        if self._resolver is None or artefact_type == PROJECT_ARTEFACT_TYPE:
            return None
        summary = self._resolver.visible((artefact_type, artefact_id))
        if summary is None:
            return None
        return {
            "artefact_type": artefact_type, "artefact_id": str(summary.id), "type_label": registry.get_artefact_type_label(artefact_type),
            "label": summary.label, "status": summary.status,
            "project_id": None if summary.project_id is None else str(summary.project_id),
            "organization_id": None if summary.organization_id is None else str(summary.organization_id),
            "project_code": self._resolver.project_code(summary.project_id), "organization_code": self._resolver.organization_code(summary),
        }

    def blockers(self, blocking: Sequence[BlockingRecord]) -> tuple[list[dict[str, Any]], int]:
        """The blocking records the person may open, each with its reason, and how many were not named."""
        named = []
        for blocker in blocking:
            record = self.record(blocker.artefact_type, blocker.artefact_id)
            if record is not None:
                named.append({**record, "reason": blocker.reason})
        return named, len(blocking) - len(named)


def refusal_body(
    db: Session, project: Project, *, kind: RefusalKind, headline: str, message: str, failures: Sequence[RefusalFailure],
) -> dict[str, Any]:
    """The 409 body of a refusal.

    Args:
        db: Active session (read only here).
        project: The project the action was refused in.
        kind: What was refused: `approval`, `move`, `baseline` or `link`.
        headline: The short title of the notice (the opening sentence without the failures).
        message: The full sentence, as the response's plain message.
        failures: Every failure, in the order to list them.

    Returns:
        `{message, headline, kind, failures[]}`; each failure carries `check_key`, `check_name`, `artefact_type`,
        `artefact_id`, `code`, `message`, `record` (the failing record when the acting person may open it, else `null`),
        `blockers[]` (the blocking records the person may open, each with its `reason`) and `hidden_blockers` (how many were not named).
    """
    named_budget = MAX_NAMED_BLOCKERS
    taken: list[Sequence[BlockingRecord]] = []
    for failure in failures:
        named = failure.blockers[:named_budget]
        named_budget -= len(named)
        taken.append(named)
    namer = RecordNamer(db, project, [
        *((f.artefact_type, f.artefact_id) for f in failures),
        *((b.artefact_type, b.artefact_id) for group in taken for b in group),
    ])
    out: list[dict[str, Any]] = []
    for failure, chosen in zip(failures, taken, strict=True):
        blockers, _hidden = namer.blockers(chosen)
        out.append({
            "check_key": failure.check_key, "check_name": failure.check_name, "artefact_type": failure.artefact_type,
            "artefact_id": str(failure.artefact_id), "code": failure.code, "message": failure.message,
            "record": namer.record(failure.artefact_type, failure.artefact_id), "blockers": blockers,
            "hidden_blockers": len(failure.blockers) - len(blockers),
        })
    return {"message": message, "headline": headline, "kind": kind, "failures": out}


def message_of(error: HTTPException) -> str:
    """The sentence of a response's `detail`, whether it is a plain message or a refusal body (`{message, ...}`).

    Args:
        error: The refusal a caller caught and reports as text.
    """
    detail = error.detail
    if isinstance(detail, dict) and isinstance(detail.get("message"), str):
        return detail["message"]
    return str(detail)


def prefixed(error: HTTPException, prefix: str) -> HTTPException:
    """The same refusal with `prefix` before its sentence, keeping a refusal body's records.

    Args:
        error: The refusal caught.
        prefix: Text to put before the sentence (`Link 2 of 3: `).
    """
    detail = error.detail
    if isinstance(detail, dict) and isinstance(detail.get("message"), str):
        return HTTPException(error.status_code, {**detail, "message": f"{prefix}{detail['message']}"})
    return HTTPException(error.status_code, f"{prefix}{detail}")
