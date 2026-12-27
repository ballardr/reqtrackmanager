"""
Module: modules.traceability.policy_wording

Formal wording of the policy rows a governance profile or a project holds, for the readable policy summary.

Responsibilities:
- Turn one exported policy row of each kind (the rows `ProfileContributor.export_rows` returns) into a short sentence that
  says what it requires, sets or locks, and name the record type, role, group and level as a person reads them.
- Word a profile's mode and reach.

Design decisions:
- Every function reads the exported row, never the table, so the summary and the policy file cannot disagree.
- A value a function does not know is shown as it is stored rather than left out, so a row added to a kind is still
  stated before its wording is written.
- The wording follows the glossary (Enforced, Default and Opt-in profiles; Note, Warning and Blocking levels).

Dependencies: `modules.registry` (record type labels), `modules.traceability.labels`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.modules import registry
from app.modules.traceability.labels import RULE_LEVEL_LABEL

MODE_LABEL: dict[str, str] = {"enforced": "Enforced", "default": "Default", "opt_in": "Opt-in"}
_ENFORCEMENT_LABEL = {
    "module": {"check": "reported only", "apply": "turned on once", "lock": "turned on and locked"},
    "setting": {"check": "reported only", "apply": "set once", "lock": "set and locked"},
    "type": {"check": "reported only", "apply": "added once", "lock": "added and kept"},
}
_APPROVAL_CHECK_LABEL = {
    "off": "no approval", "manual": "manual approvals", "automatic": "automatic approvals", "both": "manual and automatic approvals",
}
_STAGE_MODE_LABEL = {"default": "the workflow new stages start in", "restrict": "the only workflow the project may use"}
_OPERATOR_LABEL = {
    "equals": "is", "not_equals": "is not", "in": "is one of", "not_in": "is not one of", "gte": "is at least",
    "lte": "is at most", "gt": "is more than", "lt": "is less than", "is_empty": "is empty", "is_not_empty": "is not empty",
}


def words(value: Any) -> str:
    """A stored key as words: `only_approvers` becomes `Only approvers`; a value that is not text is shown as it is."""
    text = str(value if value is not None else "")
    return text.replace("_", " ").replace(":", " ").strip().capitalize()


def type_label(artefact_type: Any, subtype: Any = None) -> str:
    """The record type's label, with the sub-type after a slash when the row is limited to one."""
    if not artefact_type:
        return "Every record type"
    label = registry.get_artefact_type_label(str(artefact_type))
    return f"{label} / {subtype}" if subtype else label


def _list(values: Sequence[str]) -> str:
    """Values as `A, B and C`."""
    items = [v for v in values if v]
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _role(role: Mapping[str, Any]) -> str:
    """A role of an approval or required-group row."""
    return str(role.get("name")) if role.get("name") else words(role.get("key"))


def _sentence(text: str) -> str:
    """`text` ended with a full stop."""
    return text if text.endswith(".") else f"{text}."


def describe_required_group(row: Mapping[str, Any]) -> str:
    """The group a profile requires in every project it reaches, and the project roles it holds there."""
    name = row.get("org_group") or row.get("group_name") or "A group"
    roles = _list([_role(r) for r in row.get("roles") or []])
    return _sentence(f"Requires the group {name} in each project{f', whose members hold {roles}' if roles else ''}")


def describe_lifecycle(row: Mapping[str, Any]) -> str:
    """A required lifecycle state, the ban on skipping steps, or a stale-record threshold."""
    kind = row.get("kind")
    if kind == "skip":
        return "Forbids skipping steps of a record's lifecycle."
    if kind == "stale":
        text = f"{type_label(row.get('artefact_type') or None)}: reminder after {row.get('remind_after_days')} days without activity"
        if row.get("abandon_after_days"):
            reason = f" (reason: {row['abandon_reason']})" if row.get("abandon_reason") else ""
            text += f"; automatic abandon after {row['abandon_after_days']} days{reason}"
        if row.get("post_comment"):
            text += "; the reminder is also posted as a comment"
        return _sentence(text)
    states = _list([words(s) for s in row.get("states") or []])
    return _sentence(f"{type_label(row.get('artefact_type'))}: keeps the state {states} switched on")


def describe_stage_workflow(row: Mapping[str, Any]) -> str:
    """The stage workflow a profile requires and how it binds."""
    how = _STAGE_MODE_LABEL.get(str(row.get("mode")), words(row.get("mode")))
    return _sentence(f"Requires the stage workflow {row.get('workflow')} as {how}")


