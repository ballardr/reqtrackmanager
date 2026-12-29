"""
Module: modules.traceability.status

A record's traceability status: every rule that applies to it, whether it meets each requirement of each rule, and where
an unmet Blocking rule refuses something. The records' standing is computed from the rules and links each time; nothing is
stored.

Responsibilities:
- Evaluate a project's active rules for the records of one type (`record_statuses`).
- Say where a rule is enforced in a project, or why it is not (`Enforcement`, `enforcement_for`).

Design decisions:
- Traceability computes and never blocks. A Blocking rule refuses a baseline or an approval only through the baseline
  policy that enables the module's check (`baseline_checks`), and anywhere it does not, it says so with the reason rather
  than reading as enforced. A rule that refuses a change of status (`refuse_move`) does so on its own setting, with no
  baseline policy.
- A rule a record does not meet and an approved exception covers is `excepted`, never `met`, so a waiver reads apart from
  real coverage (`exception_cover`).
- A record is `incomplete` when any applying rule is unmet, else `inherited` when any is met only through carried-over
  links, else `excepted` when any is covered only by an exception, else `complete`; with no applying rule it is
  `not_applicable`. The highest level among the rules that are neither met nor excepted lets a view highlight a warning or
  required rule apart from an informational one.
- A rule that cannot be evaluated is reported by name and counts neither way.
- A status shown to a person and a check may differ across projects: a check counts every live link, while a screen
  counts what `cross_project.view_for` allows the viewer.
- The statements grow with the rules and their leaves, never with the records (`rule_evaluation`).

Dependencies: `rules`, `rule_evaluation`, `exception_cover`, `cross_project`, `services.baseline` (which checks run),
`services.approval_separation` (which types have an approval), `services.record_summaries`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules import registry
from app.modules.traceability import cross_project, exception_cover, rule_evaluation, rules
from app.modules.traceability._shared import BASELINE_POLICIES, TRACEABILITY_MODULE_KEY
from app.modules.traceability.enums import (
    EnforcementPoint,
    NotEnforcedReason,
    RecordTraceabilityStatus,
    RuleLevel,
    TraceabilityState,
)
from app.modules.traceability.models import GovernanceTraceabilityRule
from app.services import approval_separation, record_summaries
from app.services import baseline as core_baseline

RULES_CHECK_KEY = "traceability_rules"
#: The check's key as a baseline policy stores it.
RULES_CHECK = f"{TRACEABILITY_MODULE_KEY}:{RULES_CHECK_KEY}"

_LEVEL_ORDER = (RuleLevel.INFORMATIONAL, RuleLevel.WARNING, RuleLevel.REQUIRED)


@dataclass(frozen=True)
class Enforcement:
    """Where an unmet Blocking rule refuses something in a project.

    Attributes:
        points: The baselines and approvals that run the traceability check and can hold the rule's record type.
        moves: A forward change of status is refused too.
        reason: Why it refuses nothing, `None` when `points` is not empty or `moves` is true.
    """

    points: tuple[EnforcementPoint, ...] = ()
    reason: NotEnforcedReason | None = None
    moves: bool = False


@dataclass(frozen=True)
class RuleStatus:
    """One rule that applies to a record.

    Attributes:
        entry: The rule in effect, with its source.
        state: Whether the record meets it.
        leaves: One result per requirement of the rule, in tree order; an excepted rule keeps the results it has.
        exception: The exception covering the rule, set only when `state` is `excepted`.
    """

    entry: rules.EffectiveRule
    state: TraceabilityState
    leaves: tuple[rule_evaluation.LeafResult, ...]
    exception: exception_cover.Cover | None = None

    @property
    def level(self) -> RuleLevel:
        """The rule's enforcement level."""
        return RuleLevel(self.entry.rule.level)


@dataclass(frozen=True)
class RecordStatus:
    """One record's standing against every rule that applies to it.

    Attributes:
        record_id: The record.
        rules: The rules that apply, in the order the project holds them.
        summary: The record's code and title, as its type summarises it.
    """

    record_id: uuid.UUID
    rules: tuple[RuleStatus, ...] = ()
    summary: registry.ArtefactSummary | None = None

    @property
    def status(self) -> RecordTraceabilityStatus:
        """The record's overall standing."""
        if not self.rules:
            return RecordTraceabilityStatus.NOT_APPLICABLE
        states = {r.state for r in self.rules}
        if TraceabilityState.UNMET in states:
            return RecordTraceabilityStatus.INCOMPLETE
        if TraceabilityState.INHERITED in states:
            return RecordTraceabilityStatus.INHERITED
        if TraceabilityState.EXCEPTED in states:
            return RecordTraceabilityStatus.EXCEPTED
        return RecordTraceabilityStatus.COMPLETE

    @property
    def highest_level(self) -> RuleLevel | None:
        """The highest level among the rules the record neither meets nor is excepted from, `None` when there is none."""
        levels = [r.level for r in self.rules if r.state not in (TraceabilityState.MET, TraceabilityState.EXCEPTED)]
        return max(levels, key=_LEVEL_ORDER.index) if levels else None


