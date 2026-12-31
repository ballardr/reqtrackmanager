"""
Module: services.setup_sections_core

The setup-file sections core registers (`CORE_SECTIONS`), which a module names in `SetupFileDefinition.core_sections` to
carry beside its own: the requirement types, the lifecycle settings and the stage workflows.

Responsibilities:
- `vocabulary_section`: a section for any `TypeVocabulary` (the organisation's entries; a project's own entries and the
  organisation entries it hides), so another typed list joins by one call.
- `requirement_types`, `lifecycle` and `stage_workflows`: each reads and writes through the functions the screens use
  (`TypeVocabulary`, `services.lifecycles`, `services.stage_workflows`), so a limit of the screen is a limit of the file.

Design decisions:
- A row names a project by its code in the destination organisation (never an id); a code the organisation lacks is
  reported and the row is left out, so a file never widens an exemption.
- The order of existing entries is the destination's: the file's order places only entries it creates.
- Replace removes only what the screens may remove: a type or workflow in use, one a governance profile requires and a
  state an organisation requires are refused row by row, never forced.
- A section needs the right its screen needs (an organisation administrator for the organisation's lists and requirements,
  project settings authority for a project's).

Dependencies: `services.type_vocabulary`, `services.lifecycles`, `services.stage_workflows`, `services.rbac`,
`services.setup_files`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import OrgRole, StagePhaseKind
from app.models.project import Project
from app.models.stage_workflow import StageWorkflow
from app.modules.seams import SetupScope, SetupSection
from app.services import definition_suppression, lifecycles, stage_workflows
from app.services.audit import change_detail, log_event
from app.services.rbac import can_manage_project_settings, get_effective_org_roles
from app.services.requirement_types import REQUIREMENT_TYPES
from app.services.setup_files import rows_section
from app.services.stage_workflows import PhaseInput, WorkflowConflict
from app.services.type_vocabulary import TypeVocabulary

_MAX_NAME = 100


def _org_admin_only(scope: SetupScope) -> str | None:
    """Why the importer may not change an organisation-level list, or `None` for an organisation administrator and
    project settings authority at project level."""
    if scope.project is not None:
        return None if can_manage_project_settings(scope.db, scope.user, scope.project) else "Changing this needs project settings authority."
    if OrgRole.ORG_ADMIN in get_effective_org_roles(scope.db, scope.user.id, scope.organization.id):
        return None
    return "Changing this needs an organisation administrator."


def projects_by_code(db: Session, organization_id: uuid.UUID) -> dict[str, Project]:
    """The organisation's projects by code."""
    return {p.code: p for p in db.scalars(select(Project).where(Project.organization_id == organization_id))}


def codes_by_id(db: Session, organization_id: uuid.UUID) -> dict[uuid.UUID, str]:
    """The organisation's project codes by project id."""
    return {pid: code for pid, code in db.execute(select(Project.id, Project.code).where(Project.organization_id == organization_id)).tuples()}


# --- typed lists ------------------------------------------------------------------------------------------


