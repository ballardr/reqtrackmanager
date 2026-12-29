"""
Module: modules.context_strategy.schemas

Pydantic request/response models for the four artefact types, their comments
and cross-artefact links.
- Versioned types (Strategy, Guiding Principle) are built
  explicitly by the router: identity plus current version, computed `is_locked`.
- One `ContextStrategyLinkOut` serves every source type.
- `owner` is a principal: a `PrincipalRef` in, a `PrincipalOut` out.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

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
from app.modules.context_strategy.models import GuidingPrincipleVersion, PainPoint, PainPointTypeDefinition, ProjectPainPointType, StrategyVersion
from app.modules.context_strategy.service import (
    GuidingPrincipleLinkKind,
    OpenQuestionLinkKind,
    PainPointLinkKind,
    StrategyLinkKind,
)
from app.modules.context_strategy.strategy_types import clean_prefix
from app.schemas.file import FileAssetOut
from app.schemas.names import name_of
from app.schemas.principal import PrincipalOut, PrincipalRef
from app.schemas.project_scope import ProjectScopedRow
from app.schemas.type_vocabulary import (
    EffectiveTypeOut,
    OrgTypeCreate,
    OrgTypeOut,
    OrgTypeUpdate,
    ProjectTypeCreate,
    ProjectTypeOut,
    ProjectTypeOverrideUpdate,
)

# --- Strategies --------------------------------------------------------------


class StrategyCreate(BaseModel):
    """A new Strategy. The field names of the former Future State type (`desired_state`, `outcomes`, `success_measures`)
    are accepted for the matching Strategy fields. `strategy_type_id` is an entry of the owner's Strategy type list; the
    type called "Strategy" (else the first enabled type) applies when it is omitted."""

    model_config = ConfigDict(populate_by_name=True)

    title: Annotated[str, name_of(StrategyVersion.title)]
    strategy_type_id: UUID | None = None
    objective: str = ""
    current_state: str = ""
    desired_future_state: str = Field("", validation_alias=AliasChoices("desired_future_state", "desired_state"))
    rationale: str = ""
    expected_outcomes: str = Field("", validation_alias=AliasChoices("expected_outcomes", "outcomes"))
    constraints: str = ""
    measures_of_success: str = Field("", validation_alias=AliasChoices("measures_of_success", "success_measures"))
    target_date: date | None = None
    assumptions: str = ""
    priority: StrategyPriority = StrategyPriority.MEDIUM
    time_horizon: StrategyTimeHorizon = StrategyTimeHorizon.MEDIUM_TERM


class StrategyUpdate(BaseModel):
    """Full replace of every content field — rejected outright (409) by
    the router once the Strategy's own current version is locked (past
    `UNDER_REVIEW` — see `service.LOCKED_STATUSES`), mirroring Decision
    Management's identical router-layer enforcement pattern.

    A field left out of the request is left unchanged where it is optional (`objective`, `strategy_type_id`,
    `assumptions`, `priority`, `time_horizon`); `target_date` is cleared by sending `null`. The field names of the former
    Future State type are accepted for the matching Strategy fields."""

    model_config = ConfigDict(populate_by_name=True)

    title: Annotated[str, name_of(StrategyVersion.title)]
    strategy_type_id: UUID | None = None
    objective: str | None = None
    current_state: str = ""
    desired_future_state: str = Field("", validation_alias=AliasChoices("desired_future_state", "desired_state"))
    rationale: str = ""
    expected_outcomes: str = Field("", validation_alias=AliasChoices("expected_outcomes", "outcomes"))
    constraints: str = ""
    measures_of_success: str = Field("", validation_alias=AliasChoices("measures_of_success", "success_measures"))
    target_date: date | None = None
    assumptions: str | None = None
    priority: StrategyPriority | None = None
    time_horizon: StrategyTimeHorizon | None = None
    change_note: str = ""


class StrategyOut(ProjectScopedRow):
    """Always built explicitly by the router (`_strategy_to_out`) — merges
    the `Strategy` identity row with its current `StrategyVersion`'s
    content; `is_locked` is computed, not a column (see this module's own
    docstring)."""

    id: UUID
    scope: StrategyScope
    organization_id: UUID | None
    project_id: UUID | None
    unique_code: str
    creator_id: UUID

    title: str
    objective: str
    current_state: str
    desired_future_state: str
    rationale: str
    expected_outcomes: str
    constraints: str
    measures_of_success: str
    target_date: date | None
    assumptions: str
    strategy_type_id: UUID | None
    strategy_type_name: str | None
    priority: StrategyPriority
    time_horizon: StrategyTimeHorizon
    status: StrategyStatus
    version_number: int
    is_locked: bool

    created_at: datetime
    updated_at: datetime


class StrategyVersionOut(BaseModel):
    """One historical `StrategyVersion` snapshot, for the version-history
    endpoint."""

    model_config = {"from_attributes": True}

    id: UUID
    strategy_id: UUID
    version_number: int
    valid_from: datetime
    valid_to: datetime | None
    title: str
    objective: str
    current_state: str
    desired_future_state: str
    rationale: str
    expected_outcomes: str
    constraints: str
    measures_of_success: str
    target_date: date | None = None
    assumptions: str = ""
    strategy_type_name: str | None = None
    priority: StrategyPriority
    time_horizon: StrategyTimeHorizon
    status: StrategyStatus
    change_note: str
    created_by: UUID
    created_at: datetime


class StrategyTransitionRequest(BaseModel):
    """Payload for every lifecycle-transition endpoint (`propose`/`submit-
    for-review`/`send-back`/`approve`/`activate`/`supersede`/`retire`).
    `comment` is validated as mandatory specifically for `send-back`, at
    the router layer, not here — mirrors `DecisionTransitionRequest`'s
    identical optional-here, enforced-at-the-router-for-one-specific-
    action shape."""

    comment: str | None = None


# --- Comments ----------------------------------------------------------------


class StrategyCommentCreate(BaseModel):
    body: str


class StrategyCommentUpdate(BaseModel):
    body: str


class StrategyCommentOut(BaseModel):
    """Built explicitly by the router (`_comment_to_out`) — the author's
    display name isn't a column of the shared comment row itself."""

    id: UUID
    strategy_id: UUID
    author_id: UUID | None
    author_display_name: str
    body: str
    created_at: datetime
    edited_at: datetime | None = None
    attachments: list[FileAssetOut] = []
    can_delete: bool = False
    reaction_count: int = 0
    reacted_by_me: bool = False


