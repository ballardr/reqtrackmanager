"""
Module: services.setup_files

Export and import of a module's configuration as one versioned JSON file made of named sections, with a preview of what an
import would do before it is applied.

Responsibilities:
- Resolve a module's sections (its own `ModuleDefinition.setup_file.sections` and the core sections it names, from
  `services.setup_sections_core`) for a level.
- Export: each section the exporter may read, by portable key, as `{format, version, module, source, sections}`.
- Plan and apply an import (`run`): for each section the file carries and the importer selected, check the importer's rights
  and that the part is switched on, write through the section's own functions inside a savepoint, and report per row what
  was created, changed, left, removed, refused or skipped. A preview keeps nothing; an apply keeps what the preview showed.
- Fingerprint a plan (`digest`), so an apply of a plan the data has since moved away from is refused.
- Offer `rows_section` and `diff_rows`, so a section made of keyed rows needs only a reader, a writer and (for replace) a
  remover.

Design decisions:
- One function plans and applies, as `modules.traceability.policy_file.run`: a preview is the apply rolled back, so the two
  cannot differ.
- A section the importer lacks a right for, or whose part is not switched on, is `skipped` with the reason and never applied;
  a section that raises an `HTTPException` is `refused` as a whole and its writes are rolled back, the others are kept.
- Merge writes what the file names and leaves the rest; replace also removes what the file lacks from each selected section.
  Removal is only as safe as the section's own remove function (a record in use, an Enforced policy and a held switch refuse).
- A file is untrusted input: size and shape are checked by `schemas.setup_file`, and each section validates its own data.
- Audit: the sections' own writes are audited by the functions they call; the file adds one `exported` and one `imported`
  event with counts and section keys, never a value (a row can hold a person's email address).

Dependencies: `modules.registry`, `modules.seams`, `services.rbac`, `services.audit`, `services.setup_sections_core`.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules import registry
from app.modules.seams import (
    SetupFileDefinition,
    SetupLevel,
    SetupOutcome,
    SetupRowChange,
    SetupScope,
    SetupSection,
)
from app.services.audit import log_event
from app.services.rbac import get_effective_permissions, permission_satisfied

VERSION = 1
FILE_AUDIT_ENTITY_TYPE = "setup_file"
CORE_OWNER = "core"

SectionState = Literal["update", "unchanged", "skipped", "refused", "left_out"]


@dataclass
class SectionPlan:
    """What the file does to one section.

    Attributes:
        key: The section's key in the file (`<owner>:<key>`).
        name: Its display name.
        description: What it carries.
        state: `update`, `unchanged`, `skipped`, `refused` or `left_out`.
        reason: Why it was skipped or refused.
        rows: The section's rows by state.
        warnings: What could not be resolved.
        detail: A section's own plan, when its rows are not a flat list.
    """

    key: str
    name: str
    description: str
    state: SectionState
    reason: str | None = None
    rows: list[SetupRowChange] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    detail: dict[str, Any] | None = None


@dataclass
class SetupPlan:
    """The result of reading a file against a destination.

    Attributes:
        replace: Whether the import removes what the file lacks.
        sections: One entry per section the file carries, in write order.
        warnings: File-level notes (a section of the file this version does not know).
        counts: Sections by state and rows by state.
        digest: Fingerprint of everything above.
    """

    replace: bool
    sections: list[SectionPlan]
    warnings: list[str]
    counts: dict[str, int] = field(default_factory=dict)
    digest: str = ""


def canonical(value: Any) -> str:
    """`value` as stable JSON, so two rows compare equal whatever their key order."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


# --- sections ---------------------------------------------------------------------------------------------


def definition_for(module_key: str) -> SetupFileDefinition:
    """The module's setup file definition.

    Raises:
        HTTPException: 404 when the module has no setup file.
    """
    found = dict(registry.get_setup_files()).get(module_key)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This module has no setup file.")
    return found


def sections_for(module_key: str, level: SetupLevel) -> list[tuple[str, str, SetupSection]]:
    """The sections of a module's file at a level as `(file key, owner, section)`, in write order.

    The module's own sections come first (its switches first of all), then the core sections it names.
    """
    from app.services.setup_sections_core import CORE_SECTIONS

    definition = definition_for(module_key)
    found = [(f"{module_key}:{s.key}", module_key, s) for s in definition.sections if level in s.levels]
    found += [
        (f"{CORE_OWNER}:{key}", CORE_OWNER, CORE_SECTIONS[key]) for key in definition.core_sections
        if key in CORE_SECTIONS and level in CORE_SECTIONS[key].levels
    ]
    return found


