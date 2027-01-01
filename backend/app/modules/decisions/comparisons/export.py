"""
Module: modules.decisions.comparisons.export

The options comparison part of the organisation and project bundles: the comparison types, the settings, and the
comparisons with their parts, attached files, comments, tags, places, review dates, references and links.

Design decisions:
- The status and the conclusion are imported as exported, because a bundle is a backup. The approver and the person who
  concluded travel by e-mail address; one the target cannot match is left empty with a warning.
- Types travel by name and people as principals; a code is information only and an import numbers afresh.
- An instant travels in UTC and a due date as a plain date.
- Options, criteria, scores, pairwise answers and evaluators are written by `part_export`, and concluded versions by
  `version_export`. A project template carries no version and no comment.
- A comparison whose independent scores are sealed says so, and an import warns that the evaluators have to score again.

Dependencies: `part_export`, `services.bundle_common`, `services.vocabulary_bundle`, `service`.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.assessment import ScoringMode, WeightingMethod
from app.models.file import FileAsset
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons import part_export, service, version_export
from app.modules.decisions.comparisons.enums import ComparisonStatus, ModerationBy
from app.modules.decisions.comparisons.models import ComparisonFile, OptionsComparison
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.services.bundle_comments import export_comments, import_comments, strip_comments
from app.services.bundle_common import BundleImportWarnings, UserResolver, export_file_links, import_file_links, prime_file_links
from app.services.bundle_links import export_artefact_links, import_artefact_links
from app.services.bundle_record_links import link_key, restored_record
from app.services.external_references import prime_record_references, record_references, restore_record_references
from app.services.placements import prime_record_placements, record_placements, restore_record_placements
from app.services.principals import principal_columns_from_bundle, principal_to_bundle
from app.services.record_reviews import prime_record_reviews, record_review_entry, restore_record_review
from app.services.sequences import generate_unique_code
from app.services.tags import prime_record_tag_names, record_tag_names, restore_record_tags
from app.services.template_reset import fresh_drafts
from app.services.vocabulary_bundle import NameResolver, export_project_list

TYPES_KEY = "comparison_types"
SETTINGS_KEY = "comparison_settings"
RECORDS_KEY = "comparisons"
VERSIONS_KEY = "versions"
LINKS_KEY = "comparison_links"

_TEXT_FIELDS = (
    "question", "scoring_opened_reason", "summary", "recommendation", "recommendation_reason", "approval_comment", "status_reason",
)
_INSTANTS = ("scoring_opened_at", "weights_changed_at", "concluded_at", "approved_at")
#: The people a comparison names for something they did; each is optional.
_ACTORS = ("scoring_opened_by", "weights_changed_by", "concluded_by", "approved_by")


def export_settings(db: Session, owner: Project | Organization) -> dict[str, Any] | None:
    """The comparison settings the project or the organisation has chosen itself; `None` when it has chosen none."""
    own = service.own_settings(db, owner)
    chosen = {name: value.value if isinstance(value, ModerationBy) else value for name, value in own.items() if value is not None}
    return chosen or None


def import_settings(db: Session, owner: Project | Organization, data: Any, *, actor_id: uuid.UUID | None) -> None:
    """Stores the settings `export_settings` wrote; a value the setting cannot hold is ignored."""
    if not isinstance(data, dict):
        return
    choices: dict[str, Any] = {}
    if isinstance(data.get("concluded_counts_as_approved"), bool):
        choices["concluded_counts_as_approved"] = data["concluded_counts_as_approved"]
    if data.get("moderation_by") in {by.value for by in ModerationBy}:
        choices["moderation_by"] = ModerationBy(data["moderation_by"])
    service.set_settings(db, owner, choices, actor_id=actor_id)


def export_project(db: Session, project: Project, assets: dict[uuid.UUID, FileAsset]) -> dict[str, Any]:
    """The project's comparison types, setting, comparisons and links.

    Args:
        db: Active session (read only).
        project: The project.
        assets: Filled with the files the comparisons hold, for the bundle to pack.
    """
    records = list(db.scalars(
        select(OptionsComparison).where(OptionsComparison.project_id == project.id)
        .order_by(OptionsComparison.unique_code, OptionsComparison.id)
    ))
    ids = [c.id for c in records]
    names = service.comparison_type_names(db, [c.comparison_type_id for c in records])
    user_ids = {u for c in records for u in (c.creator_id, *(getattr(c, f"{a}_id") for a in _ACTORS)) if u}
    # query-order-ok: fills a dict keyed by user
    emails = {u.id: u.email for u in db.scalars(select(User).where(User.id.in_(user_ids)))} if user_ids else {}
    prime_record_tag_names(db, COMPARISON_ARTEFACT_TYPE, ids)
    prime_record_placements(db, COMPARISON_ARTEFACT_TYPE, ids)
    prime_record_reviews(db, COMPARISON_ARTEFACT_TYPE, ids)
    prime_record_references(db, COMPARISON_ARTEFACT_TYPE, ids)
    of_the_whole = ComparisonFile.option_id.is_(None)
    prime_file_links(db, ComparisonFile, "comparison_id", ids, only=of_the_whole)
    comments = export_comments(db, COMPARISON_ARTEFACT_TYPE, ids, lambda kind, key: None)
    parts = part_export.export_parts(db, project, records, assets)
    versions = version_export.export_versions(db, project, ids)
    return {
        TYPES_KEY: export_project_list(db, project, service.COMPARISON_TYPES),
        SETTINGS_KEY: export_settings(db, project),
        RECORDS_KEY: [
            {
                "ref": c.unique_code, "title": c.title, "type_name": names.get(c.comparison_type_id), "status": c.status.value,
                "owner": principal_to_bundle(db, c.owner_type, c.owner_id),
                "moderator": principal_to_bundle(db, c.moderator_type, c.moderator_id),
                "due_date": c.due_date.isoformat() if c.due_date else None,
                "scale_min": c.scale_min, "scale_max": c.scale_max, "weighting_method": c.weighting_method.value,
                "scoring_mode": c.scoring_mode.value, "spread_threshold": str(c.spread_threshold),
                "rescored_after_opening": c.rescored_after_opening,
                **{f: getattr(c, f) for f in _TEXT_FIELDS},
                **{f: value.isoformat() if (value := getattr(c, f)) else None for f in _INSTANTS},
                **{f"{a}_email": emails.get(getattr(c, f"{a}_id")) for a in _ACTORS},
                "created_by_email": emails.get(c.creator_id), "created_at": c.created_at.isoformat(),
                "link_key": link_key(COMPARISON_ARTEFACT_TYPE, c.id),
                "tags": record_tag_names(db, COMPARISON_ARTEFACT_TYPE, c.id),
                "placements": record_placements(db, COMPARISON_ARTEFACT_TYPE, c.id),
                "review": record_review_entry(db, COMPARISON_ARTEFACT_TYPE, c.id),
                "external_references": record_references(db, COMPARISON_ARTEFACT_TYPE, c.id),
                "attachments": export_file_links(db, ComparisonFile, "comparison_id", c.id, assets, only=of_the_whole),
                **comments.get(c.id, {}),
                **parts[c.id],
                VERSIONS_KEY: versions.get(c.id, []),
            }
            for c in records
        ],
        LINKS_KEY: export_artefact_links(db, project, {COMPARISON_ARTEFACT_TYPE: {c.id: c.unique_code for c in records}}),
    }


def reset_for_template(data: dict[str, Any]) -> None:
    """Turns the comparisons of a project template into fresh drafts: no due date, conclusion or approval. The options, criteria,
    weights and agreed scores stay, because a template may hold them on purpose; an independent scoring starts again."""
    strip_comments(data.get(RECORDS_KEY) or [])
    fresh_drafts(
        data.get(RECORDS_KEY) or [], status=ComparisonStatus.DRAFT.value,
        clear=(
            "due_date", "summary", "recommendation", "recommendation_reason", "approval_comment", "status_reason",
            "scoring_opened_reason", *_INSTANTS, *(f"{a}_email" for a in _ACTORS),
        ),
    )
    for entry in data.get(RECORDS_KEY) or []:
        entry["rescored_after_opening"] = False
        entry.pop(VERSIONS_KEY, None)
        part_export.reset_parts(entry)


def _actor(users: UserResolver, entry: dict[str, Any], name: str, context: str) -> uuid.UUID | None:
    """The person an entry names for something they did, or `None`."""
    return users.resolve(entry.get(f"{name}_email"), required=False, context=f"{context} {name.replace('_', ' ')}")


def import_project(
    db: Session, project: Project, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes], current_user: User,
    users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """Recreates what `export_project` wrote in `project`, numbered afresh.

    Args:
        db: Active session (the caller commits).
        project: The target project.
        data: The module's part of the bundle.
        file_bytes_by_ref: The bundle's files.
        current_user: The person importing.
        users: Resolves people by e-mail address.
        warnings: Collects what could not be placed.
    """
    import_settings(db, project, data.get(SETTINGS_KEY), actor_id=current_user.id)
    type_list = data.get(TYPES_KEY) or {}
    entries = data.get(RECORDS_KEY) or []
    if not entries and not type_list:
        return
    organization_id = project.organization_id
    types = NameResolver(db, service.COMPARISON_TYPES, organization_id, project, warnings, "comparison type")
    types.import_project_rows(type_list.get("rows", []))
    db.flush()

    by_ref: dict[str, uuid.UUID] = {}
    versions = version_export.VersionImport(db, project, current_user, users, warnings)
    parts = part_export.PartImport(db, project, file_bytes_by_ref, current_user, users, warnings)
    for entry in entries:
        context = f"Options comparison {entry['ref']}"
        creator_id = users.resolve(entry.get("created_by_email"), required=True, context=f"{context} creator")
        people = {
            column: value
            for field in ("owner", "moderator")
            for column, value in principal_columns_from_bundle(
                db, entry, field, organization_id=organization_id, project_id=project.id, users=users, warnings=warnings,
                context=f"{context} {field}", required=field == "owner",
            ).items()
        }
        comparison = OptionsComparison(
            project_id=project.id,
            unique_code=generate_unique_code(db, project, COMPARISON_ARTEFACT_TYPE, service.COMPARISON_CODE_PREFIX),
            title=entry["title"], comparison_type_id=types.row_id(entry.get("type_name") or "Imported"),
            status=ComparisonStatus(entry.get("status", "draft")), creator_id=creator_id, **people,
            due_date=date.fromisoformat(entry["due_date"]) if entry.get("due_date") else None,
            scale_min=entry.get("scale_min", 1), scale_max=entry.get("scale_max", 5),
            weighting_method=WeightingMethod(entry.get("weighting_method", WeightingMethod.DIRECT.value)),
            scoring_mode=ScoringMode(entry.get("scoring_mode", ScoringMode.AGREED.value)),
            spread_threshold=Decimal(entry.get("spread_threshold", "2")),
            rescored_after_opening=bool(entry.get("rescored_after_opening")),
            **{f: entry.get(f) for f in _TEXT_FIELDS},
            **{f: datetime.fromisoformat(entry[f]) if entry.get(f) else None for f in _INSTANTS},
            **{f"{a}_id": _actor(users, entry, a, context) for a in _ACTORS},
        )
        db.add(comparison)
        db.flush()
        by_ref[entry["ref"]] = comparison.id
        restored_record(COMPARISON_ARTEFACT_TYPE, entry, comparison.id)
        restore_record_tags(
            db, organization_id=organization_id, record_project_id=project.id, actor_id=creator_id,
            artefact_type=COMPARISON_ARTEFACT_TYPE, artefact_id=comparison.id, names=entry.get("tags"),
        )
        restore_record_placements(
            db, project_id=project.id, actor_id=creator_id, artefact_type=COMPARISON_ARTEFACT_TYPE,
            artefact_id=comparison.id, entries=entry.get("placements"),
        )
        restore_record_review(
            db, organization_id=organization_id, project_id=project.id, actor_id=creator_id,
            artefact_type=COMPARISON_ARTEFACT_TYPE, artefact_id=comparison.id, entry=entry.get("review"),
        )
        restore_record_references(
            db, organization_id=organization_id, record_project_id=project.id, actor_id=creator_id,
            artefact_type=COMPARISON_ARTEFACT_TYPE, artefact_id=comparison.id, entries=entry.get("external_references"),
        )
        import_file_links(
            db, organization_id=organization_id, file_model=ComparisonFile, fk="comparison_id", record_id=comparison.id,
            entries=entry.get("attachments", []), file_bytes_by_ref=file_bytes_by_ref, current_user=current_user,
            users=users, context=context,
        )
        import_comments(
            db, project=project, artefact_type=COMPARISON_ARTEFACT_TYPE, record_id=comparison.id, entry=entry, users=users,
            warnings=warnings, context=context, resolve_anchor=lambda kind, code: None,
        )
        parts.restore(comparison, entry, context)
        versions.restore(comparison, entry.get(VERSIONS_KEY), context)
    parts.finish()
    versions.finish()
    import_artefact_links(
        db, project, data.get(LINKS_KEY) or [], {COMPARISON_ARTEFACT_TYPE: by_ref}, current_user, users, warnings,
        context="Options comparisons",
    )
    types.hide(type_list.get("hidden", []))
    db.flush()
