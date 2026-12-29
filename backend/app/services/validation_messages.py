"""
Module: services.validation_messages

Turns the errors of a refused request (pydantic's list) into sentences a person can act on.

Responsibilities:
- `sentence(error)`: one error as a sentence that names its field, such as "Title must not be blank."
- `summary(errors)`: the sentences of a response, limited in number.

Design decisions:
- Written once on the server and returned beside FastAPI's `detail` list, so the browser, the MCP server and a row of a CSV
  import show the same words.
- The refused value is never part of a sentence: it may be a secret or a personal detail, and may be very long.

Dependencies: none beyond pydantic's error shape (`type`, `loc`, `msg`, `ctx`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

#: The parts of a location that say where the request carried the field, not which field it is.
_CONTAINERS = frozenset({"body", "query", "path", "header", "cookie"})
#: The most sentences one response gives.
MAX_SENTENCES = 5


def _field(loc: Iterable[Any]) -> str:
    """The field a location names, in words: `("body", "levels", 0, "name")` is "Levels 1 name"."""
    parts = [str(part + 1) if isinstance(part, int) else str(part).replace("_", " ").strip() for part in loc]
    if parts and parts[0] in _CONTAINERS:
        parts = parts[1:]
    text = " ".join(part for part in parts if part)
    return text[:1].upper() + text[1:]


def sentence(error: Mapping[str, Any]) -> str:
    """One validation error as a sentence.

    Args:
        error: An entry of pydantic's `errors()`.

    Returns:
        A sentence naming the field, without the refused value.
    """
    field = _field(error.get("loc", ())) or "The request"
    kind, context = error.get("type"), error.get("ctx") or {}
    if kind == "string_too_short" and context.get("min_length") == 1:
        return f"{field} must not be blank."
    if kind == "string_too_long":
        return f"{field} can have at most {context.get('max_length')} characters."
    if kind == "missing":
        return f"{field}: a value is required."
    message = str(error.get("msg", "is not valid")).removeprefix("Value error, ").rstrip(".")
    return f"{message}." if kind == "value_error" else f"{field}: {message}."


def summary(errors: Iterable[Mapping[str, Any]]) -> str:
    """The sentences of every error, at most `MAX_SENTENCES`, without repeats.

    Args:
        errors: pydantic's `errors()`.

    Returns:
        The sentences separated by a space.
    """
    return " ".join(list(dict.fromkeys(sentence(error) for error in errors))[:MAX_SENTENCES])