def held_permissions(db: Session, organization: Organization, project: Project | None, user: User) -> set[str]:
    """The permission atoms the user holds at the destination's level."""
    if project is not None:
        return get_effective_permissions(db, user.id, project_id=project.id)
    return get_effective_permissions(db, user.id, organization_id=organization.id)


def unavailable_reason(scope: SetupScope, module_key: str, owner: str, section: SetupSection) -> str | None:
    """Why the section cannot be written at this destination by this person, or `None` when it can."""
    needed = section.project_permission if scope.project is not None else section.org_permission
    if needed is not None and not permission_satisfied(scope.held, needed):
        return f"{section.name} needs a right the importer does not hold."
    if section.allowed is not None and (why := section.allowed(scope)) is not None:
        return why
    if owner == CORE_OWNER:
        return None
    db, org = scope.db, scope.organization
    module_on = (
        registry.is_module_enabled_for_project(db, scope.project.id, module_key) if scope.project is not None
        else registry.is_module_enabled(db, org.id, module_key)
    )
    if not module_on and not section.works_when_module_off:
        return "The module is not switched on here."
    if section.sub_component is not None:
        part_on = (
            registry.is_module_subcomponent_enabled(db, scope.project.id, module_key, section.sub_component)
            if scope.project is not None
            else registry.is_org_module_subcomponent_enabled(db, org.id, module_key, section.sub_component)
        )
        if not part_on:
            return f"{section.name} is not switched on here."
    return None


# --- export -----------------------------------------------------------------------------------------------


def export_file(scope: SetupScope, module_key: str, section_keys: Sequence[str] | None = None) -> dict[str, Any]:
    """The module's setup as a file.

    Args:
        scope: The exporter's destination (organisation or project) and rights.
        module_key: The module.
        section_keys: The file keys to carry, or `None` for every section.

    Returns:
        The file as a JSON-serialisable mapping. A section the exporter may not change is left out and named in `omitted`
        with the reason, since they could not import it back.

    Raises:
        HTTPException: 404 when the module has no setup file; 422 when a named section does not exist at this level.
    """
    definition = definition_for(module_key)
    available = sections_for(module_key, scope.level)
    known = {key for key, _, _ in available}
    if section_keys is not None and (missing := [k for k in section_keys if k not in known]):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown setup section: {missing[0]}.")
    sections: dict[str, Any] = {}
    omitted: dict[str, str] = {}
    for key, owner, section in available:
        if section_keys is not None and key not in section_keys:
            continue
        why = unavailable_reason(scope, module_key, owner, section)
        if why is not None:
            omitted[key] = why
            continue
        sections[key] = section.export(scope)
    return {
        "format": definition.format, "version": VERSION, "module": module_key,
        "source": {"level": scope.level, "project_code": None if scope.project is None else scope.project.code},
        "sections": sections, "omitted": omitted,
    }


def log_export(scope: SetupScope, module_key: str, file: Mapping[str, Any], *, by_token: bool) -> None:
    """Records one export event with the section keys only."""
    owner = scope.project if scope.project is not None else scope.organization
    log_event(
        scope.db, entity_type=FILE_AUDIT_ENTITY_TYPE, entity_id=owner.id, action="exported", actor_id=scope.user.id,
        organization_id=scope.organization.id, project_id=None if scope.project is None else scope.project.id,
        detail={"module_key": module_key, "sections": sorted(file.get("sections", {})), "by_token": by_token},
    )


# --- import -----------------------------------------------------------------------------------------------


def _counts(plan: SetupPlan) -> dict[str, int]:
    """Sections and rows by state."""
    counts: dict[str, int] = {}
    for section in plan.sections:
        counts[f"section_{section.state}"] = counts.get(f"section_{section.state}", 0) + 1
        for row in section.rows:
            counts[f"row_{row.state}"] = counts.get(f"row_{row.state}", 0) + 1
    return counts


def digest_of(plan: SetupPlan) -> str:
    """The fingerprint of a plan: what it would create, change, remove, refuse and skip."""
    body = asdict(plan)
    body.pop("digest", None)
    return hashlib.sha256(canonical(body).encode("utf-8")).hexdigest()


def has_changes(plan: SetupPlan) -> bool:
    """Whether applying the plan would write anything."""
    return any(s.state == "update" for s in plan.sections)


