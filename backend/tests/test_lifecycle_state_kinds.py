"""Registry completeness of `LifecycleDefinition.state_kinds`: the states a rule reads as approved. Every type with a gated
state names it as approved, every kind and state named exists, and a type with no approval concept names none (a rule
never judges it as approved or not approved)."""

from __future__ import annotations

from app.modules import registry


def test_every_gated_state_is_an_approved_state():
    for artefact_type, (_module, definition) in registry.get_lifecycles().items():
        for state in definition.gated:
            assert definition.state_kinds.get(state) == registry.STATE_KIND_APPROVED, (
                f"{artefact_type}: the gated state {state!r} must be mapped to the kind {registry.STATE_KIND_APPROVED!r} in "
                "LifecycleDefinition.state_kinds"
            )


def test_every_state_kind_names_a_state_of_the_type_and_a_known_kind():
    for artefact_type, (_module, definition) in registry.get_lifecycles().items():
        states = set(definition.transitions) | {s for moves in definition.transitions.values() for s in moves} | set(definition.path)
        for state, kind in definition.state_kinds.items():
            assert state in states, f"{artefact_type}: state_kinds names {state!r}, which is not a state of the type"
            assert kind in registry.STATE_KINDS, f"{artefact_type}: {kind!r} is not a known state kind"


def test_a_type_without_a_gated_state_is_not_judged():
    for artefact_type, (_module, definition) in registry.get_lifecycles().items():
        if not definition.gated:
            assert registry.approved_states(artefact_type) is None, artefact_type
            assert not definition.state_kinds, f"{artefact_type} has no gated state, so it has no approval to map"


def test_the_approved_states_of_types_whose_records_stay_in_force_after_approval():
    assert registry.approved_states("requirement") == {"approved"}
    assert registry.approved_states("strategy") == {"approved", "active"}
    assert registry.approved_states("decision") == {"approved"}
    assert "superseded" not in (registry.approved_states("strategy") or set())
    assert registry.approved_states("requirement_action") is None
    assert registry.approved_states("no_such_type") is None