# --- Strategy types ------------------------------------------------------------


def _clean_code_prefix(value: str | None) -> str | None:
    """A prefix in capitals; a blank one is `None` (the Strategy prefix). Raises `ValueError` (a 422) for a bad one."""
    return clean_prefix(value)


_PREFIX_HELP = "The prefix records of this type are numbered with (2 to 5 letters), or blank for the Strategy prefix."
_CODE_PREFIX = Field(default=None, description=_PREFIX_HELP)


class StrategyTypeOrgCreate(OrgTypeCreate):
    """A new organisation Strategy type: its name and optional code prefix."""

    code_prefix: str | None = _CODE_PREFIX
    _clean = field_validator("code_prefix")(_clean_code_prefix)


class StrategyTypeOrgUpdate(OrgTypeUpdate):
    """Partial change of an organisation Strategy type; a null or blank `code_prefix` clears it."""

    code_prefix: str | None = _CODE_PREFIX
    _clean = field_validator("code_prefix")(_clean_code_prefix)


class StrategyTypeOrgOut(OrgTypeOut):
    """An organisation Strategy type."""

    code_prefix: str | None = None


class StrategyTypeEffectiveOut(EffectiveTypeOut):
    """One Strategy type of a project's list; `code_prefix` is the one in effect there."""

    code_prefix: str | None = None


class StrategyTypeProjectCreate(ProjectTypeCreate):
    """A Strategy type of a project's own."""

    code_prefix: str | None = _CODE_PREFIX
    _clean = field_validator("code_prefix")(_clean_code_prefix)


class StrategyTypeProjectOverride(ProjectTypeOverrideUpdate):
    """Partial override of a Strategy type in one project; a null or blank `code_prefix` follows the organisation's."""

    code_prefix: str | None = _CODE_PREFIX
    _clean = field_validator("code_prefix")(_clean_code_prefix)


class StrategyTypeProjectOut(ProjectTypeOut):
    """A raw project Strategy type row (override or project-only)."""

    code_prefix: str | None = None


# --- Pain Points ---------------------------------------------------


# A type definition is a sentence or two; the cap keeps the picker hint readable.
PAIN_POINT_TYPE_DEFINITION_MAX = 2000


class PainPointTypeCreate(BaseModel):
    name: Annotated[str, name_of(PainPointTypeDefinition.name)]
    definition: str | None = Field(default=None, max_length=PAIN_POINT_TYPE_DEFINITION_MAX)