def run(
    scope: SetupScope, module_key: str, file: Mapping[str, Any], *, include: Mapping[str, bool] | None, apply: bool,
) -> SetupPlan:
    """Reads a file against the destination and, when `apply`, keeps the writes it makes.

    A preview (`apply` false) makes the same writes inside a savepoint it always rolls back. The caller commits an apply.

    Args:
        scope: The destination, the importer, their rights, `replace` and each section's own choices (`options`).
        module_key: The module the file is for.
        file: A validated file (`schemas.setup_file.SetupFile` dumped).
        include: Per file key, whether to import the section; a section with no entry is imported.
        apply: Keep the writes.

    Returns:
        The plan, with its fingerprint.

    Raises:
        HTTPException: 404 when the module has no setup file; 422 when the file is for another module.
    """
    db = scope.db
    definition = definition_for(module_key)
    if file.get("format") != definition.format or file.get("module") != module_key:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This file is not a setup file for this module.")
    data = file.get("sections") or {}
    available = sections_for(module_key, scope.level)
    plan = SetupPlan(replace=scope.replace, sections=[], warnings=[])
    known = {key for key, _, _ in available}
    for key in data:
        if key not in known:
            plan.warnings.append(f"The section {key!r} is not available at this level here and was not imported.")
    db.flush()
    outer = db.begin_nested()
    try:
        for key, owner, section in available:
            if key not in data:
                continue
            entry = SectionPlan(key, section.name, section.description, "update")
            plan.sections.append(entry)
            if include is not None and not include.get(key, True):
                entry.state = "left_out"
                continue
            why = unavailable_reason(scope, module_key, owner, section)
            if why is not None:
                entry.state, entry.reason = "skipped", why
                continue
            savepoint = db.begin_nested()
            try:
                outcome: SetupOutcome = section.apply(scope, data[key])
            except HTTPException as error:
                savepoint.rollback()
                entry.state, entry.reason = "refused", str(error.detail)
                continue
            savepoint.commit()
            entry.rows, entry.warnings, entry.detail = outcome.rows, outcome.warnings, outcome.detail
            written = outcome.changed or any(r.state in ("create", "change", "remove") for r in outcome.rows)
            entry.state = "update" if written else "unchanged"
        plan.counts = _counts(plan)
        if apply:
            owner_row = scope.project if scope.project is not None else scope.organization
            log_event(
                db, entity_type=FILE_AUDIT_ENTITY_TYPE, entity_id=owner_row.id, action="imported", actor_id=scope.user.id,
                organization_id=scope.organization.id, project_id=None if scope.project is None else scope.project.id,
                detail={
                    "module_key": module_key, "replace": scope.replace,
                    "sections": {s.key: s.state for s in plan.sections},
                    "counts": {k: v for k, v in plan.counts.items() if k.startswith("row_")},
                },
            )
    except BaseException:
        outer.rollback()
        raise
    if apply:
        outer.commit()
    else:
        outer.rollback()
    plan.digest = digest_of(plan)
    return plan


# --- helpers for a section of keyed rows ------------------------------------------------------------------


def diff_rows(
    before: Sequence[Mapping[str, Any]], after: Sequence[Mapping[str, Any]], file_rows: Sequence[Mapping[str, Any]], *,
    row_key: Callable[[Mapping[str, Any]], str], label: Callable[[Mapping[str, Any]], str], warnings: Sequence[str],
    refused: Mapping[str, str] | None = None, replace: bool = False,
) -> list[SetupRowChange]:
    """Classifies each row of a section by comparing the rows before and after the write.

    A file row is `create` (not there before), `change` (different after), `unchanged`, or `refused` (a reason given, or
    absent after the write, with the first warning as its reason). A row the file lacks is `remove` when replace took it
    away, `refused` when replace could not, else `keep`.
    """
    refused = refused or {}
    before_map = {row_key(r): dict(r) for r in before}
    after_map = {row_key(r): dict(r) for r in after}
    file_map = {row_key(r): dict(r) for r in file_rows}
    out: list[SetupRowChange] = []
    for key, row in file_map.items():
        name = label(row)
        if key in refused:
            out.append(SetupRowChange(key, name, "refused", before_map.get(key), row, refused[key]))
        elif key not in after_map:
            reason = warnings[0] if warnings else "The row could not be written here."
            out.append(SetupRowChange(key, name, "refused", before_map.get(key), row, reason))
        elif key not in before_map:
            out.append(SetupRowChange(key, name, "create", None, after_map[key]))
        elif canonical(before_map[key]) == canonical(after_map[key]):
            out.append(SetupRowChange(key, name, "unchanged", None, after_map[key]))
        else:
            out.append(SetupRowChange(key, name, "change", before_map[key], after_map[key]))
    for key, row in before_map.items():
        if key in file_map:
            continue
        name = label(row)
        if key not in after_map:
            out.append(SetupRowChange(key, name, "remove", row, None))
        elif replace:
            reason = warnings[0] if warnings else "The row could not be removed here."
            out.append(SetupRowChange(key, name, "refused", row, None, reason))
        else:
            out.append(SetupRowChange(key, name, "keep", row, None))
    return out


