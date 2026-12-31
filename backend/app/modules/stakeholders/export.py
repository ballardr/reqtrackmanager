"""
Module: modules.stakeholders.export

Contributes Personas to the org/project bundle export and import
(`ModuleOrgBundleHooks`/`ModuleProjectBundleHooks`): the Persona type
vocabulary and org personas (org); project personas with attachments, type
overrides and weight overrides (project). Only current content travels;
cross-references use portable keys. Org personas travel with their attachments
(`export_org_files`, `import_org_records`); a merge skips a same-named persona or type so re-import is idempotent.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.file import FileAsset
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.stakeholders._principals import PERSONA_PRINCIPAL_FIELDS, principals_from_bundle, principals_to_bundle
from app.modules.stakeholders.enums import PersonaScope, PersonaStatus
from app.modules.stakeholders.models import (
    Persona,
    PersonaFile,
    PersonaTypeDefinition,
    PersonaVersion,
    ProjectPersonaType,
    ProjectPersonaVisibility,
    ProjectPersonaWeight,
)
from app.modules.stakeholders.service import (
    PERSONA_ARTEFACT_TYPE,
    PERSONA_TYPES,
    create_persona,
    get_current_persona_version,
    prime_people,
)
from app.services.bundle_common import (
    BundleImportWarnings,
    UserResolver,
    export_file_links,
    import_bundled_file,
    import_file_links,
    prime_file_links,
)
from app.services.bundle_legacy_end import legacy_end_status
from app.services.bundle_record_links import link_key, restored_record
from app.services.current_versions import prime_current_versions
from app.services.external_references import prime_record_references, record_references, restore_record_references
from app.services.import_names import with_bundle_names
from app.services.lookups import get_or_404
from app.services.placements import prime_record_placements, record_placements, restore_record_placements
from app.services.relationships import prime_links
from app.services.tags import prime_record_tag_names, record_tag_names, restore_record_tags
from app.services.template_reset import fresh_drafts

_TEXT_FIELDS = (
    "name", "description", "role_title", "goals", "needs", "behaviours", "context_environment",
    "skills_proficiency", "frequency_of_use", "constraints", "weight",
)


def _j(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _emails(db: Session, user_ids: set[UUID | None]) -> dict[UUID, str]:
    ids = {u for u in user_ids if u is not None}
    return {u.id: u.email for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def _persona_json(db: Session, persona: Persona, ref: str, emails: dict[UUID, str]) -> dict[str, Any]:
    v = get_current_persona_version(db, persona.id)
    # `unique_code` is informational: an import numbers the persona afresh and matches by `ref`/name.
    data: dict[str, Any] = {"ref": ref, "unique_code": persona.unique_code, **{f: getattr(v, f) for f in _TEXT_FIELDS}}
    type_name = PERSONA_TYPES.display_name(db, org_type_id=v.org_type_id, project_type_id=v.project_type_id)
    type_is_local = False
    if v.project_type_id is not None:
        type_is_local = PERSONA_TYPES.is_project_local(db, v.project_type_id)
    data.update({
        "type_name": type_name, "type_is_project_local": type_is_local, "status": v.status.value,
        **principals_to_bundle(db, v, PERSONA_PRINCIPAL_FIELDS), "created_by_email": emails.get(persona.creator_id),
        "created_at": _j(persona.created_at),
        "link_key": link_key(PERSONA_ARTEFACT_TYPE, persona.id),
        "tags": record_tag_names(db, PERSONA_ARTEFACT_TYPE, persona.id),
        "placements": record_placements(db, PERSONA_ARTEFACT_TYPE, persona.id),
        "external_references": record_references(db, PERSONA_ARTEFACT_TYPE, persona.id),
    })
    return data


def _persona_emails(db: Session, personas: list[Persona]) -> dict[UUID, str]:
    return _emails(db, {p.creator_id for p in personas})


# --- Org level ---------------------------------------------------------------


def export_org_data(db: Session, org: Organization) -> dict[str, Any]:
    """The org's Persona types. Org personas carry files, so `export_org_files` writes them."""
    types = db.scalars(
        select(PersonaTypeDefinition).where(PersonaTypeDefinition.organization_id == org.id)
        .order_by(PersonaTypeDefinition.sort_order, PersonaTypeDefinition.id)
    ).all()
    return {"persona_types": [{"name": t.name, "sort_order": t.sort_order, "is_active": t.is_active} for t in types]}