def rule_runs_at(rule: GovernanceTraceabilityRule, points: Collection[EnforcementPoint]) -> bool:
    """Whether a rule is enforced at one of `points`: a rule that names no points runs at every one."""
    return rule.enforce_at is None or any(point.value in rule.enforce_at for point in points)


def refuses_move(entry: rules.EffectiveRule, target_state: str | None = None) -> bool:
    """Whether a rule in effect refuses a forward change of status: active, Blocking and with the option on.

    Args:
        entry: The rule in effect.
        target_state: The state being entered; `None` asks about any forward move.
    """
    rule = entry.rule
    if not (entry.active and rule.refuse_move and rule.level == RuleLevel.REQUIRED.value):
        return False
    return target_state is None or rule.refuse_move_states is None or target_state in rule.refuse_move_states


def points_of(kind: core_baseline.BaselineKindName, *, automated: bool = False) -> frozenset[EnforcementPoint]:
    """The enforcement points a baseline or approval of `kind` stands for. A stage baseline taken by the review deadline is
    both a stage baseline and an automated approval; a move along a state path is no point (`refuses_move` decides it)."""
    if kind == "approval":
        return frozenset({EnforcementPoint.MANUAL_APPROVAL})
    if kind == "manual":
        return frozenset({EnforcementPoint.MANUAL_BASELINE})
    if kind == "stage":
        return frozenset({EnforcementPoint.STAGE_BASELINE, *([EnforcementPoint.AUTOMATED_APPROVAL] if automated else [])})
    return frozenset()


@dataclass(frozen=True)
class TypeStatus:
    """The statuses of the records of one type.

    Attributes:
        records: `{record id: status}` for each live record asked about that the project holds.
        unevaluated: The names of rules for the type that could not be evaluated.
        links_left_out: A link was not counted because the viewer may not open the record it leads to.
    """

    records: dict[uuid.UUID, RecordStatus]
    unevaluated: tuple[str, ...] = ()
    links_left_out: bool = False


def _kept_evaluations(
    project_id: uuid.UUID, ids: Sequence[uuid.UUID], viewer_id: uuid.UUID | None,
    assume_approved: Mapping[str, Collection[uuid.UUID]] | None, assume_status: str | None,
) -> dict[uuid.UUID, rule_evaluation.RuleEvaluation]:
    """`{rule id: evaluation}` of these records under these assumptions, shared by the rest of a `memoize_module_state()`
    block (governance health asks the same rules once per kind of baseline and approval); a fresh dictionary outside one."""
    memo = registry.module_state_memo()
    if memo is None:
        return {}
    assumed = None if assume_approved is None else frozenset((t, frozenset(i)) for t, i in assume_approved.items())
    return memo.setdefault(("rule_evaluations", project_id, frozenset(ids), viewer_id, assumed, assume_status), {})


def record_statuses(
    db: Session, project: Project, artefact_type: str, record_ids: Collection[uuid.UUID] | None = None, *,
    viewer_id: uuid.UUID | None, levels: Collection[RuleLevel] | None = None,
    at: Collection[EnforcementPoint] | None = None, assume_approved: Mapping[str, Collection[uuid.UUID]] | None = None,
    only: Callable[[rules.EffectiveRule], bool] | None = None, assume_status: str | None = None,
) -> TypeStatus:
    """The traceability status of a project's records of one type.

    Args:
        db: Active session (read only).
        project: The project.
        artefact_type: The record type.
        record_ids: The records to report, `None` for every live record of the type. An id the project does not hold, or
            an archived record, is absent from the result.
        viewer_id: The person the result is shown to, or `None` for a check; it decides which links into parent and child
            projects are counted (`cross_project.view_for`).
        levels: Evaluate only rules of these levels; `None` for all.
        at: Evaluate only the rules enforced at one of these points (`rule_runs_at`); `None` for every rule.
        assume_approved: Records, by type, that count as approved wherever a rule asks about the approval of the record at
            the other end of a link: the set an approval or a baseline is approving.
        only: Evaluate only the rules this accepts; `None` for every rule.
        assume_status: The state the records count as holding where a rule asks for their status (the state a move takes
            them to); `None` for the state they hold.

    Returns:
        A status per record, and the names of the type's rules that could not be evaluated.

    The caller applies the type's `view` permission before showing the result.
    """
    summaries = (
        record_summaries.list_summaries(db, project.id, artefact_type) if record_ids is None
        else list(record_summaries.read_summaries(db, project.id, artefact_type, sorted(record_ids)).values())
    )
    live = {s.id: s for s in registry.without_dropped(artefact_type, summaries)}
    ids = sorted(live)
    found: dict[uuid.UUID, list[RuleStatus]] = {i: [] for i in ids}
    unevaluated: list[str] = []
    links_left_out = False
    if ids:
        applying = {
            entry.rule.id: entry for entry in rules.effective_rules(db, project)
            if entry.active and entry.rule.source_type == artefact_type
            and (levels is None or RuleLevel(entry.rule.level) in levels)
            and (at is None or rule_runs_at(entry.rule, at))
            and (only is None or only(entry))
        }
        covers = exception_cover.covers_for(db, project.id, artefact_type, ids, applying)
        view = cross_project.view_for(db, project, viewer_id) if applying else None
        ends = rule_evaluation.OtherEnds(db, assume_approved)
        kept = _kept_evaluations(project.id, ids, viewer_id, assume_approved, assume_status)
        for rule_id, entry in applying.items():
            result = kept.get(rule_id)
            if result is None:
                result = kept[rule_id] = rules.evaluate(
                    db, project, entry.rule, view=view, record_ids=ids, assume_approved=assume_approved,
                    assume_status=assume_status, ends=ends,
                )
            links_left_out = links_left_out or result.links_left_out
            if result.problems:
                unevaluated.append(entry.rule.name)
                continue
            for record in result.in_scope:
                cover = None if record.state == TraceabilityState.MET else covers.get((record.record_id, rule_id))
                state = record.state if cover is None else TraceabilityState.EXCEPTED
                found[record.record_id].append(RuleStatus(entry, state, record.leaves, cover))
    return TypeStatus({i: RecordStatus(i, tuple(v), live[i]) for i, v in found.items()}, tuple(unevaluated), links_left_out)


