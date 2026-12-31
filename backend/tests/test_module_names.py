"""
Module: test_module_names

Pins the wording rules for the names a module registers and a person reads: navigation entries, sub-components,
configuration sections, role display names and lifecycle state labels.

Rules (docs/ux-style-guide.md, "Pattern: names and labels"):
- A label is in sentence case: only the first word is capitalised, apart from acronyms and the words in `PROPER`.
  A label that is a module's own name (a navigation entry or settings group that stands for the module) keeps the
  module name's capitals.
- A navigation entry that names a list is plural.
- A role display name spells out "Organisation" and uses no other abbreviation of it.
- State labels for one idea share one wording across record types.

The registry is read in-process, so no test depends on database state.
"""

from __future__ import annotations

import re

from app.modules.registry import get_lifecycles, get_module_registry

#: Words that keep their capital inside a label: product and proper names.
PROPER = frozenset({"Structurizr", "Mermaid", "Jira", "ServiceNow", "Gitea", "OpenID", "Markdown"})

#: A navigation entry that is not a plural list: it names an area, or a group of people.
NAV_NOT_PLURAL = frozenset({"People", "Traceability", "Strategy"})

#: A sub-component that is a view or an area rather than a list of records.
SUBCOMPONENT_NOT_PLURAL = frozenset({"Governance health", "Cross-project traceability", "Organisation-level request inbox"})

#: Wording that one idea must not be spelt two ways, `{label: required wording}`.
STATE_LABEL_WORDING = {"In review": "Under review", "Declined": "Rejected", "Ready for Decision": "Ready for decision"}


def is_sentence_case(label: str, *, allowed: frozenset[str] = frozenset()) -> bool:
    """Whether `label` capitalises only its first word, apart from acronyms, `PROPER` words and `allowed` phrases.

    Args:
        label: The text a person reads.
        allowed: Exact labels exempt from the rule (a module's own name).

    Returns:
        True when every later word is lower case, an acronym, a number or a proper name.
    """
    if label in allowed:
        return True
    for word in re.split(r"[ /]", label)[1:]:
        core = word.strip("(),:;")
        if not core or core == "&" or core in PROPER:
            continue
        if core[0].isupper() and not (core.isupper() and len(core) > 1):
            return False
    return True


def _module_names() -> frozenset[str]:
    return frozenset(m.name for m in get_module_registry().values())


def test_navigation_entries_are_plural_sentence_case_or_the_module_name() -> None:
    """Every rail entry is a plural list name in sentence case, or the module's own name."""
    names = _module_names()
    bad = []
    for key, module in get_module_registry().items():
        manifest = module.frontend_manifest
        if manifest is None:
            continue
        for entry in manifest.all_nav_entries():
            label = entry.nav_label
            if not is_sentence_case(label, allowed=names):
                bad.append(f"{key}: '{label}' is not sentence case")
            elif label not in names and label not in NAV_NOT_PLURAL and not label.endswith("s"):
                bad.append(f"{key}: '{label}' is not plural")
            group = entry.group
            if group is not None and label not in {group.label} | NAV_NOT_PLURAL and not is_sentence_case(group.label, allowed=names):
                bad.append(f"{key}: group '{group.label}' is not sentence case")
    assert not bad, bad


def test_sub_component_names_are_plural_sentence_case() -> None:
    """Every sub-component name is sentence case, and plural where it names a list of records."""
    bad = []
    for key, module in get_module_registry().items():
        for sub in module.sub_components:
            if not is_sentence_case(sub.name):
                bad.append(f"{key}: '{sub.name}' is not sentence case")
            elif sub.name not in SUBCOMPONENT_NOT_PLURAL and not sub.name.endswith("s"):
                bad.append(f"{key}: '{sub.name}' is not plural")
    assert not bad, bad


def test_configuration_section_names_are_sentence_case() -> None:
    """Every configuration section a module reads out is named in sentence case."""
    bad = [
        f"{key}: '{section.name}'"
        for key, module in get_module_registry().items()
        for section in module.configuration_sections
        if not is_sentence_case(section.name)
    ]
    assert not bad, bad


def test_role_display_names_spell_out_organisation() -> None:
    """A role display name never abbreviates Organisation, so one role reads the same on every screen."""
    bad = [
        f"{key}.{role.role_key}: '{role.name}'"
        for key, module in get_module_registry().items()
        for role in module.roles
        if re.search(r"\bOrgs?\b", role.name)
    ]
    assert not bad, bad


def test_state_labels_share_one_wording_and_sentence_case() -> None:
    """A lifecycle state label is sentence case and never one of the retired wordings of the same idea."""
    bad = []
    for artefact_type, (_key, definition) in get_lifecycles().items():
        for state, label in definition.labels.items():
            if label in STATE_LABEL_WORDING:
                bad.append(f"{artefact_type}.{state}: '{label}' should read '{STATE_LABEL_WORDING[label]}'")
            elif not is_sentence_case(label):
                bad.append(f"{artefact_type}.{state}: '{label}' is not sentence case")
            elif "re-assess" in label.lower():
                bad.append(f"{artefact_type}.{state}: '{label}' should read 'reassessment'")
    assert not bad, bad


def test_the_sentence_case_rule_itself() -> None:
    """The rule accepts sentence case, acronyms and exempt phrases, and refuses Title Case."""
    assert is_sentence_case("Pain point types")
    assert is_sentence_case("Export OIDC settings")
    assert is_sentence_case("Risk Management", allowed=frozenset({"Risk Management"}))
    assert not is_sentence_case("Pain Point Types")
    assert not is_sentence_case("Workflow Settings")
