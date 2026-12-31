"""
Module: modules.stakeholders.service

Business logic for the Stakeholders & Personas module:
- Persona CRUD as an identity row plus temporal `PersonaVersion` snapshots, archive/unarchive and the
  `Draft -> Active -> Retired` lifecycle; the Persona type vocabulary (`PERSONA_TYPES`).
- Weight resolution (`resolve_persona_weight`): project override, then nearest ancestor project's, then
  the persona's own weight, then `None` (equal weighting).
- Per-project visibility of org Personas and Stakeholders (nearest ancestor override wins), one
  implementation bound per record kind.
- `persona_scoring_targets` (this module's `scoring_target_providers` entry) and
  `resolve_persona_file_project_id` (the file-ownership hook).
- Stakeholder CRUD/lifecycle with the same version-table shape, the Influence × Interest grid read-out,
  the "represents" links and `erase_stakeholder`.
- Stakeholder Need (last section): project-scoped CRUD/lifecycle and its "has need" and "gives rise to" links.

Design decisions:
- No content lock: with no approval gate a persona stays editable in every status; each edit is a new version.
- Only `ACTIVE` personas are scoring targets, so an unvetted draft cannot skew a weighted roll-up.
- A persona's own weight lives on its version, not the identity row, so re-weighting is part of its history.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.models.file import FileAsset
from app.models.project import Project
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.models.scoring import ScoringLevel
from app.models.user import User
from app.modules.registry import ScoringTarget, is_module_subcomponent_enabled, scoped_memo
from app.modules.stakeholders.enums import (
    NeedStatus,
    PersonaScope,
    PersonaStatus,
    StakeholderScope,
    StakeholderStatus,
    TargetCadence,
)
from app.modules.stakeholders.models import (
    Persona,
    PersonaTypeDefinition,
    PersonaVersion,
    ProjectPersonaType,
    ProjectPersonaVisibility,
    ProjectPersonaWeight,
    ProjectStakeholderType,
    ProjectStakeholderVisibility,
    Stakeholder,
    StakeholderFile,
    StakeholderGroupMember,
    StakeholderNeed,
    StakeholderNeedVersion,
    StakeholderTypeDefinition,
    StakeholderVersion,
)
from app.modules.stakeholders.scoring import INFLUENCE_AXIS_KEY, INTEREST_AXIS_KEY, STAKEHOLDER_SCORING_SCHEME_KEY
from app.services.artefact_changes import notify_record_deleted
from app.services.audit import log_event
from app.services.current_versions import current_versions, prime_current_versions, prime_records, primed_current_version
from app.services.ended_filter import live_versioned
from app.services.external_references import forget_record_references
from app.services.files import delete_file
from app.services.lifecycles import check_move
from app.services.link_types import ensure_org_link_type
from app.services.lookups import get_or_404
from app.services.placements import forget_record_placements
from app.services.project_hierarchy import get_ancestor_chain
from app.services.record_comments import forget_record_comments
from app.services.relationships import create_link, delete_link, get_all_links, get_link_between
from app.services.sequences import code_owner, generate_unique_code
from app.services.tags import forget_record_tags
from app.services.type_vocabulary import TypeVocabulary
from app.services.withdrawal import delete_outcomes

STAKEHOLDERS_MODULE_KEY = "stakeholders"
PERSONA_ARTEFACT_TYPE = "persona"
STAKEHOLDER_ARTEFACT_TYPE = "stakeholder"
NEED_ARTEFACT_TYPE = "stakeholder_need"
NEED_CODE_PREFIX = "NEED"
PERSONA_CODE_PREFIX = "PER"
STAKEHOLDER_CODE_PREFIX = "STK"

# §10.2 names no persona categories, so these are Agent defaults;
# all are org-editable.
DEFAULT_PERSONA_TYPES: tuple[str, ...] = ("Primary", "Secondary", "Negative")

PERSONA_TYPES = TypeVocabulary(
    kind="persona_type",
    label="Persona type",
    org_model=PersonaTypeDefinition,
    project_model=ProjectPersonaType,
    default_names=DEFAULT_PERSONA_TYPES,
    org_type_in_use=lambda db, type_id: db.scalar(
        select(PersonaVersion.id).where(PersonaVersion.org_type_id == type_id).limit(1)
    ) is not None,
    project_type_in_use=lambda db, type_id: db.scalar(
        select(PersonaVersion.id).where(PersonaVersion.project_type_id == type_id).limit(1)
    ) is not None,
)

# Versioned content fields `apply_persona_new_version` carries forward.
PERSONA_CONTENT_FIELDS: tuple[str, ...] = (
    "name", "description", "org_type_id", "project_type_id", "role_title", "goals", "needs", "behaviours",
    "context_environment", "skills_proficiency", "frequency_of_use", "constraints", "weight", "status",
    "owner_type", "owner_id", "champion_type", "champion_id",
)

PERSONA_ALLOWED_TRANSITIONS: dict[PersonaStatus, frozenset[PersonaStatus]] = {
    PersonaStatus.DRAFT: frozenset({PersonaStatus.ACTIVE, PersonaStatus.ABANDONED}),
    PersonaStatus.ACTIVE: frozenset({PersonaStatus.WITHDRAWN}),
    PersonaStatus.WITHDRAWN: frozenset({PersonaStatus.ACTIVE}),
    PersonaStatus.ABANDONED: frozenset({PersonaStatus.DRAFT}),
}


def get_current_persona_version(db: Session, persona_id: uuid.UUID) -> PersonaVersion:
    """Returns the current (`valid_to IS NULL`) version of a persona.

    Raises:
        ValueError: If none exists (a data-integrity bug).
    """
    primed = primed_current_version(PersonaVersion, persona_id)
    if primed is not None:
        return primed
    version = db.scalar(
        select(PersonaVersion).where(PersonaVersion.persona_id == persona_id, PersonaVersion.valid_to.is_(None))
    )
    if version is None:
        raise ValueError(f"Persona {persona_id} has no current version.")
    return version


def resolve_type_refs(
    db: Session, vocabulary: TypeVocabulary, *, is_org_scope: bool, organization_id: uuid.UUID,
    project_id: uuid.UUID | None, type_id: uuid.UUID | None,
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """Resolves a payload's type id to `(org_type_id, project_type_id)` for an
    artefact of the given scope, against `vocabulary`.

    An org artefact must use an active org type; a project artefact uses the
    project's effective list (`TypeVocabulary.get_or_create_project_type`)
    and the type must be enabled there.

    Raises:
        ValueError: If `type_id` is not usable for this scope/project.
    """
    label = vocabulary.label
    if type_id is None:
        return None, None
    if is_org_scope:
        org_type = db.get(vocabulary.org_model, type_id)
        if org_type is None or org_type.organization_id != organization_id or not org_type.is_active:
            raise ValueError(f"This is not a valid {label} for this organisation.")
        return org_type.id, None
    assert project_id is not None
    row = vocabulary.get_or_create_project_type(db, project_id, organization_id, type_id)
    if not row.is_enabled:
        raise ValueError(f"This {label} is disabled for this project.")
    return None, row.id


def resolve_persona_type_refs(
    db: Session, persona_scope: PersonaScope, *, organization_id: uuid.UUID, project_id: uuid.UUID | None,
    type_id: uuid.UUID | None,
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """`resolve_type_refs` for a persona of `persona_scope`."""
    return resolve_type_refs(
        db, PERSONA_TYPES, is_org_scope=persona_scope == PersonaScope.ORGANIZATION, organization_id=organization_id,
        project_id=project_id, type_id=type_id,
    )


def create_persona(
    db: Session, *, scope: PersonaScope, organization_id: uuid.UUID, project_id: uuid.UUID | None, creator: User,
    **content: Any,
) -> Persona:
    """Creates a persona with the next `PER-nnn` code of its owner and its version 1 in `DRAFT`.

    Args:
        scope: Org or project scope.
        organization_id: The owning organisation (stored only for org scope).
        project_id: The owning project (stored only for project scope).
        creator: The acting user.
        **content: Any `PERSONA_CONTENT_FIELDS` except `status`; `name` is
            required.
    """
    code_scope = code_owner(
        db, is_org_scope=scope == PersonaScope.ORGANIZATION, organization_id=organization_id, project_id=project_id
    )
    persona = Persona(
        scope=scope,
        organization_id=organization_id if scope == PersonaScope.ORGANIZATION else None,
        project_id=project_id if scope == PersonaScope.PROJECT else None,
        unique_code=generate_unique_code(db, code_scope, PERSONA_ARTEFACT_TYPE, PERSONA_CODE_PREFIX),
        creator_id=creator.id,
    )
    db.add(persona)
    db.flush()
    now = datetime.now(UTC)
    content = {k: v for k, v in content.items() if k in PERSONA_CONTENT_FIELDS and k != "status"}
    db.add(PersonaVersion(
        persona_id=persona.id, version_number=1, valid_from=now, valid_to=None, status=PersonaStatus.DRAFT,
        change_note="Initial creation.", created_by=creator.id, created_at=now, **content,
    ))
    db.flush()
    return persona


def apply_persona_new_version(
    db: Session, persona: Persona, current_version: PersonaVersion, actor: User, *, changes: dict[str, Any],
    change_note: str = "",
) -> PersonaVersion:
    """Closes `current_version` and inserts a new one with `changes` applied
    over the carried-forward content. A key present in `changes` is applied
    even when `None`, so nullable fields (weight, owner, champion, type) can
    be cleared; absent keys are carried forward."""
    now = datetime.now(UTC)
    current_version.valid_to = now
    persona.updated_at = now  # a new version is a change to the record: its Modified time moves
    values = {f: getattr(current_version, f) for f in PERSONA_CONTENT_FIELDS}
    values.update({k: v for k, v in changes.items() if k in PERSONA_CONTENT_FIELDS})
    new_version = PersonaVersion(
        persona_id=persona.id, version_number=current_version.version_number + 1, valid_from=now, valid_to=None,
        change_note=change_note, created_by=actor.id, created_at=now, **values,
    )
    db.add(new_version)
    db.flush()
    return new_version


def _record_type(record: Persona | Stakeholder | StakeholderNeed) -> str:
    """The registered type of a persona, stakeholder or need."""
    if isinstance(record, Persona):
        return PERSONA_ARTEFACT_TYPE
    return STAKEHOLDER_ARTEFACT_TYPE if isinstance(record, Stakeholder) else NEED_ARTEFACT_TYPE


def transition_persona(
    db: Session, persona: Persona, current_version: PersonaVersion, new_status: PersonaStatus, actor: User,
    *, action: str, comment: str | None = None,
) -> PersonaVersion:
    """Applies a lifecycle transition as a new version and audit-logs it.

    Raises:
        ValueError: If `new_status` is not reachable from the current status.
    """
    if new_status not in PERSONA_ALLOWED_TRANSITIONS[current_version.status]:
        raise ValueError(f"Cannot move a Persona from '{current_version.status.value}' to '{new_status.value}'.")
    check_move(db, persona.project_id, PERSONA_ARTEFACT_TYPE, current_version.status.value, new_status.value, record_id=persona.id)
    new_version = apply_persona_new_version(
        db, persona, current_version, actor, changes={"status": new_status}, change_note=comment or "",
    )
    log_event(
        db, entity_type=PERSONA_ARTEFACT_TYPE, entity_id=persona.id, action=action, actor_id=actor.id,
        organization_id=persona.organization_id, project_id=persona.project_id,
        detail={"comment": comment} if comment else None,
    )
    return new_version


# --- Weights -----------------------------------------------------------------


def resolve_persona_weight_with_source(
    db: Session, project_id: uuid.UUID, persona_id: uuid.UUID, own_weight: float | None
) -> tuple[float | None, str]:
    """A persona's effective weight in `project_id` and the tier it came from:
    the project's own override (`"project"`), else the nearest ancestor
    project's (`"ancestor_project"`), else `own_weight` (`"persona"`), else
    `None` (`"none"`, equal weighting). Cycle-safe via `get_ancestor_chain`."""
    chain = [project_id, *(p.id for p in reversed(get_ancestor_chain(db, project_id)))]
    overrides = {
        row.project_id: row.weight
        for row in db.scalars(
            select(ProjectPersonaWeight).where(
                ProjectPersonaWeight.persona_id == persona_id, ProjectPersonaWeight.project_id.in_(chain)
            )
        ).all()
    }
    for pid in chain:
        if pid in overrides:
            return overrides[pid], "project" if pid == project_id else "ancestor_project"
    return own_weight, "persona" if own_weight is not None else "none"


def resolve_persona_weights(
    db: Session, project_id: uuid.UUID, own_weights: dict[uuid.UUID, float | None]
) -> dict[uuid.UUID, tuple[float | None, str, float | None]]:
    """`resolve_persona_weight_with_source` for many personas in two statements (the ancestor chain, then every
    override), however many personas.

    Args:
        db: Active session (read only).
        project_id: The project.
        own_weights: `{persona id: the persona's own weight}`.

    Returns:
        `{persona id: (effective weight, source tier, this project's own override or None)}`.
    """
    chain = [project_id, *(p.id for p in reversed(get_ancestor_chain(db, project_id)))]
    overrides: dict[uuid.UUID, dict[uuid.UUID, float]] = {}
    if own_weights:
        for row in db.scalars(  # query-order-ok: fills a dict keyed by persona and project
            select(ProjectPersonaWeight).where(
                ProjectPersonaWeight.persona_id.in_(list(own_weights)), ProjectPersonaWeight.project_id.in_(chain)
            )
        ):
            overrides.setdefault(row.persona_id, {})[row.project_id] = row.weight
    out = {}
    for persona_id, own in own_weights.items():
        found = overrides.get(persona_id, {})
        here = found.get(project_id)
        resolved = next(((found[pid], "project" if pid == project_id else "ancestor_project") for pid in chain if pid in found), None)
        weight, source = resolved if resolved else (own, "persona" if own is not None else "none")
        out[persona_id] = (weight, source, here)
    return out


def resolve_persona_weight(db: Session, project_id: uuid.UUID, persona_id: uuid.UUID, own_weight: float | None) -> float | None:
    """The effective weight alone; see `resolve_persona_weight_with_source`."""
    return resolve_persona_weight_with_source(db, project_id, persona_id, own_weight)[0]


def set_project_persona_weight(db: Session, project_id: uuid.UUID, persona_id: uuid.UUID, weight: float) -> ProjectPersonaWeight:
    """Creates or updates a project's weight override for a persona.

    Raises:
        ValueError: If `weight` is not positive.
    """
    if weight <= 0:
        raise ValueError("A persona weight must be greater than zero.")
    row = db.scalar(
        select(ProjectPersonaWeight).where(
            ProjectPersonaWeight.project_id == project_id, ProjectPersonaWeight.persona_id == persona_id
        )
    )
    if row is None:
        row = ProjectPersonaWeight(project_id=project_id, persona_id=persona_id, weight=weight)
        db.add(row)
    else:
        row.weight = weight
    db.flush()
    return row


def clear_project_persona_weight(db: Session, project_id: uuid.UUID, persona_id: uuid.UUID) -> bool:
    """Removes a project's override. Returns whether one existed."""
    row = db.scalar(
        select(ProjectPersonaWeight).where(
            ProjectPersonaWeight.project_id == project_id, ProjectPersonaWeight.persona_id == persona_id
        )
    )
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True


