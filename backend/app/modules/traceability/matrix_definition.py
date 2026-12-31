"""
Module: modules.traceability.matrix_definition

The shape of a traceability matrix, and its parsing, validation and serialisation. It touches no database.

A matrix definition names the records of its first column (`rows`) and one to five further columns (`levels`), each
reached from the column before it by links:

    {"rows": {"artefact_type": "requirement", "subtype": "Business", "applies_when": null},
     "levels": [{"label": "", "targets": [{"artefact_type": "requirement", "subtype": "Project"}],
                 "link_types": {"mode": "types", "ids": ["..."]}, "direction": "incoming", "projects": []}]}

Responsibilities:
- Parse a stored or submitted document into frozen dataclasses, rejecting a malformed one with the place of the fault
  (`parse`), and serialise them back to the canonical JSON (`to_json`).

Design decisions:
- A level reuses a rule's link requirement vocabulary (link types, targets, project limit, `rule_tree`), so a matrix and
  a rule describe the same links in the same words. The direction adds `either`, since a matrix reads a relationship and
  does not require it to run one way.
- `rows.applies_when` is a rule's scope tree, so a matrix can be limited exactly as a rule can.
- A matrix with one level can also be shown as a grid of rows against columns; with more it is a chain table only.
- Link types are stored by id and types by key, never by name, so a rename changes nothing; bundles translate link types
  to names.

Dependencies: `rule_tree`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from app.modules.traceability import rule_tree
from app.modules.traceability.rule_tree import LinkProject, LinkTypes, Node, RuleTreeError, Target, Vocabulary

SCHEMA_VERSION = 1
MAX_LEVELS = 5
MAX_LABEL = 120

Direction = Literal["outgoing", "incoming", "either"]
DIRECTIONS: tuple[Direction, ...] = ("outgoing", "incoming", "either")


@dataclass(frozen=True)
class Rows:
    """The records of the first column.

    Attributes:
        artefact_type: Their record type.
        subtype: A sub-type they are limited to, or `None`.
        applies_when: A scope tree they must satisfy, or `None`.
    """

    artefact_type: str
    subtype: str | None = None
    applies_when: Node | None = None


@dataclass(frozen=True)
class Level:
    """One further column, reached from the column before it.

    Attributes:
        targets: The record types (and sub-types) the column holds.
        link_types: The links that reach them.
        direction: `outgoing` follows links the previous record is the source of, `incoming` links it is the target of,
            `either` both.
        label: The column heading; empty for a generated one.
        projects: Where the reached record may be (`rule_tree.LINK_PROJECTS`); empty for no limit.
    """

    targets: tuple[Target, ...]
    link_types: LinkTypes
    direction: Direction = "either"
    label: str = ""
    projects: tuple[LinkProject, ...] = ()


@dataclass(frozen=True)
class Matrix:
    """A parsed definition."""

    rows: Rows
    levels: tuple[Level, ...]


def _mapping(raw: Any, path: str) -> Mapping[str, Any]:
    if not isinstance(raw, Mapping):
        raise RuleTreeError("A matrix part must be an object.", path)
    return raw


def _optional_text(raw: Any, path: str, what: str, *, high: int) -> str:
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise RuleTreeError(f"{what} must be text.", path)
    cleaned = raw.strip()
    if len(cleaned) > high:
        raise RuleTreeError(f"{what} must be at most {high} characters.", path)
    return cleaned


def _parse_rows(raw: Any, vocab: Vocabulary | None, fields: Mapping[str, Any] | None) -> Rows:
    entry = _mapping(raw, "rows")
    artefact_type = _optional_text(entry.get("artefact_type"), "rows", "The record type", high=64)
    if not artefact_type or (vocab is not None and artefact_type not in vocab.artefact_types):
        raise RuleTreeError("A matrix needs a record type for its first column.", "rows")
    subtype = _optional_text(entry.get("subtype"), "rows", "The sub-type", high=rule_tree.MAX_TEXT_VALUE)
    scope_vocab = None if vocab is None or fields is None else Vocabulary(
        artefact_types=vocab.artefact_types, fields=fields, link_type_ids=vocab.link_type_ids, source_type=artefact_type,
    )
    return Rows(artefact_type, subtype or None, rule_tree.parse_applies_when(entry.get("applies_when"), scope_vocab))


def _parse_level(raw: Any, position: int, vocab: Vocabulary | None) -> Level:
    path = f"levels.{position}"
    entry = _mapping(raw, path)
    direction = entry.get("direction", "either")
    if direction not in DIRECTIONS:
        raise RuleTreeError("The direction must be outgoing, incoming or either.", path)
    return Level(
        targets=rule_tree.parse_targets(entry.get("targets"), path, vocab, conditions=False),
        link_types=rule_tree.parse_link_types(entry.get("link_types"), path, vocab), direction=direction,
        label=_optional_text(entry.get("label"), path, "A column heading", high=MAX_LABEL),
        projects=rule_tree.parse_projects(entry.get("projects") or None, path),
    )


def parse(raw: Any, vocab: Vocabulary | None = None) -> Matrix:
    """Parses a definition document.

    Args:
        raw: The document.
        vocab: What it may name (record types, link types, condition fields); `None` parses structurally only, so a
            stored definition whose type has since gone still loads. `vocab.source_type` is ignored.

    Raises:
        RuleTreeError: If the document is malformed, too large or names something unknown.
    """
    entry = _mapping(raw, "")
    rows = _parse_rows(entry.get("rows"), vocab, None if vocab is None else vocab.fields)
    levels = entry.get("levels")
    if not isinstance(levels, list | tuple) or not 1 <= len(levels) <= MAX_LEVELS:
        raise RuleTreeError(f"A matrix has 1 to {MAX_LEVELS} columns after the first.", "levels")
    return Matrix(rows, tuple(_parse_level(level, i, vocab) for i, level in enumerate(levels)))


def to_json(matrix: Matrix) -> dict[str, Any]:
    """The canonical document of a definition, as stored and returned by the API."""
    levels: list[dict[str, Any]] = []
    for level in matrix.levels:
        link_types: dict[str, Any] = {"mode": level.link_types.mode}
        if level.link_types.mode == "types":
            link_types["ids"] = [str(i) for i in level.link_types.ids]
        levels.append({
            "label": level.label, "direction": level.direction, "link_types": link_types,
            "targets": [{"artefact_type": t.artefact_type, "subtype": t.subtype} for t in level.targets],
            "projects": list(level.projects),
        })
    return {
        "rows": {
            "artefact_type": matrix.rows.artefact_type, "subtype": matrix.rows.subtype,
            "applies_when": None if matrix.rows.applies_when is None else rule_tree.to_json(matrix.rows.applies_when),
        },
        "levels": levels,
    }


def record_types(matrix: Matrix) -> set[str]:
    """Every record type the matrix names."""
    return {matrix.rows.artefact_type, *(t.artefact_type for level in matrix.levels for t in level.targets)}
