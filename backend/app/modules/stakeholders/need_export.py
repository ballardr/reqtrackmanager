"""
Module: modules.stakeholders.need_export

The Stakeholder Need part of this module's project bundle export/import (`export.py` and
`stakeholder_export.py` hold the other halves; `module.py` composes them). A Need is project-scoped, so
there is no org-level half.

Design decisions:
- Current content and status only, no version history or comments; cross-references use portable keys
  (a user's email, a Stakeholder or Persona's name and scope, a Requirement's unique code), never ids.
- Needs import after the Persona and Stakeholder halves and after core Requirements; a holder or
  Requirement the target lacks is skipped with a warning.
- A Need can quote what a person said, so a bundle holding Needs is treated as Confidential.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.file import FileAsset
from app.models.project import Project
from app.models.requirement import Requirement
from app.models.user import User
from app.modules.stakeholders._principals import NEED_PRINCIPAL_FIELDS, principals_from_bundle, principals_to_bundle
from app.modules.stakeholders.enums import NeedStatus, PersonaScope, StakeholderScope
from app.modules.stakeholders.models import Persona, Stakeholder, StakeholderNeed, StakeholderNeedFile, StakeholderNeedVersion
from app.modules.stakeholders.service import (
    NEED_ARTEFACT_TYPE,
    STAKEHOLDER_ARTEFACT_TYPE,
    add_gives_rise_to_link,
    add_has_need_link,
    create_need,
    get_current_need_version,
    get_current_persona_version,
    get_current_stakeholder_version,
    list_need_holders,
    list_need_requirement_links,
    prime_linked_people,
)
from app.services.bundle_common import BundleImportWarnings, UserResolver, export_file_links, import_bundled_file, prime_file_links
from app.services.bundle_legacy_end import legacy_end_status
from app.services.bundle_record_links import link_key, restored_record
from app.services.current_versions import prime_current_versions, prime_records
from app.services.external_references import prime_record_references, record_references, restore_record_references
from app.services.lookups import get_or_404
from app.services.placements import prime_record_placements, record_placements, restore_record_placements
from app.services.relationships import prime_links
from app.services.tags import prime_record_tag_names, record_tag_names, restore_record_tags
from app.services.template_reset import fresh_drafts

_TEXT_FIELDS = ("name", "description", "rationale")


def _j(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _need_json(db: Session, need: StakeholderNeed, project: Project, emails: dict[UUID, str]) -> dict[str, Any]:
    v = get_current_need_version(db, need.id)
    holders = []
    for _, kind, record in list_need_holders(db, need, project.organization_id):
        name = (
            get_current_stakeholder_version(db, record.id).name if kind == STAKEHOLDER_ARTEFACT_TYPE
            else get_current_persona_version(db, record.id).name
        )
        holders.append({"kind": kind, "name": name, "scope": record.scope.value})
    codes = []
    for link in list_need_requirement_links(db, need, project.organization_id):
        requirement = db.get(Requirement, link.target_id)
        if requirement is not None:
            codes.append(requirement.unique_code)
    return {
        "unique_code": need.unique_code,  # informational: an import numbers the need afresh
        **{f: getattr(v, f) for f in _TEXT_FIELDS}, "status": v.status.value,
        **principals_to_bundle(db, v,
            NEED_PRINCIPAL_FIELDS), "created_by_email": emails.get(need.creator_id), "created_at": _j(need.created_at), "holders": holders,
        "link_key": link_key(NEED_ARTEFACT_TYPE, need.id),
        "requirement_unique_codes": codes, "tags": record_tag_names(db, NEED_ARTEFACT_TYPE, need.id),
        "placements": record_placements(db, NEED_ARTEFACT_TYPE, need.id),
        "external_references": record_references(db, NEED_ARTEFACT_TYPE, need.id),
    }


def export_project_data(db: Session, project: Project) -> tuple[dict[str, Any], dict[UUID, FileAsset]]:
    """The project's needs with their holders, requirement codes and attachments."""
    needs = list(db.scalars(
        select(StakeholderNeed).where(StakeholderNeed.project_id == project.id).order_by(StakeholderNeed.created_at)
    ).all())
    user_ids = {need.creator_id for need in needs}
    emails = {u.id: u.email for u in db.scalars(select(User).where(User.id.in_(user_ids)))} if user_ids else {}
    assets: dict[UUID, FileAsset] = {}
    ids = [n.id for n in needs]
    prime_current_versions(db, StakeholderNeedVersion, "need_id", ids)
    prime_links(db, NEED_ARTEFACT_TYPE, ids)
    prime_linked_people(db, NEED_ARTEFACT_TYPE, ids)
    prime_records(db, Requirement, {
        link.target_id for need in needs for link in list_need_requirement_links(db, need, project.organization_id)
    })
    prime_record_tag_names(db, NEED_ARTEFACT_TYPE, ids)
    prime_record_placements(db, NEED_ARTEFACT_TYPE, ids)
    prime_record_references(db, NEED_ARTEFACT_TYPE, ids)
    prime_file_links(db, StakeholderNeedFile, "need_id", ids)
    out = []
    for need in needs:
        entry = _need_json(db, need, project, emails)
        entry["attachments"] = export_file_links(db, StakeholderNeedFile, "need_id", need.id, assets)
        out.append(entry)
    return {"project_stakeholder_needs": out}, assets