class PainPointTypeOut(BaseModel):
    """A plain, org-scoped `PainPointTypeDefinition` row."""

    model_config = {"from_attributes": True}

    id: UUID
    organization_id: UUID
    name: str
    sort_order: int
    is_active: bool
    definition: str | None = None


class PainPointTypeUpdate(BaseModel):
    """`definition` of `""` clears it; `None` leaves it unchanged."""

    name: Annotated[str, name_of(PainPointTypeDefinition.name)] | None = None
    is_active: bool | None = None
    definition: str | None = Field(default=None, max_length=PAIN_POINT_TYPE_DEFINITION_MAX)


class EffectivePainPointTypeOut(BaseModel):
    """One row of a project's merged effective Pain Point type list —
    Pydantic sibling of `service.EffectivePainPointType` (see that
    dataclass's own docstring for what `id`/`source` mean). `from_attributes`
    is enabled since the router returns `service.EffectivePainPointType`
    dataclass instances directly (not already this schema type), mirroring
    `StrategyVersionOut`'s identical need for it when returning ORM rows
    verbatim."""

    model_config = {"from_attributes": True}

    id: UUID
    name: str
    display_order: int
    is_enabled: bool
    source: str
    definition: str | None = None


class ProjectPainPointTypeCreate(BaseModel):
    """Payload for creating a fully project-local Pain Point type (§6.2)."""

    name: Annotated[str, name_of(ProjectPainPointType.name_override)]
    display_order: int | None = None
    definition: str | None = Field(default=None, max_length=PAIN_POINT_TYPE_DEFINITION_MAX)


class ProjectPainPointTypeOverrideUpdate(BaseModel):
    """Payload for `PUT .../pain-point-types/{type_ref_id}` — applies a
    partial override to either an org-backed type (creating the override
    row the first time, if none exists yet) or a project-local type's own
    fields. Only non-`None` fields are changed."""

    name: Annotated[str, name_of(ProjectPainPointType.name_override)] | None = None
    display_order: int | None = None
    is_enabled: bool | None = None
    definition: str | None = Field(
        default=None, max_length=PAIN_POINT_TYPE_DEFINITION_MAX,
        description='`""` clears the project override of an organisation type (the organisation\'s text shows again).',
    )


class ProjectPainPointTypeOut(BaseModel):
    """A raw `ProjectPainPointType` row (override or project-local)."""

    model_config = {"from_attributes": True}

    id: UUID
    project_id: UUID
    org_type_id: UUID | None
    name_override: str | None
    display_order_override: int | None
    is_enabled: bool
    definition_override: str | None = None


class PainPointScoreEntryIn(BaseModel):
    """One requested score row. `target_id` null = the General row (every criterion, the default for the
    per-persona ones); a persona row holds per-persona criteria only. `levels` maps a scoring axis key to its
    level id; a null level, or a missing axis, is not scored. Unknown fields are refused, so a client still sending
    the earlier `severity_level_id` fields is told so rather than having its scores silently dropped."""

    model_config = {"extra": "forbid"}

    target_id: UUID | None = None
    levels: dict[str, UUID | None] = Field(default_factory=dict, max_length=64)


class PainPointCreate(BaseModel):
    """`pain_point_type_id` is an `EffectivePainPointTypeOut.id` (see that
    schema's own docstring for what it may resolve to)."""

    pain_point_type_id: UUID
    title: Annotated[str, name_of(PainPoint.title)]
    description: str = ""
    source: str = ""
    impact: str = ""
    evidence: str = ""
    priority: PainPointPriority = PainPointPriority.MEDIUM
    date_identified: date | None = None
    is_intentional: bool = False
    # Severity / frequency / confidence at creation, the same rows `PainPointScoresUpdate` takes.
    # Scoring is a triage-tier action, so a non-empty list needs the manager role even though
    # creating a Pain Point does not.
    scores: list[PainPointScoreEntryIn] = Field(default_factory=list, max_length=500)


class PainPointUpdate(BaseModel):
    """Full content update — rejected outright (409) by the router once
    the Pain Point is in a `service.PAIN_POINT_LOCKED_STATUSES` terminal
    state. Manager-only (`_shared.require_pain_point_manage_role`), unlike
    Strategy's creator-may-not-edit-but-may-propose split — Pain Point's
    broad-creation model (§6.5) grants create/comment/evidence, not a
    standing edit right over submitted content; see `project_router.py`'s
    own docstring."""

    pain_point_type_id: UUID
    title: Annotated[str, name_of(PainPoint.title)]
    description: str = ""
    source: str = ""
    impact: str = ""
    evidence: str = ""
    priority: PainPointPriority
    owner: PrincipalRef | None = None
    date_identified: date | None = None
    is_intentional: bool | None = None  # None = leave unchanged


