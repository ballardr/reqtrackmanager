"""
Module: modules.context_strategy.enums

Context & Strategy-owned vocabulary, kept here rather than in `app.models.enums` (as `app.modules.decisions.enums`).

Design decisions (**Decided by: Agent**): each artefact type owns its vocabularies even where another's has the same
shape (`GuidingPrincipleScope` and `GuidingPrincipleStatus` beside `StrategyScope` and `StrategyStatus`, as `DecisionStatus`
is separate), so a later divergence in one never reaches the other's column values.
- Pain Point: `PainPointStatus` (a branching lifecycle, not Strategy's linear chain) and `PainPointPriority`.
- Guiding Principle: `GuidingPrincipleScope`, `GuidingPrinciplePriority` and `GuidingPrincipleStatus`, the same states as
  Strategy (§8: submit, approve, withdraw; see `GuidingPrincipleStatus`).
- Open Question: `OpenQuestionPriority` and `OpenQuestionStatus`, a branching lifecycle (§9.3: `Open -> Investigating ->
  Completed`, or Abandoned) built like Pain Point's dict-of-frozensets transitions. It has no `type`
  field or version history and is project-scoped only because it resolves into a Decision (§9.5); see
  `models.OpenQuestion` and `OpenQuestionStatus`.
"""

from __future__ import annotations

import enum


class StrategyScope(str, enum.Enum):
    """Which level a `Strategy` row belongs to — exactly one of
    `Strategy.organization_id`/`project_id` is set, matching this value.
    A single table with this discriminator, rather than two separate
    tables, so a future Portfolio/Programme scope (overview §5.2's own
    explicit ask) can be added without a fundamental redesign.
    """

    ORGANIZATION = "organization"
    PROJECT = "project"


class StrategyPriority(str, enum.Enum):
    """A Strategy's relative priority — a small, fixed vocabulary (unlike
    Pain Point's project-configurable `type`), since nothing in
    this module's scope asks for priority itself to vary per
    organisation/project. No precedent for a "priority" field exists
    elsewhere in this codebase yet (checked before adding this enum), so
    this is Context & Strategy's own first use of the concept, kept
    module-local rather than promoted to `app.models.enums` on day one —
    a later module needing the identical concept can either reuse this
    or, if genuinely core, be the point at which promoting it is
    reconsidered. **Decided by: Agent.**
    """

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class StrategyTimeHorizon(str, enum.Enum):
    """How far out a Strategy's desired future state is targeted — a small,
    fixed vocabulary rather than a free-text field, for the same
    consistency-of-display reasoning `StrategyPriority` uses.
    **Decided by: Agent.**
    """

    SHORT_TERM = "short_term"
    MEDIUM_TERM = "medium_term"
    LONG_TERM = "long_term"


class StrategyStatus(str, enum.Enum):
    """Lifecycle states for a `Strategy`: `Draft -> Under review -> Active`, then `Withdrawn` (it left force) or
    `Abandoned` (it was dropped before it was approved). Approval is the move into `ACTIVE`. A Strategy sent back from
    `UNDER_REVIEW` returns to `DRAFT`; transition enforcement is in `service._ALLOWED_TRANSITIONS`.
    """

    DRAFT = "draft"
    UNDER_REVIEW = "under_review"
    ACTIVE = "active"
    WITHDRAWN = "withdrawn"
    ABANDONED = "abandoned"

    @classmethod
    def _missing_(cls, value: object) -> StrategyStatus | None:
        """Reads the values an earlier release stored or exported: `proposed` as Under review, `approved` as Active and
        `superseded` and `retired` as Withdrawn."""
        return {
            "proposed": cls.UNDER_REVIEW, "approved": cls.ACTIVE, "superseded": cls.WITHDRAWN, "retired": cls.WITHDRAWN,
        }.get(str(value))