def describe_approval(row: Mapping[str, Any]) -> str:
    """Who may approve a record type, and whether only they may."""
    holders = [f"the role {_role(r)}" for r in row.get("roles") or []]
    holders += [f"the group {g.get('name')}" for g in row.get("groups") or []]
    text = f"{type_label(row.get('artefact_type'), row.get('subtype'))}: approval by {_list(holders) or 'the usual approvers'}"
    if row.get("only_these_may_approve"):
        text += "; only these may approve"
    if row.get("artefact_type") != "change_request" and not row.get("covers_change_requests", True):
        text += "; change requests are not covered"
    return _sentence(text)


def describe_review(row: Mapping[str, Any]) -> str:
    """The review interval, reminder lead and default owner of a record type."""
    parts = []
    if row.get("interval_days"):
        parts.append(f"review every {row['interval_days']} days")
    if row.get("lead_days"):
        parts.append(f"reminder {row['lead_days']} days ahead")
    owner = row.get("default_owner")
    if owner:
        parts.append(f"default owner {owner.get('name') or owner.get('email')} ({words(owner.get('type'))})")
    return _sentence(f"{type_label(row.get('artefact_type'))}: {_list(parts) if parts else 'no review set'}")


def describe_link_review(row: Mapping[str, Any]) -> str:
    """What happens to a link whose other record has ended."""
    effects = [label for key, label in (("review_required", "review required"), ("not_valid", "link not valid")) if row.get(key)]
    effects.append("owner notified" if row.get("notify", True) else "owner not notified")
    link = f"link type {row['link_type']}" if row.get("link_type") else "any link type"
    return _sentence(f"{type_label(row.get('artefact_type'))}, {link}: {_list(effects)}")


def describe_configuration(row: Mapping[str, Any]) -> str:
    """A module, part, check, setting or sub-type a project must have, with its level and how it is enforced."""
    level = RULE_LEVEL_LABEL.get(str(row.get("level")), words(row.get("level")))
    if row.get("requirement") == "type":
        how = _ENFORCEMENT_LABEL["type"].get(str(row.get("enforcement")), words(row.get("enforcement")))
        return _sentence(f"Type {type_label(row.get('key'), row.get('sub_component'))}: {level.lower()}; {how}")
    what = f"{words(row.get('requirement'))} {row.get('key')}"
    if row.get("sub_component"):
        what += f" ({words(row['sub_component'])})"
    text = f"{what}: {level.lower()}"
    if row.get("requirement") == "setting":
        value = row.get("value")
        shown = ", ".join(f"{k} = {v}" for k, v in value.items()) if isinstance(value, Mapping) else str(value)
        text += f"; value {shown}; {_ENFORCEMENT_LABEL['setting'].get(str(row.get('enforcement')), words(row.get('enforcement')))}"
    elif row.get("requirement") == "module" and row.get("enforcement") in ("apply", "lock"):
        text += f"; {_ENFORCEMENT_LABEL['module'][str(row['enforcement'])]}"
    return _sentence(text)


def _condition(node: Mapping[str, Any]) -> str:
    """A condition of a rule's requirement."""
    value = node.get("value")
    shown = ", ".join(str(v) for v in value) if isinstance(value, list) else str(value)
    operator = _OPERATOR_LABEL.get(str(node.get("operator")), words(node.get("operator")))
    return f"{words(node.get('field'))} {operator} {shown}".strip()


def _target(target: Mapping[str, Any]) -> str:
    """A record type at the other end of a link, with its conditions."""
    text = type_label(target.get("artefact_type"), target.get("subtype"))
    extras = [words(target[key]) for key in ("owner_scope", "approval") if target.get(key) not in (None, "any")]
    extras.extend(_target_condition(condition) for condition in target.get("conditions") or [])
    return f"{text} ({', '.join(extras)})" if extras else text


def _target_condition(condition: Mapping[str, Any]) -> str:
    """A registered condition of a linked record with the names it carries in a file."""
    registered = registry.get_rule_target_conditions().get(str(condition.get("key")))
    phrase = words(condition.get("key")) if registered is None else registered.phrase
    names = [str(r.get("name") or r.get("email") or "a deleted record") for r in condition.get("references") or []]
    return " ".join([phrase, " or ".join(names)]).strip()