def export_org_files(db: Session, org: Organization, assets: dict[UUID, FileAsset]) -> dict[str, Any]:
    """The org-scoped personas with their attachments (archived included — a bundle is a backup, readers filter)."""
    personas = list(db.scalars(
        select(Persona).where(Persona.organization_id == org.id, Persona.scope == PersonaScope.ORGANIZATION)
        .order_by(Persona.created_at)
    ).all())
    emails = _persona_emails(db, personas)
    prime_file_links(db, PersonaFile, "persona_id", [p.id for p in personas])
    entries = []
    for number, persona in enumerate(personas, start=1):
        entry = _persona_json(db, persona, f"PERSONA-{number}", emails)
        entry["attachments"] = export_file_links(db, PersonaFile, "persona_id", persona.id, assets)
        entries.append(entry)
    return {"personas": entries}


def _create_persona_from_json(
    db: Session, data: dict[str, Any], *, scope: PersonaScope, organization_id: UUID, project_id: UUID | None,
    org_type_id: UUID | None, project_type_id: UUID | None, users: UserResolver, warnings: BundleImportWarnings,
) -> Persona:
    creator_id = users.resolve(data.get("created_by_email"), required=True, context=f"Persona {data['name']!r} creator")
    creator = get_or_404(db, User, creator_id, "User")
    persona = create_persona(
        db, scope=scope, organization_id=organization_id, project_id=project_id, creator=creator,
        org_type_id=org_type_id, project_type_id=project_type_id,
        **principals_from_bundle(
            db, data, PERSONA_PRINCIPAL_FIELDS, organization_id=organization_id, project_id=project_id, users=users,
            warnings=warnings, context=f"Persona {data['name']!r}",
        ),
        **{f: data.get(f, "" if f != "weight" else None) for f in _TEXT_FIELDS},
    )
    version = get_current_persona_version(db, persona.id)
    version.status = PersonaStatus(legacy_end_status(PERSONA_ARTEFACT_TYPE, data.get("status", "draft"), bool(data.get("is_archived"))))
    version.change_note = "Imported from bundle."
    db.flush()
    restore_record_tags(
        db, organization_id=organization_id, record_project_id=project_id, actor_id=creator_id,
        artefact_type=PERSONA_ARTEFACT_TYPE, artefact_id=persona.id, names=data.get("tags"),
    )
    restored_record(PERSONA_ARTEFACT_TYPE, data, persona.id)
    restore_record_placements(
        db, project_id=project_id, actor_id=creator_id,
        artefact_type=PERSONA_ARTEFACT_TYPE, artefact_id=persona.id, entries=data.get("placements"),
    )
    restore_record_references(
        db, organization_id=organization_id, record_project_id=project_id, actor_id=creator_id,
        artefact_type=PERSONA_ARTEFACT_TYPE, artefact_id=persona.id, entries=data.get("external_references"),
    )
    return persona


def import_org_data(
    db: Session, org: Organization, data: dict[str, Any], users: UserResolver, warnings: BundleImportWarnings,
    resolutions: dict[str, str] | None,
) -> None:
    """Recreates Persona types, skipping names the org already has."""
    existing_types = with_bundle_names(
        {t.name: t for t in db.scalars(select(PersonaTypeDefinition).where(PersonaTypeDefinition.organization_id == org.id))},
        PersonaTypeDefinition,
    )
    for t in data.get("persona_types", []):
        if t["name"] in existing_types:
            continue
        row = PersonaTypeDefinition(
            organization_id=org.id, name=t["name"], sort_order=t.get("sort_order", len(existing_types)),
            is_active=t.get("is_active", True),
        )
        db.add(row)
        existing_types[t["name"]] = row
    db.flush()


def import_org_records(
    db: Session, org: Organization, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes], current_user: User,
    users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """Recreates org personas with their attachments, skipping same-named ones. Runs after the types exist."""
    existing_types = with_bundle_names(
        {t.name: t for t in db.scalars(select(PersonaTypeDefinition).where(PersonaTypeDefinition.organization_id == org.id))},
        PersonaTypeDefinition,
    )
    existing_names = {
        get_current_persona_version(db, p.id).name
        for p in db.scalars(select(Persona).where(Persona.organization_id == org.id, Persona.scope == PersonaScope.ORGANIZATION))
    }
    for p in data.get("personas", []):
        if p["name"] in existing_names:
            warnings.add(f"Persona {p['name']!r} already exists in this organisation — skipped.")
            continue
        type_row = existing_types.get(p.get("type_name") or "")
        if p.get("type_name") and type_row is None:
            warnings.add(f"Persona {p['name']!r}: type {p['type_name']!r} not found — left untyped.")
        persona = _create_persona_from_json(
            db, p, scope=PersonaScope.ORGANIZATION, organization_id=org.id, project_id=None,
            org_type_id=type_row.id if type_row else None, project_type_id=None, users=users, warnings=warnings,
        )
        import_file_links(
            db, organization_id=org.id, file_model=PersonaFile, fk="persona_id", record_id=persona.id,
            entries=p.get("attachments", []), file_bytes_by_ref=file_bytes_by_ref, current_user=current_user,
            users=users, context=f"Persona {p['name']!r}", is_org_resource=True,
        )
    db.flush()


