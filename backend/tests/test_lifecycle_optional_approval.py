"""Tests for a record type that is in force before its approval (`services.lifecycles.optional_closing_approval`,
`registry.in_force_unapproved`): which definitions may leave their closing approval out, and what the path offers when a
project does. Definitions are built here, so no record type is needed."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import cast

from app.modules.registry import STATE_KIND_APPROVED, STATE_KIND_DRAFT, LifecycleDefinition, in_force_unapproved
from app.services.lifecycles import effective_moves, optional_closing_approval, validate_definition

_DEFINITION = LifecycleDefinition(
    label="Study", path=("draft", "concluded", "approved"),
    transitions={"draft": frozenset({"concluded"}), "concluded": frozenset({"approved", "draft"}), "approved": frozenset({"draft"})},
    labels={"draft": "Draft", "concluded": "Concluded", "approved": "Approved"},
    optional=("approved",), gated=("approved",),
    record_model=cast(type, SimpleNamespace(creator_id=None)),
    state_kinds={"draft": STATE_KIND_DRAFT, "concluded": STATE_KIND_APPROVED, "approved": STATE_KIND_APPROVED},
)


def _about_optional(definition: LifecycleDefinition) -> list[str]:
    """The problems reported about optional states and `unapproved_counts`."""
    return [p for p in validate_definition(definition) if "optional" in p or "unapproved_counts" in p]


def test_a_closing_approval_is_optional_only_after_a_step_the_record_is_in_force_in():
    assert optional_closing_approval(_DEFINITION, "approved") and _about_optional(_DEFINITION) == []
    not_in_force = replace(_DEFINITION, state_kinds={"draft": STATE_KIND_DRAFT, "approved": STATE_KIND_APPROVED})
    assert not optional_closing_approval(not_in_force, "approved")
    assert _about_optional(not_in_force), "turning that approval off would let a record through a gate"
    assert not optional_closing_approval(replace(_DEFINITION, gated=("concluded", "approved")), "approved")


def test_a_state_in_force_without_approval_is_told_apart_only_for_a_type_with_an_approval():
    assert in_force_unapproved(_DEFINITION) == {"concluded"}
    ungated = replace(_DEFINITION, gated=(), optional=())
    assert in_force_unapproved(ungated) == frozenset()
    assert _about_optional(replace(ungated, unapproved_counts=lambda db, project_id: True))


def test_a_turned_off_closing_approval_is_not_offered_and_nothing_is_reached_through_it():
    assert effective_moves(_DEFINITION, set(), "concluded") == {"draft": (), "approved": ()}
    assert effective_moves(_DEFINITION, {"approved"}, "concluded") == {"draft": ()}
    assert "draft" in effective_moves(_DEFINITION, {"approved"}, "approved"), "a record already there can still move on"
