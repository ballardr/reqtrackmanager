"""
Module: handle_rules

Pure rules for a person's handle (`@vanbergj`): the characters a handle may use, the organisation's generation rule (a
template of name parts and separators), accent folding and the candidates a rule yields, best first.

Responsibilities:
- Validate and normalise a typed handle (`normalise_handle`, `handle_problem`).
- Validate a generation rule and render it for a name (`rule_problem`, `render_rule`).
- Yield the candidates for a person: the rule's result, then numbered variants (`candidates`).
- Split a display name into given and family parts when none are stored (`split_display_name`).

Design decisions:
- No database and no framework, as `code_rules`: models and migrations import it.
- A handle is stored lower-case, so a plain comparison is case-insensitive.
- A result shorter than `MIN_LENGTH` falls back, in order, to the given and family names joined, the email name and
  `FALLBACK_BASE`, so every person receives a handle whatever their name looks like.
- A number is added by shortening the base so the whole stays within `MAX_LENGTH`.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass

MIN_LENGTH = 2
MAX_LENGTH = 32
MAX_RULE_LENGTH = 100
DEFAULT_RULE = "{family}{given:1}"
FALLBACK_BASE = "member"
MAX_NUMBER = 10_000

#: Rules offered as presets beside a free template.
RULE_PRESETS: tuple[str, ...] = ("{family}{given:1}", "{given}.{family}", "{given:1}{family}", "{email_name}")

#: Words no handle may be, as they would read as a role or a keyword in a picker or an import file.
RESERVED_HANDLES: frozenset[str] = frozenset({
    "admin", "administrator", "all", "anonymous", "api", "bot", "channel", "deleted", "everyone", "former", "group",
    "guest", "here", "me", "mcp", "none", "null", "org", "organisation", "organization", "owner", "project", "root",
    "server", "service", "support", "system", "team", "unassigned", "user", "users",
})

_HANDLE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_TOKEN = re.compile(r"\{(family|given|email_name)(?::(\d{1,2}))?\}")
_SEPARATORS = "._-"
_SPECIAL_LETTERS = str.maketrans({"ß": "ss", "ø": "o", "æ": "ae", "œ": "oe", "đ": "d", "ł": "l", "ı": "i", "þ": "th", "ð": "d"})


@dataclass(frozen=True)
class NameParts:
    """The inputs of a rule.

    Attributes:
        given: Given name (may be empty).
        family: Family name (may be empty).
        email: The account's email address; only the part before `@` is used.
    """

    given: str
    family: str
    email: str


def fold(value: str, *, keep: str = "") -> str:
    """Lower-cases `value`, folds accents (`é` to `e`) and keeps only `a-z`, `0-9` and the characters in `keep`.

    Args:
        value: Any text.
        keep: Extra characters that survive (separators for an email name).

    Returns:
        The folded text, possibly empty (for example for a name in a non-Latin script).
    """
    lowered = value.lower().translate(_SPECIAL_LETTERS)
    decomposed = unicodedata.normalize("NFKD", lowered)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return "".join(ch for ch in stripped if ch.isascii() and (ch.isalnum() or ch in keep))


def split_display_name(display_name: str) -> tuple[str, str]:
    """Splits a display name into `(given, family)`: the first word and the last word.

    Args:
        display_name: The name as shown, for example `Jane van Berg`.

    Returns:
        `("Jane", "Berg")`; a one-word name gives `(word, "")` and an empty one `("", "")`. The caller treats the
        result as a guess.
    """
    words = display_name.split()
    if not words:
        return "", ""
    if len(words) == 1:
        return words[0], ""
    return words[0], words[-1]


def normalise_handle(value: str) -> str:
    """The stored form of a typed handle: trimmed, a leading `@` removed, lower-case."""
    return value.strip().removeprefix("@").strip().lower()


def handle_problem(value: str) -> str | None:
    """Why `value` cannot be a handle, or `None` when it can.

    Args:
        value: A normalised handle (see `normalise_handle`).

    Returns:
        A message for the person, or `None`.
    """
    if not MIN_LENGTH <= len(value) <= MAX_LENGTH:
        return f"A handle has {MIN_LENGTH} to {MAX_LENGTH} characters."
    if not _HANDLE.match(value):
        return "A handle uses lower-case letters, digits, full stops, underscores and hyphens, and starts with a letter or digit."
    if value in RESERVED_HANDLES:
        return "This word is reserved and cannot be used as a handle."
    return None


def rule_problem(rule: str) -> str | None:
    """Why `rule` is not a usable generation rule, or `None` when it is.

    A rule is made of `{family}`, `{given}`, `{email_name}` and `{family:N}` / `{given:N}` (the first N letters),
    with `.`, `_` and `-` as the only literal characters.

    Args:
        rule: The template text.
    """
    if not rule or len(rule) > MAX_RULE_LENGTH:
        return f"The rule has 1 to {MAX_RULE_LENGTH} characters."
    rest = _TOKEN.sub("", rule)
    if any(ch not in _SEPARATORS for ch in rest):
        return "The rule may contain {family}, {given}, {email_name}, {family:N}, {given:N} and the separators . _ -"
    if not _TOKEN.search(rule):
        return "The rule needs at least one name part."
    for match in _TOKEN.finditer(rule):
        count = match.group(2)
        if match.group(1) == "email_name" and count is not None:
            return "{email_name} takes no length."
        if count is not None and not 1 <= int(count) <= MAX_LENGTH:
            return f"A length is between 1 and {MAX_LENGTH}."
    return None


def _clean(value: str) -> str:
    """Collapses repeated separators and trims them from both ends."""
    collapsed = re.sub(r"([._-])[._-]+", r"\1", value)
    return collapsed.strip(_SEPARATORS)


def render_rule(rule: str, parts: NameParts) -> str:
    """The base handle `rule` gives for `parts`, before any clash number and before the fallbacks.

    Args:
        rule: A valid rule (`rule_problem` is `None`).
        parts: The person's name parts.

    Returns:
        The folded result, trimmed of separators; possibly empty or too short.
    """
    given = fold(parts.given)
    family = fold(parts.family)
    email_name = fold(parts.email.split("@", 1)[0].split("+", 1)[0], keep=_SEPARATORS)

    def part(match: re.Match[str]) -> str:
        kind, count = match.group(1), match.group(2)
        text = {"given": given, "family": family, "email_name": email_name}[kind]
        return text[: int(count)] if count is not None else text

    return _clean(_TOKEN.sub(part, rule))[:MAX_LENGTH]


def with_number(base: str, number: int) -> str:
    """`base` with `number` appended, the base shortened to keep the whole within `MAX_LENGTH`."""
    suffix = str(number)
    return base[: MAX_LENGTH - len(suffix)].rstrip(_SEPARATORS) + suffix


def base_handle(rule: str, parts: NameParts) -> str:
    """The first usable base for a person: the rule's result, else a fallback, else `FALLBACK_BASE`.

    Args:
        rule: The organisation's rule.
        parts: The person's name parts.

    Returns:
        A base that satisfies `handle_problem`, or `FALLBACK_BASE` when nothing usable can be made.
    """
    options = (
        render_rule(rule, parts),
        _clean(fold(parts.given) + fold(parts.family))[:MAX_LENGTH],
        render_rule("{email_name}", parts),
    )
    for option in options:
        if handle_problem(option) is None:
            return option
    return FALLBACK_BASE


def candidates(rule: str, parts: NameParts) -> Iterator[str]:
    """Yields handles for a person, best first: the base, then the base with 2, 3, ... added.

    Args:
        rule: The organisation's rule.
        parts: The person's name parts.

    Yields:
        Valid handles, the caller taking the first one not already in use.
    """
    base = base_handle(rule, parts)
    yield base
    for number in range(2, MAX_NUMBER):
        numbered = with_number(base, number)
        if handle_problem(numbered) is None:
            yield numbered
