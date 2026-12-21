"""
Module: modules.context_strategy.export

This module's contribution to the core organisation and project bundles (`app.services.org_export`, `project_export`),
registered through `ModuleOrgBundleHooks` and `ModuleProjectBundleHooks` on `MODULE_DEFINITION`.

- Organisation level: the Pain Point type vocabulary (with definitions), the Strategy types (with their code prefixes) and
  the organisation-scoped Strategies and Guiding Principles.
- Project level: the project's Pain Point type and Strategy type overrides, local types and hidden organisation defaults;
  its Strategies and Guiding Principles; Pain Points with scores; Open Questions; and the links between those records and
  to Requirements.
- A bundle written while Future States were a record type of their own carries a `future_states` section and links to
  `future_state` ends; both are read as Strategies of the type "Future state" (`ModuleDefinition.retired_artefact_types`).
- The Pain point submission policy travels as its own setting (the project's own, or the organisation default), only when
  set; an organisation merge keeps a default the organisation already has.

Design decisions (**Decided by: Agent**):
- A record travels as its current content and status (Strategy and Guiding Principle as their current version).
  Version history, comments and comment attachments are not carried: a bundle is a migration artefact, and the
  imported record starts at version 1 attributed to the importer where the author cannot be matched.
- Status is imported as exported, as the Requirement and Risk sections do: the bundle is a restore and an import is
  privileged. A bundle carries no approver identity, so no approval is attributed to anyone who did not give it.
- Codes are information only: an import numbers records afresh, in their original order; within the bundle a record is
  addressed by its exported code (`ref`).
- Cross-references use portable keys: type names, scoring level axis and name, persona labels, user emails; an owner is
  `{type, email | name}`.
- Pain Point scores are imported in `import_late`, after the Stakeholders module has recreated Personas. A score against
  a persona the target cannot list is skipped with a warning. Scoring configuration (levels, bands, models) is not
  bundled; a level the target lacks leaves that axis unscored with a warning rather than silently re-rating.
- Links travel only between this module's project records and Requirements (`services.bundle_links`); links to
  organisation-level records, other modules' records or other projects are dropped.
- Organisation-scoped records travel with their attachments (`export_org_files`, `import_org_records`). A merge skips a
  type, Strategy or Guiding Principle whose name the organisation already has, so a re-import is
  idempotent.

Dependencies: `app.services.bundle_common`, `bundle_links`, `principals`, `tags`, this module's models and service.
"""

from __future__ import annotations

import enum
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.file import FileAsset
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.context_strategy import strategy_types
from app.modules.context_strategy.enums import (
    GuidingPrinciplePriority,
    GuidingPrincipleScope,
    GuidingPrincipleStatus,
    OpenQuestionPriority,
    OpenQuestionStatus,
    PainPointPriority,
    PainPointStatus,
    PainPointSubmissionPolicy,
    StrategyPriority,
    StrategyScope,
    StrategyStatus,
    StrategyTimeHorizon,
)
from app.modules.context_strategy.models import (
    GuidingPrinciple,
    GuidingPrincipleFile,
    GuidingPrincipleVersion,
    OpenQuestion,
    OpenQuestionFile,
    PainPoint,
    PainPointFile,
    PainPointScore,
    PainPointTypeDefinition,
    ProjectPainPointType,
    Strategy,
    StrategyFile,
    StrategyVersion,
)
from app.modules.context_strategy.pain_point_scores import PERSONA_TARGET_TYPE, assign_score_level_ids, score_level_ids
from app.modules.context_strategy.scoring import PAIN_POINT_SCORING_SCHEME, PAIN_POINT_SCORING_SCHEME_KEY
from app.modules.context_strategy.service import (
    GUIDING_PRINCIPLE_ARTEFACT_TYPE,
    GUIDING_PRINCIPLE_CODE_PREFIX,
    OPEN_QUESTION_ARTEFACT_TYPE,
    OPEN_QUESTION_CODE_PREFIX,
    PAIN_POINT_ARTEFACT_TYPE,
    PAIN_POINT_CODE_PREFIX,
    PAIN_POINT_TYPE_KIND,
    STRATEGY_ARTEFACT_TYPE,
    STRATEGY_CODE_PREFIX,
    clean_type_definition,
    get_or_create_project_pain_point_type,
    list_hidden_pain_point_types,
)
from app.modules.context_strategy.submission_policy import (
    get_org_submission_policy,
    get_project_submission_policy,
    set_org_submission_policy,
    set_project_submission_policy,
)
from app.modules.registry import get_scoring_targets
from app.services import definition_suppression
from app.services.bundle_common import BundleImportWarnings, UserResolver, export_file_links, import_file_links, prime_file_links
from app.services.bundle_links import export_artefact_links, import_artefact_links
from app.services.bundle_record_links import link_key, restored_record
from app.services.current_versions import prime_current_versions, primed_current_version
from app.services.external_references import prime_record_references, record_references, restore_record_references
from app.services.placements import prime_record_placements, record_placements, restore_record_placements
from app.services.principals import principal_columns_from_bundle, principal_to_bundle
from app.services.record_reviews import prime_record_reviews, record_review_entry, restore_record_review
from app.services.scoring import list_levels, seed_missing_scoring_levels
from app.services.scoring_custom import export_definitions, import_definitions
from app.services.sequences import generate_unique_code
from app.services.tags import prime_record_tag_names, record_tag_names, restore_record_tags
from app.services.template_reset import fresh_drafts
from app.services.vocabulary_bundle import NameResolver, export_org_list, export_project_list, import_org_list

_LINKS_KEY = "context_strategy_links"
ORG_STRATEGY_TYPES_KEY = "strategy_types"
PROJECT_STRATEGY_TYPES_KEY = "strategy_project_types"
HIDDEN_STRATEGY_TYPES_KEY = "strategy_hidden_org_types"
#: The section a bundle written while Future States were a type of their own holds, and the end type its links name.
_LEGACY_FUTURE_STATES_KEY = "future_states"
_LEGACY_FUTURE_STATE_END = "future_state"
_PENDING_SCORES = "context_strategy_pending_scores"
_AXIS_MAP = "context_strategy_scoring_axis_map"
#: A bundle written before scores were stored per axis names these three levels beside the target.
_LEGACY_SCORE_AXES = ("severity", "frequency", "confidence")


