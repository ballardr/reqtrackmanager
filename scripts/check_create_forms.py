#!/usr/bin/env python3
"""
Module: check_create_forms

Fails when a create form drifts from what the style guide requires of the create form of a registered artefact
type, so the forms sweep cannot be undone one form at a time (docs/ux-style-guide.md, "Pattern: quick-link on
create", "Pattern: tags", "Pattern: save and activate", "Pattern: create and edit share one field group").

`scripts/create_form_registry.json` names, per artefact type, the file that holds its create form and what the form
carries. This script reads those files and fails when:
- a flag (`quick_link`, `tags`, `save_and_activate`) says a form has a control and the source does not render it, or
  says it omits one (the flag is then the reason, a non-empty string) and the source renders it;
- a type has no create form and gives no reason, or an edit form that is neither the same component, a component
  both forms import, nor a stated reason;
- a frontend file renders `QuickLinkField` or `TagField` but is neither a registered create form nor a shared
  field component named in `NOT_FORMS`, which is how a new create form is forced into the registry.

Whether every registered type has an entry, and whether a gated type offers Save and activate, is checked on the
backend (`backend/tests/test_create_form_registry.py`), which knows the registry and the approval gates.

Design notes:
- Source is read with regular expressions on the JSX tag names, the same way the neighbouring `check_*` scripts do.
- No baseline: every omission carries its reason in the registry.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"
REGISTRY = Path(__file__).resolve().parent / "create_form_registry.json"

# Files that render the controls but are not create forms: the controls themselves and the shared field components
# that compose them.
NOT_FORMS = {
    "components/QuickLinkField.tsx",
    "components/TagField.tsx",
    "components/ComponentField.tsx",
    "components/ReviewField.tsx",
    "components/ReferenceField.tsx",
    "modules/product_feedback/RequestersField.tsx",  # a requester field fixed to one link type, in create and edit
}

CONTROLS = {
    "quick_link": ("<QuickLinkField", "QuickLinkField"),
    "tags": ("<TagField", "TagField"),
}


def text_of(rel: str) -> str | None:
    """Returns the source of a frontend file by its path under `frontend/src`, or None when it is missing."""
    path = SRC / rel
    return path.read_text(encoding="utf-8") if path.is_file() else None


def check_flag(artefact: str, flag: str, value: object, source: str, token: str, control: str) -> list[str]:
    """Compares one flag with the source: True needs the control, a string reason needs its absence.

    Args:
        artefact: The registered type, for the message.
        flag: The registry key.
        value: `True`, `False` or a reason.
        source: The create form's source.
        token: The text that shows the control is rendered.
        control: The control's name, for the message.

    Returns:
        The problems found, empty when the flag matches the source.
    """
    present = token in source
    if value is True and not present:
        return [f"{artefact}: the create form has no {control}; add it or give the reason in the registry"]
    if isinstance(value, str) and present:
        return [f"{artefact}: the registry gives a reason for omitting {control} but the form renders it; set the flag true"]
    if isinstance(value, str) and not value.strip():
        return [f"{artefact}: the reason for omitting {control} is empty"]
    if value is False and flag != "save_and_activate":
        return [f"{artefact}: {flag} is false with no reason; give the reason as text"]
    return []


def check_entry(artefact: str, entry: dict) -> list[str]:
    """Checks one registry entry against the files it names.

    Args:
        artefact: The registered type.
        entry: Its registry entry.

    Returns:
        The problems found.
    """
    create = entry.get("create")
    if create is None:
        reason = entry.get("no_create_reason", "")
        return [] if str(reason).strip() else [f"{artefact}: no create form and no no_create_reason"]
    source = text_of(create)
    if source is None:
        return [f"{artefact}: create form {create} does not exist"]
    problems: list[str] = []
    for flag, (token, control) in CONTROLS.items():
        if flag not in entry:
            problems.append(f"{artefact}: the registry has no {flag} flag")
            continue
        problems += check_flag(artefact, flag, entry[flag], source, token, control)
    activate = entry.get("save_and_activate")
    if not isinstance(activate, bool):
        problems.append(f"{artefact}: save_and_activate must be true or false")
    elif activate and "onSaveAndActivate" not in source:
        problems.append(f"{artefact}: the registry says Save and activate is offered and the create form does not pass onSaveAndActivate")
    elif not activate and "onSaveAndActivate" in source:
        problems.append(f"{artefact}: the create form passes onSaveAndActivate but the registry says it is not offered")
    problems += check_edit(artefact, create, source, entry.get("edit"))
    return problems


def check_edit(artefact: str, create: str, create_source: str, edit: object) -> list[str]:
    """Checks that the edit form is the create form, shares a field group with it, or states why it does not exist.

    Args:
        artefact: The registered type.
        create: The create form's path.
        create_source: Its source.
        edit: `"same"`, a path, `{"shared_fields", "file"}` or `{"none": reason}`.

    Returns:
        The problems found.
    """
    if edit == "same":
        if "initial" not in create_source:
            return [f"{artefact}: the edit form is said to be the create form but {create} takes no `initial` value"]
        return []
    if isinstance(edit, dict) and "none" in edit:
        return [] if str(edit["none"]).strip() else [f"{artefact}: the reason there is no edit form is empty"]
    if isinstance(edit, dict) and "shared_fields" in edit:
        component, other = edit["shared_fields"], text_of(edit.get("file", ""))
        if other is None:
            return [f"{artefact}: edit file {edit.get('file')} does not exist"]
        tag = f"<{component}"
        missing = [name for name, source in ((create, create_source), (edit["file"], other)) if tag not in source]
        return [f"{artefact}: {name} does not render the shared field group {component}" for name in missing]
    return [f"{artefact}: the edit entry must be 'same', {{shared_fields, file}} or {{none: reason}}"]


def unregistered_forms(registered: set[str]) -> list[str]:
    """Lists frontend files that render a quick-link or tag field and are not a registered create form.

    Args:
        registered: The create-form paths in the registry.

    Returns:
        One problem per file.
    """
    problems = []
    for path in sorted(SRC.rglob("*.tsx")):
        rel = path.relative_to(SRC).as_posix()
        if rel.endswith(".stories.tsx") or rel in NOT_FORMS or rel in registered:
            continue
        source = path.read_text(encoding="utf-8")
        if "<QuickLinkField" in source or "<TagField" in source:
            problems.append(f"{rel}: renders QuickLinkField or TagField but is not a create form in scripts/create_form_registry.json")
    return problems


def find_problems() -> list[str]:
    """Runs every check against the registry and the frontend source.

    Returns:
        One message per problem; empty when the registry matches the source.
    """
    registry = {k: v for k, v in json.loads(REGISTRY.read_text(encoding="utf-8")).items() if not k.startswith("_")}
    problems: list[str] = []
    for artefact, entry in sorted(registry.items()):
        problems += check_entry(artefact, entry)
    problems += unregistered_forms({e["create"] for e in registry.values() if e.get("create")})
    return problems


def main() -> int:
    """Prints what failed.

    Returns:
        0 when the registry matches the source, 1 otherwise.
    """
    problems = find_problems()
    if problems:
        print("Create forms do not match scripts/create_form_registry.json:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("OK: every artefact type's create form matches the registry.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