def requirement_words(node: Mapping[str, Any] | None) -> str:
    """A rule's requirement tree as a phrase."""
    if not node:
        return "no requirement"
    operator = node.get("op")
    if operator in ("all", "any"):
        joiner = " and " if operator == "all" else " or "
        return "(" + joiner.join(requirement_words(c) for c in node.get("children") or []) + ")"
    if operator == "not":
        return f"not {requirement_words(node.get('child'))}"
    if operator == "condition":
        return _condition(node)
    low, high = node.get("min"), node.get("max")
    count = f"at least {low}" if high is None else f"{low}" if low == high else f"{low} to {high}"
    targets = _list([_target(t) for t in node.get("targets") or []]) or "any record"
    direction = "incoming" if node.get("direction") == "incoming" else "outgoing"
    link_types = (node.get("link_types") or {}).get("mode", "any")
    kind = {"any": "links", "untyped": "untyped links", "types": "links of the chosen types"}.get(str(link_types), "links")
    return f"{count} {direction} {kind} to {targets}"


def describe_rule(row: Mapping[str, Any]) -> str:
    """A traceability rule: whom it judges, its level, and what it requires."""
    level = RULE_LEVEL_LABEL.get(str(row.get("level")), words(row.get("level")))
    parts = [level, "switched off" if row.get("enabled") is False else "switched on"]
    if row.get("enforce_at"):
        parts.append("enforced at " + _list([words(p) for p in row["enforce_at"]]))
    if row.get("refuse_link") is False:
        parts.append("a link that breaks it is not refused")
    if row.get("refuse_move"):
        states = [words(s) for s in row.get("refuse_move_states") or []]
        parts.append(f"a status change to {_list(states)} is refused" if states else "a forward status change is refused")
    when = f"; applies when {requirement_words(row['applies_when'])}" if row.get("applies_when") else ""
    return _sentence(
        f"{row.get('name')} ({type_label(row.get('source_type'), row.get('source_subtype'))}): {_list(parts)}; "
        f"requires {requirement_words(row.get('requires'))}{when}"
    )


def describe_matrix(row: Mapping[str, Any]) -> str:
    """A traceability matrix: its rows and its levels."""
    definition = row.get("definition") or {}
    rows = definition.get("rows") or {}
    levels = [_list([_target(t) for t in lvl.get("targets") or []]) for lvl in definition.get("levels") or []]
    return _sentence(
        f"{row.get('name')}: rows are {type_label(rows.get('artefact_type'), rows.get('subtype'))}"
        f"{'; levels ' + ', then '.join(levels) if levels else ''}"
    )


def describe_baseline(row: Mapping[str, Any]) -> str:
    """When the baseline checks run, which checks, and the fields a record must have filled."""
    runs = [label for key, label in (("applies_to_stage", "stage baselines"), ("applies_to_manual", "manual baselines")) if row.get(key)]
    approvals = _APPROVAL_CHECK_LABEL.get(str(row.get("approval_checks")), words(row.get("approval_checks")))
    if row.get("approval_checks") not in (None, "off"):
        runs.append(approvals)
    if row.get("applies_to_moves"):
        runs.append("moves along a lifecycle")
    checks = _list([words(str(c).split(":")[-1]) for c in row.get("checks") or []])
    fields = _list([
        f"{type_label(f.get('artefact_type'), f.get('subtype'))}: {_list([words(x) for x in f.get('fields') or []])}"
        for f in row.get("required_fields") or []
    ])
    text = f"Checks run before {_list(runs) or 'no baseline'}; checks {checks or 'none'}"
    if fields:
        text += f"; required fields {fields}"
    text += "; managers are notified" if row.get("notify_managers", True) else "; managers are not notified"
    return _sentence(text)


def describe_fields(row: Mapping[str, Any]) -> str:
    """A row of a kind with no wording of its own, as `name: value` pairs in the order stored."""
    return "; ".join(f"{words(k)}: {v}" for k, v in row.items() if k != "kind" and v not in (None, [], {}, ""))


def reach_words(profile: Mapping[str, Any]) -> str:
    """Whom a profile reaches: every project, or the named ones."""
    if profile.get("target_kind") == "all_projects":
        return "Every project"
    targets = [f"{t['project_code']}{' and nested projects' if t.get('include_children') else ''}" for t in profile.get("targets") or []]
    return _list(targets) or "No project"
