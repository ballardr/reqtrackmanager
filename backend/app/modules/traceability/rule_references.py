"""
Module: modules.traceability.rule_references

The records, people and groups a traceability rule's target conditions name (`seams.RuleTargetCondition`): their current
names, whether a rule's owner may name them, and their portable form in a bundle or policy file.

Responsibilities:
- `shapes`: what each registered condition accepts, for `rule_tree` validation.
- `check_owner`: refuse a record, person or group outside the rule's organisation or project.
- `names_of`, `with_labels` and `missing_problem`: the current name of each, and the ones that no longer exist.
- `to_portable` and `from_portable`: ids to names for a file and back.
- `names_group`: whether a stored rule names a group, so the group is not deleted under it.

Design decisions:
- A rule stores ids, so a rename changes no rule and every screen shows the current name. A file carries names, because an
  id means nothing in another organisation; every record of that name is then named, since any one of them is enough.
- An organisation profile's rule may name only what the organisation owns; a project's rule may also name its own.

Dependencies: `modules.registry`, `services.principals`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from typing import Any

from fastapi import HTTPException
from sqlalchemy import String, cast, select
from sqlalchemy.orm import Session

from app.models.organization import OrgGroup
from app.models.project import Project, ProjectGroup
from app.models.user import User
from app.modules import registry
from app.modules.seams import RuleReferenceSource, RuleTargetCondition
from app.modules.traceability import rule_tree
from app.modules.traceability.models import GovernanceTraceabilityRule
from app.modules.traceability.rule_tree import ConditionShape, Node, Reference, RuleTreeError
from app.schemas.principal import PrincipalRef, PrincipalType
from app.services import principals

PRINCIPAL_TYPES = tuple(kind.value for kind in PrincipalType)
#: Never read: an unmatched optional principal has no fallback.
_NO_FALLBACK = uuid.UUID(int=0)

Names = Mapping[Reference, str]


def reference_types(condition: RuleTargetCondition) -> tuple[str, ...]:
    """The types a condition may name; empty when it names nothing."""
    if condition.names_principals:
        return PRINCIPAL_TYPES
    return () if condition.references is None else (condition.references.artefact_type,)


def shapes() -> dict[str, ConditionShape]:
    """What each registered condition accepts."""
    return {
        key: ConditionShape(condition.artefact_types, reference_types(condition))
        for key, condition in registry.get_rule_target_conditions().items()
    }


def _sources() -> dict[str, RuleReferenceSource]:
    """The registered source of each record type a condition may name."""
    return {
        c.references.artefact_type: c.references for c in registry.get_rule_target_conditions().values() if c.references is not None
    }


def references_in(node: Node) -> set[Reference]:
    """Everything the target conditions of a `requires` tree name."""
    return {
        reference for _path, leaf in rule_tree.leaves(node) for target in leaf.targets
        for condition in target.conditions for reference in condition.references
    }


def names_of(db: Session, references: Iterable[Reference]) -> dict[Reference, str]:
    """The current name of each reference that still exists, in one statement per type.

    Args:
        db: Active session (read only).
        references: What to name.
    """
    ids: dict[str, set[uuid.UUID]] = defaultdict(set)
    for reference in references:
        ids[reference.type].add(reference.id)
    columns = {
        PrincipalType.USER.value: (User.id, User.display_name), PrincipalType.ORG_GROUP.value: (OrgGroup.id, OrgGroup.name),
        PrincipalType.PROJECT_GROUP.value: (ProjectGroup.id, ProjectGroup.name),
    }
    sources = _sources()
    found: dict[Reference, str] = {}
    for kind, wanted in ids.items():
        if kind in columns:
            id_column, name_column = columns[kind]
            rows = db.execute(select(id_column, name_column).where(id_column.in_(wanted))).tuples()  # query-order-ok: keyed by id
            found.update({Reference(kind, row_id): name for row_id, name in rows})
        elif kind in sources:
            found.update({Reference(kind, i): r.name for i, r in sources[kind].named(db, wanted).items()})
    return found


def check_owner(db: Session, node: Node, organization_id: uuid.UUID, project: Project | None) -> None:
    """Refuses a rule that names something outside its owner's reach.

    Args:
        db: Active session (read only).
        node: The parsed `requires` tree.
        organization_id: The rule's organisation.
        project: The owning project, or `None` for an organisation profile's rule.

    Raises:
        RuleTreeError: If a record, person or group does not exist, or belongs to another organisation or project.
    """
    project_id = None if project is None else project.id
    sources = _sources()
    records: dict[str, set[uuid.UUID]] = defaultdict(set)
    for reference in sorted(references_in(node), key=lambda r: (r.type, str(r.id))):
        if reference.type not in PRINCIPAL_TYPES:
            records[reference.type].add(reference.id)
            continue
        try:
            principals.validate_principal(
                db, PrincipalRef(type=PrincipalType(reference.type), id=reference.id), organization_id=organization_id,
                project_id=project_id, field="A person or group a condition names",
            )
        except HTTPException as error:
            raise RuleTreeError(str(error.detail)) from None
    for kind, ids in records.items():
        known = sources[kind].named(db, ids) if kind in sources else {}
        for record_id in ids:
            record = known.get(record_id)
            if record is None or not (
                record.organization_id == organization_id or (project_id is not None and record.project_id == project_id)
            ):
                label = registry.get_artefact_type_label(kind)
                owner = "the organisation" if project is None else "the project or its organisation"
                raise RuleTreeError(f"A {label} a condition names does not exist or does not belong to {owner}.")


def condition_words(condition: rule_tree.TargetCondition, names: Names, *, met: bool = True) -> str:
    """A target condition in words, completing "a record that ...": "covers persona Clinician or Nurse".

    Args:
        condition: The condition.
        names: `names_of` what it names.
        met: `False` for why a record that does not meet it is not counted ("does not cover persona Clinician or Nurse").
    """
    registered = registry.get_rule_target_conditions().get(condition.key)
    phrase = condition.key if registered is None else registered.phrase if met else registered.unmet
    return " ".join([phrase, " or ".join(names.get(r, "a deleted record") for r in condition.references)]).strip()


def _map_conditions(doc: Any, fn: Callable[[dict[str, Any]], dict[str, Any] | None]) -> Any:
    """A copy of a requirement document with each target condition passed through `fn`; `None` drops it."""
    if not isinstance(doc, Mapping):
        return doc
    copy = dict(doc)
    if isinstance(copy.get("targets"), list):
        copy["targets"] = [
            {**target, "conditions": [made for made in (fn(dict(c)) for c in target["conditions"]) if made is not None]}
            if isinstance(target, Mapping) and isinstance(target.get("conditions"), list) else target
            for target in copy["targets"]
        ]
    if isinstance(copy.get("children"), list):
        copy["children"] = [_map_conditions(child, fn) for child in copy["children"]]
    return copy


def _stored(condition: Mapping[str, Any]) -> list[Reference]:
    """The references of a stored condition."""
    return [Reference(str(r["type"]), uuid.UUID(str(r["id"]))) for r in condition.get("references") or []]


def stored_references(docs: Iterable[Any]) -> set[Reference]:
    """Everything the target conditions of stored `requires` documents name."""
    found: set[Reference] = set()

    def collect(condition: dict[str, Any]) -> dict[str, Any]:
        found.update(_stored(condition))
        return condition

    for doc in docs:
        _map_conditions(doc, collect)
    return found


def with_labels(doc: Any, names: Names) -> Any:
    """A stored `requires` document with each reference's current name (`label`) and whether it still exists (`exists`).

    Args:
        doc: The stored document.
        names: `names_of` its references.
    """
    def label(condition: dict[str, Any]) -> dict[str, Any]:
        references = _stored(condition)
        if references:
            condition["references"] = [
                {"type": r.type, "id": str(r.id), "label": names.get(r, "Deleted record"), "exists": r in names} for r in references
            ]
        return condition

    return _map_conditions(doc, label)


def missing_problem(doc: Any, names: Names) -> str | None:
    """Why a rule whose condition names something deleted needs a change, or `None` when everything it names exists."""
    problem: list[str] = []
    registered = registry.get_rule_target_conditions()

    def look(condition: dict[str, Any]) -> dict[str, Any]:
        if any(r not in names for r in _stored(condition)):
            known = registered.get(str(condition.get("key")))
            problem.append(known.label if known is not None else str(condition.get("key")))
        return condition

    _map_conditions(doc, look)
    return f"The condition {problem[0]!r} names a record that no longer exists." if problem else None


def to_portable(db: Session, doc: Any) -> Any:
    """A stored `requires` document with every reference by name, for a bundle or a policy file: a person by email, a group by
    name, a record by name and whether the organisation or the project owns it. One that no longer exists has an empty name."""
    sources = _sources()

    def translate(condition: dict[str, Any]) -> dict[str, Any]:
        out: list[dict[str, Any]] = []
        for reference in _stored(condition):
            entry: dict[str, Any] | None
            if reference.type in PRINCIPAL_TYPES:
                entry = dict(principals.principal_to_bundle(db, reference.type, reference.id) or {"type": reference.type, "name": ""})
            else:
                source = sources.get(reference.type)
                record = None if source is None else source.named(db, [reference.id]).get(reference.id)
                entry = {"type": reference.type, "name": "" if record is None else record.name}
                if record is not None:
                    entry["owner"] = "project" if record.project_id is not None else "organisation"
            if entry not in out:
                out.append(entry)
        if out:
            condition["references"] = out
        return condition

    return _map_conditions(doc, translate)


def from_portable(db: Session, doc: Any, organization_id: uuid.UUID, project: Project | None) -> tuple[Any, list[str], list[str]]:
    """A bundle's `requires` document with every named record, person and group as an id here.

    Args:
        db: Active session (read only).
        doc: The bundled document.
        organization_id: The importing organisation.
        project: The importing project, or `None` for an organisation profile.

    Returns:
        `(document, not found, emptied)`: the names that match nothing here, and those of a condition left naming nothing, which
        cannot be imported.
    """
    project_id = None if project is None else project.id
    sources = _sources()
    offered: dict[str, dict[str, list[tuple[str, uuid.UUID]]]] = {}
    not_found: list[str] = []
    emptied: list[str] = []

    def records(kind: str, name: str, owner: str | None) -> Sequence[uuid.UUID]:
        if kind not in sources:
            return ()
        if kind not in offered:
            by_name: dict[str, list[tuple[str, uuid.UUID]]] = defaultdict(list)
            for record in sources[kind].offered(db, organization_id, project_id):
                by_name[record.name.casefold()].append(("project" if record.project_id is not None else "organisation", record.id))
            offered[kind] = by_name
        found = offered[kind].get(name.casefold(), [])
        same_owner = [record_id for held_by, record_id in found if held_by == owner]
        return same_owner or [record_id for _held_by, record_id in found]

    def translate(condition: dict[str, Any]) -> dict[str, Any]:
        named = condition.get("references")
        if not isinstance(named, list) or not named:
            return condition
        ids: list[dict[str, str]] = []
        lost: list[str] = []
        for entry in named:
            if not isinstance(entry, Mapping):
                continue
            kind, shown = str(entry.get("type")), str(entry.get("email") or entry.get("name") or "")
            if kind in PRINCIPAL_TYPES:
                ref, _warning = principals.principal_from_bundle(
                    db, dict(entry), organization_id=organization_id, project_id=project_id, fallback_user_id=_NO_FALLBACK,
                    required=False,
                )
                matches: Sequence[uuid.UUID] = () if ref is None else (ref.id,)
            else:
                matches = records(kind, shown, entry.get("owner"))
            if not matches:
                lost.append(shown)
            ids.extend({"type": kind, "id": str(i)} for i in matches)
        not_found.extend(lost)
        if not ids:
            emptied.extend(lost)
        condition["references"] = ids
        return condition

    return _map_conditions(doc, translate), not_found, emptied


def rules_naming_group(db: Session, group_id: uuid.UUID) -> Collection[str]:
    """The names of the stored rules with a condition that names a group, in order."""
    rows = db.execute(
        select(GovernanceTraceabilityRule.name, GovernanceTraceabilityRule.requires)
        .where(cast(GovernanceTraceabilityRule.requires, String).contains(str(group_id)))
        .order_by(GovernanceTraceabilityRule.name, GovernanceTraceabilityRule.id)
    ).tuples()
    return [name for name, doc in rows if any(r.id == group_id for r in stored_references([doc]))]


def group_block_message(db: Session, group_id: uuid.UUID) -> str | None:
    """`ModuleDefinition.validate_org_group_deletion` / `validate_project_group_deletion`: why a group a rule names cannot be
    deleted, or `None`."""
    found = rules_naming_group(db, group_id)
    if not found:
        return None
    return f"The group is named by a condition of the traceability rule {', '.join(repr(n) for n in found)}. Change the rule first."