def _j(value: datetime | date | None) -> str | None:
    """ISO 8601 text for a date or instant, or None."""
    return value.isoformat() if value else None


def _dt(value: str | None) -> datetime | None:
    """Parses an exported instant, or None."""
    return datetime.fromisoformat(value) if value else None


def _date(value: str | None) -> date | None:
    """Parses an exported plain date, or None."""
    return date.fromisoformat(value) if value else None


def _emails(db: Session, user_ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    """`{user id: email}` for the given ids (None ignored)."""
    ids = {u for u in user_ids if u is not None}
    return {u.id: u.email for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def _policy_from_bundle(value: Any, warnings: BundleImportWarnings, context: str) -> PainPointSubmissionPolicy | None:
    """The submission policy named in a bundle, or `None` (with a warning for an unknown value)."""
    if value is None:
        return None
    try:
        return PainPointSubmissionPolicy(value)
    except ValueError:
        warnings.add(f"{context} submission policy {value!r} skipped — unknown value.")
        return None


@dataclass(frozen=True)
class _VersionedSpec:
    """How one identity+version artefact (Strategy, Guiding Principle) maps to a bundle.

    Attributes:
        key: Bundle key for the list of records.
        artefact_type / prefix: For tags, links and the code generator.
        identity / version / file_model: The three tables.
        fk / file_fk: The version's and the file link's foreign key attribute names.
        scope_enum: The `scope` enum of the identity row.
        title_field: The version column that names the record.
        text_fields: Plain text/str columns carried as-is.
        enum_fields: Enum columns, by value.
        date_fields: Plain `date` columns.
        status_enum: The status enum (also in `enum_fields`).
        owner: Whether the version has a principal `owner`.
        typed: Whether the record has a Strategy type (a `strategy_type` name travels with it).
    """

    key: str
    artefact_type: str
    prefix: str
    identity: type[Any]  # mapped classes whose columns are read by name (`fk`, `title_field`, ...)
    version: type[Any]
    file_model: type[Any]
    fk: str
    file_fk: str
    scope_enum: type[Any]  # an enum with `PROJECT` and `ORGANIZATION` members
    title_field: str
    text_fields: tuple[str, ...]
    enum_fields: dict[str, type[enum.Enum]]
    date_fields: tuple[str, ...] = ()
    owner: bool = False
    typed: bool = False


_SPECS: tuple[_VersionedSpec, ...] = (
    _VersionedSpec(
        key="strategies", artefact_type=STRATEGY_ARTEFACT_TYPE, prefix=STRATEGY_CODE_PREFIX,
        identity=Strategy, version=StrategyVersion, file_model=StrategyFile, fk="strategy_id", file_fk="strategy_id",
        scope_enum=StrategyScope, title_field="title",
        text_fields=(
            "title", "objective", "current_state", "desired_future_state", "rationale", "expected_outcomes",
            "constraints", "measures_of_success", "assumptions",
        ),
        enum_fields={"priority": StrategyPriority, "time_horizon": StrategyTimeHorizon, "status": StrategyStatus},
        date_fields=("target_date",), typed=True,
    ),
    _VersionedSpec(
        key="guiding_principles", artefact_type=GUIDING_PRINCIPLE_ARTEFACT_TYPE, prefix=GUIDING_PRINCIPLE_CODE_PREFIX,
        identity=GuidingPrinciple, version=GuidingPrincipleVersion, file_model=GuidingPrincipleFile,
        fk="guiding_principle_id", file_fk="guiding_principle_id", scope_enum=GuidingPrincipleScope,
        title_field="name", text_fields=("name", "principle_statement", "rationale"),
        enum_fields={"priority": GuidingPrinciplePriority, "status": GuidingPrincipleStatus}, owner=True,
    ),
)


# --- shared pieces -----------------------------------------------------------


def _current_version(db: Session, spec: _VersionedSpec, record_id: uuid.UUID):
    """The open (current) version row of an identity+version record."""
    primed = primed_current_version(spec.version, record_id)
    if primed is not None:
        return primed
    return db.scalar(
        select(spec.version).where(getattr(spec.version, spec.fk) == record_id, spec.version.valid_to.is_(None))
    )


def _versioned_json(
    db: Session, spec: _VersionedSpec, record, version, emails: dict[uuid.UUID, str], assets: dict[uuid.UUID, FileAsset] | None,
    type_names: dict[uuid.UUID, str] | None = None,
) -> dict[str, Any]:
    """One identity+version record as a bundle entry (attachments only when `assets` is given; `type_names` is
    `strategy_types.type_names_by_version` for a typed record)."""
    entry: dict[str, Any] = {
        "ref": record.unique_code,
        **{f: getattr(version, f) for f in spec.text_fields},
        **{f: getattr(version, f).value for f in spec.enum_fields},
        **{f: _j(getattr(version, f)) for f in spec.date_fields},
        "created_by_email": emails.get(record.creator_id), "created_at": _j(record.created_at),
        "is_archived": record.is_archived, "archived_at": _j(record.archived_at),
        "archived_by_email": emails.get(record.archived_by),
        "link_key": link_key(spec.artefact_type, record.id),
        "tags": record_tag_names(db, spec.artefact_type, record.id),
        "placements": record_placements(db, spec.artefact_type, record.id),
        "review": record_review_entry(db, spec.artefact_type, record.id),
        "external_references": record_references(db, spec.artefact_type, record.id),
    }
    if spec.owner:
        entry["owner"] = principal_to_bundle(db, version.owner_type, version.owner_id)
    if spec.typed:
        entry["strategy_type"] = (type_names or {}).get(version.id)
    if assets is not None:
        entry["attachments"] = export_file_links(db, spec.file_model, spec.file_fk, record.id, assets)
    return entry


def _type_columns(
    db: Session, owner_row: Project | Organization, organization_id: uuid.UUID, project_id: uuid.UUID | None,
    entry: dict[str, Any], types: NameResolver | None,
) -> dict[str, uuid.UUID | None]:
    """The type columns of a Strategy entry: the type it names, else the owner's default type."""
    name = entry.get("strategy_type")
    if name and types is not None:
        row_id = types.row_id(name)
        if row_id is not None:
            return (
                {"project_strategy_type_id": row_id, "org_strategy_type_id": None} if project_id is not None
                else {"project_strategy_type_id": None, "org_strategy_type_id": row_id}
            )
    return strategy_types.default_columns(db, organization_id, project_id)


def _legacy_future_state_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """A `future_states` entry of an earlier bundle as a Strategy entry of the type "Future state".

    The shared fields keep their names, the Future State's `desired_state`, `outcomes` and `success_measures` become the
    Strategy's `desired_future_state`, `expected_outcomes` and `measures_of_success`, and the Strategy fields it never held
    take their defaults.
    """
    renamed = {"desired_state": "desired_future_state", "outcomes": "expected_outcomes", "success_measures": "measures_of_success"}
    out = {renamed.get(key, key): value for key, value in entry.items()}
    out.update({
        "strategy_type": strategy_types.FUTURE_STATE_TYPE_NAME, "objective": "", "priority": "medium",
        "time_horizon": "medium_term",
    })
    return out


def _entries(data: dict[str, Any], spec: _VersionedSpec) -> list[dict[str, Any]]:
    """The bundle entries of `spec`: its section, and for Strategies the Future States of an earlier bundle."""
    entries = list(data.get(spec.key, []))
    if spec.typed:
        entries += [_legacy_future_state_entry(e) for e in data.get(_LEGACY_FUTURE_STATES_KEY, [])]
    return entries


def _legacy_refs(data: dict[str, Any], by_ref: dict[str, uuid.UUID]) -> dict[str, uuid.UUID]:
    """`by_ref` restricted to the refs of the earlier bundle's Future States, the refs its links name under `future_state`."""
    legacy = {e["ref"] for e in data.get(_LEGACY_FUTURE_STATES_KEY, []) if "ref" in e}
    return {ref: record_id for ref, record_id in by_ref.items() if ref in legacy}


def _create_versioned(
    db: Session, spec: _VersionedSpec, entry: dict[str, Any], *, owner_row: Project | Organization, scope,
    organization_id: uuid.UUID, project_id: uuid.UUID | None, users: UserResolver, warnings: BundleImportWarnings,
    context: str, types: NameResolver | None = None,
):
    """Creates one identity+version record (version 1, current) from a bundle entry and applies its tags.

    A typed record takes the type its entry names, through `types`; an entry with no name takes the default type, and a name
    the owner's list does not offer is added as the project's own entry (a warning says so)."""
    type_columns: dict[str, uuid.UUID | None] = {}
    if spec.typed:
        type_columns = _type_columns(db, owner_row, organization_id, project_id, entry, types)
    creator_id = users.resolve(entry.get("created_by_email"), required=True, context=f"{context} creator")
    archived = bool(entry.get("is_archived"))
    archiver = users.resolve(entry.get("archived_by_email"), required=False, context=f"{context} archiver")
    record = spec.identity(
        scope=scope, organization_id=organization_id if project_id is None else None, project_id=project_id,
        unique_code=generate_unique_code(
            db, owner_row, spec.artefact_type, spec.prefix,
            subtype_prefix=(
                strategy_types.prefix_of(db, type_columns.get("org_strategy_type_id"), type_columns.get("project_strategy_type_id"))
                if spec.typed else None
            ),
        ),
        creator_id=creator_id,
        is_archived=archived, archived_at=_dt(entry.get("archived_at")), archived_by=(archiver or creator_id) if archived else None,
    )
    db.add(record)
    db.flush()
    now = datetime.now(UTC)
    values: dict[str, Any] = {f: entry.get(f, "") for f in spec.text_fields}
    values.update({f: enum_cls(entry[f]) for f, enum_cls in spec.enum_fields.items() if entry.get(f)})
    values.update({f: _date(entry.get(f)) for f in spec.date_fields})
    if spec.owner:
        values.update(principal_columns_from_bundle(
            db, entry, "owner", organization_id=organization_id, project_id=project_id, users=users, warnings=warnings,
            context=f"{context} owner", required=False,
        ))
    db.add(spec.version(
        **{spec.fk: record.id}, version_number=1, valid_from=now, valid_to=None, change_note="Imported from bundle.",
        created_by=creator_id, created_at=now, **type_columns, **values,
    ))
    db.flush()
    restore_record_tags(
        db, organization_id=organization_id, record_project_id=project_id, actor_id=creator_id,
        artefact_type=spec.artefact_type, artefact_id=record.id, names=entry.get("tags"),
    )
    restored_record(spec.artefact_type, entry, record.id)
    restore_record_placements(
        db, project_id=project_id, actor_id=creator_id,
        artefact_type=spec.artefact_type, artefact_id=record.id, entries=entry.get("placements"),
    )
    restore_record_review(
        db, organization_id=organization_id, project_id=project_id, actor_id=creator_id,
        artefact_type=spec.artefact_type, artefact_id=record.id, entry=entry.get("review"),
    )
    restore_record_references(
        db, organization_id=organization_id, record_project_id=project_id, actor_id=creator_id,
        artefact_type=spec.artefact_type, artefact_id=record.id, entries=entry.get("external_references"),
    )
    return record


# --- Org level ---------------------------------------------------------------


def export_org_data(db: Session, org: Organization) -> dict[str, Any]:
    """`ModuleOrgBundleHooks.export`: the organisation's Pain point types, scoring definitions and submission default.
    Its records carry files, so `export_org_files` writes them."""
    types = db.scalars(
        select(PainPointTypeDefinition).where(PainPointTypeDefinition.organization_id == org.id)
        .order_by(PainPointTypeDefinition.sort_order)
    ).all()
    out: dict[str, Any] = {
        "pain_point_types": [
            {"name": t.name, "sort_order": t.sort_order, "is_active": t.is_active, "definition": t.definition} for t in types
        ],
        "pain_point_scoring_definitions": export_definitions(db, org.id, PAIN_POINT_SCORING_SCHEME, None),
        ORG_STRATEGY_TYPES_KEY: export_org_list(db, org, strategy_types.STRATEGY_TYPES),
    }
    default_policy = get_org_submission_policy(db, org.id)
    if default_policy is not None:
        out["pain_point_submission_policy"] = default_policy.value
    return out


def export_org_files(db: Session, org: Organization, assets: dict[uuid.UUID, FileAsset]) -> dict[str, Any]:
    """`ModuleOrgBundleHooks.export_files`: the organisation-scoped Strategies and Guiding Principles with
    their attachments (archived included — a bundle is a backup, readers filter)."""
    out: dict[str, Any] = {}
    for spec in _SPECS:
        records = list(db.scalars(
            select(spec.identity).where(spec.identity.organization_id == org.id, spec.identity.scope == spec.scope_enum.ORGANIZATION)
            .order_by(spec.identity.created_at)
        ).all())
        emails = _emails(db, {r.creator_id for r in records} | {r.archived_by for r in records})
        prime_record_tag_names(db, spec.artefact_type, [r.id for r in records])
        prime_record_placements(db, spec.artefact_type, [r.id for r in records])
        prime_record_reviews(db, spec.artefact_type, [r.id for r in records])
        prime_record_references(db, spec.artefact_type, [r.id for r in records])
        prime_file_links(db, spec.file_model, spec.file_fk, [r.id for r in records])
        versions = [_current_version(db, spec, r.id) for r in records]
        type_names = strategy_types.type_names_by_version(db, versions) if spec.typed else None
        out[spec.key] = [
            _versioned_json(db, spec, r, version, emails, assets, type_names) for r, version in zip(records, versions, strict=True)
        ]
    return out


def import_org_data(
    db: Session, org: Organization, data: dict[str, Any], users: UserResolver, warnings: BundleImportWarnings,
    resolutions: dict[str, str] | None,
) -> None:
    """`ModuleOrgBundleHooks.import_`: recreates Pain point types and Strategy types (skipping a name the organisation
    already has), scoring definitions and the submission default."""
    _import_scoring_definitions(db, org.id, None, data, warnings)
    import_org_list(db, org, strategy_types.STRATEGY_TYPES, data.get(ORG_STRATEGY_TYPES_KEY) or [])
    existing = {t.name for t in db.scalars(select(PainPointTypeDefinition).where(PainPointTypeDefinition.organization_id == org.id))}
    for t in data.get("pain_point_types", []):
        if t["name"] in existing:
            continue
        db.add(PainPointTypeDefinition(
            organization_id=org.id, name=t["name"], sort_order=t.get("sort_order", len(existing)),
            is_active=t.get("is_active", True), definition=clean_type_definition(t.get("definition")),
        ))
        existing.add(t["name"])
    db.flush()

    # A default the organisation already chose is kept: a merge never overrides its own settings.
    imported_policy = _policy_from_bundle(data.get("pain_point_submission_policy"), warnings, "Organisation")
    if imported_policy is not None and get_org_submission_policy(db, org.id) is None:
        set_org_submission_policy(db, org.id, imported_policy)
    db.flush()


def import_org_records(
    db: Session, org: Organization, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes], current_user: User,
    users: UserResolver, warnings: BundleImportWarnings, resolutions: dict[str, str] | None,
) -> None:
    """`ModuleOrgBundleHooks.import_records`: recreates the organisation-scoped Strategies and Guiding
    Principles with their attachments, skipping a record whose name the organisation already has."""
    types = NameResolver(db, strategy_types.STRATEGY_TYPES, org.id, None, warnings, "Strategy type")
    for spec in _SPECS:
        entries = _entries(data, spec)
        if not entries:
            continue
        have = {
            getattr(_current_version(db, spec, r.id), spec.title_field)
            for r in db.scalars(select(spec.identity).where(
                spec.identity.organization_id == org.id, spec.identity.scope == spec.scope_enum.ORGANIZATION,
            ))
        }
        for entry in entries:
            name = entry[spec.title_field]
            if name in have:
                warnings.add(f"Organisation {spec.key.replace('_', ' ')} {name!r} skipped — the organisation already has one with that name.")
                continue
            context = f"{spec.key.replace('_', ' ').title()} {name!r}"
            record = _create_versioned(
                db, spec, entry, owner_row=org, scope=spec.scope_enum.ORGANIZATION, organization_id=org.id, project_id=None,
                users=users, warnings=warnings, context=context, types=types,
            )
            have.add(name)
            import_file_links(
                db, organization_id=org.id, file_model=spec.file_model, fk=spec.file_fk, record_id=record.id,
                entries=entry.get("attachments", []), file_bytes_by_ref=file_bytes_by_ref, current_user=current_user,
                users=users, context=context, is_org_resource=True,
            )
    db.flush()


# --- Project level: export ---------------------------------------------------


def _import_scoring_definitions(
    db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None, data: dict[str, Any],
    warnings: BundleImportWarnings, current_user: User | None = None,
) -> dict[str, str]:
    """Recreates the bundle's custom scoring axes, models and hidden criteria for the tier before any score, so
    their levels exist when the scores are matched. Returns the exported-to-local axis key map."""
    definitions = data.get("pain_point_scoring_definitions")
    if not definitions:
        return {}
    messages: list[str] = []
    mapping = import_definitions(
        db, organization_id, PAIN_POINT_SCORING_SCHEME, project_id, definitions,
        current_user.id if current_user is not None else None, messages,  # an organisation import has no actor
    )
    for message in messages:
        warnings.add(message)
    return mapping


def _level_refs(db: Session, project: Project) -> dict[uuid.UUID, str]:
    """`{level id: name}` for the organisation's Pain point scoring levels."""
    return {
        level.id: level.name
        for levels in list_levels(db, project.organization_id, PAIN_POINT_SCORING_SCHEME_KEY).values() for level in levels
    }


def _type_name(org_types: dict[uuid.UUID, PainPointTypeDefinition], row: ProjectPainPointType) -> tuple[str | None, bool]:
    """`(effective name, is project-local)` of a project Pain Point type row; `org_types` holds the organisation types
    the project's rows point at."""
    if row.org_type_id is None:
        return row.name_override, True
    org_type = org_types.get(row.org_type_id)
    return (row.name_override or (org_type.name if org_type else None)), False


def _pain_point_json(
    db: Session, project: Project, pp: PainPoint, emails: dict[uuid.UUID, str], assets: dict[uuid.UUID, FileAsset],
    levels: dict[uuid.UUID, str], persona_labels: dict[uuid.UUID, str],
    type_rows: dict[uuid.UUID, ProjectPainPointType], org_types: dict[uuid.UUID, PainPointTypeDefinition],
    scores_by_pain_point: dict[uuid.UUID, list[PainPointScore]],
) -> dict[str, Any]:
    """One Pain Point with its type, scores and attachments; the type rows, organisation types and scores of every
    exported Pain Point are loaded once by the caller."""
    type_row = type_rows[pp.pain_point_type_id]
    type_name, type_is_local = _type_name(org_types, type_row)
    org_type_name = None
    if type_row.org_type_id is not None:
        org_type = org_types.get(type_row.org_type_id)
        org_type_name = org_type.name if org_type else None
    scores = []
    for score in scores_by_pain_point.get(pp.id, []):
        target = None
        if score.target_id is not None:
            label = persona_labels.get(score.target_id) if score.target_type == PERSONA_TARGET_TYPE else None
            if label is None:
                continue  # a target the module no longer lists has no portable key
            target = {"type": score.target_type, "label": label}
        scores.append({
            "target": target,
            "levels": {axis: levels[level_id] for axis, level_id in score_level_ids(score).items() if level_id in levels},
            "scored_by_email": (emails.get(score.scored_by) if score.scored_by else None),
        })
    return {
        "ref": pp.unique_code, "title": pp.title, "description": pp.description, "source": pp.source, "impact": pp.impact,
        "evidence": pp.evidence, "priority": pp.priority.value, "status": pp.status.value,
        "type_name": type_name, "type_org_name": org_type_name, "type_is_project_local": type_is_local,
        "owner": principal_to_bundle(db, pp.owner_type, pp.owner_id), "date_identified": _j(pp.date_identified),
        "is_intentional": pp.is_intentional, "created_by_email": emails.get(pp.creator_id), "created_at": _j(pp.created_at),
        "is_archived": pp.is_archived, "archived_at": _j(pp.archived_at),
        "archived_by_email": (emails.get(pp.archived_by) if pp.archived_by else None),
        "link_key": link_key(PAIN_POINT_ARTEFACT_TYPE, pp.id),
        "tags": record_tag_names(db, PAIN_POINT_ARTEFACT_TYPE, pp.id),
        "placements": record_placements(db, PAIN_POINT_ARTEFACT_TYPE, pp.id),
        "external_references": record_references(db, PAIN_POINT_ARTEFACT_TYPE, pp.id),
        "attachments": export_file_links(db, PainPointFile, "pain_point_id", pp.id, assets),
        "scores": scores,
    }


def export_project_data(db: Session, project: Project) -> tuple[dict[str, Any], dict[uuid.UUID, FileAsset]]:
    """`ModuleProjectBundleHooks.export`: the project's Pain point types and Strategy types, Strategies,
    Guiding Principles, Pain Points (with scores), Open Questions, attachments and
    the links between them and to Requirements (archived records included)."""
    assets: dict[uuid.UUID, FileAsset] = {}
    out: dict[str, Any] = {}
    refs: dict[str, dict[uuid.UUID, str]] = {}

    type_rows = []
    own_rows = list(db.scalars(
        select(ProjectPainPointType).where(ProjectPainPointType.project_id == project.id)
        .order_by(ProjectPainPointType.created_at, ProjectPainPointType.id)
    ))
    own_org_types = {
        t.id: t for t in db.scalars(select(PainPointTypeDefinition).where(
            PainPointTypeDefinition.id.in_({r.org_type_id for r in own_rows if r.org_type_id is not None})
        ))
    } if own_rows else {}
    for row in own_rows:
        org_type = own_org_types.get(row.org_type_id) if row.org_type_id else None
        type_rows.append({
            "org_type_name": org_type.name if org_type else None, "name_override": row.name_override,
            "display_order_override": row.display_order_override, "is_enabled": row.is_enabled,
            "definition_override": row.definition_override,
        })
    out["pain_point_project_types"] = type_rows
    own_policy = get_project_submission_policy(db, project.id)
    if own_policy is not None:
        out["pain_point_submission_policy"] = own_policy.value
    out["pain_point_hidden_org_types"] = [
        t.name for t in list_hidden_pain_point_types(db, project.id, project.organization_id)
    ]
    strategy_type_list = export_project_list(db, project, strategy_types.STRATEGY_TYPES)
    out[PROJECT_STRATEGY_TYPES_KEY] = strategy_type_list["rows"]
    out[HIDDEN_STRATEGY_TYPES_KEY] = strategy_type_list["hidden"]

    for spec in _SPECS:
        records = list(db.scalars(
            select(spec.identity).where(spec.identity.project_id == project.id, spec.identity.scope == spec.scope_enum.PROJECT)
            .order_by(spec.identity.unique_code)
        ).all())
        emails = _emails(db, {r.creator_id for r in records} | {r.archived_by for r in records})
        prime_current_versions(db, spec.version, spec.fk, [r.id for r in records])
        prime_record_tag_names(db, spec.artefact_type, [r.id for r in records])
        prime_record_placements(db, spec.artefact_type, [r.id for r in records])
        prime_record_reviews(db, spec.artefact_type, [r.id for r in records])
        prime_record_references(db, spec.artefact_type, [r.id for r in records])
        prime_file_links(db, spec.file_model, spec.file_fk, [r.id for r in records])
        versions = [_current_version(db, spec, r.id) for r in records]
        type_names = strategy_types.type_names_by_version(db, versions) if spec.typed else None
        out[spec.key] = [
            _versioned_json(db, spec, r, version, emails, assets, type_names) for r, version in zip(records, versions, strict=True)
        ]
        refs[spec.artefact_type] = {r.id: r.unique_code for r in records}

    levels = _level_refs(db, project)
    persona_labels = {t.id: t.label for t in get_scoring_targets(db, project.id, PERSONA_TARGET_TYPE)}
    pain_points = list(db.scalars(select(PainPoint).where(PainPoint.project_id == project.id).order_by(PainPoint.unique_code)))
    emails = _emails(db, {p.creator_id for p in pain_points} | {p.archived_by for p in pain_points})
    scorer_ids = {
        s.scored_by for s in db.scalars(select(PainPointScore).where(PainPointScore.pain_point_id.in_([p.id for p in pain_points])))
    } if pain_points else set()
    emails.update(_emails(db, scorer_ids))
    prime_record_tag_names(db, PAIN_POINT_ARTEFACT_TYPE, [p.id for p in pain_points])
    prime_record_placements(db, PAIN_POINT_ARTEFACT_TYPE, [p.id for p in pain_points])
    prime_record_references(db, PAIN_POINT_ARTEFACT_TYPE, [p.id for p in pain_points])
    prime_file_links(db, PainPointFile, "pain_point_id", [p.id for p in pain_points])
    pain_point_type_rows = {
        r.id: r for r in db.scalars(select(ProjectPainPointType).where(ProjectPainPointType.id.in_({p.pain_point_type_id for p in pain_points})))
    } if pain_points else {}
    org_types = {
        t.id: t for t in db.scalars(select(PainPointTypeDefinition).where(
            PainPointTypeDefinition.id.in_({r.org_type_id for r in pain_point_type_rows.values() if r.org_type_id is not None})
        ))
    } if pain_point_type_rows else {}
    scores_by_pain_point: dict[uuid.UUID, list[PainPointScore]] = {}
    for score in db.scalars(
        select(PainPointScore).where(PainPointScore.pain_point_id.in_([p.id for p in pain_points])).order_by(PainPointScore.created_at)
    ) if pain_points else []:
        scores_by_pain_point.setdefault(score.pain_point_id, []).append(score)
    out["pain_points"] = [
        _pain_point_json(db, project, p, emails, assets, levels, persona_labels, pain_point_type_rows, org_types, scores_by_pain_point)
        for p in pain_points
    ]
    refs[PAIN_POINT_ARTEFACT_TYPE] = {p.id: p.unique_code for p in pain_points}

    questions = list(db.scalars(select(OpenQuestion).where(OpenQuestion.project_id == project.id).order_by(OpenQuestion.unique_code)))
    emails = _emails(db, {q.creator_id for q in questions} | {q.archived_by for q in questions})
    prime_record_tag_names(db, OPEN_QUESTION_ARTEFACT_TYPE, [q.id for q in questions])
    prime_record_placements(db, OPEN_QUESTION_ARTEFACT_TYPE, [q.id for q in questions])
    prime_record_references(db, OPEN_QUESTION_ARTEFACT_TYPE, [q.id for q in questions])
    prime_file_links(db, OpenQuestionFile, "open_question_id", [q.id for q in questions])
    out["open_questions"] = [
        {
            "ref": q.unique_code, "question": q.question, "context": q.context, "evidence": q.evidence,
            "priority": q.priority.value, "status": q.status.value, "owner": principal_to_bundle(db, q.owner_type, q.owner_id),
            "due_date": _j(q.due_date), "created_by_email": emails.get(q.creator_id), "created_at": _j(q.created_at),
            "is_archived": q.is_archived, "archived_at": _j(q.archived_at),
            "archived_by_email": (emails.get(q.archived_by) if q.archived_by else None),
            "link_key": link_key(OPEN_QUESTION_ARTEFACT_TYPE, q.id),
            "tags": record_tag_names(db, OPEN_QUESTION_ARTEFACT_TYPE, q.id),
            "placements": record_placements(db, OPEN_QUESTION_ARTEFACT_TYPE, q.id),
            "external_references": record_references(db, OPEN_QUESTION_ARTEFACT_TYPE, q.id),
            "attachments": export_file_links(db, OpenQuestionFile, "open_question_id", q.id, assets),
        }
        for q in questions
    ]
    refs[OPEN_QUESTION_ARTEFACT_TYPE] = {q.id: q.unique_code for q in questions}

    out["pain_point_scoring_definitions"] = export_definitions(db, project.organization_id, PAIN_POINT_SCORING_SCHEME, project.id)
    out[_LINKS_KEY] = export_artefact_links(db, project, refs)
    return out, assets


# --- Project level: import ---------------------------------------------------


def _import_types(db: Session, project: Project, data: dict[str, Any], warnings: BundleImportWarnings) -> dict[str, ProjectPainPointType]:
    """Recreates the project's type rows; returns the rows by effective name."""
    org_types = {
        t.name: t for t in db.scalars(
            select(PainPointTypeDefinition).where(PainPointTypeDefinition.organization_id == project.organization_id)
        )
    }
    rows: dict[str, ProjectPainPointType] = {}
    for t in data.get("pain_point_project_types", []):
        if t.get("org_type_name"):
            org_type = org_types.get(t["org_type_name"])
            if org_type is None:
                warnings.add(f"Pain Point type override for {t['org_type_name']!r} skipped — the organisation has no such type.")
                continue
            row = ProjectPainPointType(
                project_id=project.id, org_type_id=org_type.id, name_override=t.get("name_override"),
                display_order_override=t.get("display_order_override"), is_enabled=t.get("is_enabled", True),
                definition_override=clean_type_definition(t.get("definition_override")),
            )
            rows[t.get("name_override") or org_type.name] = row
        else:
            row = ProjectPainPointType(
                project_id=project.id, org_type_id=None, name_override=t["name_override"],
                display_order_override=t.get("display_order_override"), is_enabled=t.get("is_enabled", True),
                definition_override=clean_type_definition(t.get("definition_override")),
            )
            rows[t["name_override"]] = row
        db.add(row)
    db.flush()
    return rows


def _type_row_for(
    db: Session, project: Project, entry: dict[str, Any], rows: dict[str, ProjectPainPointType],
    org_types: dict[str, PainPointTypeDefinition], warnings: BundleImportWarnings, context: str,
) -> ProjectPainPointType:
    """The project type row a Pain Point should use: one imported above, else a passthrough of
    the organisation type, else a new project-local type (with a warning)."""
    name = entry.get("type_name")
    if name in rows:
        return rows[name]
    org_type = org_types.get(entry.get("type_org_name") or name or "")
    if org_type is not None and org_type.is_active:
        return get_or_create_project_pain_point_type(db, project.id, project.organization_id, org_type.id)
    warnings.add(f"{context}: type {name!r} not found — created as a project-local type.")
    local_name = name or "Imported"
    row = ProjectPainPointType(project_id=project.id, org_type_id=None, name_override=local_name, is_enabled=True)
    db.add(row)
    db.flush()
    rows[local_name] = row
    return row


def reset_for_template(data: dict[str, Any]) -> None:
    """`ModuleProjectBundleHooks.template_reset`: starter Strategies and Guiding Principles become
    drafts, Pain Points submitted (unscored) and Open Questions open with no due date."""
    for spec in _SPECS:
        fresh_drafts(data.get(spec.key, []), status="draft")
    fresh_drafts(data.get("pain_points", []), status=PainPointStatus.SUBMITTED.value, empty=("scores",))
    fresh_drafts(data.get("open_questions", []), status=OpenQuestionStatus.OPEN.value, clear=("due_date",))


def import_project_data(
    db: Session, project: Project, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes], current_user: User,
    users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """`ModuleProjectBundleHooks.import_`: recreates the project's Pain point types, Strategy types, Strategies,
    Guiding Principles, Pain Points, Open Questions and links. Anything that cannot be matched
    in the target (a type, a user, a group) is left unset or created locally with a warning, never guessed.
    Scores are imported later, by `import_late`."""
    if not any(data.get(k) for k in (
        "pain_point_project_types", "pain_point_hidden_org_types", "pain_points", "open_questions",
        "pain_point_submission_policy", "pain_point_scoring_definitions", PROJECT_STRATEGY_TYPES_KEY,
        HIDDEN_STRATEGY_TYPES_KEY, _LEGACY_FUTURE_STATES_KEY, *(spec.key for spec in _SPECS),
    )):
        return
    organization_id = project.organization_id
    db.info[(_AXIS_MAP, project.id)] = _import_scoring_definitions(db, organization_id, project.id, data, warnings, current_user)
    refs: dict[str, dict[str, uuid.UUID]] = {}
    types = NameResolver(db, strategy_types.STRATEGY_TYPES, organization_id, project, warnings, "Strategy type")
    types.import_project_rows(data.get(PROJECT_STRATEGY_TYPES_KEY) or [])

    for spec in _SPECS:
        by_ref: dict[str, uuid.UUID] = {}
        for entry in _entries(data, spec):
            record = _create_versioned(
                db, spec, entry, owner_row=project, scope=spec.scope_enum.PROJECT, organization_id=organization_id,
                project_id=project.id, users=users, warnings=warnings,
                context=f"{spec.key.replace('_', ' ').title()} {entry[spec.title_field]!r}", types=types,
            )
            by_ref[entry["ref"]] = record.id
            import_file_links(
                db, organization_id=organization_id, file_model=spec.file_model, fk=spec.file_fk, record_id=record.id,
                entries=entry.get("attachments", []), file_bytes_by_ref=file_bytes_by_ref, current_user=current_user,
                users=users, context=f"{spec.artefact_type} {entry['ref']}",
            )
        refs[spec.artefact_type] = by_ref
        if spec.typed:
            refs[_LEGACY_FUTURE_STATE_END] = _legacy_refs(data, by_ref)

    imported_policy = _policy_from_bundle(data.get("pain_point_submission_policy"), warnings, "Project")
    if imported_policy is not None:
        set_project_submission_policy(db, project, imported_policy)

    rows = _import_types(db, project, data, warnings)
    org_types = {t.name: t for t in db.scalars(select(PainPointTypeDefinition).where(PainPointTypeDefinition.organization_id == organization_id))}
    pain_points: dict[str, uuid.UUID] = {}
    for entry in data.get("pain_points", []):
        context = f"Pain Point {entry['ref']}"
        creator_id = users.resolve(entry.get("created_by_email"), required=True, context=f"{context} creator")
        archived = bool(entry.get("is_archived"))
        archiver = users.resolve(entry.get("archived_by_email"), required=False, context=f"{context} archiver")
        type_row = _type_row_for(db, project, entry, rows, org_types, warnings, context)
        pp = PainPoint(
            project_id=project.id, pain_point_type_id=type_row.id, creator_id=creator_id,
            unique_code=generate_unique_code(db, project, PAIN_POINT_ARTEFACT_TYPE, PAIN_POINT_CODE_PREFIX),
            title=entry["title"], description=entry.get("description", ""), source=entry.get("source", ""),
            impact=entry.get("impact", ""), evidence=entry.get("evidence", ""),
            priority=PainPointPriority(entry.get("priority", "medium")), status=PainPointStatus(entry.get("status", "submitted")),
            date_identified=_date(entry.get("date_identified")) or date.today(), is_intentional=bool(entry.get("is_intentional")),
            is_archived=archived, archived_at=_dt(entry.get("archived_at")), archived_by=(archiver or creator_id) if archived else None,
            **principal_columns_from_bundle(
                db, entry, "owner", organization_id=organization_id, project_id=project.id, users=users, warnings=warnings,
                context=f"{context} owner", required=False,
            ),
        )
        db.add(pp)
        db.flush()
        pain_points[entry["ref"]] = pp.id
        restore_record_tags(
            db, organization_id=organization_id, record_project_id=project.id, actor_id=creator_id,
            artefact_type=PAIN_POINT_ARTEFACT_TYPE, artefact_id=pp.id, names=entry.get("tags"),
        )
        restored_record(PAIN_POINT_ARTEFACT_TYPE, entry, pp.id)
        restore_record_placements(
            db, project_id=project.id, actor_id=creator_id,
            artefact_type=PAIN_POINT_ARTEFACT_TYPE, artefact_id=pp.id, entries=entry.get("placements"),
        )
        restore_record_references(
            db, organization_id=organization_id, record_project_id=project.id, actor_id=creator_id,
            artefact_type=PAIN_POINT_ARTEFACT_TYPE, artefact_id=pp.id, entries=entry.get("external_references"),
        )
        import_file_links(
            db, organization_id=organization_id, file_model=PainPointFile, fk="pain_point_id", record_id=pp.id,
            entries=entry.get("attachments", []), file_bytes_by_ref=file_bytes_by_ref, current_user=current_user,
            users=users, context=context,
        )
    refs[PAIN_POINT_ARTEFACT_TYPE] = pain_points
    db.info[(_PENDING_SCORES, project.id)] = pain_points

    questions: dict[str, uuid.UUID] = {}
    for entry in data.get("open_questions", []):
        context = f"Open Question {entry['ref']}"
        creator_id = users.resolve(entry.get("created_by_email"), required=True, context=f"{context} creator")
        archived = bool(entry.get("is_archived"))
        archiver = users.resolve(entry.get("archived_by_email"), required=False, context=f"{context} archiver")
        oq = OpenQuestion(
            project_id=project.id, creator_id=creator_id,
            unique_code=generate_unique_code(db, project, OPEN_QUESTION_ARTEFACT_TYPE, OPEN_QUESTION_CODE_PREFIX),
            question=entry["question"], context=entry.get("context", ""), evidence=entry.get("evidence", ""),
            priority=OpenQuestionPriority(entry.get("priority", "medium")), status=OpenQuestionStatus(entry.get("status", "open")),
            due_date=_date(entry.get("due_date")),
            is_archived=archived, archived_at=_dt(entry.get("archived_at")), archived_by=(archiver or creator_id) if archived else None,
            **principal_columns_from_bundle(
                db, entry, "owner", organization_id=organization_id, project_id=project.id, users=users, warnings=warnings,
                context=f"{context} owner", required=False,
            ),
        )
        db.add(oq)
        db.flush()
        questions[entry["ref"]] = oq.id
        restore_record_tags(
            db, organization_id=organization_id, record_project_id=project.id, actor_id=creator_id,
            artefact_type=OPEN_QUESTION_ARTEFACT_TYPE, artefact_id=oq.id, names=entry.get("tags"),
        )
        restored_record(OPEN_QUESTION_ARTEFACT_TYPE, entry, oq.id)
        restore_record_placements(
            db, project_id=project.id, actor_id=creator_id,
            artefact_type=OPEN_QUESTION_ARTEFACT_TYPE, artefact_id=oq.id, entries=entry.get("placements"),
        )
        restore_record_references(
            db, organization_id=organization_id, record_project_id=project.id, actor_id=creator_id,
            artefact_type=OPEN_QUESTION_ARTEFACT_TYPE, artefact_id=oq.id, entries=entry.get("external_references"),
        )
        import_file_links(
            db, organization_id=organization_id, file_model=OpenQuestionFile, fk="open_question_id", record_id=oq.id,
            entries=entry.get("attachments", []), file_bytes_by_ref=file_bytes_by_ref, current_user=current_user,
            users=users, context=context,
        )
    refs[OPEN_QUESTION_ARTEFACT_TYPE] = questions

    # Hidden last: a record above may use a type the project hides, which needs its row created first.
    types.hide(data.get(HIDDEN_STRATEGY_TYPES_KEY) or [])
    hidden = set(data.get("pain_point_hidden_org_types", []))
    for name in sorted(hidden):
        org_type = org_types.get(name)
        if org_type is None:
            warnings.add(f"Hidden Pain Point type {name!r} skipped — the organisation has no such type.")
            continue
        definition_suppression.hide_definition(db, project.id, PAIN_POINT_TYPE_KIND, org_type.id)

    import_artefact_links(
        db, project, data.get(_LINKS_KEY, []), refs, current_user, users, warnings, context="Context & Strategy",
    )
    db.flush()


def import_late_project_data(
    db: Session, project: Project, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes], current_user: User,
    users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """`ModuleProjectBundleHooks.import_late`: recreates the Pain Point scores, once the Personas they
    target exist. A persona the project cannot list, or a level the organisation lacks, is skipped with a warning."""
    pain_points: dict[str, uuid.UUID] | None = db.info.pop((_PENDING_SCORES, project.id), None)
    axis_map: dict[str, str] = db.info.pop((_AXIS_MAP, project.id), None) or {}
    if not pain_points:
        return
    seed_missing_scoring_levels(db, project.organization_id)
    level_ids = {
        (axis, level.name): level.id
        for axis, levels in list_levels(db, project.organization_id, PAIN_POINT_SCORING_SCHEME_KEY).items() for level in levels
    }
    by_label: dict[str, list[uuid.UUID]] = {}
    for target in get_scoring_targets(db, project.id, PERSONA_TARGET_TYPE):
        by_label.setdefault(target.label, []).append(target.id)
    for entry in data.get("pain_points", []):
        pain_point_id = pain_points.get(entry["ref"])
        if pain_point_id is None:
            continue
        for score in entry.get("scores", []):
            context = f"Pain Point {entry['ref']} score"
            target_type = target_id = None
            if score.get("target"):
                matches = by_label.get(score["target"]["label"], [])
                if len(matches) != 1:
                    warnings.add(f"{context}: persona {score['target']['label']!r} not found or ambiguous — skipped.")
                    continue
                target_type, target_id = score["target"]["type"], matches[0]
            named = score.get("levels")
            if named is None:  # a bundle from before scores were stored per axis
                named = {axis: score[axis] for axis in _LEGACY_SCORE_AXES if score.get(axis)}
            levels: dict[str, uuid.UUID | None] = {}
            for exported_axis, name in named.items():
                axis = axis_map.get(exported_axis, exported_axis)
                level_id = level_ids.get((axis, name)) if name else None
                if name and level_id is None:
                    warnings.add(f"{context}: {axis} level {name!r} not found — left unscored.")
                levels[axis] = level_id
            row = PainPointScore(
                pain_point_id=pain_point_id, target_type=target_type, target_id=target_id,
                scored_by=users.resolve(score.get("scored_by_email"), required=False, context=f"{context} scorer"),
            )
            assign_score_level_ids(row, levels)
            db.add(row)
    db.flush()