# --- Project level -----------------------------------------------------------


def export_project_data(db: Session, project: Project) -> tuple[dict[str, Any], dict[UUID, FileAsset]]:
    """`ModuleProjectBundleHooks.export`: project-scoped personas with their
    attachments, the project's type rows and its weight overrides (which may
    target an org persona, recorded by that persona's name)."""
    assets: dict[UUID, FileAsset] = {}
    personas = list(db.scalars(
        select(Persona).where(Persona.project_id == project.id, Persona.scope == PersonaScope.PROJECT).order_by(Persona.created_at)
    ).all())
    emails = _persona_emails(db, personas)
    ids = [p.id for p in personas]
    versions = prime_current_versions(db, PersonaVersion, "persona_id", ids)
    PERSONA_TYPES.prime_display_names(db, [(v.org_type_id, v.project_type_id) for v in versions.values()])
    prime_links(db, PERSONA_ARTEFACT_TYPE, ids)
    prime_record_tag_names(db, PERSONA_ARTEFACT_TYPE, ids)
    prime_record_placements(db, PERSONA_ARTEFACT_TYPE, ids)
    prime_record_references(db, PERSONA_ARTEFACT_TYPE, ids)
    prime_file_links(db, PersonaFile, "persona_id", ids)
    personas_json = []
    for i, persona in enumerate(personas):
        entry = _persona_json(db, persona, f"PROJECT-PERSONA-{i + 1}", emails)
        entry["attachments"] = export_file_links(db, PersonaFile, "persona_id", persona.id, assets)
        personas_json.append(entry)

    types_json = []
    own_rows = list(db.scalars(
        select(ProjectPersonaType).where(ProjectPersonaType.project_id == project.id)
        .order_by(ProjectPersonaType.created_at, ProjectPersonaType.id)
    ))
    own_org_ids = {r.org_type_id for r in own_rows if r.org_type_id is not None}
    own_org_types = {
        t.id: t for t in db.scalars(select(PersonaTypeDefinition).where(PersonaTypeDefinition.id.in_(own_org_ids)))
    } if own_rows else {}
    for row in own_rows:
        org_type = own_org_types.get(row.org_type_id) if row.org_type_id else None
        types_json.append({
            "org_type_name": org_type.name if org_type else None, "name_override": row.name_override,
            "display_order_override": row.display_order_override, "is_enabled": row.is_enabled,
        })

    ref_by_id = {p.id: f"PROJECT-PERSONA-{i + 1}" for i, p in enumerate(personas)}
    weights_json = []
    weights = db.scalars(
        select(ProjectPersonaWeight).where(ProjectPersonaWeight.project_id == project.id)
        .order_by(ProjectPersonaWeight.created_at, ProjectPersonaWeight.id)
    ).all()
    visibilities = db.scalars(
        select(ProjectPersonaVisibility).where(ProjectPersonaVisibility.project_id == project.id)
        .order_by(ProjectPersonaVisibility.created_at, ProjectPersonaVisibility.id)
    ).all()
    prime_people(db, persona_ids=[w.persona_id for w in weights] + [v.persona_id for v in visibilities])
    for w in weights:
        if w.persona_id in ref_by_id:
            weights_json.append({"persona_ref": ref_by_id[w.persona_id], "weight": w.weight})
        else:
            target = db.get(Persona, w.persona_id)
            if target is not None and target.scope == PersonaScope.ORGANIZATION:
                weights_json.append({"org_persona_name": get_current_persona_version(db, target.id).name, "weight": w.weight})
    visibility_json = []
    for v in visibilities:
        target = db.get(Persona, v.persona_id)
        if target is not None and target.scope == PersonaScope.ORGANIZATION:
            visibility_json.append({"org_persona_name": get_current_persona_version(db, target.id).name, "hidden": v.hidden})
    return {
        "project_persona_types": types_json, "project_persona_hidden_org_types": PERSONA_TYPES.hidden_names(db, project.id, project.organization_id),
        "project_personas": personas_json,
        "project_persona_weights": weights_json, "project_persona_visibility": visibility_json,
    }, assets


def reset_for_template(data: dict[str, Any]) -> None:
    """`ModuleProjectBundleHooks.template_reset`: starter Personas become drafts."""
    fresh_drafts(data.get("project_personas", []), status=PersonaStatus.DRAFT.value)