def vocabulary_section(
    *, key: str, name: str, description: str, vocabulary: TypeVocabulary, entity_type: str,
) -> SetupSection:
    """A section for a two-tier typed list.

    Organisation level: the entries (`name`, `is_active` and the list's extra columns). Project level: the project's own
    rows (an override of an organisation entry, or a project-local entry) and the organisation entries it hides, as
    `scope` `own` or `hidden`.

    Args:
        key: The section key.
        name: Display name.
        description: What it carries.
        vocabulary: The list.
        entity_type: The audit entity name the list's screens use (organisation tier; the project tier prefixes `project_`).

    Returns:
        The section.
    """

    def read(scope: SetupScope) -> list[dict[str, Any]]:
        """The rows now held."""
        db = scope.db
        if scope.project is None:
            model = vocabulary.org_model
            entries = db.scalars(select(model).where(model.organization_id == scope.organization.id).order_by(model.sort_order, model.id)).all()
            return [
                {"name": r.name, "is_active": r.is_active, **{c: getattr(r, c) for c in vocabulary.extra_columns}} for r in entries
            ]
        # query-order-ok: sorted by row key below
        own = list(db.scalars(select(vocabulary.project_model).where(vocabulary.project_model.project_id == scope.project.id)))
        org_ids = {r.org_type_id for r in own if r.org_type_id is not None}
        org_names = {
            t.id: t.name for t in db.scalars(select(vocabulary.org_model).where(vocabulary.org_model.id.in_(org_ids)))
        } if org_ids else {}
        rows: list[dict[str, Any]] = [
            {
                "scope": "own", "org_type_name": org_names.get(r.org_type_id) if r.org_type_id else None,
                "name_override": r.name_override, "display_order_override": r.display_order_override,
                "is_enabled": r.is_enabled, **{c: getattr(r, c) for c in vocabulary.extra_columns},
            }
            for r in own
        ]
        rows += [{"scope": "hidden", "name": n} for n in vocabulary.hidden_names(db, scope.project.id, scope.organization.id)]
        return sorted(rows, key=lambda r: row_key(r))

    def row_key(row: Mapping[str, Any]) -> str:
        """The row's identity: the entry's name, with `hidden:` for a hidden organisation entry."""
        if "scope" not in row:
            return str(row.get("name", ""))
        if row["scope"] == "hidden":
            return f"hidden:{row.get('name', '')}"
        return f"own:{row.get('name_override') or row.get('org_type_name') or ''}"

    def extras_of(row: Mapping[str, Any]) -> dict[str, Any]:
        """The row's values for the list's extra columns, with an unacceptable value read as unset."""
        out: dict[str, Any] = {}
        for column in vocabulary.extra_columns:
            value = row.get(column)
            if value is not None and vocabulary.clean_extra is not None:
                try:
                    value = vocabulary.clean_extra(column, value)
                except ValueError:
                    value = None
            out[column] = value
        return out

    def write(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> dict[str, str]:
        """Creates and updates the entries the rows name; returns the reason for each row refused, by row key."""
        db = scope.db
        refused: dict[str, str] = {}

        def refuse(row: Mapping[str, Any], message: str) -> None:
            """Records why a row was not written and reports it."""
            refused[row_key(row)] = message
            warn(message)

        if scope.project is None:
            model = vocabulary.org_model
            held = {r.name: r for r in db.scalars(select(model).where(model.organization_id == scope.organization.id))}
            for row in rows:
                label = str(row.get("name", "")).strip()
                if not label or len(label) > _MAX_NAME:
                    refuse(row, f"An entry without a usable name (1 to {_MAX_NAME} characters) was skipped.")
                    continue
                extras = extras_of(row)
                entry = held.get(label)
                if entry is None:
                    entry = vocabulary.create_org_type(db, scope.organization.id, label, **extras)
                    entry.is_active = bool(row.get("is_active", True))
                    held[label] = entry
                    log_event(db, entity_type=entity_type, entity_id=entry.id, action="created", actor_id=scope.user.id,
                              organization_id=scope.organization.id, detail={"name": label})
                    continue
                values_before = {"is_active": entry.is_active, **{c: getattr(entry, c) for c in extras}}
                entry.is_active = bool(row.get("is_active", entry.is_active))
                for column, value in extras.items():
                    setattr(entry, column, value)
                after = {"is_active": entry.is_active, **{c: getattr(entry, c) for c in extras}}
                if after != values_before:
                    log_event(db, entity_type=entity_type, entity_id=entry.id, action="updated", actor_id=scope.user.id,
                              organization_id=scope.organization.id, detail=change_detail(values_before, after, name=label))
            db.flush()
            return refused
        project = scope.project
        org_by_name = {
            t.name: t for t in db.scalars(select(vocabulary.org_model).where(vocabulary.org_model.organization_id == scope.organization.id))
        }
        for row in rows:
            if row.get("scope") == "hidden":
                for missing in vocabulary.hide_by_names(db, project.id, scope.organization.id, [str(row.get("name", ""))]):
                    refuse(row, f"The hidden entry {missing!r} was skipped: the organisation has no such entry.")
                continue
            extras = extras_of(row)
            order = row.get("display_order_override")
            if row.get("org_type_name"):
                org_type = org_by_name.get(str(row["org_type_name"]))
                if org_type is None:
                    refuse(row, f"The override for {row['org_type_name']!r} was skipped: the organisation has no such entry.")
                    continue
                try:
                    target = vocabulary.get_or_create_project_type(db, project.id, scope.organization.id, org_type.id)
                except ValueError as error:
                    refuse(row, str(error))
                    continue
                vocabulary.set_override(
                    db, target, name=row.get("name_override"), display_order=order, is_enabled=row.get("is_enabled"), extras=extras,
                )
                continue
            local_name = str(row.get("name_override") or "").strip()
            if not local_name or len(local_name) > _MAX_NAME:
                refuse(row, f"A project entry without a usable name (1 to {_MAX_NAME} characters) was skipped.")
                continue
            existing = db.scalar(select(vocabulary.project_model).where(
                vocabulary.project_model.project_id == project.id, vocabulary.project_model.org_type_id.is_(None),
                vocabulary.project_model.name_override == local_name,
            ))
            if existing is None:
                created = vocabulary.create_project_local(db, project.id, local_name, display_order=order, **extras)
                created.is_enabled = bool(row.get("is_enabled", True))
                log_event(db, entity_type=f"project_{entity_type}", entity_id=created.id, action="created", actor_id=scope.user.id,
                          project_id=project.id, detail={"name": local_name})
            else:
                vocabulary.set_override(db, existing, display_order=order, is_enabled=row.get("is_enabled"), extras=extras)
        db.flush()
        return refused

    def remove(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> None:
        """Deletes the entries replace removes; one in use is reported and kept."""
        db = scope.db
        if scope.project is None:
            for row in rows:
                entry = db.scalar(select(vocabulary.org_model).where(
                    vocabulary.org_model.organization_id == scope.organization.id, vocabulary.org_model.name == row["name"],
                ))
                if entry is None:
                    continue
                try:
                    vocabulary.delete_org_type(db, entry)
                except ValueError as error:
                    warn(f"{row['name']}: {error}")
                    continue
                log_event(db, entity_type=entity_type, entity_id=entry.id, action="deleted", actor_id=scope.user.id,
                          organization_id=scope.organization.id, detail={"name": row["name"]})
            return
        project = scope.project
        for row in rows:
            if row.get("scope") == "hidden":
                wanted = {t.id for t in vocabulary.list_hidden(db, project.id, scope.organization.id) if t.name == row.get("name")}
                if wanted:
                    vocabulary.restore_hidden(db, project.id, scope.organization.id, wanted)
                continue
            conditions = [vocabulary.project_model.project_id == project.id]
            if row.get("org_type_name"):
                conditions.append(vocabulary.project_model.org_type_id.in_(
                    select(vocabulary.org_model.id).where(
                        vocabulary.org_model.organization_id == scope.organization.id,
                        vocabulary.org_model.name == row["org_type_name"],
                    )
                ))
            else:
                conditions += [
                    vocabulary.project_model.org_type_id.is_(None), vocabulary.project_model.name_override == row.get("name_override"),
                ]
            target = db.scalar(select(vocabulary.project_model).where(*conditions))
            if target is None:
                continue
            try:
                vocabulary.delete_project_type(db, target)
            except ValueError as error:
                warn(f"{row_key(row)}: {error}")

    return rows_section(
        key=key, name=name, description=description, levels=("organisation", "project"), read=read, write=write, remove=remove,
        row_key=row_key, label=lambda r: str(r.get("name") or r.get("name_override") or r.get("org_type_name") or ""),
        allowed=_org_admin_only,
    )


# --- lifecycle --------------------------------------------------------------------------------------------


def _lifecycle_read(scope: SetupScope) -> list[dict[str, Any]]:
    """The organisation's required states, exemptions and skip rule, or a project's turned-off states and skip choice."""
    db = scope.db
    if scope.project is not None:
        rows: list[dict[str, Any]] = [{"kind": "setting", **r} for r in lifecycles.export_project(db, scope.project)]
        rows.append({"kind": "skip", **lifecycles.export_project_skip(db, scope.project)})
        return rows
    codes = codes_by_id(db, scope.organization.id)
    exported = lifecycles.export_org(db, scope.organization, codes)
    rows = [{"kind": "requirement", **r} for r in exported["lifecycle_requirements"]]
    rows += [{"kind": "exemption", "artefact_type": r["artefact_type"], "project_code": r["project_ref"], "include_children": r["include_children"]}
             for r in exported["lifecycle_exemptions"]]
    skip = exported["lifecycle_skip"]
    rows.append({"kind": "skip", "forbidden": skip["forbidden"]})
    rows += [{"kind": "skip_exemption", "project_code": r["project_ref"], "include_children": r["include_children"]} for r in skip["exemptions"]]
    return rows


def _lifecycle_key(row: Mapping[str, Any]) -> str:
    """The identity of a lifecycle row."""
    kind = row.get("kind")
    if kind in ("setting", "requirement"):
        return f"{kind}:{row.get('artefact_type', '')}"
    if kind == "exemption":
        return f"exemption:{row.get('artefact_type', '')}:{row.get('project_code', '')}"
    if kind == "skip_exemption":
        return f"skip_exemption:{row.get('project_code', '')}"
    return "skip"


def _lifecycle_write(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> dict[str, str]:
    """Writes the lifecycle rows through the functions of the screens, one row at a time so one refusal leaves the rest;
    returns the reason for each row refused, by row key."""
    db, actor = scope.db, scope.user.id
    refused: dict[str, str] = {}
    codes = projects_by_code(db, scope.organization.id)
    for row in rows:
        kind = row.get("kind")
        savepoint = db.begin_nested()
        try:
            if scope.project is not None:
                if kind == "setting":
                    lifecycles.set_project_disabled(
                        db, project=scope.project, artefact_type=str(row.get("artefact_type", "")),
                        disabled=[str(s) for s in row.get("disabled_states") or []], actor_id=actor,
                    )
                elif kind == "skip":
                    lifecycles.set_project_skip(db, project=scope.project, allowed=row.get("allowed"), actor_id=actor)
            elif kind == "requirement":
                lifecycles.set_org_required(
                    db, organization=scope.organization, artefact_type=str(row.get("artefact_type", "")),
                    required=[str(s) for s in row.get("states") or []], actor_id=actor,
                )
            elif kind == "skip":
                lifecycles.set_org_skip_forbidden(db, organization=scope.organization, forbidden=bool(row.get("forbidden")), actor_id=actor)
            elif kind in ("exemption", "skip_exemption"):
                project = codes.get(str(row.get("project_code", "")))
                if project is None:
                    message = f"No project with the code {row.get('project_code')!r} in the organisation; the exemption was left out."
                    refused[_lifecycle_key(row)] = message
                    warn(message)
                    savepoint.rollback()
                    continue
                if kind == "exemption":
                    lifecycles.add_exemption(
                        db, organization=scope.organization, artefact_type=str(row.get("artefact_type", "")), project=project,
                        include_children=bool(row.get("include_children")), actor_id=actor,
                    )
                else:
                    lifecycles.add_skip_exemption(
                        db, organization=scope.organization, project=project, include_children=bool(row.get("include_children")),
                        actor_id=actor,
                    )
            else:
                warn(f"A lifecycle row of kind {kind!r} is not known here and was skipped.")
        except HTTPException as error:
            savepoint.rollback()
            refused[_lifecycle_key(row)] = str(error.detail)
            warn(f"{_lifecycle_key(row)}: {error.detail}")
            continue
        savepoint.commit()
    return refused


def _lifecycle_remove(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """Clears the lifecycle rows the file lacks: a requirement, an exemption, a project's choice."""
    db, actor = scope.db, scope.user.id
    codes = projects_by_code(db, scope.organization.id)
    for row in rows:
        kind = row.get("kind")
        savepoint = db.begin_nested()
        try:
            if scope.project is not None:
                if kind == "setting":
                    lifecycles.set_project_disabled(
                        db, project=scope.project, artefact_type=str(row["artefact_type"]), disabled=None, actor_id=actor,
                    )
                elif kind == "skip":
                    lifecycles.set_project_skip(db, project=scope.project, allowed=None, actor_id=actor)
            elif kind == "requirement":
                lifecycles.set_org_required(
                    db, organization=scope.organization, artefact_type=str(row["artefact_type"]), required=[], actor_id=actor,
                )
            elif kind == "skip":
                lifecycles.set_org_skip_forbidden(db, organization=scope.organization, forbidden=False, actor_id=actor)
            elif kind in ("exemption", "skip_exemption"):
                project = codes.get(str(row.get("project_code", "")))
                if project is None:
                    savepoint.rollback()
                    continue
                if kind == "exemption":
                    lifecycles.remove_exemption(
                        db, organization=scope.organization, artefact_type=str(row["artefact_type"]), project_id=project.id, actor_id=actor,
                    )
                else:
                    lifecycles.remove_skip_exemption(db, organization=scope.organization, project_id=project.id, actor_id=actor)
        except HTTPException as error:
            savepoint.rollback()
            warn(f"{_lifecycle_key(row)}: {error.detail}")
            continue
        savepoint.commit()


def lifecycle_section() -> SetupSection:
    """The lifecycle section: required states, exemptions and the skip rule (organisation); turned-off states and the skip
    choice (project)."""
    return rows_section(
        key="lifecycle", name="Lifecycle settings",
        description=(
            "Organisation: the states every project must keep, the projects exempt from that and the rule on skipping steps. "
            "Project: the optional states it turns off and its choice on skipping steps."
        ),
        levels=("organisation", "project"), read=_lifecycle_read, write=_lifecycle_write, remove=_lifecycle_remove,
        row_key=_lifecycle_key, allowed=_org_admin_only,
    )


# --- stage workflows --------------------------------------------------------------------------------------


def _workflow_read(scope: SetupScope) -> list[dict[str, Any]]:
    """The organisation's workflows, or a project's own workflows and the organisation workflows it hides."""
    db = scope.db
    project_id = None if scope.project is None else scope.project.id
    rows: list[dict[str, Any]] = [{"scope": "own", **w} for w in _export(db, scope.organization.id, project_id)]
    if scope.project is not None:
        hidden = definition_suppression.get_suppressed_ids(db, scope.project.id, stage_workflows.WORKFLOW_KIND)
        names = sorted(db.scalars(select(StageWorkflow.name).where(StageWorkflow.id.in_(hidden)))) if hidden else []
        rows += [{"scope": "hidden", "name": n} for n in names]
    return rows


def _export(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> list[dict[str, Any]]:
    """One tier's workflows as `{name, phases: [{name, kind}]}`."""
    from app.services.stage_workflow_bundle import export_workflows

    return export_workflows(db, organization_id, project_id)


def _workflow_key(row: Mapping[str, Any]) -> str:
    """The identity of a workflow row: its name, `hidden:` for a hidden organisation workflow."""
    return f"hidden:{row.get('name', '')}" if row.get("scope") == "hidden" else f"workflow:{str(row.get('name', ''))}"


def _workflow_write(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> dict[str, str]:
    """Creates the workflows the rows name and updates one of the same name, keeping the phases it already has by name;
    returns the reason for each row refused, by row key."""
    db = scope.db
    refused: dict[str, str] = {}
    organization_id = scope.organization.id
    project_id = None if scope.project is None else scope.project.id
    tier = {
        w.name.casefold(): w for w in db.scalars(
            select(StageWorkflow).where(
                StageWorkflow.organization_id == organization_id,
                StageWorkflow.project_id.is_(None) if project_id is None
                else StageWorkflow.project_id == project_id,
            )
        )
    }
    org_workflows = {
        w.name.casefold(): w for w in db.scalars(select(StageWorkflow).where(
            StageWorkflow.organization_id == organization_id, StageWorkflow.project_id.is_(None),
        ))
    }
    for row in rows:
        name = str(row.get("name", "")).strip()
        if row.get("scope") == "hidden":
            workflow = org_workflows.get(name.casefold())
            if workflow is None:
                refused[_workflow_key(row)] = f"The hidden workflow {name!r} was skipped: the organisation has no such workflow."
                warn(refused[_workflow_key(row)])
            elif scope.project is not None:
                definition_suppression.hide_definition(db, scope.project.id, stage_workflows.WORKFLOW_KIND, workflow.id)
            continue
        savepoint = db.begin_nested()
        try:
            existing = tier.get(name.casefold())
            held = {p.name.casefold(): p.id for p in stage_workflows.phases_of(db, existing.id)} if existing is not None else {}
            phases = [
                PhaseInput(name=str(p["name"]), kind=StagePhaseKind(p["kind"]), id=held.get(str(p["name"]).casefold()))
                for p in row.get("phases") or []
            ]
            written = stage_workflows.write_workflow(
                db, organization_id=organization_id, project_id=project_id, name=name, phases=phases, workflow=existing,
                actor_id=scope.user.id,
            )
        except (ValueError, KeyError, TypeError, WorkflowConflict) as error:
            savepoint.rollback()
            refused[_workflow_key(row)] = str(error)
            warn(f"{name or 'A workflow'}: {error}")
            continue
        savepoint.commit()
        tier[name.casefold()] = written
    return refused


def _workflow_remove(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """Deletes the workflows the file lacks and shows the hidden ones again; one a stage follows is reported and kept."""
    db = scope.db
    organization_id = scope.organization.id
    project_id = None if scope.project is None else scope.project.id
    for row in rows:
        name = str(row.get("name", ""))
        if row.get("scope") == "hidden":
            if scope.project is None:
                continue
            workflow = db.scalar(select(StageWorkflow).where(
                StageWorkflow.organization_id == organization_id, StageWorkflow.project_id.is_(None),
                StageWorkflow.name == name,
            ))
            if workflow is not None:
                definition_suppression.restore_definitions(db, scope.project.id, stage_workflows.WORKFLOW_KIND, {workflow.id})
            continue
        workflow = db.scalar(select(StageWorkflow).where(
            StageWorkflow.organization_id == organization_id,
            StageWorkflow.project_id.is_(None) if project_id is None else StageWorkflow.project_id == project_id,
            StageWorkflow.name == name,
        ))
        if workflow is None:
            continue
        savepoint = db.begin_nested()
        try:
            stage_workflows.delete_workflow(db, workflow, scope.user.id)
        except WorkflowConflict as error:
            savepoint.rollback()
            warn(f"{name}: {error}")
            continue
        savepoint.commit()


def stage_workflows_section() -> SetupSection:
    """The stage workflow section: the organisation's workflows, or a project's own and the ones it hides."""
    return rows_section(
        key="stage_workflows", name="Stage workflows",
        description="The workflows stages follow, their statuses and kinds. A project also carries the organisation workflows it hides.",
        levels=("organisation", "project"), read=_workflow_read, write=_workflow_write, remove=_workflow_remove,
        row_key=_workflow_key, label=lambda r: str(r.get("name", "")), allowed=_org_admin_only,
    )


CORE_SECTIONS: dict[str, SetupSection] = {
    "requirement_types": vocabulary_section(
        key="requirement_types", name="Requirement types",
        description="The organisation's requirement types, or a project's own types and the organisation types it hides.",
        vocabulary=REQUIREMENT_TYPES, entity_type="requirement_type_definition",
    ),
    "lifecycle": lifecycle_section(),
    "stage_workflows": stage_workflows_section(),
}