class PainPointPriority(str, enum.Enum):
    """A Pain Point's relative priority/significance (§6.3
    "Priority / significance") — its own enum, not a reuse of
    `StrategyPriority` (see this module's own docstring for why). Same
    three-value shape as `StrategyPriority` since nothing in either
    artefact's own scope asks for a different granularity."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class PainPointSubmissionPolicy(str, enum.Enum):
    """Who may submit a Pain Point in a project: only a Pain Point Manager (the platform default) or any project
    member (§6.5's broad-creation model, which a project or organisation opts in to). Ordinary requests are raised
    as Enhancement Requests where Product Feedback is enabled. Editing and triage stay manager-tier whichever is
    chosen."""

    MEMBERS = "members"
    MANAGERS = "managers"


class PainPointStatus(str, enum.Enum):
    """Lifecycle states for a `PainPoint`: `Under review -> {Rejected | Accepted -> Completed}`; an Accepted Pain Point can
    also be Withdrawn, and one still under review can be Abandoned. `UNDER_REVIEW` has several legal next states
    (`service._PP_ALLOWED_TRANSITIONS`).

    No version-history table backs it: a `PainPoint` row is mutated in place and every transition is recorded with
    `services.audit.log_event` (**Decided by: Agent**); a full version table exists only for Strategy and
    Guiding Principle.
    """

    UNDER_REVIEW = "under_review"
    REJECTED = "rejected"
    ACCEPTED = "accepted"
    COMPLETED = "completed"
    WITHDRAWN = "withdrawn"
    ABANDONED = "abandoned"

    @classmethod
    def _missing_(cls, value: object) -> PainPointStatus | None:
        """Reads the values an earlier release stored or exported: `submitted` and `triaged` as Under review, `addressed`
        and `closed` as Completed and `duplicate` as Rejected (the original is its successor)."""
        return {
            "submitted": cls.UNDER_REVIEW, "triaged": cls.UNDER_REVIEW, "addressed": cls.COMPLETED, "closed": cls.COMPLETED,
            "duplicate": cls.REJECTED,
        }.get(str(value))


class GuidingPrincipleScope(str, enum.Enum):
    """Which level a `GuidingPrinciple` row belongs to — same org/project
    discriminator shape as `StrategyScope`, its own enum
    for the same "two independent artefact types, two owned vocabularies"
    reasoning (see this module's own docstring above)."""

    ORGANIZATION = "organization"
    PROJECT = "project"


class GuidingPrinciplePriority(str, enum.Enum):
    """A Guiding Principle's relative priority — its own enum, not a reuse
    of `StrategyPriority`/`PainPointPriority` (see this module's own
    docstring for why). Same three-value shape as its siblings since
    nothing in this artefact's own scope (§8.3) asks for a
    different granularity."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class GuidingPrincipleStatus(str, enum.Enum):
    """Lifecycle states for a `GuidingPrinciple`: `Draft -> Under review -> Active`, then `Withdrawn` or `Abandoned`
    (**Decided by: Agent**). Approval is the move into `ACTIVE`; a Principle under review can return to `DRAFT`
    (`service.send_guiding_principle_back_to_draft`). `WITHDRAWN` keeps a Decision that cites the Principle as rationale
    resolvable (§8.4). Transition enforcement is in `service._GP_ALLOWED_TRANSITIONS`.
    """

    DRAFT = "draft"
    UNDER_REVIEW = "under_review"
    ACTIVE = "active"
    WITHDRAWN = "withdrawn"
    ABANDONED = "abandoned"

    @classmethod
    def _missing_(cls, value: object) -> GuidingPrincipleStatus | None:
        """Reads the values an earlier release stored or exported: `proposed` as Under review, `approved` as Active and
        `superseded` and `retired` as Withdrawn."""
        return {
            "proposed": cls.UNDER_REVIEW, "approved": cls.ACTIVE, "superseded": cls.WITHDRAWN, "retired": cls.WITHDRAWN,
        }.get(str(value))


class OpenQuestionPriority(str, enum.Enum):
    """An Open Question's relative priority (§9.2): its own enum (see the module docstring) with the three-value shape of
    its siblings."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class OpenQuestionStatus(str, enum.Enum):
    """Lifecycle states for an `OpenQuestion` (§9.3): a branching lifecycle, as `PainPointStatus`, not the linear chain of
    Strategy and Guiding Principle: `Open -> Investigating -> Completed`, or `Abandoned` from either working state
    (a question can become moot or answered elsewhere). `OPEN` advances only to `INVESTIGATING`. There is no rework
    transition: the lifecycle is investigatory, not a review-and-approval gate. Transition enforcement is in
    `service._OQ_ALLOWED_TRANSITIONS`.
    """

    OPEN = "open"
    INVESTIGATING = "investigating"
    COMPLETED = "completed"
    ABANDONED = "abandoned"

    @classmethod
    def _missing_(cls, value: object) -> OpenQuestionStatus | None:
        """Reads the values an earlier release stored or exported: `resolved` as Completed, `ready_for_decision` as
        Investigating and `cancelled` and `withdrawn` as Abandoned."""
        return {
            "resolved": cls.COMPLETED, "ready_for_decision": cls.INVESTIGATING, "cancelled": cls.ABANDONED,
            "withdrawn": cls.ABANDONED,
        }.get(str(value))