def import_project_data(
    db: Session, project: Project, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes], current_user: User,
    users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """`ModuleProjectBundleHooks.import_`: recreates the project's type rows,
    personas (with attachments), weight overrides and visibility overrides. An org type or org
    persona named in the bundle that the target organisation lacks is skipped
    with a warning."""
    organization_id = project.organization_id
    org_types = with_bundle_names(
        {t.name: t for t in db.scalars(select(PersonaTypeDefinition).where(PersonaTypeDefinition.organization_id == organization_id))},
        PersonaTypeDefinition,
    )
    local_types: dict[str, ProjectPersonaType] = {}
    for t in data.get("project_persona_types", []):
        if t.get("org_type_name"):
            org_type = org_types.get(t["org_type_name"])
            if org_type is None:
                warnings.add(f"Persona type override for {t['org_type_name']!r} skipped — the organisation has no such type.")
                continue
            row = PERSONA_TYPES.get_or_create_project_type(db, project.id, organization_id, org_type.id)
            PERSONA_TYPES.set_override(
                db, row, name=t.get("name_override"), display_order=t.get("display_order_override"), is_enabled=t.get("is_enabled"),
            )
        else:
            row = PERSONA_TYPES.create_project_local(
                db, project.id, t["name_override"], display_order=t.get("display_order_override"),
            )
            row.is_enabled = t.get("is_enabled", True)
            local_types[t["name_override"]] = row

    persona_id_by_ref: dict[str, UUID] = {}
    for p in data.get("project_personas", []):
        project_type_id = None
        if p.get("type_name"):
            if p.get("type_is_project_local"):
                row = local_types.get(p["type_name"])
            else:
                org_type = org_types.get(p["type_name"])
                row = (
                    PERSONA_TYPES.get_or_create_project_type(db, project.id, organization_id, org_type.id)
                    if org_type else _find_renamed_override(db, project.id, p["type_name"])
                )
            if row is None:
                warnings.add(f"Persona {p['name']!r}: type {p['type_name']!r} not found — left untyped.")
            else:
                project_type_id = row.id
        persona = _create_persona_from_json(
            db, p, scope=PersonaScope.PROJECT, organization_id=organization_id, project_id=project.id,
            org_type_id=None, project_type_id=project_type_id, users=users, warnings=warnings,
        )
        persona_id_by_ref[p["ref"]] = persona.id
        for att in p.get("attachments", []):
            att_bytes = file_bytes_by_ref.get(att["file_ref"])
            if att_bytes is None:
                continue
            uploader_id = users.resolve(att.get("linked_by_email"), required=False, context="Persona attachment uploader") or current_user.id
            asset = import_bundled_file(
                db, organization_id=organization_id, uploaded_by=uploader_id, filename=att["filename"],
                content_type=att.get("content_type") or "application/octet-stream", data=att_bytes,
                confidential=bool(att.get("confidential")),
            )
            db.add(PersonaFile(persona_id=persona.id, file_id=asset.id, linked_by=uploader_id, created_at=datetime.now(UTC)))
    db.flush()

    org_persona_ids = {
        get_current_persona_version(db, persona.id).name: persona.id
        for persona in db.scalars(select(Persona).where(Persona.organization_id == organization_id, Persona.scope == PersonaScope.ORGANIZATION))
    }
    for w in data.get("project_persona_weights", []):
        persona_id = persona_id_by_ref.get(w.get("persona_ref", "")) or org_persona_ids.get(w.get("org_persona_name", ""))
        if persona_id is None:
            warnings.add("A persona weight override was skipped — its persona was not found in the target organisation.")
            continue
        db.add(ProjectPersonaWeight(project_id=project.id, persona_id=persona_id, weight=w["weight"]))
    for v in data.get("project_persona_visibility", []):
        persona_id = org_persona_ids.get(v.get("org_persona_name", ""))
        if persona_id is None:
            warnings.add("A persona visibility override was skipped — its persona was not found in the target organisation.")
            continue
        db.add(ProjectPersonaVisibility(project_id=project.id, persona_id=persona_id, hidden=v["hidden"]))
    # Hidden last: a persona above may use a type the project hides, which needs its row created first.
    for name in PERSONA_TYPES.hide_by_names(db, project.id, organization_id, data.get("project_persona_hidden_org_types", [])):
        warnings.add(f"Hidden persona type {name!r} skipped — the organisation has no such type.")
    db.flush()


def _find_renamed_override(db: Session, project_id: UUID, name: str) -> ProjectPersonaType | None:
    """The project's own type row whose effective name is `name` (a renamed
    org type whose org original no longer matches by name)."""
    return db.scalar(select(ProjectPersonaType).where(ProjectPersonaType.project_id == project_id, ProjectPersonaType.name_override == name))