def reset_for_template(data: dict[str, Any]) -> None:
    """Starter Needs become drafts."""
    fresh_drafts(data.get("project_stakeholder_needs", []), status=NeedStatus.DRAFT.value)


def import_project_data(
    db: Session, project: Project, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes], current_user: User,
    users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """Recreates the project's needs, their holder and requirement links and
    attachments. Runs after the Persona and Stakeholder halves."""
    organization_id = project.organization_id
    stakeholders = {
        (get_current_stakeholder_version(db, s.id).name, s.scope.value): s.id
        for s in db.scalars(select(Stakeholder).where(
            ((Stakeholder.organization_id == organization_id) & (Stakeholder.scope == StakeholderScope.ORGANIZATION))
            | ((Stakeholder.project_id == project.id) & (Stakeholder.scope == StakeholderScope.PROJECT))
        ))
    }
    personas = {
        (get_current_persona_version(db, p.id).name, p.scope.value): p.id
        for p in db.scalars(select(Persona).where(
            ((Persona.organization_id == organization_id) & (Persona.scope == PersonaScope.ORGANIZATION))
            | ((Persona.project_id == project.id) & (Persona.scope == PersonaScope.PROJECT))
        ))
    }
    requirement_ids = {
        r.unique_code: r.id for r in db.scalars(select(Requirement).where(Requirement.project_id == project.id))
    }
    for n in data.get("project_stakeholder_needs", []):
        context = f"Stakeholder Need {n['name']!r}"
        creator_id = users.resolve(n.get("created_by_email"), required=True, context=f"{context} creator")
        creator = get_or_404(db, User, creator_id, "User")
        need = create_need(
            db, project=project, creator=creator,
            **principals_from_bundle(
                db, n, NEED_PRINCIPAL_FIELDS, organization_id=organization_id, project_id=project.id, users=users,
                warnings=warnings, context=context,
            ),
            **{f: n.get(f, "") for f in _TEXT_FIELDS},
        )
        version = get_current_need_version(db, need.id)
        version.status = NeedStatus(legacy_end_status(NEED_ARTEFACT_TYPE, n.get("status", "draft"), bool(n.get("is_archived"))))
        version.change_note = "Imported from bundle."
        db.flush()
        restore_record_tags(
            db, organization_id=organization_id, record_project_id=project.id, actor_id=creator_id,
            artefact_type=NEED_ARTEFACT_TYPE, artefact_id=need.id, names=n.get("tags"),
        )
        restored_record(NEED_ARTEFACT_TYPE, n, need.id)
        restore_record_placements(
            db, project_id=project.id, actor_id=creator_id,
            artefact_type=NEED_ARTEFACT_TYPE, artefact_id=need.id, entries=n.get("placements"),
        )
        restore_record_references(
            db, organization_id=organization_id, record_project_id=project.id, actor_id=creator_id,
            artefact_type=NEED_ARTEFACT_TYPE, artefact_id=need.id, entries=n.get("external_references"),
        )
        for holder in n.get("holders", []):
            lookup = stakeholders if holder["kind"] == STAKEHOLDER_ARTEFACT_TYPE else personas
            holder_id = lookup.get((holder["name"], holder["scope"]))
            if holder_id is None:
                warnings.add(f"{context}: holder {holder['name']!r} not found — link skipped.")
                continue
            try:
                add_has_need_link(db, holder["kind"], holder_id, need, current_user, organization_id=organization_id)
            except ValueError as exc:
                warnings.add(f"{context}: {exc}")
        for code in n.get("requirement_unique_codes", []):
            requirement_id = requirement_ids.get(code)
            if requirement_id is None:
                warnings.add(f"{context}: Requirement {code!r} not found — link skipped.")
                continue
            try:
                add_gives_rise_to_link(db, need, requirement_id, current_user, organization_id=organization_id)
            except ValueError as exc:
                warnings.add(f"{context}: {exc}")
        for att in n.get("attachments", []):
            att_bytes = file_bytes_by_ref.get(att["file_ref"])
            if att_bytes is None:
                continue
            uploader_id = (
                users.resolve(att.get("linked_by_email"), required=False, context="Stakeholder Need attachment uploader")
                or current_user.id
            )
            asset = import_bundled_file(
                db, organization_id=organization_id, uploaded_by=uploader_id, filename=att["filename"],
                content_type=att.get("content_type") or "application/octet-stream", data=att_bytes,
                confidential=bool(att.get("confidential")),
            )
            db.add(StakeholderNeedFile(need_id=need.id, file_id=asset.id, linked_by=uploader_id, created_at=datetime.now(UTC)))
    db.flush()