class PainPointOut(ProjectScopedRow):
    id: UUID
    project_id: UUID
    unique_code: str
    pain_point_type_id: UUID
    pain_point_type_name: str
    creator_id: UUID

    title: str
    description: str
    source: str
    impact: str
    evidence: str
    priority: PainPointPriority
    status: PainPointStatus
    owner: PrincipalOut | None
    date_identified: date
    is_intentional: bool
    is_locked: bool

    created_at: datetime
    updated_at: datetime


class PainPointTransitionRequest(BaseModel):
    """Payload for every lifecycle-transition endpoint (`triage`/`reject`/
    `mark-duplicate`/`accept`/`address`/`close`). `comment` is validated as
    mandatory specifically for `reject`/`mark-duplicate`, at the router
    layer, not here — mirrors `StrategyTransitionRequest`'s identical
    optional-here, enforced-at-the-router shape."""

    comment: str | None = None


class PainPointCommentCreate(BaseModel):
    body: str


class PainPointCommentUpdate(BaseModel):
    body: str


class PainPointCommentOut(BaseModel):
    """Built explicitly by the router — exact mirror of `StrategyCommentOut`."""

    id: UUID
    pain_point_id: UUID
    author_id: UUID | None
    author_display_name: str
    body: str
    created_at: datetime
    edited_at: datetime | None = None
    attachments: list[FileAssetOut] = []
    can_delete: bool = False
    reaction_count: int = 0
    reacted_by_me: bool = False


# --- Pain point scoring -------------------------------------------


class PainPointScoresUpdate(BaseModel):
    """Replaces a Pain Point's whole score set (empty list clears it). The
    cap is far above any real persona count; it just bounds the request."""

    scores: list[PainPointScoreEntryIn] = Field(max_length=500)


class ScoreOut(BaseModel):
    """A computed score: raw product, normalised 0–1 value and rating band."""

    raw: float
    normalised: float
    band_label: str | None = None
    band_tone: str | None = None


class PainPointScoreEntryOut(BaseModel):
    """One resolved score row. `status` is `general`/`active`/`inactive`/
    `unavailable` (see `pain_point_scores.TargetStatus`); `label` and
    `weight` come from the target (null for General/unavailable). `levels` is what the row itself holds and
    `effective_levels` what it scores with (a persona row's own per-persona criteria over General's)."""

    target_id: UUID | None
    target_type: str | None
    label: str | None
    weight: float | None
    status: str
    levels: dict[str, UUID]
    effective_levels: dict[str, UUID]
    score: ScoreOut | None
    is_blocker: bool


class PainPointScoringSummaryOut(BaseModel):
    """A Pain Point's roll-up under the requested model and method."""

    pain_point_id: UUID
    scope: str  # none, general or per_persona
    score: ScoreOut | None
    counted: int
    is_blocker: bool
    blocker_labels: list[str]
    personas_degraded: bool
    entries: list[PainPointScoreEntryOut]


class ScoringTargetOut(BaseModel):
    """A persona the project can score against."""

    id: UUID
    label: str
    weight: float | None
    is_active: bool


class PainPointScoringTargetsOut(BaseModel):
    """`GET .../pain-point-scoring-targets`: what a create form needs to offer scoring before a
    Pain Point exists. `can_score` is false for a member who may create but not score, so the form
    leaves the section out rather than showing a control that would be refused."""

    can_score: bool
    available_targets: list[ScoringTargetOut]


class PainPointScoringListOut(BaseModel):
    """`GET .../pain-point-scores`: every (non-archived) Pain Point's roll-up
    under one model and method."""

    # `model_key`/`model_source` are scoring-domain names, not Pydantic internals.
    model_config = {"protected_namespaces": ()}

    model_key: str
    model_source: str
    rollup: str
    items: list[PainPointScoringSummaryOut]


class PainPointScoresOut(PainPointScoringSummaryOut):
    """One Pain Point's roll-up plus what the score grid needs: the
    model/method used and the personas available to score against
    (empty if the Stakeholders module's personas are off — then only the General
    scores are possible)."""

    model_config = {"protected_namespaces": ()}

    model_key: str
    model_source: str
    rollup: str
    available_targets: list[ScoringTargetOut]


