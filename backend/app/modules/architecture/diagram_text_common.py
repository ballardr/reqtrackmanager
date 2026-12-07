"""
Module: modules.architecture.diagram_text_common

What the block diagram and state machine text planners share: the plan and preview shapes, the type lookup by name, the
permission check, free places for new boxes and the error that ends an apply.

Responsibilities:
- Define the API shapes for a text preview and apply (`TextPreviewOut`, `TextApplyIn`, `TextApplyOut`).
- Hold a plan: ordered steps, each a visible change (`ChangeOut`) and the action that carries it out, so a preview and an
  apply run the same planner and cannot disagree.
- Resolve a type written by name to the vocabulary row the project may use (`TypeIndex`).
- Give a new box a free place (`free_slots`).

Design decisions:
- Planning never writes: it reads, resolves and builds steps. Applying runs the steps in phase order inside the caller's
  transaction, so any refusal rolls the whole text back.
- A step that fails is reported with the text line that caused it (`TextApplyError`).
- Permissions are decided from the plan (a text that changes only a diagram needs only the diagram right) and reported in
  the preview, never discovered half way through an apply.

Dependencies: `diagram_text_parser`, `service` (the vocabularies), `_shared` (the gates), `records` (`RuleError`).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.architecture._shared import require_architect
from app.modules.architecture.diagram_text_parser import Issue
from app.modules.architecture.records import RuleError

#: The text a preview shows for a long value.
_SHOWN_CHARS = 200


class IssueOut(BaseModel):
    """A problem in the text: its line and column (0 when it concerns the whole line or text) and the sentence."""

    line: int
    column: int
    message: str
    severity: str


class FieldChangeOut(BaseModel):
    """One field of a record that a change alters, as shown before and after (long text is shortened)."""

    field: str
    before: str | None = None
    after: str | None = None


class ChangeOut(BaseModel):
    """One change the text makes.

    Attributes:
        action: `create`, `update`, `remove` (the record is deleted) or `unplace` (taken off the diagram, kept in the model).
        record_type: `element`, `connection`, `note`, `state`, `transition`, `settings` or `route`.
        code: The record's code, empty for one without a code or not created yet.
        label: How the change is named (`ELM-001 Gateway`).
        line: The text line it comes from, if any.
        fields: What changes, for an update.
        note: An explanation shown beside the change.
        destructive: Whether it deletes a record (an apply needs a confirmation).
    """

    action: str
    record_type: str
    code: str = ""
    label: str
    line: int | None = None
    fields: list[FieldChangeOut] = Field(default_factory=list)
    note: str = ""
    destructive: bool = False


class TextFormatOut(BaseModel):
    """A diagram as text, with the version it was read at."""

    version: int
    kind: str
    text: str


class TextPreviewIn(BaseModel):
    """A text to check against a diagram."""

    text: str = Field(max_length=500_000)


class TextPreviewOut(BaseModel):
    """What applying a text would do: the problems found and, when there are none, every change in order."""

    version: int
    kind: str
    ok: bool
    issues: list[IssueOut]
    changes: list[ChangeOut]
    counts: dict[str, int]
    requires_confirmation: bool
    text: str


class TextApplyIn(BaseModel):
    """A text to apply. `version` is the diagram's (the optimistic lock); `confirm_removals` must be true when the text
    deletes records (`TextPreviewOut.requires_confirmation`)."""

    version: int
    text: str = Field(max_length=500_000)
    confirm_removals: bool = False


class TextApplyOut(BaseModel):
    """What an apply did: the changes made, the diagram's new version and the text as it now reads (new records have their
    codes)."""

    version: int
    kind: str
    changes: list[ChangeOut]
    counts: dict[str, int]
    text: str


class TextApplyError(Exception):
    """A step failed while applying; the whole text is rolled back.

    Attributes:
        line: The text line the step came from, if known.
        status_code: The HTTP status the rule gave.
    """

    def __init__(self, message: str, line: int | None, status_code: int) -> None:
        super().__init__(message)
        self.line = line
        self.status_code = status_code


@dataclass
class Step:
    """One unit of work in a plan.

    Attributes:
        phase: The order it runs in (lower first); steps of one phase run in the order they were planned.
        change: What the preview shows for it; `None` for a step that only supports another (a temporary rename).
        run: Carries it out; it raises `RuleError` when a rule refuses.
    """

    phase: int
    change: ChangeOut | None
    run: Callable[[], None]


@dataclass
class Plan:
    """The result of planning a text.

    Attributes:
        issues: The problems found; any error means nothing can be applied.
        steps: The steps, in the order planned.
        needs: The permission atoms the steps need (beyond the diagram's own, which the route checks).
    """

    issues: list[Issue] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    needs: set[str] = field(default_factory=set)

    def error(self, line: int, message: str, column: int = 0) -> None:
        """Adds an error."""
        self.issues.append(Issue(line, column, message))

    def warn(self, line: int, message: str) -> None:
        """Adds a warning."""
        self.issues.append(Issue(line, 0, message, "warning"))

    def add(self, phase: int, change: ChangeOut | None, run: Callable[[], None], need: str | None = None) -> None:
        """Adds a step, and the permission it needs."""
        self.steps.append(Step(phase, change, run))
        if need:
            self.needs.add(need)

    def add_group(self, phase: int, changes: list[ChangeOut], run: Callable[[], None], need: str | None = None) -> None:
        """Adds several changes that one action carries out: the first holds the action, the rest are shown with it."""
        for index, change in enumerate(changes):
            self.steps.append(Step(phase, change, run if index == 0 else (lambda: None)))
        if changes and need:
            self.needs.add(need)

    @property
    def ok(self) -> bool:
        """Whether no error was found."""
        return not any(i.severity == "error" for i in self.issues)

    @property
    def ordered(self) -> list[Step]:
        """The steps in the order they run."""
        return sorted(self.steps, key=lambda s: s.phase)

    @property
    def requires_confirmation(self) -> bool:
        """Whether a step deletes a record."""
        return any(s.change is not None and s.change.destructive for s in self.steps)

    @property
    def changes(self) -> list[ChangeOut]:
        """The changes to show, in the order they run."""
        return [s.change for s in self.ordered if s.change is not None]


def shown(value: Any) -> str | None:
    """A value as the preview shows it: text shortened, a flag as yes or no, nothing as `None`."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "yes" if value else "no"
    text = str(value)
    return text if len(text) <= _SHOWN_CHARS else text[:_SHOWN_CHARS] + "…"


def field_change(name: str, before: Any, after: Any) -> FieldChangeOut:
    """One field's change as the preview shows it."""
    return FieldChangeOut(field=name, before=shown(before), after=shown(after))


def issues_out(issues: list[Issue]) -> list[IssueOut]:
    """The problems as the API gives them, in text order."""
    return [IssueOut(line=i.line, column=i.column, message=i.message, severity=i.severity) for i in issues]


def counts_of(changes: list[ChangeOut]) -> dict[str, int]:
    """How many changes there are of each `action:record_type` (`create:element` and so on)."""
    counts: dict[str, int] = {}
    for change in changes:
        key = f"{change.action}:{change.record_type}"
        counts[key] = counts.get(key, 0) + 1
    return counts


def can_manage(db: Session, user: User, project: Project, permission: str) -> bool:
    """Whether the person holds the permission atom (the Architect role carries them all)."""
    try:
        require_architect(db, user, project, permission)
    except HTTPException:
        return False
    return True


def run_step(step: Step) -> None:
    """Runs a step, naming its text line in any refusal.

    Raises:
        TextApplyError: When a rule refuses.
    """
    try:
        step.run()
    except RuleError as error:
        raise TextApplyError(str(error), step.change.line if step.change else None, error.status_code) from error


class TypeIndex:
    """The vocabulary rows a project may use, found by name.

    Args:
        rows: The project's effective rows (`vocabulary.resolve_effective(...).rows`).
        stored: `{id: name}` of rows a record already holds that may no longer be in the list (a hidden default).
        db / model: When given, a name not found in either is read from the table (a record of another owner).
    """

    def __init__(self, rows: list[Any], stored: dict[uuid.UUID, str], db: Session | None = None, model: Any = None) -> None:
        self._db, self._model = db, model
        self._by_name: dict[str, list[Any]] = {}
        for row in rows:
            self._by_name.setdefault(row.name.casefold(), []).append(row)
        self._names = {row.id: row.name for row in rows}
        self._names.update({k: v for k, v in stored.items() if k not in self._names})
        self.label_names = sorted(row.name for row in rows)

    def name_of(self, type_id: uuid.UUID) -> str:
        """The name of a stored type, empty when unknown."""
        if type_id not in self._names and self._db is not None and self._model is not None:
            row = self._db.get(self._model, type_id)
            self._names[type_id] = row.name if row is not None else ""
        return self._names.get(type_id, "")

    def find(self, name: str) -> tuple[Any | None, str]:
        """The row called `name` (ignoring case) and an error sentence when there is none or it is ambiguous.

        A project's own row wins over an organisation row of the same name.
        """
        found = self._by_name.get(name.strip().casefold(), [])
        if len(found) > 1:
            own = [r for r in found if getattr(r, "project_id", None) is not None]
            found = own or found
        if len(found) == 1:
            return found[0], ""
        if found:
            return None, f"'{name}' names more than one type."
        shown_names = ", ".join(self.label_names[:12]) + (", …" if len(self.label_names) > 12 else "")
        return None, f"'{name}' is not a type this project can use. Available: {shown_names or 'none'}."


def pair_by_key(old: list[Any], new: list[Any]) -> tuple[dict[int, int], list[int], list[int]]:
    """Pairs items that have no code (notes) between what is stored and what the text says.

    An item equal on its key is paired first; the items left over are then paired in order, so an edited item is an update
    and not a delete and a create.

    Args:
        old: The key of each stored item, in order.
        new: The key of each item in the text, in order.

    Returns:
        `{new index: old index}`, the new indexes with no partner (to create) and the old indexes with no partner (to remove).
    """
    pairs: dict[int, int] = {}
    free_old = list(range(len(old)))
    loose: list[int] = []
    for index, key in enumerate(new):
        match = next((o for o in free_old if old[o] == key), None)
        if match is None:
            loose.append(index)
        else:
            pairs[index] = match
            free_old.remove(match)
    for index in list(loose):
        if free_old:
            pairs[index] = free_old.pop(0)
            loose.remove(index)
    return pairs, loose, free_old


def free_slots(
    boxes: list[tuple[float, float, float, float]], count: int, width: float, height: float, *, columns: int = 4, gap: float = 40.0,
) -> list[tuple[float, float]]:
    """Places for `count` new boxes: a grid of `columns` below everything already on the diagram, aligned to its left edge.

    Args:
        boxes: The existing boxes as `(x, y, width, height)`.
        count: How many places are wanted.
        width / height: The size of a new box.
        columns: Boxes per row.
        gap: Space between boxes and below the existing ones.
    """
    left = min((b[0] for b in boxes), default=0.0)
    top = max((b[1] + b[3] for b in boxes), default=-gap) + gap
    return [(left + (i % columns) * (width + gap), top + (i // columns) * (height + gap)) for i in range(count)]
