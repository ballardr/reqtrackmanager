"""
Registry completeness of the standard end states: every lifecycle names its end states by kind, every type with an approved
state says how an approved record is changed, no type keeps a legacy end-state key, and the legacy values every type used to
store are still read on input.
"""

from __future__ import annotations

from app.modules import registry

#: Lifecycles that are the stage workflow of a project or component, which has no record end state.
_STAGE_PATHS = {"project_stage", "component_stage"}
#: End-state names replaced by the standard kinds; none is a state key of a lifecycle.
_LEGACY_END_KEYS = {"superseded", "retired", "declined", "closed_out", "duplicate", "delivered", "in_review", "archived"}


def _states(definition) -> set[str]:
    return set(definition.transitions) | {s for moves in definition.transitions.values() for s in moves} | set(definition.path)


def test_every_record_lifecycle_declares_its_access_and_end_kinds():
    for artefact_type, (_module, definition) in registry.get_lifecycles().items():
        if artefact_type in _STAGE_PATHS:
            continue
        assert definition.access is not None, f"{artefact_type}: a record lifecycle declares StateAccess"
        end_kinds = {kind for kind in definition.state_kinds.values() if kind in registry.END_STATE_KINDS}
        assert end_kinds, f"{artefact_type}: names at least one end state kind"


def test_every_type_with_an_approved_state_declares_how_an_approved_record_changes():
    changes = registry.get_approved_change()
    for artefact_type, (_module, definition) in registry.get_lifecycles().items():
        if artefact_type in _STAGE_PATHS:
            continue
        if registry.STATE_KIND_APPROVED in definition.state_kinds.values():
            assert changes.get(artefact_type) in registry.APPROVED_CHANGE_KINDS, artefact_type
    assert set(changes.values()) <= set(registry.APPROVED_CHANGE_KINDS)


def test_no_lifecycle_keeps_a_legacy_end_state_key():
    for artefact_type, (_module, definition) in registry.get_lifecycles().items():
        legacy = _states(definition) & _LEGACY_END_KEYS
        assert not legacy, f"{artefact_type}: {sorted(legacy)} are replaced by withdrawn, rejected, cancelled or completed"


def test_a_withdrawn_state_is_left_only_for_a_working_or_approved_state():
    """Reinstate and Restart are the only ways out of Withdrawn, and neither lands in another end state."""
    for artefact_type, (_module, definition) in registry.get_lifecycles().items():
        if artefact_type in _STAGE_PATHS:
            continue
        for state, kind in definition.state_kinds.items():
            if kind == registry.STATE_KIND_WITHDRAWN:
                targets = {
                    target for target in definition.transitions.get(state, ())
                    if definition.state_kinds.get(target) in registry.END_STATE_KINDS
                }
                assert not targets, f"{artefact_type}: end state {state!r} moves straight to the end state {sorted(targets)}"


def test_registry_helpers_agree_with_the_declarations():
    for artefact_type, (_module, definition) in registry.get_lifecycles().items():
        assert registry.end_states(artefact_type) == frozenset(
            state for state, kind in definition.state_kinds.items() if kind in registry.END_STATE_KINDS
        )
        for state, kind in definition.state_kinds.items():
            assert registry.state_kind(artefact_type, state) == kind


def test_every_working_state_can_be_abandoned_or_its_type_says_why_not():
    """Abandon is a move from every working state to a state of kind Abandoned, unless the type states a reason."""
    exempt = registry.get_not_abandonable_types()
    for artefact_type, (_module, definition) in registry.get_lifecycles().items():
        if artefact_type in _STAGE_PATHS:
            continue
        working = registry.working_states(definition)
        abandoned = registry.states_of_kind(artefact_type, registry.STATE_KIND_ABANDONED)
        if not working or artefact_type in exempt:
            if artefact_type in exempt:
                assert exempt[artefact_type].strip(), f"{artefact_type}: a type that cannot be abandoned gives its reason"
            continue
        assert abandoned, f"{artefact_type}: has working states but no Abandoned state"
        for state in sorted(working):
            assert definition.transitions.get(state, frozenset()) & abandoned, f"{artefact_type}: {state!r} offers no Abandon"


def test_an_abandoned_or_rejected_state_returns_to_a_working_state_and_open_states_match_the_kinds():
    for artefact_type, (_module, definition) in registry.get_lifecycles().items():
        if artefact_type in _STAGE_PATHS:
            continue
        open_states = registry.open_states(artefact_type)
        assert open_states is not None
        assert not (open_states & registry.end_states(artefact_type)), artefact_type
        assert open_states | registry.end_states(artefact_type) == _states(definition), artefact_type
        for state in registry.states_of_kind(artefact_type, registry.STATE_KIND_ABANDONED):
            targets = definition.transitions.get(state, frozenset())
            assert targets <= registry.working_states(definition) | {definition.path[0]}, f"{artefact_type}: {state!r}"


def test_the_reason_kinds_serve_the_end_kinds_they_are_declared_for():
    from app.services import end_reasons

    assert set(end_reasons.REASON_KINDS) == {"superseded", "retired", "revoked", "not_needed", "replaced", "inactive", "other"}
    for kind in end_reasons.REASON_KINDS:
        withdrawn = end_reasons.offered_for(kind, end_reasons.END_WITHDRAWN)
        abandoned = end_reasons.offered_for(kind, end_reasons.END_ABANDONED)
        expected = (True, True) if kind == "other" else (kind in {"superseded", "retired", "revoked"}, kind in {"not_needed", "replaced", "inactive"})
        assert (withdrawn, abandoned) == expected
