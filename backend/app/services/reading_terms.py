"""
Module: services.reading_terms

The names of renamable record types in the terminology (C-C-03) of the project being read: a project that calls a
requirement a "Spec" reads "Spec" wherever the server names the record type.

Responsibilities:
- Hold, for one request, the terminology of the project named in its path, and only once an access check for that
  project has passed (`access_granted`), or the terminology a service reads under explicitly (`read_as`, `reading_as`).
- Give the name of a record type in those terms (`type_name`), and the same name inside a sentence (`type_noun`,
  `a_type_noun`).

Design decisions:
- The names are applied to the server's own names for the types, so they reach screens, files and the MCP server alike.
  Names a person typed (a requirement type, a rule), column headings and prose are not record type names and are left.
- A refused caller never reads a project's terms: nothing is loaded before a check for that same project succeeds.
- With no request, or outside a project, every name is the built-in one, as the screens read outside a project.
- The word forms mirror `frontend/src/i18n/terminology.ts`.

Dependencies: `models.project`.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project

_DEFAULT_TERMS = {
    "project": "project", "stage": "stage", "component": "component", "category": "category",
    "requirement": "requirement", "change_request": "change request",
}


@dataclass(frozen=True)
class _Term:
    """One renamable noun inside a record type's name, capitalised at the start of a name."""

    key: str
    plural: bool = False
    capital: bool = True


#: `(record type, the server's built-in name)` to the parts the name is built from.
_NAMES: dict[tuple[str, str], tuple[_Term | str, ...]] = {
    ("project", "Project"): (_Term("project"),),
    ("requirement", "Requirement"): (_Term("requirement"),),
    ("requirement", "Requirements"): (_Term("requirement", plural=True),),
    ("change_request", "Change request"): (_Term("change_request"),),
    ("change_request", "Change requests"): (_Term("change_request", plural=True),),
    ("project_stage", "Project stage"): (_Term("project"), " ", _Term("stage", capital=False)),
    ("project_stage", "Project stages"): (_Term("project"), " ", _Term("stage", plural=True, capital=False)),
    ("component_stage", "Component stage"): (_Term("component"), " ", _Term("stage", capital=False)),
    ("component_stage_state", "Component statuses"): (_Term("component"), " statuses"),
}


@dataclass
class _Reading:
    """What one request reads in. Shared by reference across the threads a request runs on."""

    project_id: uuid.UUID | None
    terms: Mapping[str, str] = field(default_factory=dict)
    loaded: bool = False


_reading: ContextVar[_Reading | None] = ContextVar("reading_terms", default=None)

_PROJECT_PATH = re.compile(r"/projects/([0-9a-fA-F-]{36})(?:/|$)")


def begin_request(path: str) -> Token:
    """Starts a request's reading, with no terms yet (call once per request, from the middleware).

    Args:
        path: The request path; its project id, if it names one, is the only project whose terms an access check
            may load.

    Returns:
        The token `end_request` takes.
    """
    found = _PROJECT_PATH.search(path)
    project_id = None
    if found:
        try:
            project_id = uuid.UUID(found.group(1))
        except ValueError:
            project_id = None
    return _reading.set(_Reading(project_id))


def end_request(token: Token) -> None:
    """Ends the reading `begin_request` started."""
    _reading.reset(token)


def _terms_of(db: Session, project_id: uuid.UUID) -> Mapping[str, str]:
    """The project's own terminology overrides (empty for an unknown project)."""
    return db.scalar(select(Project.terminology).where(Project.id == project_id)) or {}


def access_granted(db: Session, project_id: uuid.UUID) -> None:
    """Records that the caller passed an access check for `project_id`: when it is the project the request path names,
    its terms apply to the rest of the request. A check for any other project changes nothing."""
    reading = _reading.get()
    if reading is not None and not reading.loaded and reading.project_id == project_id:
        reading.terms = _terms_of(db, project_id)
        reading.loaded = True


def read_as(db: Session, project_id: uuid.UUID) -> None:
    """Applies `project_id`'s terms to the rest of the request, for a request that names its project outside the path.

    Call only after the caller's access to the project is established.
    """
    reading = _reading.get()
    if reading is not None:
        reading.terms = _terms_of(db, project_id)


@contextmanager
def reading_as(terms: Mapping[str, str] | None) -> Iterator[None]:
    """Reads in `terms` for the block: work for one project that has no request of its own (a background report)."""
    token = _reading.set(_Reading(None, dict(terms or {})))
    try:
        yield
    finally:
        _reading.reset(token)


def _current_terms() -> Mapping[str, str]:
    reading = _reading.get()
    return reading.terms if reading is not None else {}


def _word(term: _Term, terms: Mapping[str, str]) -> str:
    """One noun in its plural and capitalised form."""
    word = terms.get(term.key) or _DEFAULT_TERMS[term.key]
    if term.plural:
        word = f"{word[:-1]}ies" if re.search(r"[^aeiou]y$", word, re.IGNORECASE) else f"{word}s"
    return word[0].upper() + word[1:] if term.capital else word


def type_name(artefact_type: str, name: str) -> str:
    """The name of a record type in the terms being read.

    Args:
        artefact_type: The record type's key.
        name: The built-in name, singular or plural.

    Returns:
        The renamed name, or `name` unchanged for a type that cannot be renamed or when no term applies.
    """
    terms = _current_terms()
    parts = _NAMES.get((artefact_type, name))
    if not terms or parts is None:
        return name
    return "".join(part if isinstance(part, str) else _word(part, terms) for part in parts)


def type_noun(name: str) -> str:
    """A type's name as it reads inside a sentence: lower case, except that an abbreviation ("ECR") keeps its case."""
    return name if re.match(r"[A-Z]{2}", name) else name.lower()


def a_type_noun(name: str) -> str:
    """`type_noun` with its indefinite article: "a requirement", "an ECR", "a user story"."""
    noun = type_noun(name)
    if re.match(r"[A-Z]{2}", noun):
        an = bool(re.match(r"[AEFHILMNORSX]", noun))
    else:
        an = bool(re.match(r"[aeiou]", noun, re.IGNORECASE)) and not re.match(r"(eu|one\b|uni|use|usu|uti)", noun, re.IGNORECASE)
    return f"{'an' if an else 'a'} {noun}"