def rows_section(
    *, key: str, name: str, description: str, levels: tuple[SetupLevel, ...],
    read: Callable[[SetupScope], list[dict[str, Any]]],
    write: Callable[[SetupScope, list[dict[str, Any]], Callable[[str], None]], Mapping[str, str] | None],
    row_key: Callable[[Mapping[str, Any]], str],
    remove: Callable[[SetupScope, list[dict[str, Any]], Callable[[str], None]], None] | None = None,
    label: Callable[[Mapping[str, Any]], str] | None = None,
    bundle_keys: frozenset[str] = frozenset(), org_permission: str | None = None, project_permission: str | None = None,
    allowed: Callable[[SetupScope], str | None] | None = None, sub_component: str | None = None,
    works_when_module_off: bool = False,
) -> SetupSection:
    """A section whose data is a list of keyed rows.

    Args:
        key, name, description, levels, bundle_keys, org_permission, project_permission, allowed, sub_component,
        works_when_module_off: As `SetupSection`.
        read: The rows now held, in the shape the file carries.
        write: Writes the file's rows (an upsert by key), reporting a row it cannot write through the third argument, and
            returns the reason for each row it refused by row key (a row it could not write that already exists would otherwise
            read as unchanged).
        row_key: The identity of a row within the section.
        remove: Removes the given rows (replace only); `None` for a section replace cannot remove from.
        label: How a row reads on screen; its key by default.

    Returns:
        The section, whose `export` is `read` and whose `apply` writes, optionally removes, and classifies each row.
    """
    display = label or row_key

    def apply(scope: SetupScope, data: Any) -> SetupOutcome:
        """Writes the rows, removes what replace asks for, and classifies each row."""
        if not isinstance(data, list) or any(not isinstance(r, Mapping) for r in data):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"The section {name!r} must be a list of rows.")
        file_rows = [dict(r) for r in data]
        warnings: list[str] = []
        before = read(scope)
        refused = dict(write(scope, file_rows, warnings.append) or {})
        scope.db.flush()
        if scope.replace:
            wanted = {row_key(r) for r in file_rows}
            surplus = [r for r in read(scope) if row_key(r) not in wanted]
            if surplus and remove is None:
                warnings.append(f"{name} cannot be removed by an import; the rows the file lacks were kept.")
            elif surplus and remove is not None:
                remove(scope, surplus, warnings.append)
                scope.db.flush()
        rows = diff_rows(
            before, read(scope), file_rows, row_key=row_key, label=display, warnings=warnings, refused=refused,
            replace=scope.replace and remove is not None,
        )
        return SetupOutcome(rows=rows, warnings=warnings)

    return SetupSection(
        key=key, name=name, description=description, levels=levels, export=read, apply=apply, bundle_keys=bundle_keys,
        org_permission=org_permission, project_permission=project_permission, allowed=allowed, sub_component=sub_component,
        works_when_module_off=works_when_module_off,
    )


def new_scope(
    db: Session, organization: Organization, project: Project | None, user: User, *, replace: bool = False,
    options: dict[str, Any] | None = None,
) -> SetupScope:
    """A scope for the destination with the user's rights read once."""
    return SetupScope(
        db=db, organization=organization, project=project, user=user, held=held_permissions(db, organization, project, user),
        replace=replace, options=options or {},
    )


__all__ = [
    "FILE_AUDIT_ENTITY_TYPE", "SectionPlan", "SetupPlan", "VERSION", "canonical", "definition_for", "diff_rows", "digest_of",
    "export_file", "has_changes", "log_export", "new_scope", "rows_section", "run", "sections_for", "unavailable_reason",
]