# --- Guiding Principles --------------------------------------------


class GuidingPrincipleCreate(BaseModel):
    name: Annotated[str, name_of(GuidingPrincipleVersion.name)]
    principle_statement: str
    rationale: str = ""
    priority: GuidingPrinciplePriority = GuidingPrinciplePriority.MEDIUM
    owner: PrincipalRef | None = None


class GuidingPrincipleUpdate(BaseModel):
    """Full replace of every content field — rejected outright (409) by the
    router once the Guiding Principle's own current version is locked (past
    `PROPOSED` — see `service.GUIDING_PRINCIPLE_LOCKED_STATUSES`), exact
    mirror of `StrategyUpdate`."""

    name: Annotated[str, name_of(GuidingPrincipleVersion.name)]
    principle_statement: str
    rationale: str = ""
    priority: GuidingPrinciplePriority
    owner: PrincipalRef | None = None
    change_note: str = ""


class GuidingPrincipleOut(ProjectScopedRow):
    """Always built explicitly by the router (`guiding_principle_to_out`) —
    exact mirror of `StrategyOut`."""

    id: UUID
    scope: GuidingPrincipleScope
    organization_id: UUID | None
    project_id: UUID | None
    unique_code: str
    creator_id: UUID

    name: str
    principle_statement: str
    rationale: str
    priority: GuidingPrinciplePriority
    status: GuidingPrincipleStatus
    owner: PrincipalOut | None
    version_number: int
    is_locked: bool

    created_at: datetime
    updated_at: datetime


class GuidingPrincipleVersionOut(BaseModel):
    """One historical `GuidingPrincipleVersion` snapshot — like
    `StrategyVersionOut`, but built by the router
    (`_shared.guiding_principle_version_out`) so the owner is resolved."""

    id: UUID
    guiding_principle_id: UUID
    version_number: int
    valid_from: datetime
    valid_to: datetime | None
    name: str
    principle_statement: str
    rationale: str
    priority: GuidingPrinciplePriority
    status: GuidingPrincipleStatus
    owner: PrincipalOut | None
    change_note: str
    created_by: UUID
    created_at: datetime


class GuidingPrincipleTransitionRequest(BaseModel):
    """Payload for every Guiding Principle lifecycle-transition endpoint
    (`propose`/`send-back`/`approve`/`activate`/`supersede`/`retire`) —
    exact mirror of `StrategyTransitionRequest`."""

    comment: str | None = None


class GuidingPrincipleCommentCreate(BaseModel):
    body: str


class GuidingPrincipleCommentUpdate(BaseModel):
    body: str


class GuidingPrincipleCommentOut(BaseModel):
    """Built explicitly by the router — exact mirror of `StrategyCommentOut`."""

    id: UUID
    guiding_principle_id: UUID
    author_id: UUID | None
    author_display_name: str
    body: str
    created_at: datetime
    edited_at: datetime | None = None
    attachments: list[FileAssetOut] = []
    can_delete: bool = False
    reaction_count: int = 0
    reacted_by_me: bool = False


# --- Open Questions -------------------------------------------------


class OpenQuestionCreate(BaseModel):
    question: str
    context: str = ""
    evidence: str = ""
    priority: OpenQuestionPriority = OpenQuestionPriority.MEDIUM
    due_date: date | None = None


class OpenQuestionUpdate(BaseModel):
    """Full content update — rejected outright (409) by the router once the
    Open Question is in a `service.OPEN_QUESTION_LOCKED_STATUSES` terminal
    state. Manager-only (`_shared.require_open_question_manage_role`),
    exact mirror of `PainPointUpdate`'s creator-may-not-edit posture — the
    broad-creation model (§9.4) grants create/comment/evidence, not a
    standing edit right over a submitted question."""

    question: str
    context: str = ""
    evidence: str = ""
    priority: OpenQuestionPriority
    owner: PrincipalRef | None = None
    due_date: date | None = None


class OpenQuestionOut(ProjectScopedRow):
    id: UUID
    project_id: UUID
    unique_code: str
    creator_id: UUID

    question: str
    context: str
    evidence: str
    priority: OpenQuestionPriority
    status: OpenQuestionStatus
    owner: PrincipalOut | None
    due_date: date | None
    is_locked: bool

    created_at: datetime
    updated_at: datetime


