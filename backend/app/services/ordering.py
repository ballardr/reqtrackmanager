"""
Module: services.ordering

Shared reordering of a person-ordered list, so every router moves an item in the same way.

Responsibilities:
- `target_index`: where a requested move (`schemas.project.OrderMove`) puts an item.
- `reassign_order`: gives a list's order numbers to its items in their new order.
- `move_ordered`: moves one row of a `sort_order`-ordered sibling group (components, categories, the organisation- and
  project-owned definition tables).
- `move_effective`: moves one entry of a project's merged type list, whose organisation entries take their place in the
  project from an override row.

Design decisions:
- Only the rows between the old and the new place are written. A group whose numbers repeat (left by earlier deletions) is
  numbered afresh, because exchanging equal numbers changes nothing.
- Nothing is committed: the caller writes its audit event and commits, so a move is one transaction.

External dependencies: SQLAlchemy, FastAPI (`HTTPException`).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.schemas.project import OrderMove

T = TypeVar("T")


@dataclass(frozen=True)
class OrderedMove:
    """What a move did.

    Attributes:
        row: The moved row, or `None` when the entry has no row of its own (an unmoved organisation default).
        moved: Whether the item's place changed; a move that leaves the order as it was records no audit event.
        detail: The audit detail: the instruction and the 1-based place the item has afterwards.
    """

    row: Any
    moved: bool
    detail: dict[str, Any] = field(default_factory=dict)


class OrderedEntry(Protocol):
    """An entry of a project's merged type list, as `move_effective` reads it."""

    @property
    def id(self) -> UUID: ...
    @property
    def display_order(self) -> int: ...


def target_index(current: int, count: int, move: OrderMove) -> int:
    """The 0-based index a move puts the item at.

    Args:
        current: The item's 0-based index.
        count: How many items the list has.
        move: The instruction. A direction at the end of the list leaves the item where it is.

    Raises:
        HTTPException: 400 if `position` is beyond the last item.
    """
    if move.position is not None:
        if move.position > count:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"position must be between 1 and {count}.")
        return move.position - 1
    return min(max(current + (-1 if move.direction == "up" else 1), 0), count - 1)


def reassign_order(
    items: Sequence[T], current: int, target: int, order_of: Callable[[T], int], set_order: Callable[[T, int], None],
) -> None:
    """Moves the item at `current` to `target` by giving the list's order numbers to the items in their new order.

    Args:
        items: The list in its present order.
        current: The moving item's index.
        target: The index it takes.
        order_of: Reads an item's order number.
        set_order: Stores an item's new order number; called only for an item whose number changes.
    """
    numbers = [order_of(item) for item in items]
    if len(set(numbers)) < len(numbers):
        numbers = list(range(len(items)))
    after = list(items)
    after.insert(target, after.pop(current))
    for item, number in zip(after, numbers, strict=True):
        if order_of(item) != number:
            set_order(item, number)


def move_detail(move: OrderMove, target: int) -> dict[str, Any]:
    """The audit detail of a move: the instruction that was sent and the 1-based place it led to."""
    return {"direction": move.direction, "position": move.position, "new_position": target + 1}


def move_ordered(db: Session, model, scope_conditions: list, item_id: UUID, move: OrderMove) -> OrderedMove:
    """Moves one row among its siblings (C-E-01/C-E-02). Flushed, not committed.

    Args:
        db: Active database session.
        model: The SQLAlchemy model class being reordered.
        scope_conditions: SQLAlchemy filter expressions identifying the
            sibling group `item_id` is ordered within (e.g. same
            `project_id` for components, same `organization_id` for
            project statuses).
        item_id: The row being moved.
        move: One place up or down, or a 1-based position. A direction at the end of the group changes nothing.

    Returns:
        The row, whether its place changed, and the audit detail.

    Raises:
        HTTPException: 404 if `item_id` is not among the scoped siblings; 400 if the position is beyond the last one.
    """
    items = db.scalars(select(model).where(*scope_conditions).order_by(model.sort_order, model.id)).all()
    current = next((i for i, it in enumerate(items) if it.id == item_id), None)
    if current is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found.")
    target = target_index(current, len(items), move)
    reassign_order(items, current, target, lambda it: it.sort_order, lambda it, number: setattr(it, "sort_order", number))
    db.flush()
    return OrderedMove(items[current], target != current, move_detail(move, target))


def move_effective(
    db: Session, *, entries: Sequence[OrderedEntry], project_model, project_id: UUID, type_ref_id: UUID, move: OrderMove,
) -> OrderedMove:
    """Moves one entry of a project's merged type list. Flushed, not committed.

    The place of an organisation entry is kept on its row in the project (`display_order_override`), which is created for an
    entry whose number changes. Entries outside the moved range keep their numbers and get no row.

    Args:
        db: Active database session.
        entries: The project's effective list in its present order (hidden entries left out).
        project_model: The project-tier table (`project_id`, `org_type_id`, `display_order_override`, `is_enabled`).
        project_id: The project whose list changes.
        type_ref_id: An entry's id, or the id of the organisation type behind it.
        move: The instruction.

    Returns:
        The entry's project row (`None` for an organisation entry that did not move), whether its place changed, and the
        audit detail.

    Raises:
        LookupError: If the id is not in the list.
        HTTPException: 400 if the position is beyond the last entry.
    """
    ids = [e.id for e in entries]
    if type_ref_id not in ids:
        standing = db.scalar(select(project_model.id).where(
            project_model.project_id == project_id, project_model.org_type_id == type_ref_id,
        ))
        if standing is None or standing not in ids:
            raise LookupError("The type is not in this project's list.")
        type_ref_id = standing
    current = ids.index(type_ref_id)
    target = target_index(current, len(entries), move)
    if target == current:
        return OrderedMove(db.get(project_model, type_ref_id), False, move_detail(move, target))
    numbers: dict[UUID, int] = {}
    reassign_order(entries, current, target, lambda e: e.display_order, lambda e, number: numbers.update({e.id: number}))
    rows = {
        r.id: r for r in db.scalars(
            select(project_model).where(project_model.project_id == project_id, project_model.id.in_(numbers))
            .order_by(project_model.id)
        )
    }
    org_ids = [i for i in numbers if i not in rows]
    if org_ids:
        # A concurrent request may insert the same row first: the conflict is ignored and the row read back.
        db.execute(
            pg_insert(project_model).on_conflict_do_nothing(),
            [{"project_id": project_id, "org_type_id": i, "is_enabled": True} for i in org_ids],
        )
        rows.update({
            r.org_type_id: r for r in db.scalars(
                select(project_model).where(project_model.project_id == project_id, project_model.org_type_id.in_(org_ids))
                .order_by(project_model.id)
            )
        })
    for entry_id, number in numbers.items():
        rows[entry_id].display_order_override = number
    db.flush()
    return OrderedMove(rows[type_ref_id], True, move_detail(move, target))