def list_project_visible_personas(
    db: Session, project: Project, *, include_archived: bool = False, include_hidden: bool = False
) -> list[Persona]:
    """The personas a project can use: its own plus its organisation's, minus
    org ones hidden from it (`include_hidden=True` keeps them, for the manage
    UI). Scoring targets are built from this, so a hidden persona is not scored."""
    query = select(Persona).where(
        or_(
            (Persona.scope == PersonaScope.PROJECT) & (Persona.project_id == project.id),
            (Persona.scope == PersonaScope.ORGANIZATION) & (Persona.organization_id == project.organization_id),
        )
    )
    if not include_archived:
        query = query.where(live_versioned(PERSONA_ARTEFACT_TYPE, Persona, PersonaVersion, PersonaVersion.persona_id))
    personas = list(db.scalars(query.order_by(Persona.created_at)).all())
    if include_hidden:
        return personas
    hidden = hidden_persona_ids(db, project.id)
    return [p for p in personas if p.id not in hidden]


def project_personas(
    db: Session, project: Project, *, include_archived: bool = False, include_org: bool = True, include_hidden: bool = False
) -> list[Persona]:
    """The personas the project's list shows: `list_project_visible_personas`, without the organisation's when
    `include_org` is false. The list endpoint and the record table share it."""
    personas = list_project_visible_personas(db, project, include_archived=include_archived, include_hidden=include_hidden)
    return personas if include_org else [p for p in personas if p.scope == PersonaScope.PROJECT]


