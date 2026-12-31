"""
Module: modules.decisions.export

Contributes Decisions to the org/project bundle export and import through
`ModuleOrgBundleHooks`/`ModuleProjectBundleHooks`: Decision templates and the organisation's Decision types (org),
and the project's type rows (overrides, its own types, hidden organisation types), Decisions (with attachments) and links.
- Status is imported as exported (a restore); a superseded Decision keeps its
  "Supersedes" link without re-running the transition. Comments do not travel.
- The options comparisons, their types and the project's setting for them come from `comparisons.export`.
- Types travel by name (`services.vocabulary_bundle`); codes are information only; owners are principals.
- A bundle written before the organisation tier holds `decision_types` as a list of the project's own names; it imports
  as project-local types.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.file import FileAsset
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons import export as comparison_export
from app.modules.decisions.comparisons.service import COMPARISON_TYPES
from app.modules.decisions.enums import DecisionStatus
from app.modules.decisions.models import Decision, DecisionFile, DecisionTemplateDefinition
from app.modules.decisions.service import DECISION_ARTEFACT_TYPE, DECISION_CODE_PREFIX, DECISION_TYPES, decision_type_names
from app.services.bundle_common import BundleImportWarnings, UserResolver, export_file_links, import_file_links, prime_file_links
from app.services.bundle_legacy_end import legacy_end_status
from app.services.bundle_links import export_artefact_links, import_artefact_links
from app.services.bundle_record_links import link_key, restored_record
from app.services.external_references import prime_record_references, record_references, restore_record_references
from app.services.placements import prime_record_placements, record_placements, restore_record_placements
from app.services.principals import principal_columns_from_bundle, principal_to_bundle
from app.services.record_reviews import prime_record_reviews, record_review_entry, restore_record_review
from app.services.sequences import generate_unique_code
from app.services.tags import prime_record_tag_names, record_tag_names, restore_record_tags
from app.services.template_reset import fresh_drafts
from app.services.vocabulary_bundle import NameResolver, export_org_list, export_project_list, import_org_list

_TEXT_FIELDS = ("context", "options_considered", "chosen_option", "rationale", "consequences", "assumptions", "constraints", "document")
_TEMPLATE_FIELDS = (
    "description", "context_prompt", "options_considered_prompt", "chosen_option_prompt", "rationale_prompt",
    "consequences_prompt", "assumptions_prompt", "constraints_prompt",
)
_LINKS_KEY = "decision_links"


def _j(value: datetime | date | None) -> str | None:
    """ISO 8601 text for a date or instant, or None."""
    return value.isoformat() if value else None


def _dt(value: str | None) -> datetime | None:
    """Parses an exported instant, or None."""
    return datetime.fromisoformat(value) if value else None


def _date(value: str | None) -> date | None:
    """Parses an exported plain date, or None."""
    return date.fromisoformat(value) if value else None


# --- Org level ---------------------------------------------------------------


def export_org_data(db: Session, org: Organization) -> dict[str, Any]:
    """`ModuleOrgBundleHooks.export`: the organisation's Decision templates, Decision types, comparison types and
    comparison settings."""
    templates = db.scalars(
        select(DecisionTemplateDefinition).where(DecisionTemplateDefinition.organization_id == org.id)
        .order_by(DecisionTemplateDefinition.sort_order, DecisionTemplateDefinition.id)
    ).all()
    return {
        "decision_templates": [
            {"name": t.name, "sort_order": t.sort_order, **{f: getattr(t, f) for f in _TEMPLATE_FIELDS}} for t in templates
        ],
        "decision_types": export_org_list(db, org, DECISION_TYPES),
        comparison_export.TYPES_KEY: export_org_list(db, org, COMPARISON_TYPES),
        comparison_export.SETTINGS_KEY: comparison_export.export_settings(db, org),
    }


def import_org_data(
    db: Session, org: Organization, data: dict[str, Any], users: UserResolver, warnings: BundleImportWarnings,
    resolutions: dict[str, str] | None,
) -> None:
    """`ModuleOrgBundleHooks.import_`: recreates Decision templates, Decision types, comparison types and comparison
    settings, skipping a name the organisation already has (so a default seeded at creation is not doubled)."""
    import_org_list(db, org, DECISION_TYPES, data.get("decision_types", []))
    import_org_list(db, org, COMPARISON_TYPES, data.get(comparison_export.TYPES_KEY, []))
    comparison_export.import_settings(db, org, data.get(comparison_export.SETTINGS_KEY), actor_id=None)
    existing = {t.name for t in db.scalars(select(DecisionTemplateDefinition).where(DecisionTemplateDefinition.organization_id == org.id))}
    for t in data.get("decision_templates", []):
        if t["name"] in existing:
            continue
        db.add(DecisionTemplateDefinition(
            organization_id=org.id, name=t["name"], sort_order=t.get("sort_order", len(existing)),
            **{f: t.get(f) for f in _TEMPLATE_FIELDS},
        ))
        existing.add(t["name"])
    db.flush()


# --- Project level -----------------------------------------------------------


def export_project_data(db: Session, project: Project) -> tuple[dict[str, Any], dict[uuid.UUID, FileAsset]]:
    """`ModuleProjectBundleHooks.export`: the project's Decision type rows and hidden organisation types, its
    Decisions with attachments (archived included — a bundle is a backup) and their links."""
    assets: dict[uuid.UUID, FileAsset] = {}
    decisions = list(db.scalars(select(Decision).where(Decision.project_id == project.id).order_by(Decision.unique_code)))
    type_names = decision_type_names(db, [d.decision_type_id for d in decisions])
    user_ids = {d.creator_id for d in decisions}
    emails = {u.id: u.email for u in db.scalars(select(User).where(User.id.in_({u for u in user_ids if u})))} if decisions else {}
    prime_record_tag_names(db, DECISION_ARTEFACT_TYPE, [d.id for d in decisions])
    prime_record_placements(db, DECISION_ARTEFACT_TYPE, [d.id for d in decisions])
    prime_record_reviews(db, DECISION_ARTEFACT_TYPE, [d.id for d in decisions])
    prime_record_references(db, DECISION_ARTEFACT_TYPE, [d.id for d in decisions])
    prime_file_links(db, DecisionFile, "decision_id", [d.id for d in decisions])
    entries = [
        {
            "ref": d.unique_code, "title": d.title, "decision_statement": d.decision_statement,
            "type_name": type_names.get(d.decision_type_id), "status": d.status.value,
            "decision_date": _j(d.decision_date), "decision_maker": principal_to_bundle(db, d.decision_maker_type, d.decision_maker_id),
            "owner": principal_to_bundle(db, d.owner_type, d.owner_id), **{f: getattr(d, f) for f in _TEXT_FIELDS},
            "created_by_email": emails.get(d.creator_id), "created_at": _j(d.created_at),
            "link_key": link_key(DECISION_ARTEFACT_TYPE, d.id),
            "tags": record_tag_names(db, DECISION_ARTEFACT_TYPE, d.id),
            "placements": record_placements(db, DECISION_ARTEFACT_TYPE, d.id),
            "review": record_review_entry(db, DECISION_ARTEFACT_TYPE, d.id),
            "external_references": record_references(db, DECISION_ARTEFACT_TYPE, d.id),
            "attachments": export_file_links(db, DecisionFile, "decision_id", d.id, assets),
        }
        for d in decisions
    ]
    return {
        "decision_types": export_project_list(db, project, DECISION_TYPES),
        "decisions": entries,
        _LINKS_KEY: export_artefact_links(db, project, {DECISION_ARTEFACT_TYPE: {d.id: d.unique_code for d in decisions}}),
        **comparison_export.export_project(db, project, assets),
    }, assets


def reset_for_template(data: dict[str, Any]) -> None:
    """`ModuleProjectBundleHooks.template_reset`: starter Decisions become fresh drafts with no decision date, and
    starter options comparisons fresh drafts with no conclusion."""
    fresh_drafts(data.get("decisions", []), status=DecisionStatus.DRAFT.value, clear=("decision_date",))
    comparison_export.reset_for_template(data)


def import_project_data(
    db: Session, project: Project, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes], current_user: User,
    users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """`ModuleProjectBundleHooks.import_`: recreates the project's Decision types and Decisions
    (numbered afresh) with attachments, tags and links. A user or group the target cannot match
    is replaced or left unset with a warning, never guessed. Options comparisons follow, so a link to a Decision resolves."""
    _import_decisions(db, project, data, file_bytes_by_ref, current_user, users, warnings)
    comparison_export.import_project(db, project, data, file_bytes_by_ref, current_user, users, warnings)


def _import_decisions(
    db: Session, project: Project, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes], current_user: User,
    users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """The Decision types and Decisions of `import_project_data`; does nothing for a bundle with neither."""
    if not data.get("decisions") and not data.get("decision_types"):
        return
    organization_id = project.organization_id
    types = NameResolver(db, DECISION_TYPES, organization_id, project, warnings, "Decision type")
    type_list = data.get("decision_types") or {}
    if isinstance(type_list, list):
        type_list = {"rows": [{"name_override": t["name"], "display_order_override": t.get("sort_order")} for t in type_list]}
    types.import_project_rows(type_list.get("rows", []))
    db.flush()

    by_ref: dict[str, uuid.UUID] = {}
    for entry in data.get("decisions", []):
        context = f"Decision {entry['ref']}"
        type_id = types.row_id(entry.get("type_name") or "Imported")
        creator_id = users.resolve(entry.get("created_by_email"), required=True, context=f"{context} creator")
        maker = principal_columns_from_bundle(
            db, entry, "decision_maker", organization_id=organization_id, project_id=project.id, users=users,
            warnings=warnings, context=f"{context} decision maker", required=False,
        )
        decision = Decision(
            project_id=project.id, unique_code=generate_unique_code(db, project, DECISION_ARTEFACT_TYPE, DECISION_CODE_PREFIX),
            title=entry["title"], decision_statement=entry["decision_statement"], decision_type_id=type_id,
            status=DecisionStatus(legacy_end_status(DECISION_ARTEFACT_TYPE, entry.get("status", "draft"),
                bool(entry.get("is_archived")))), decision_date=_date(entry.get("decision_date")),
            **maker,
            **principal_columns_from_bundle(
                db, entry, "owner", organization_id=organization_id, project_id=project.id, users=users, warnings=warnings,
                context=f"{context} owner", required=True,
            ),
            **{f: entry.get(f) for f in _TEXT_FIELDS}, creator_id=creator_id,
        )
        db.add(decision)
        db.flush()
        by_ref[entry["ref"]] = decision.id
        restore_record_tags(
            db, organization_id=organization_id, record_project_id=project.id, actor_id=creator_id,
            artefact_type=DECISION_ARTEFACT_TYPE, artefact_id=decision.id, names=entry.get("tags"),
        )
        restored_record(DECISION_ARTEFACT_TYPE, entry, decision.id)
        restore_record_placements(
            db, project_id=project.id, actor_id=creator_id,
            artefact_type=DECISION_ARTEFACT_TYPE, artefact_id=decision.id, entries=entry.get("placements"),
        )
        restore_record_review(
            db, organization_id=organization_id, project_id=project.id, actor_id=creator_id,
            artefact_type=DECISION_ARTEFACT_TYPE, artefact_id=decision.id, entry=entry.get("review"),
        )
        restore_record_references(
            db, organization_id=organization_id, record_project_id=project.id, actor_id=creator_id,
            artefact_type=DECISION_ARTEFACT_TYPE, artefact_id=decision.id, entries=entry.get("external_references"),
        )
        import_file_links(
            db, organization_id=organization_id, file_model=DecisionFile, fk="decision_id", record_id=decision.id,
            entries=entry.get("attachments", []), file_bytes_by_ref=file_bytes_by_ref, current_user=current_user,
            users=users, context=context,
        )

    import_artefact_links(
        db, project, data.get(_LINKS_KEY, []), {DECISION_ARTEFACT_TYPE: by_ref}, current_user, users, warnings,
        context="Decisions",
    )
    types.hide(type_list.get("hidden", []))
    db.flush()