@dataclass(frozen=True)
class EnforcementContext:
    """What decides enforcement for every rule of one project, read once.

    Attributes:
        baseline_policies_on: The baseline policies part is in effect.
        running: The baselines and approvals whose enabled checks include the traceability check.
        baseline_types: The record types a baseline of the project holds.
        approval_types: The record types with an approval.
        cross_project_on: The cross-project traceability part is in effect.
    """

    baseline_policies_on: bool
    running: frozenset[EnforcementPoint]
    baseline_types: frozenset[str]
    approval_types: frozenset[str]
    cross_project_on: bool

    def for_rule(self, entry: rules.EffectiveRule) -> Enforcement | None:
        """Where the rule is enforced; `None` for a rule below the Blocking level, which refuses nothing anywhere."""
        if RuleLevel(entry.rule.level) != RuleLevel.REQUIRED:
            return None
        if not entry.active:
            return Enforcement(reason=NotEnforcedReason.RULE_NOT_ACTIVE)
        if not self.cross_project_on and rules.needs_cross_project(entry.rule):
            return Enforcement(reason=NotEnforcedReason.CROSS_PROJECT_OFF)
        moves = refuses_move(entry)
        points, reason = self._baseline_points(entry)
        return Enforcement(points, None if moves else reason, moves)

    def _baseline_points(self, entry: rules.EffectiveRule) -> tuple[tuple[EnforcementPoint, ...], NotEnforcedReason | None]:
        """The baselines and approvals that judge an active Blocking rule, or why none does."""
        if not self.baseline_policies_on:
            return (), NotEnforcedReason.BASELINE_POLICIES_OFF
        if not self.running:
            return (), NotEnforcedReason.CHECK_NOT_ENABLED
        source = entry.rule.source_type
        points = tuple(
            point for point in EnforcementPoint
            if point in self.running
            and source in (self.approval_types if point == EnforcementPoint.MANUAL_APPROVAL else self.baseline_types)
        )
        if not points:
            return (), NotEnforcedReason.TYPE_NOT_COVERED
        chosen = tuple(point for point in points if rule_runs_at(entry.rule, (point,)))
        return (chosen, None) if chosen else ((), NotEnforcedReason.RULE_POINTS_NOT_RUNNING)


def enforcement_for(db: Session, project: Project) -> EnforcementContext:
    """Reads what decides where the project's Blocking rules are enforced.

    Args:
        db: Active session (read only).
        project: The project.
    """
    runs: tuple[tuple[EnforcementPoint, core_baseline.BaselineKindName, bool], ...] = (
        (EnforcementPoint.STAGE_BASELINE, "stage", False),
        (EnforcementPoint.MANUAL_BASELINE, "manual", False),
        (EnforcementPoint.MANUAL_APPROVAL, "approval", False),
        (EnforcementPoint.AUTOMATED_APPROVAL, "stage", True),
    )
    running = frozenset(
        point for point, kind, automated in runs
        if any(key == RULES_CHECK for key, _ in core_baseline.active_checks(db, project, kind, automated=automated))
    )
    return EnforcementContext(
        baseline_policies_on=registry.is_module_subcomponent_enabled(db, project.id, TRACEABILITY_MODULE_KEY, BASELINE_POLICIES),
        running=running,
        baseline_types=frozenset({core_baseline.REQUIREMENT_ITEM_TYPE, *core_baseline.enabled_snapshot_providers(db, project)}),
        approval_types=frozenset(approval_separation.approval_gates()),
        cross_project_on=cross_project.part_in_effect(db, project.id),
    )