def organization_personas(db: Session, organization_id: uuid.UUID, *, include_archived: bool = False) -> list[Persona]:
    """The personas the organisation itself owns, oldest first: the organisation list endpoint and the record table share it."""
    query = select(Persona).where(Persona.organization_id == organization_id, Persona.scope == PersonaScope.ORGANIZATION)
    if not include_archived:
        query = query.where(live_versioned(PERSONA_ARTEFACT_TYPE, Persona, PersonaVersion, PersonaVersion.persona_id))
    return list(db.scalars(query.order_by(Persona.created_at)).all())


def persona_scoring_targets(db: Session, project_id: uuid.UUID) -> list[ScoringTarget]:
    """`ModuleDefinition.scoring_target_providers["persona"]`: the project's
    visible personas with their effective weights, a Withdrawn or Abandoned one included so scores that name it stay
    listed. Returns `[]` when the `persona` sub-component is off for the project; only `ACTIVE` personas are flagged
    `is_active`."""
    project = db.get(Project, project_id)
    if project is None or not is_module_subcomponent_enabled(db, project_id, STAKEHOLDERS_MODULE_KEY, "persona"):
        return []
    personas = list_project_visible_personas(db, project, include_archived=True)
    versions = current_versions(db, PersonaVersion, "persona_id", [p.id for p in personas])
    weights = resolve_persona_weights(db, project_id, {p.id: versions[p.id].weight for p in personas})
    return [
        ScoringTarget(
            id=persona.id, label=versions[persona.id].name, weight=weights[persona.id][0],
            is_active=versions[persona.id].status == PersonaStatus.ACTIVE,
        )
        for persona in personas
    ]


# --- File ownership ----------------------------------------------------------


def resolve_persona_file_project_id(db: Session, file_id: uuid.UUID) -> uuid.UUID | None:
    """Resolves a `FileAsset` id to the project of the **project-scoped**
    persona it is attached to (directly or via a comment). Org personas'
    files are org shared resources and never resolved here."""
    from app.modules.stakeholders._shared import PERSONA_ATTACHMENTS
    from app.services.module_attachments import resolve_file_project_id

    return resolve_file_project_id(db, PERSONA_ATTACHMENTS, Persona, file_id)


# =============================================================================
# Stakeholder
# =============================================================================

# §10.2's list; all are org-editable.
DEFAULT_STAKEHOLDER_TYPES: tuple[str, ...] = (
    "Customer", "End user", "Operator", "Maintainer", "Service engineer", "Business owner", "Project sponsor",
    "Regulator", "Supplier", "Internal engineering team", "Support organisation",
)

STAKEHOLDER_TYPES = TypeVocabulary(
    kind="stakeholder_type",
    label="Stakeholder type",
    org_model=StakeholderTypeDefinition,
    project_model=ProjectStakeholderType,
    default_names=DEFAULT_STAKEHOLDER_TYPES,
    org_type_in_use=lambda db, type_id: db.scalar(
        select(StakeholderVersion.id).where(StakeholderVersion.org_type_id == type_id).limit(1)
    ) is not None,
    project_type_in_use=lambda db, type_id: db.scalar(
        select(StakeholderVersion.id).where(StakeholderVersion.project_type_id == type_id).limit(1)
    ) is not None,
)

# Versioned content fields `apply_stakeholder_new_version` carries forward.
STAKEHOLDER_CONTENT_FIELDS: tuple[str, ...] = (
    "name", "description", "org_type_id", "project_type_id", "role", "organisation_group", "interests",
    "responsibilities", "goals_needs", "priorities", "constraints", "workflows_scenarios", "contact_info",
    "target_cadence", "availability_constraints", "influence_level_id", "interest_level_id", "status", "owner_type",
    "owner_id", "user_id",
)

STAKEHOLDER_ALLOWED_TRANSITIONS: dict[StakeholderStatus, frozenset[StakeholderStatus]] = {
    StakeholderStatus.DRAFT: frozenset({StakeholderStatus.ACTIVE, StakeholderStatus.ABANDONED}),
    StakeholderStatus.ACTIVE: frozenset({StakeholderStatus.WITHDRAWN}),
    StakeholderStatus.WITHDRAWN: frozenset({StakeholderStatus.ACTIVE}),
    StakeholderStatus.ABANDONED: frozenset({StakeholderStatus.DRAFT}),
}

GridQuadrant = Literal["manage_closely", "keep_satisfied", "keep_informed", "monitor"]

# Default mapping (Decided by: Agent).
CADENCE_HINT_BY_QUADRANT: dict[GridQuadrant, TargetCadence] = {
    "manage_closely": TargetCadence.MONTHLY,
    "keep_satisfied": TargetCadence.QUARTERLY,
    "keep_informed": TargetCadence.QUARTERLY,
    "monitor": TargetCadence.AD_HOC,
}