class OpenQuestionTransitionRequest(BaseModel):
    """Payload for every lifecycle-transition endpoint (`investigate`/
    `mark-ready-for-decision`/`withdraw`/`resolve`). `comment` is validated
    as mandatory specifically for `withdraw`, at the router layer, not here
    — mirrors `PainPointTransitionRequest`'s identical optional-here,
    enforced-at-the-router shape."""

    comment: str | None = None


class OpenQuestionCommentCreate(BaseModel):
    body: str


class OpenQuestionCommentUpdate(BaseModel):
    body: str


class OpenQuestionCommentOut(BaseModel):
    """Built explicitly by the router — exact mirror of `StrategyCommentOut`."""

    id: UUID
    open_question_id: UUID
    author_id: UUID | None
    author_display_name: str
    body: str
    created_at: datetime
    edited_at: datetime | None = None
    attachments: list[FileAssetOut] = []
    can_delete: bool = False
    reaction_count: int = 0
    reacted_by_me: bool = False


# --- cross-artefact relationships -----------------------------------


class ContextStrategyLinkOut(BaseModel):
    """A relationship touching one specific source artefact, from that
    artefact's own viewpoint — shared by every source artefact type's `GET
    .../relationships` and `POST .../relationships` endpoints (`router.py`/
    `project_router.py`). Mirrors `modules.decisions.schemas.DecisionLinkOut`'s
    shape and "built explicitly per request, from the viewpoint artefact"
    reasoning exactly, generalised to five possible source types instead of
    one.

    `other_display_code`/`other_display_name` are resolved best-effort: `None`
    for an `other_type` this module doesn't know how to resolve (in
    practice, only ever `"decision"` today — a Decision-target relationship
    is reserved, not yet created by any endpoint, but a future link of that
    shape reaching this schema, e.g. once a Decision-resolution workflow starts
    writing rows this module can also read via `GET .../relationships`,
    still renders without erroring)."""

    id: UUID
    source_type: str
    source_id: UUID
    target_type: str
    target_id: UUID
    link_type_id: UUID | None
    direction: str
    display_name: str
    other_type: str
    other_id: UUID
    other_display_code: str | None
    other_display_name: str | None
    created_by: UUID
    created_at: datetime


class StrategyLinkCreate(BaseModel):
    kind: StrategyLinkKind
    target_id: UUID


class PainPointLinkCreate(BaseModel):
    kind: PainPointLinkKind
    target_id: UUID


class GuidingPrincipleLinkCreate(BaseModel):
    kind: GuidingPrincipleLinkKind
    target_id: UUID


class OpenQuestionLinkCreate(BaseModel):
    kind: OpenQuestionLinkKind
    target_id: UUID


class StrategySupersessionCreate(BaseModel):
    old_strategy_id: UUID
    comment: str | None = None


class GuidingPrincipleSupersessionCreate(BaseModel):
    old_guiding_principle_id: UUID
    comment: str | None = None
    attachments: list[FileAssetOut] = []


# --- Pain point submission policy ----------------------------------------------------------------------------------


class PainPointSubmissionSettingsOut(BaseModel):
    """A project's Pain point submission setting, resolved."""

    submission_policy: PainPointSubmissionPolicy = Field(description="The policy that applies to the project.")
    source: Literal["project", "ancestor", "organization", "default"] = Field(
        description="Where the policy comes from: the project's own setting, a parent project's, the organisation default or the platform default.",
    )
    own_policy: PainPointSubmissionPolicy | None = Field(
        description="The project's own setting; null when it inherits.",
    )
    organization_default: PainPointSubmissionPolicy | None = Field(
        description="The organisation's default; null when it has not set one.",
    )
    can_submit: bool = Field(description="Whether the caller may submit a Pain Point under the policy.")
    restriction_message: str | None = Field(
        description="Why the caller cannot submit and where to raise the request instead; null when they can.",
    )


class PainPointSubmissionSettingsUpdate(BaseModel):
    """Sets (or, with null, clears) a project's own policy."""

    submission_policy: PainPointSubmissionPolicy | None = Field(
        description="The policy to set; null removes the project's own setting so it inherits.",
    )


class OrgPainPointSubmissionSettingsOut(BaseModel):
    """An organisation's default Pain point submission policy."""

    submission_policy: PainPointSubmissionPolicy | None = Field(
        description="The organisation's default; null when it has not set one (the platform default, Pain Point Managers only, applies).",
    )
