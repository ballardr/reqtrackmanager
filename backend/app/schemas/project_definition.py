"""
Module: schemas.project_definition

A project's position on each kind of policy it can define for itself: whether it may, and whether it shares its own
with child projects.
"""

from __future__ import annotations

from pydantic import BaseModel


class DefinitionKindOut(BaseModel):
    """One kind of project policy.

    Attributes:
        kind: The registered kind.
        label: Its formal name, lower case.
        allowed: Whether the project may define its own.
        decided_by: What does not allow it, when not allowed.
        inherits: When not allowed, whether the project still takes its parent project's rows.
        has_own: Whether the project holds rows of its own (kept, and not in effect, when not allowed).
        shared: Whether child projects that may not define their own can inherit the project's rows.
        can_share: Whether the caller may change `shared`.
        inheritable: Whether a project that may not define the kind can take a parent's rows; `False` for a kind that
            reaches child projects by its own targets, which has no sharing choice.
    """

    kind: str
    label: str
    allowed: bool
    decided_by: str | None = None
    inherits: bool = False
    has_own: bool
    shared: bool
    can_share: bool
    inheritable: bool = True


class ProjectDefinitionsOut(BaseModel):
    """A project's position on every kind.

    Attributes:
        controlled: Whether anything switched on for the organisation can limit what projects define.
        has_children: Whether any project is nested under this one.
        kinds: One entry per kind.
    """

    controlled: bool
    has_children: bool
    kinds: list[DefinitionKindOut]


class DefinitionSharingSet(BaseModel):
    """Whether child projects that may not define their own inherit the project's rows of a kind."""

    shared: bool