REPRESENTS_FORWARD = "Represents"
REPRESENTS_REVERSE = "Is represented by"


def get_current_stakeholder_version(db: Session, stakeholder_id: uuid.UUID) -> StakeholderVersion:
    """Returns the current (`valid_to IS NULL`) version of a stakeholder.

    Raises:
        ValueError: If none exists (a data-integrity bug).
    """
    primed = primed_current_version(StakeholderVersion, stakeholder_id)
    if primed is not None:
        return primed
    version = db.scalar(
        select(StakeholderVersion).where(
            StakeholderVersion.stakeholder_id == stakeholder_id, StakeholderVersion.valid_to.is_(None)
        )
    )
    if version is None:
        raise ValueError(f"Stakeholder {stakeholder_id} has no current version.")
    return version


def resolve_stakeholder_type_refs(
    db: Session, scope: StakeholderScope, *, organization_id: uuid.UUID, project_id: uuid.UUID | None,
    type_id: uuid.UUID | None,
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """`resolve_type_refs` for a stakeholder of `scope`."""
    return resolve_type_refs(
        db, STAKEHOLDER_TYPES, is_org_scope=scope == StakeholderScope.ORGANIZATION, organization_id=organization_id,
        project_id=project_id, type_id=type_id,
    )


def validate_scoring_levels(
    db: Session, organization_id: uuid.UUID, *, influence_level_id: uuid.UUID | None,
    interest_level_id: uuid.UUID | None,
) -> None:
    """Checks each given level is a level of this organisation on the right
    axis of the `stakeholder` scheme.

    Raises:
        ValueError: If a level belongs to another organisation, scheme or axis.
    """
    for level_id, axis_key in ((influence_level_id, INFLUENCE_AXIS_KEY), (interest_level_id, INTEREST_AXIS_KEY)):
        if level_id is None:
            continue
        level = db.get(ScoringLevel, level_id)
        if (
            level is None or level.organization_id != organization_id
            or level.scheme_key != STAKEHOLDER_SCORING_SCHEME_KEY or level.axis_key != axis_key
        ):
            raise ValueError(f"This is not a valid {axis_key} level for this organisation.")


def create_stakeholder(
    db: Session, *, scope: StakeholderScope, organization_id: uuid.UUID, project_id: uuid.UUID | None,
    creator: User, **content: Any,
) -> Stakeholder:
    """Creates a stakeholder with the next `STK-nnn` code of its owner and its version 1 in `DRAFT`.

    Args:
        scope: Org or project scope.
        organization_id: The owning organisation (stored only for org scope).
        project_id: The owning project (stored only for project scope).
        creator: The acting user.
        **content: Any `STAKEHOLDER_CONTENT_FIELDS` except `status`; `name`
            is required.
    """
    code_scope = code_owner(
        db, is_org_scope=scope == StakeholderScope.ORGANIZATION, organization_id=organization_id, project_id=project_id
    )
    stakeholder = Stakeholder(
        scope=scope,
        organization_id=organization_id if scope == StakeholderScope.ORGANIZATION else None,
        project_id=project_id if scope == StakeholderScope.PROJECT else None,
        unique_code=generate_unique_code(db, code_scope, STAKEHOLDER_ARTEFACT_TYPE, STAKEHOLDER_CODE_PREFIX),
        creator_id=creator.id,
    )
    db.add(stakeholder)
    db.flush()
    now = datetime.now(UTC)
    content = {k: v for k, v in content.items() if k in STAKEHOLDER_CONTENT_FIELDS and k != "status"}
    db.add(StakeholderVersion(
        stakeholder_id=stakeholder.id, version_number=1, valid_from=now, valid_to=None,
        status=StakeholderStatus.DRAFT, change_note="Initial creation.", created_by=creator.id, created_at=now,
        **content,
    ))
    db.flush()
    return stakeholder


def apply_stakeholder_new_version(
    db: Session, stakeholder: Stakeholder, current_version: StakeholderVersion, actor: User, *,
    changes: dict[str, Any], change_note: str = "",
) -> StakeholderVersion:
    """Closes `current_version` and inserts a new one with `changes` applied
    over the carried-forward content. A key present in `changes` is applied
    even when `None`, so nullable fields can be cleared; absent keys are
    carried forward."""
    now = datetime.now(UTC)
    current_version.valid_to = now
    stakeholder.updated_at = now  # a new version is a change to the record: its Modified time moves
    values = {f: getattr(current_version, f) for f in STAKEHOLDER_CONTENT_FIELDS}
    values.update({k: v for k, v in changes.items() if k in STAKEHOLDER_CONTENT_FIELDS})
    new_version = StakeholderVersion(
        stakeholder_id=stakeholder.id, version_number=current_version.version_number + 1, valid_from=now,
        valid_to=None, change_note=change_note, created_by=actor.id, created_at=now, **values,
    )
    db.add(new_version)
    db.flush()
    return new_version


def transition_stakeholder(
    db: Session, stakeholder: Stakeholder, current_version: StakeholderVersion, new_status: StakeholderStatus,
    actor: User, *, action: str, comment: str | None = None,
) -> StakeholderVersion:
    """Applies a lifecycle transition as a new version and audit-logs it.

    Raises:
        ValueError: If `new_status` is not reachable from the current status.
    """
    if new_status not in STAKEHOLDER_ALLOWED_TRANSITIONS[current_version.status]:
        raise ValueError(
            f"Cannot move a Stakeholder from '{current_version.status.value}' to '{new_status.value}'."
        )
    check_move(
        db, stakeholder.project_id, STAKEHOLDER_ARTEFACT_TYPE, current_version.status.value, new_status.value,
        record_id=stakeholder.id,
    )
    new_version = apply_stakeholder_new_version(
        db, stakeholder, current_version, actor, changes={"status": new_status}, change_note=comment or "",
    )
    log_event(
        db, entity_type=STAKEHOLDER_ARTEFACT_TYPE, entity_id=stakeholder.id, action=action, actor_id=actor.id,
        organization_id=stakeholder.organization_id, project_id=stakeholder.project_id,
        detail={"comment": comment} if comment else None,
    )
    return new_version


# --- Per-project visibility ----------------------------------------
# One implementation for the Persona and Stakeholder override tables, which differ only in the
# record column; the public functions below bind each kind.


def _resolve_visibility(
    db: Session, project_id: uuid.UUID, override_model: Any, record_attr: str
) -> dict[uuid.UUID, tuple[bool, str]]:
    """Every org record `project_id` has a visibility override for, own or
    inherited, as `record_id -> (hidden, source)`. The nearest project's row
    wins per record (`source` is `"project"` or `"ancestor_project"`), so a
    child's `hidden=False` re-shows what its parent hid. Records absent from the
    result are visible by default. Cycle-safe via `get_ancestor_chain`."""
    nearest_first = [project_id, *(p.id for p in reversed(get_ancestor_chain(db, project_id)))]
    depth = {pid: i for i, pid in enumerate(nearest_first)}
    resolved: dict[uuid.UUID, tuple[int, bool]] = {}
    for row in db.scalars(  # query-order-ok: keeps the nearest row per record
        select(override_model).where(override_model.project_id.in_(nearest_first))
    ).all():
        record_id = getattr(row, record_attr)
        if record_id not in resolved or depth[row.project_id] < resolved[record_id][0]:
            resolved[record_id] = (depth[row.project_id], row.hidden)
    return {rid: (hidden, "project" if d == 0 else "ancestor_project") for rid, (d, hidden) in resolved.items()}


def _set_visibility(
    db: Session, project: Project, record: Any, hidden: bool, override_model: Any, record_attr: str,
    org_scope: Any, noun: str,
) -> Any:
    """Creates or updates `project`'s override for an org record.

    Raises:
        ValueError: If `record` is not an org-scoped `noun` of the project's organisation.
    """
    if record.scope != org_scope or record.organization_id != project.organization_id:
        raise ValueError(f"Only an organisation {noun} can be hidden; archive a project's own {noun} instead.")
    record_column = getattr(override_model, record_attr)
    row = db.scalar(select(override_model).where(override_model.project_id == project.id, record_column == record.id))
    if row is None:
        row = override_model(project_id=project.id, hidden=hidden, **{record_attr: record.id})
        db.add(row)
    else:
        row.hidden = hidden
    db.flush()
    return row


def _clear_visibility(
    db: Session, project_id: uuid.UUID, record_id: uuid.UUID, override_model: Any, record_attr: str
) -> bool:
    """Removes a project's own override. Returns whether one existed."""
    row = db.scalar(select(override_model).where(
        override_model.project_id == project_id, getattr(override_model, record_attr) == record_id
    ))
    if row is None:
        return False
    db.delete(row)
    db.flush()
    return True


def resolve_stakeholder_visibility(db: Session, project_id: uuid.UUID) -> dict[uuid.UUID, tuple[bool, str]]:
    """Org Stakeholders `project_id` has an own or inherited override for; see `_resolve_visibility`."""
    return _resolve_visibility(db, project_id, ProjectStakeholderVisibility, "stakeholder_id")


def resolve_persona_visibility(db: Session, project_id: uuid.UUID) -> dict[uuid.UUID, tuple[bool, str]]:
    """Org Personas `project_id` has an own or inherited override for; see `_resolve_visibility`."""
    return _resolve_visibility(db, project_id, ProjectPersonaVisibility, "persona_id")


def hidden_stakeholder_ids(db: Session, project_id: uuid.UUID) -> set[uuid.UUID]:
    """The org Stakeholders that are effectively hidden from `project_id`."""
    return {rid for rid, (hidden, _source) in resolve_stakeholder_visibility(db, project_id).items() if hidden}


def hidden_persona_ids(db: Session, project_id: uuid.UUID) -> set[uuid.UUID]:
    """The org Personas that are effectively hidden from `project_id`."""
    return {rid for rid, (hidden, _source) in resolve_persona_visibility(db, project_id).items() if hidden}


def set_project_stakeholder_visibility(
    db: Session, project: Project, stakeholder: Stakeholder, hidden: bool
) -> ProjectStakeholderVisibility:
    """Hides/shows an org Stakeholder for `project`.

    Raises:
        ValueError: If `stakeholder` is not an org-scoped Stakeholder of the project's organisation.
    """
    return _set_visibility(
        db, project, stakeholder, hidden, ProjectStakeholderVisibility, "stakeholder_id",
        StakeholderScope.ORGANIZATION, "Stakeholder",
    )


def set_project_persona_visibility(
    db: Session, project: Project, persona: Persona, hidden: bool
) -> ProjectPersonaVisibility:
    """Hides/shows an org Persona for `project`.

    Raises:
        ValueError: If `persona` is not an org-scoped Persona of the project's organisation.
    """
    return _set_visibility(
        db, project, persona, hidden, ProjectPersonaVisibility, "persona_id", PersonaScope.ORGANIZATION, "Persona",
    )


def clear_project_stakeholder_visibility(db: Session, project_id: uuid.UUID, stakeholder_id: uuid.UUID) -> bool:
    """Removes a project's own Stakeholder override, reverting to the inherited/default visibility."""
    return _clear_visibility(db, project_id, stakeholder_id, ProjectStakeholderVisibility, "stakeholder_id")


def clear_project_persona_visibility(db: Session, project_id: uuid.UUID, persona_id: uuid.UUID) -> bool:
    """Removes a project's own Persona override, reverting to the inherited/default visibility."""
    return _clear_visibility(db, project_id, persona_id, ProjectPersonaVisibility, "persona_id")


def list_project_visible_stakeholders(
    db: Session, project: Project, *, include_archived: bool = False, include_hidden: bool = False
) -> list[Stakeholder]:
    """The stakeholders a project can see: its own plus its organisation's,
    minus org ones hidden from it (`include_hidden=True` keeps them, for the
    manage UI)."""
    query = select(Stakeholder).where(
        or_(
            (Stakeholder.scope == StakeholderScope.PROJECT) & (Stakeholder.project_id == project.id),
            (Stakeholder.scope == StakeholderScope.ORGANIZATION)
            & (Stakeholder.organization_id == project.organization_id),
        )
    )
    if not include_archived:
        query = query.where(live_versioned(STAKEHOLDER_ARTEFACT_TYPE, Stakeholder, StakeholderVersion, StakeholderVersion.stakeholder_id))
    stakeholders = list(db.scalars(query.order_by(Stakeholder.created_at)).all())
    if include_hidden:
        return stakeholders
    hidden = hidden_stakeholder_ids(db, project.id)
    return [s for s in stakeholders if s.id not in hidden]


def project_stakeholders(
    db: Session, project: Project, *, include_archived: bool = False, include_org: bool = True, include_hidden: bool = False
) -> list[Stakeholder]:
    """The stakeholders the project's list shows: `list_project_visible_stakeholders`, without the organisation's
    when `include_org` is false. The list endpoint and the record table share it."""
    stakeholders = list_project_visible_stakeholders(db, project, include_archived=include_archived, include_hidden=include_hidden)
    return stakeholders if include_org else [s for s in stakeholders if s.scope == StakeholderScope.PROJECT]


def organization_stakeholders(db: Session, organization_id: uuid.UUID, *, include_archived: bool = False) -> list[Stakeholder]:
    """The stakeholders the organisation itself owns, oldest first: the organisation list endpoint and the record table share it."""
    query = select(Stakeholder).where(
        Stakeholder.organization_id == organization_id, Stakeholder.scope == StakeholderScope.ORGANIZATION
    )
    if not include_archived:
        query = query.where(live_versioned(STAKEHOLDER_ARTEFACT_TYPE, Stakeholder, StakeholderVersion, StakeholderVersion.stakeholder_id))
    return list(db.scalars(query.order_by(Stakeholder.created_at)).all())


def find_stakeholder_for_user(
    db: Session, scope: StakeholderScope, *, organization_id: uuid.UUID | None, project_id: uuid.UUID | None,
    user_id: uuid.UUID,
) -> Stakeholder | None:
    """The non-archived stakeholder in this org/project scope that already
    represents platform user `user_id`, if any (stops "create from org user"
    minting a duplicate)."""
    owner = (
        Stakeholder.organization_id == organization_id if scope == StakeholderScope.ORGANIZATION
        else Stakeholder.project_id == project_id
    )
    return db.scalar(
        select(Stakeholder).join(StakeholderVersion, StakeholderVersion.stakeholder_id == Stakeholder.id).where(
            Stakeholder.scope == scope, owner,
            live_versioned(STAKEHOLDER_ARTEFACT_TYPE, Stakeholder, StakeholderVersion, StakeholderVersion.stakeholder_id),
            StakeholderVersion.valid_to.is_(None), StakeholderVersion.user_id == user_id,
        )
    )


# --- Influence x Interest grid -----------------------------------------------


def _is_high(db: Session, level: ScoringLevel) -> bool:
    """Whether `level` sits in the upper half of its axis: its weight is at
    least half the axis's top weight, so Medium counts as high on the default
    Low/Medium/High levels and the read-out survives org re-weighting."""
    top = db.scalar(
        select(func.max(ScoringLevel.weight)).where(
            ScoringLevel.organization_id == level.organization_id, ScoringLevel.scheme_key == level.scheme_key,
            ScoringLevel.axis_key == level.axis_key,
        )
    )
    return top is not None and Decimal(level.weight) * 2 >= Decimal(top)


def grid_quadrant(
    db: Session, organization_id: uuid.UUID, *, influence_level_id: uuid.UUID | None,
    interest_level_id: uuid.UUID | None,
) -> GridQuadrant | None:
    """The power/interest grid quadrant for a pair of levels, or `None` when
    either is unset (an unscored stakeholder has no position).

    Raises:
        ValueError: If a level is not valid for the organisation.
    """
    if influence_level_id is None or interest_level_id is None:
        return None
    validate_scoring_levels(
        db, organization_id, influence_level_id=influence_level_id, interest_level_id=interest_level_id
    )
    high_influence = _is_high(db, get_or_404(db, ScoringLevel, influence_level_id, "Scoring level"))
    high_interest = _is_high(db, get_or_404(db, ScoringLevel, interest_level_id, "Scoring level"))
    if high_influence and high_interest:
        return "manage_closely"
    if high_influence:
        return "keep_satisfied"
    if high_interest:
        return "keep_informed"
    return "monitor"


def suggest_cadence(quadrant: GridQuadrant | None) -> TargetCadence | None:
    """The cadence hint for a grid quadrant; a hint only, never
    applied automatically."""
    return CADENCE_HINT_BY_QUADRANT[quadrant] if quadrant is not None else None


# --- Represents Persona ------------------------------------------------------


def get_or_create_link_type(
    db: Session, organization_id: uuid.UUID, forward_name: str, reverse_name: str
) -> RequirementLinkTypeDefinition:
    """The org's link type named `forward_name`, created on first use from the
    registered seed (`services.link_types.ensure_org_link_type`; `reverse_name`
    is the fallback phrase for an unseeded name)."""
    return ensure_org_link_type(db, organization_id, forward_name, reverse_name)


@scoped_memo
def link_type_id_if_exists(db: Session, organization_id: uuid.UUID, forward_name: str) -> uuid.UUID | None:
    """The id of the org's link type named `forward_name`, or `None` when it has
    not been created yet (so there can be no such links to list)."""
    return db.scalar(
        select(RequirementLinkTypeDefinition.id).where(
            RequirementLinkTypeDefinition.organization_id == organization_id,
            RequirementLinkTypeDefinition.forward_name == forward_name,
        )
    )


def _get_or_create_represents_link_type(db: Session, organization_id: uuid.UUID) -> RequirementLinkTypeDefinition:
    """The org's "Represents"/"Is represented by" link type."""
    return get_or_create_link_type(db, organization_id, REPRESENTS_FORWARD, REPRESENTS_REVERSE)


def _represents_type_id(db: Session, organization_id: uuid.UUID) -> uuid.UUID | None:
    return link_type_id_if_exists(db, organization_id, REPRESENTS_FORWARD)


def persona_visible_to_stakeholder(stakeholder: Stakeholder, persona: Persona, organization_id: uuid.UUID) -> bool:
    """Whether `stakeholder` may represent `persona`: same organisation, and
    an org stakeholder only ever represents org personas (so an org-level
    record never depends on one project's data); a project stakeholder may
    represent org personas or its own project's."""
    if persona.scope == PersonaScope.ORGANIZATION:
        return persona.organization_id == organization_id
    return stakeholder.scope == StakeholderScope.PROJECT and persona.project_id == stakeholder.project_id


def add_represents_link(
    db: Session, stakeholder: Stakeholder, persona: Persona, actor: User, *, organization_id: uuid.UUID,
    project_id: uuid.UUID | None = None,
) -> Any:
    """Records that `stakeholder` represents `persona`. The caller has
    authorised both; this validates compatibility and de-duplicates.

    Raises:
        ValueError: If the pair is incompatible (cross-org, or an org
            stakeholder and a project persona) or the link already exists.
    """
    if not persona_visible_to_stakeholder(stakeholder, persona, organization_id):
        raise ValueError("This Stakeholder cannot represent that Persona.")
    link_type = _get_or_create_represents_link_type(db, organization_id)
    if get_link_between(
        db, source_type=STAKEHOLDER_ARTEFACT_TYPE, source_id=stakeholder.id, target_type=PERSONA_ARTEFACT_TYPE,
        target_id=persona.id, link_type_id=link_type.id,
    ) is not None:
        raise ValueError("This Stakeholder already represents that Persona.")
    return create_link(
        db, source_type=STAKEHOLDER_ARTEFACT_TYPE, source_id=stakeholder.id, target_type=PERSONA_ARTEFACT_TYPE,
        target_id=persona.id, link_type_id=link_type.id, created_by=actor.id, project_id=project_id,
    )


def prime_linked_people(db: Session, artefact_type: str, record_ids: Iterable[uuid.UUID]) -> None:
    """Reads the Stakeholders and Personas at the far end of the records' links, with their current versions, for the
    per-record helpers of an export to answer from.

    Args:
        db: Active session (read only), inside `memoize_module_state()`; elsewhere this has no lasting effect.
        artefact_type: The records' type; their links are read already (`prime_links`).
        record_ids: The records.
    """
    people: dict[str, set[uuid.UUID]] = {STAKEHOLDER_ARTEFACT_TYPE: set(), PERSONA_ARTEFACT_TYPE: set()}
    for record_id in record_ids:
        for link in get_all_links(db, artefact_type, record_id):
            outgoing = link.source_type == artefact_type and link.source_id == record_id
            far_type, far_id = (link.target_type, link.target_id) if outgoing else (link.source_type, link.source_id)
            if far_type in people:
                people[far_type].add(far_id)
    prime_people(db, stakeholder_ids=people[STAKEHOLDER_ARTEFACT_TYPE], persona_ids=people[PERSONA_ARTEFACT_TYPE])


def prime_people(
    db: Session, *, stakeholder_ids: Iterable[uuid.UUID] = (), persona_ids: Iterable[uuid.UUID] = (),
) -> None:
    """Reads Stakeholders and Personas with their current versions, in at most four statements (`prime_records`)."""
    for model, version_model, key, ids in (
        (Stakeholder, StakeholderVersion, "stakeholder_id", stakeholder_ids), (Persona, PersonaVersion, "persona_id", persona_ids),
    ):
        wanted = sorted(set(ids))
        prime_records(db, model, wanted)
        prime_current_versions(db, version_model, key, [i for i in wanted if primed_current_version(version_model, i) is None])


def list_represented_personas(db: Session, stakeholder: Stakeholder, organization_id: uuid.UUID) -> list[tuple[Any, Persona]]:
    """`(link, persona)` for every Persona `stakeholder` represents."""
    type_id = _represents_type_id(db, organization_id)
    if type_id is None:
        return []
    rows = []
    for link in get_all_links(db, STAKEHOLDER_ARTEFACT_TYPE, stakeholder.id):
        if link.source_id == stakeholder.id and link.target_type == PERSONA_ARTEFACT_TYPE and link.link_type_id == type_id:
            persona = db.get(Persona, link.target_id)
            if persona is not None:
                rows.append((link, persona))
    return rows


def list_representing_stakeholders(db: Session, persona: Persona, organization_id: uuid.UUID) -> list[tuple[Any, Stakeholder]]:
    """`(link, stakeholder)` for every Stakeholder that represents `persona`."""
    type_id = _represents_type_id(db, organization_id)
    if type_id is None:
        return []
    rows = []
    for link in get_all_links(db, PERSONA_ARTEFACT_TYPE, persona.id):
        if link.target_id == persona.id and link.source_type == STAKEHOLDER_ARTEFACT_TYPE and link.link_type_id == type_id:
            stakeholder = db.get(Stakeholder, link.source_id)
            if stakeholder is not None:
                rows.append((link, stakeholder))
    return rows


def delete_represents_link(db: Session, link: Any) -> None:
    """Removes a "represents" link."""
    delete_link(db, link)


# --- Erasure -----------------------------------------------------------------


def erase_stakeholder(db: Session, stakeholder: Stakeholder, actor: User) -> None:
    """Hard-deletes a stakeholder and everything that holds data about them: version rows (contact
    info included), comments, every file in storage (direct and comment attachments), group memberships
    and every `ArtefactLink` touching them. Writes one audit event carrying only the id and the acting
    user, never the name or any content. The caller commits.

    Earlier audit events never held a name, filename or content (`STAKEHOLDER_ATTACHMENTS.log_filenames`
    is off and the routers log no names), so none need scrubbing.
    """
    file_ids = set(db.scalars(select(StakeholderFile.file_id).where(StakeholderFile.stakeholder_id == stakeholder.id)))
    for link in get_all_links(db, STAKEHOLDER_ARTEFACT_TYPE, stakeholder.id, include_cross_project=True):
        delete_link(db, link)
    forget_record_tags(db, STAKEHOLDER_ARTEFACT_TYPE, stakeholder.id)
    forget_record_comments(db, STAKEHOLDER_ARTEFACT_TYPE, stakeholder.id)
    forget_record_placements(db, STAKEHOLDER_ARTEFACT_TYPE, stakeholder.id)
    forget_record_references(db, STAKEHOLDER_ARTEFACT_TYPE, stakeholder.id)
    delete_outcomes(db, STAKEHOLDER_ARTEFACT_TYPE, [stakeholder.id])
    notify_record_deleted(db, STAKEHOLDER_ARTEFACT_TYPE, stakeholder.id, actor.id)
    db.execute(delete(StakeholderGroupMember).where(StakeholderGroupMember.stakeholder_id == stakeholder.id))
    # The attachment rows cascade from the stakeholder; the bytes must be
    # removed explicitly, so delete the assets (their FK cascades the links).
    for asset in db.scalars(select(FileAsset).where(FileAsset.id.in_(file_ids))).all() if file_ids else []:  # query-order-ok: deletes all
        delete_file(db, asset)
    db.flush()
    log_event(
        db, entity_type=STAKEHOLDER_ARTEFACT_TYPE, entity_id=stakeholder.id, action="erased", actor_id=actor.id,
        organization_id=stakeholder.organization_id, project_id=stakeholder.project_id,
    )
    db.delete(stakeholder)
    db.flush()


def resolve_stakeholder_file_project_id(db: Session, file_id: uuid.UUID) -> uuid.UUID | None:
    """The project owning a file attached to a project-scoped stakeholder (or
    its comment); `None` for an org stakeholder's or an unknown file."""
    from app.modules.stakeholders._stakeholder_shared import STAKEHOLDER_ATTACHMENTS
    from app.services.module_attachments import resolve_file_project_id

    return resolve_file_project_id(db, STAKEHOLDER_ATTACHMENTS, Stakeholder, file_id)


# =============================================================================
# Stakeholder Need
# =============================================================================

NEED_CONTENT_FIELDS: tuple[str, ...] = ("name", "description", "rationale", "status", "owner_type", "owner_id")

NEED_ALLOWED_TRANSITIONS: dict[NeedStatus, frozenset[NeedStatus]] = {
    NeedStatus.DRAFT: frozenset({NeedStatus.ACTIVE, NeedStatus.ABANDONED}),
    NeedStatus.ACTIVE: frozenset({NeedStatus.WITHDRAWN}),
    NeedStatus.WITHDRAWN: frozenset({NeedStatus.ACTIVE}),
    NeedStatus.ABANDONED: frozenset({NeedStatus.DRAFT}),
}

# §10.5's relationship names for the Need's two link directions.
HAS_NEED_FORWARD = "Has need"
HAS_NEED_REVERSE = "Is need of"
GIVES_RISE_TO_FORWARD = "Gives rise to"
GIVES_RISE_TO_REVERSE = "Arises from"


def get_current_need_version(db: Session, need_id: uuid.UUID) -> StakeholderNeedVersion:
    """Returns the current (`valid_to IS NULL`) version of a need.

    Raises:
        ValueError: If none exists (a data-integrity bug).
    """
    primed = primed_current_version(StakeholderNeedVersion, need_id)
    if primed is not None:
        return primed
    version = db.scalar(
        select(StakeholderNeedVersion).where(
            StakeholderNeedVersion.need_id == need_id, StakeholderNeedVersion.valid_to.is_(None)
        )
    )
    if version is None:
        raise ValueError(f"Stakeholder Need {need_id} has no current version.")
    return version


def create_need(db: Session, *, project: Project, creator: User, **content: Any) -> StakeholderNeed:
    """Creates a need with the project's next `NEED-nnn` code and its version 1 in `DRAFT`.

    Args:
        project: The owning project (its sequence counter is advanced).
        creator: The acting user.
        **content: Any `NEED_CONTENT_FIELDS` except `status`; `name` is required.
    """
    need = StakeholderNeed(
        project_id=project.id, creator_id=creator.id,
        unique_code=generate_unique_code(db, project, NEED_ARTEFACT_TYPE, NEED_CODE_PREFIX),
    )
    db.add(need)
    db.flush()
    now = datetime.now(UTC)
    content = {k: v for k, v in content.items() if k in NEED_CONTENT_FIELDS and k != "status"}
    db.add(StakeholderNeedVersion(
        need_id=need.id, version_number=1, valid_from=now, valid_to=None, status=NeedStatus.DRAFT,
        change_note="Initial creation.", created_by=creator.id, created_at=now, **content,
    ))
    db.flush()
    return need


def apply_need_new_version(
    db: Session, need: StakeholderNeed, current_version: StakeholderNeedVersion, actor: User, *,
    changes: dict[str, Any], change_note: str = "",
) -> StakeholderNeedVersion:
    """Closes `current_version` and inserts a new one with `changes` applied
    over the carried-forward content (a key present in `changes` is applied
    even when `None`, so the owner can be cleared)."""
    now = datetime.now(UTC)
    current_version.valid_to = now
    need.updated_at = now  # a new version is a change to the record: its Modified time moves
    values = {f: getattr(current_version, f) for f in NEED_CONTENT_FIELDS}
    values.update({k: v for k, v in changes.items() if k in NEED_CONTENT_FIELDS})
    new_version = StakeholderNeedVersion(
        need_id=need.id, version_number=current_version.version_number + 1, valid_from=now, valid_to=None,
        change_note=change_note, created_by=actor.id, created_at=now, **values,
    )
    db.add(new_version)
    db.flush()
    return new_version


def transition_need(
    db: Session, need: StakeholderNeed, current_version: StakeholderNeedVersion, new_status: NeedStatus,
    actor: User, *, action: str, comment: str | None = None,
) -> StakeholderNeedVersion:
    """Applies a lifecycle transition as a new version and audit-logs it.

    Raises:
        ValueError: If `new_status` is not reachable from the current status.
    """
    if new_status not in NEED_ALLOWED_TRANSITIONS[current_version.status]:
        raise ValueError(
            f"Cannot move a Stakeholder Need from '{current_version.status.value}' to '{new_status.value}'."
        )
    check_move(db, need.project_id, NEED_ARTEFACT_TYPE, current_version.status.value, new_status.value, record_id=need.id)
    new_version = apply_need_new_version(
        db, need, current_version, actor, changes={"status": new_status}, change_note=comment or "",
    )
    log_event(
        db, entity_type=NEED_ARTEFACT_TYPE, entity_id=need.id, action=action, actor_id=actor.id,
        project_id=need.project_id, detail={"comment": comment} if comment else None,
    )
    return new_version


def list_project_needs(db: Session, project_id: uuid.UUID, *, include_archived: bool = False) -> list[StakeholderNeed]:
    """The project's needs, oldest first."""
    query = select(StakeholderNeed).where(StakeholderNeed.project_id == project_id)
    if not include_archived:
        query = query.where(live_versioned(NEED_ARTEFACT_TYPE, StakeholderNeed, StakeholderNeedVersion, StakeholderNeedVersion.need_id))
    return list(db.scalars(query.order_by(StakeholderNeed.created_at)).all())


def resolve_need_file_project_id(db: Session, file_id: uuid.UUID) -> uuid.UUID | None:
    """The project owning a file attached to a need (or its comment); `None`
    for an unknown file."""
    from app.modules.stakeholders._need_shared import NEED_ATTACHMENTS
    from app.services.module_attachments import resolve_file_project_id

    return resolve_file_project_id(db, NEED_ATTACHMENTS, StakeholderNeed, file_id)


# --- Need links --------------------------------------------------------------

# Kinds of record that can have a need.
NEED_HOLDER_TYPES = (STAKEHOLDER_ARTEFACT_TYPE, PERSONA_ARTEFACT_TYPE)


def add_has_need_link(
    db: Session, holder_type: str, holder_id: uuid.UUID, need: StakeholderNeed, actor: User, *,
    organization_id: uuid.UUID, project_id: uuid.UUID | None = None,
) -> Any:
    """Records that a Stakeholder or Persona has `need`. The caller has loaded
    both records and checked the holder is visible to the need's project.

    Raises:
        ValueError: If `holder_type` is not a Stakeholder/Persona or the link exists.
    """
    if holder_type not in NEED_HOLDER_TYPES:
        raise ValueError("Only a Stakeholder or a Persona can have a need.")
    link_type = get_or_create_link_type(db, organization_id, HAS_NEED_FORWARD, HAS_NEED_REVERSE)
    if get_link_between(
        db, source_type=holder_type, source_id=holder_id, target_type=NEED_ARTEFACT_TYPE, target_id=need.id,
        link_type_id=link_type.id,
    ) is not None:
        raise ValueError("That record already has this need.")
    return create_link(
        db, source_type=holder_type, source_id=holder_id, target_type=NEED_ARTEFACT_TYPE, target_id=need.id,
        link_type_id=link_type.id, created_by=actor.id, project_id=project_id,
    )


def list_need_holders(db: Session, need: StakeholderNeed, organization_id: uuid.UUID) -> list[tuple[Any, str, Any]]:
    """`(link, holder_type, record)` for every Stakeholder/Persona that has `need`."""
    type_id = link_type_id_if_exists(db, organization_id, HAS_NEED_FORWARD)
    if type_id is None:
        return []
    models = {STAKEHOLDER_ARTEFACT_TYPE: Stakeholder, PERSONA_ARTEFACT_TYPE: Persona}
    rows = []
    for link in get_all_links(db, NEED_ARTEFACT_TYPE, need.id):
        if link.target_id == need.id and link.link_type_id == type_id and link.source_type in models:
            record = db.get(models[link.source_type], link.source_id)
            if record is not None:
                rows.append((link, link.source_type, record))
    return rows


def list_holder_needs(
    db: Session, holder_type: str, holder_id: uuid.UUID, organization_id: uuid.UUID, project_id: uuid.UUID
) -> list[tuple[Any, StakeholderNeed]]:
    """`(link, need)` for every need of this project that the Stakeholder/Persona
    has (needs of other projects are never shown, since a record can be shared
    org-wide)."""
    type_id = link_type_id_if_exists(db, organization_id, HAS_NEED_FORWARD)
    if type_id is None:
        return []
    rows = []
    for link in get_all_links(db, holder_type, holder_id):
        if link.source_id == holder_id and link.target_type == NEED_ARTEFACT_TYPE and link.link_type_id == type_id:
            need = db.get(StakeholderNeed, link.target_id)
            if need is not None and need.project_id == project_id:
                rows.append((link, need))
    return rows


def add_gives_rise_to_link(
    db: Session, need: StakeholderNeed, requirement_id: uuid.UUID, actor: User, *, organization_id: uuid.UUID,
    project_id: uuid.UUID | None = None,
) -> Any:
    """Records that `need` gave rise to a Requirement (the caller has checked it
    belongs to the need's project).

    Raises:
        ValueError: If the link already exists.
    """
    link_type = get_or_create_link_type(db, organization_id, GIVES_RISE_TO_FORWARD, GIVES_RISE_TO_REVERSE)
    if get_link_between(
        db, source_type=NEED_ARTEFACT_TYPE, source_id=need.id, target_type="requirement", target_id=requirement_id,
        link_type_id=link_type.id,
    ) is not None:
        raise ValueError("This need already gave rise to that Requirement.")
    return create_link(
        db, source_type=NEED_ARTEFACT_TYPE, source_id=need.id, target_type="requirement", target_id=requirement_id,
        link_type_id=link_type.id, created_by=actor.id, project_id=project_id,
    )


def list_need_requirement_links(db: Session, need: StakeholderNeed, organization_id: uuid.UUID) -> list[Any]:
    """The "gives rise to" links from `need` to Requirements."""
    type_id = link_type_id_if_exists(db, organization_id, GIVES_RISE_TO_FORWARD)
    if type_id is None:
        return []
    return [
        link for link in get_all_links(db, NEED_ARTEFACT_TYPE, need.id)
        if link.source_id == need.id and link.target_type == "requirement" and link.link_type_id == type_id
    ]

