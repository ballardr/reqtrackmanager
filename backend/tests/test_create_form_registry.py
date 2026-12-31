"""Tests for the create-form registry (`scripts/create_form_registry.json`), the frontend forms harness's list of what each
registered artefact type's create form carries.

Covers: every registered type has an entry (so a new type must say what its create form is or why it has none), no entry
names an unregistered type, a type that offers Save and activate has no approval gate (a second person's approval is never
skipped by a convenience button), and every omission of the quick-link or tag field carries a reason. The frontend half
(the named files really render the controls) is `scripts/check_create_forms.py`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.modules.registry import (
    get_all_registered_artefact_types,
    get_lifecycles,
    get_module_approval_gates,
    get_record_table_providers,
)

REGISTRY_PATH = Path(__file__).resolve().parents[2] / "scripts" / "create_form_registry.json"


@pytest.fixture(scope="module")
def registry() -> dict[str, dict]:
    """The registry without its `_comment` key. Skips where only `backend/` is present (the backend image)."""
    if not REGISTRY_PATH.is_file():
        pytest.skip("repository checkout not available (backend-only image)")
    raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    return {key: value for key, value in raw.items() if not key.startswith("_")}


def _is_gated(artefact_type: str) -> bool:
    """Whether a record of the type needs a second person's approval to leave Draft (any of the three places a type says so)."""
    lifecycles = get_lifecycles()
    if artefact_type in lifecycles and lifecycles[artefact_type][1].gated:
        return True
    if artefact_type in get_module_approval_gates():
        return True
    provider = get_record_table_providers().get(artefact_type)
    return bool(provider and provider.approval_gated)


def test_every_registered_type_has_an_entry(registry):
    """A new artefact type ships its create form's entry (or the reason it has no create form) in the same change."""
    missing = sorted(get_all_registered_artefact_types() - set(registry))
    assert not missing, f"scripts/create_form_registry.json has no entry for: {missing}"


def test_no_entry_names_an_unregistered_type(registry):
    """An entry for a type that no longer exists is removed with it."""
    unknown = sorted(set(registry) - get_all_registered_artefact_types())
    assert not unknown, f"scripts/create_form_registry.json names unregistered types: {unknown}"


def test_a_gated_type_never_offers_save_and_activate(registry):
    """Segregation of duties: a type with an approval gate is never activated by a create form's convenience button."""
    offered = [name for name, entry in registry.items() if entry.get("save_and_activate") is True]
    gated = [name for name in offered if _is_gated(name)]
    assert not gated, f"Save and activate is offered for gated types: {gated}"


def test_the_gate_check_recognises_a_gated_type():
    """Guards the check above: it must see the requirement and the decision as gated, or it would pass for any registry."""
    assert _is_gated("requirement")
    assert _is_gated("decision")
    assert not _is_gated("architecture_element")


def test_every_omission_has_a_reason(registry):
    """A quick-link or tag field left out is stated as a reason, never as a bare false; a missing form says why."""
    for name, entry in registry.items():
        if entry.get("create") is None:
            assert str(entry.get("no_create_reason", "")).strip(), f"{name}: no create form and no reason"
            continue
        for flag in ("quick_link", "tags"):
            value = entry.get(flag)
            assert value is True or (isinstance(value, str) and value.strip()), f"{name}: {flag} is neither true nor a reason"
