"""
Module: services.baseline

Implements stage-approval baselining (C-G-10) and the resulting
direct-edit lock on requirements (C-G-12): entering a locked phase approves
the project's requirements (with component phases on, a component's own locked
phase approves only that component's requirements for the stage), and an
approved requirement may only be modified through an approved change request.

A baseline also holds the records of every module that registered a
`BaselineSnapshotProvider` (a JSON copy per record, so it outlives the record), and a manual baseline can be taken
at any time without a stage and without approving or locking anything. Design decisions: requirements keep their
version rows; a module's records are captured only through its provider and only where the module is on for the
project; a manual baseline captures only the types the person may snapshot.

Before anything is approved or captured, the checks the project's baseline policy enables run over the records the
baseline would hold (`check_baseline`), read as ids only (`BaselineSnapshotProvider.ids`): content is built only when a
baseline is stored, and then only for the records the checks covered. One failing check refuses the whole baseline with every failure listed
(`BaselineRefused`); nothing is approved, locked or stored. The checks are the `BaselineCheckProvider`s modules register,
chosen by the `GovernanceSeam.BASELINE` policy; with none enabled no check runs. The same checks can run when a person
approves one record (`check_record_approval`), when a record moves forward on its state path (`check_record_move`) and,
beside the stage checks, when the review deadline approves a stage.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import BaselineKind, RequirementStatus
from app.models.project import Project, ProjectComponent, ProjectStage
from app.models.requirement import Baseline, BaselineItem, Requirement, RequirementVersion
from app.models.user import User
from app.modules.registry import (
    BaselineSnapshotContext,
    BaselineSnapshotProvider,
    get_baseline_snapshot_providers,
    is_module_enabled_for_project,
    memoize_module_state,
)
from app.modules.seams import BaselineCheckContext, BaselineCheckProvider, BaselinePolicy, BlockingRecord, GovernanceSeam
from app.services import approval_separation, configuration_requirements, governance_seams
from app.services.component_stages import tracked_component_ids
from app.services.lifecycles import moves_checked
from app.services.rbac import can_manage_project_settings, get_effective_permissions, permission_satisfied
from app.services.refusal_detail import PROJECT_ARTEFACT_TYPE, refusal_body
from app.services.requirement_state import live_requirement
from app.services.requirements import apply_new_version, check_status_move, get_current_version_for_update

REQUIREMENT_ITEM_TYPE = "requirement"

BaselineKindName = Literal["stage", "manual", "approval", "move"]

#: The first part of the check key of a failure that comes from a project configuration requirement
#: (`services.configuration_requirements`) rather than a baseline check.
CONFIGURATION_CHECK_PREFIX = "configuration"


@dataclass(frozen=True)
class BaselineFailure:
    """One reason a baseline is refused, with the check that found it.

    Attributes:
        check_key: The namespaced check key (`<module key>:<check key>`).
        check_name: The check's display name.
        artefact_type: The failing record's registered type.
        artefact_id: The failing record's id.
        code: The record's own code, empty when it has none.
        message: Formal sentence naming what is missing.
        blockers: The records that stand in the way (`BaselineCheckFailure.blockers`).
    """

    check_key: str
    check_name: str
    artefact_type: str
    artefact_id: UUID
    code: str
    message: str
    blockers: tuple[BlockingRecord, ...] = ()


class BaselineRefused(Exception):
    """A check of the project's baseline policy failed, so nothing was approved or stored.

    Attributes:
        failures: Every failure of every enabled check, ordered by check, type and code.
        kind: What was refused: a `stage` or `manual` baseline, one person's `approval` or a record's `move`.
    """

    def __init__(self, failures: Sequence[BaselineFailure], *, kind: BaselineKindName = "stage") -> None:
        super().__init__(
            approval_refusal_message(failures, subject="status change" if kind == "move" else "approval")
            if kind in ("approval", "move") else refusal_message(failures)
        )
        self.failures = list(failures)
        self.kind = kind


def refusal_message(failures: Sequence[BaselineFailure]) -> str:
    """The sentence that opens a refusal: how many records fail how many checks, and how many configuration requirements
    of the project are not met."""
    record_failures = [f for f in failures if f.check_key.split(":", 1)[0] != CONFIGURATION_CHECK_PREFIX]
    requirements = len({f.check_key for f in failures} - {f.check_key for f in record_failures})
    records = len({(f.artefact_type, f.artefact_id) for f in record_failures})
    checks = len({f.check_key for f in record_failures})
    reasons = []
    if record_failures:
        reasons.append(
            f"{records} record{'s' if records != 1 else ''} failed {checks} baseline check{'s' if checks != 1 else ''}"
        )
    if requirements:
        reasons.append(f"{requirements} configuration requirement{'s' if requirements != 1 else ''} not met")
    return f"The baseline was refused: {' and '.join(reasons)}. Nothing was approved or stored."


#: The failures named in an approval refusal's opening sentence; the response lists every one.
_NAMED_IN_APPROVAL_REFUSAL = 3


def approval_refusal_message(failures: Sequence[BaselineFailure], *, subject: str = "approval") -> str:
    """The refusal of one record's approval or status change: the first failures spelled out, since a dialog shows only this."""
    named = " ".join(f.message for f in failures[:_NAMED_IN_APPROVAL_REFUSAL])
    rest = len(failures) - _NAMED_IN_APPROVAL_REFUSAL
    more = f" {rest} further failure{'s' if rest != 1 else ''} not shown." if rest > 0 else ""
    return f"The {subject} was refused. {named}{more}"


def refusal_detail(refused: BaselineRefused, db: Session, project: Project) -> dict[str, object]:
    """The structured body of the 409 response to a refused baseline, approval or move: the opening sentence and every
    failure, with the records that block each one that the acting person may open (`services.refusal_detail`).

    Args:
        db: Active session (read only).
        project: The project the refusal belongs to.
    """
    if refused.kind == "approval":
        return refusal_body(db, project, kind="approval", headline="The approval was refused.", message=str(refused), failures=refused.failures)
    if refused.kind == "move":
        return refusal_body(db, project, kind="move", headline="The status change was refused.", message=str(refused), failures=refused.failures)
    return refusal_body(db, project, kind="baseline", headline=str(refused), message=str(refused), failures=refused.failures)


def configuration_failures(db: Session, project: Project) -> list[BaselineFailure]:
    """The failures of the project's configuration requirements at the `required` level, which refuse a stage or manual
    baseline. A failure that is a fact about the project names the project as its record.

    Args:
        db: An active database session (read only).
        project: The project being baselined.

    Returns:
        One failure per way a requirement is not met, ordered by requirement and then record code; empty when the policy
        states no requirement or all are met.
    """
    failures: list[BaselineFailure] = []
    for result in configuration_requirements.baseline_failures(db, project.id):
        key = f"{CONFIGURATION_CHECK_PREFIX}:{result.requirement.kind}:{result.requirement.key}"
        for failure in result.failures:
            failures.append(BaselineFailure(
                key, result.name, failure.artefact_type or PROJECT_ARTEFACT_TYPE, failure.artefact_id or project.id,
                failure.code, failure.message,
            ))
    return sorted(failures, key=lambda f: (f.check_key, f.artefact_type, f.code, str(f.artefact_id)))


def active_checks(
    db: Session, project: Project, kind: BaselineKindName, *, automated: bool = False,
) -> list[tuple[str, BaselineCheckProvider]]:
    """The checks that run before a baseline of `kind` in the project, before an approval (`approval`) or when a record
    moves forward on its state path (`move`).

    Args:
        db: An active database session.
        project: The project being baselined.
        kind: `stage`, `manual`, `approval` or `move`.
        automated: A stage baseline taken by the review deadline.

    Returns:
        `(namespaced key, provider)` for each check the project's baseline policy enables for `kind` whose provider is in
        effect (and, for `move`, supports a single record: `BaselineCheckProvider.at_moves`), in registry order, with, for
        `move`, each check that asks to run by its own settings (`runs_at_moves`); empty when none applies, so no check runs
        by default.
    """
    if kind == "move" and not governance_seams.policy_may_apply(db, project.id, GovernanceSeam.BASELINE, "move"):
        return []
    policy = governance_seams.resolve_project_policy(db, project.id, GovernanceSeam.BASELINE)
    wanted = set(policy.checks_for(kind, automated=automated)) if isinstance(policy, BaselinePolicy) else set()
    if kind != "move":
        return [(key, p) for key, p in governance_seams.baseline_checks_for_project(db, project.id) if key in wanted] if wanted else []
    return [
        (key, p) for key, p in governance_seams.baseline_checks_for_project(db, project.id)
        if p.at_moves and (key in wanted or (p.runs_at_moves is not None and p.runs_at_moves(db, project.id)))
    ]


def check_baseline(
    db: Session, project: Project, kind: BaselineKindName, actor_id: UUID | None, records: Mapping[str, Sequence[UUID]],
    *, checks: Sequence[tuple[str, BaselineCheckProvider]] | None = None, automated: bool = False,
    target_state: str | None = None,
) -> list[BaselineFailure]:
    """Runs the enabled checks over the records a baseline would hold.

    Args:
        db: An active database session (read only here).
        project: The project being baselined.
        kind: `stage`, `manual` or `approval`.
        actor_id: The person who triggers it.
        records: The ids the baseline would hold (or the record being approved), by registered artefact type.
        checks: The checks to run; `active_checks` when omitted.
        automated: A stage baseline taken by the review deadline.
        target_state: For a `move`, the state the records are moving to.

    Returns:
        Every failure of every check, ordered by check key, type and code; empty when all pass or none is enabled. A check
        whose types the baseline holds none of is not run.
    """
    chosen = active_checks(db, project, kind, automated=automated) if checks is None else checks
    context = BaselineCheckContext(
        project_id=project.id, kind=kind, actor_id=actor_id, automated=automated, target_state=target_state,
    )
    failures: list[BaselineFailure] = []
    # Checks only read, and none changes module settings, so the lookups they repeat per type and rule are kept.
    with memoize_module_state():
        for key, provider in chosen:
            wanted = provider.artefact_types or tuple(records)
            inputs = {t: records[t] for t in wanted if records.get(t)}
            if not inputs:
                continue
            failures.extend(
                BaselineFailure(key, provider.name, f.artefact_type, f.artefact_id, f.code, f.message, f.blockers)
                for f in provider.check(db, context, inputs)
            )
    return sorted(failures, key=lambda f: (f.check_key, f.artefact_type, f.code, str(f.artefact_id)))


def check_record_approval(db: Session, project: Project, actor: User, artefact_type: str, record_id: UUID) -> None:
    """Runs the checks the project's baseline policy enables for a person's approval over the one record being approved.

    `services.approval_separation.enforce_approval` calls it for every gated type, so a new type needs no call of its
    own. A path that changes the record as it approves it calls it again after the change.

    Args:
        db: An active database session; flushed, so the checks read the pending change.
        project: The record's project.
        actor: The person approving.
        artefact_type: The record's registered type.
        record_id: The record.

    Raises:
        HTTPException: 409 with `{message, failures[]}` (`refusal_detail`) when a check fails.
    """
    with memoize_module_state():
        checks = active_checks(db, project, "approval")
        if not checks:
            return
        db.flush()
        failures = check_baseline(db, project, "approval", actor.id, {artefact_type: [record_id]}, checks=checks)
    if failures:
        raise HTTPException(status.HTTP_409_CONFLICT, refusal_detail(BaselineRefused(failures, kind="approval"), db, project))


def check_record_move(db: Session, project: Project, artefact_type: str, record_id: UUID, target_state: str) -> None:
    """Runs the checks the project's baseline policy enables for a record's move forward over the one record.

    `services.lifecycles.check_move` calls it for every type, so a new type needs no call of its own. No person is read:
    the person moving the record has opened it already, and the checks that support a move read it by its code.

    Args:
        db: An active database session; flushed, so the checks read a pending change.
        project: The record's project.
        artefact_type: The record's registered type.
        record_id: The record.
        target_state: The state it is moving to.

    Raises:
        HTTPException: 409 with `{message, failures[]}` (`refusal_detail`) when a check fails.
    """
    with memoize_module_state():
        checks = active_checks(db, project, "move")
        if not checks:
            return
        db.flush()
        failures = check_baseline(db, project, "move", None, {artefact_type: [record_id]}, checks=checks, target_state=target_state)
    if failures:
        raise HTTPException(status.HTTP_409_CONFLICT, refusal_detail(BaselineRefused(failures, kind="move"), db, project))


def _stage_scope(db: Session, project: Project, stage: ProjectStage, component_id: UUID | None) -> tuple[str, list[Requirement]]:
    """The label and the requirements a stage baseline covers (the baseline's own scope rule, shared by `preview_checks`)."""
    label = f"{stage.name} baseline"
    query = (
        select(Requirement)
        .where(Requirement.project_id == project.id, live_requirement())
        .order_by(Requirement.id)
    )
    if component_id is not None:
        component = db.get(ProjectComponent, component_id)
        label = f"{stage.name} / {component.name if component else 'component'} baseline"
        query = query.where(
            Requirement.component_id == component_id,
            Requirement.id.in_(
                select(RequirementVersion.requirement_id).where(
                    RequirementVersion.valid_to.is_(None), RequirementVersion.target_stage_id == stage.id
                )
            ),
        )
    else:
        tracked = tracked_component_ids(db, project, stage)
        if tracked:
            query = query.where(Requirement.component_id.not_in(tracked))
    return label, list(db.scalars(query).all())


def _module_record_ids(
    db: Session, project: Project, context: BaselineSnapshotContext, providers: dict[str, BaselineSnapshotProvider],
) -> dict[str, list[UUID]]:
    """The ids each provider would capture now, without capturing them."""
    return {artefact_type: provider.ids(db, project, context) for artefact_type, provider in providers.items()}


def _record_ids(requirement_ids: Sequence[UUID], module_ids: Mapping[str, Sequence[UUID]]) -> dict[str, list[UUID]]:
    """The ids a baseline would hold, by type, for the checks."""
    ids: dict[str, list[UUID]] = {REQUIREMENT_ITEM_TYPE: list(requirement_ids)}
    ids.update({t: list(found) for t, found in module_ids.items()})
    return ids


def preview_checks(
    db: Session, project: Project, actor: User, kind: BaselineKindName, *, stage_id: UUID | None = None,
    component_id: UUID | None = None,
) -> tuple[list[tuple[str, BaselineCheckProvider]], list[BaselineFailure]]:
    """Runs the enabled checks against what a baseline would hold now, writing nothing.

    Args:
        db: An active database session (read only).
        project: The project.
        actor: The person who would trigger the baseline; the checks that depend on who acts read it.
        kind: `stage` (needs `stage_id`) or `manual` (every type `actor` may snapshot).
        stage_id: The stage whose baseline is previewed.
        component_id: A component's own baseline of the stage.

    Returns:
        The checks that apply and their failures; the same list `create_baseline_for_stage` or `create_manual_baseline`
        would refuse with.

    Raises:
        ValueError: A `stage` preview names no stage of the project.
    """
    checks = active_checks(db, project, kind)
    configuration = configuration_failures(db, project)
    if not checks:
        return [], configuration
    if kind == "stage":
        stage = db.get(ProjectStage, stage_id) if stage_id is not None else None
        if stage is None or stage.project_id != project.id:
            raise ValueError("A stage of the project is required.")
        _, requirements = _stage_scope(db, project, stage, component_id)
        context = BaselineSnapshotContext(kind="stage", stage_id=stage.id, component_id=component_id, actor_id=actor.id)
        providers = enabled_snapshot_providers(db, project)
        requirement_ids = [r.id for r in requirements]
    else:
        context, providers, requirement_ids = _manual_scope(db, project, actor)
    module_ids = _module_record_ids(db, project, context, providers)
    return checks, [
        *configuration, *check_baseline(db, project, kind, actor.id, _record_ids(requirement_ids, module_ids), checks=checks),
    ]


def _manual_scope(
    db: Session, project: Project, actor: User,
) -> tuple[BaselineSnapshotContext, dict[str, BaselineSnapshotProvider], list[UUID]]:
    """What a manual baseline taken by `actor` would hold: its context, the snapshot providers of the types they may
    snapshot, and the requirement ids (shared by `preview_checks` and `evaluate_checks`)."""
    types = manual_baseline_types(db, project, actor)
    context = BaselineSnapshotContext(kind="manual", stage_id=None, component_id=None, actor_id=actor.id)
    providers = {t: p for t, p in enabled_snapshot_providers(db, project).items() if t in types}
    requirement_ids = _manual_requirement_rows(db, project)[0] if REQUIREMENT_ITEM_TYPE in types else []
    return context, providers, requirement_ids


@dataclass(frozen=True)
class CheckEvaluation:
    """The enabled checks run over the records a project holds as they stand.

    Attributes:
        checks: The checks that ran, `(namespaced key, provider)`, in registry order.
        records: How many records `actor` could baseline, by registered type.
        failures: Every failure of every check.
    """

    checks: list[tuple[str, BaselineCheckProvider]]
    records: dict[str, int]
    failures: list[BaselineFailure]


def evaluate_checks(db: Session, project: Project, actor: User) -> CheckEvaluation:
    """Runs every check the project's baseline policy enables over the records `actor` could put in a manual baseline now,
    writing nothing. The governance health view reads it as readiness: each check runs as each kind of baseline or approval
    it is enabled for, over every record as it stands, so a failure is a record a baseline taken or an approval made now
    would be refused over.

    Args:
        db: An active database session (read only).
        project: The project.
        actor: The person whose view of each type's records the checks read, and who would take the baseline.

    Returns:
        The checks, the records they covered and the failures (each once); empty when the policy enables no check.
    """
    # Read only: one block, so the records, links and policy a check reads are read once across the kinds.
    with memoize_module_state():
        runs: list[tuple[BaselineKindName, bool, list[tuple[str, BaselineCheckProvider]]]] = [
            ("stage", False, active_checks(db, project, "stage")),
            ("stage", True, active_checks(db, project, "stage", automated=True)),
            ("manual", False, active_checks(db, project, "manual")),
            ("approval", False, active_checks(db, project, "approval")),
        ]
        chosen = list({key: provider for _, _, checks in runs for key, provider in checks}.items())
        if not chosen:
            return CheckEvaluation([], {}, [])
        context, providers, requirement_ids = _manual_scope(db, project, actor)
        ids = _record_ids(requirement_ids, _module_record_ids(db, project, context, providers))
        found: dict[tuple[str, str, UUID, str], BaselineFailure] = {}
        done: set[tuple[BaselineKindName, tuple[str, ...]]] = set()
        for kind, automated, checks in runs:
            signature = (kind, tuple(key for key, _ in checks))
            if not checks or signature in done:
                continue
            done.add(signature)
            for failure in check_baseline(db, project, kind, actor.id, ids, checks=checks, automated=automated):
                found.setdefault((failure.check_key, failure.artefact_type, failure.artefact_id, failure.message), failure)
        failures = sorted(found.values(), key=lambda f: (f.check_key, f.artefact_type, f.code, str(f.artefact_id)))
        return CheckEvaluation(chosen, {t: len(v) for t, v in ids.items()}, failures)


def create_baseline_for_stage(
    db: Session, project: Project, stage: ProjectStage, actor: User, *, component_id: UUID | None = None,
    automated: bool = False,
) -> Baseline:
    """Snapshots non-archived requirements' current versions into a baseline.

    Args:
        db: An active database session (changes are flushed, not committed;
            the caller commits as part of the stage-transition transaction).
        project: The project whose requirements are being baselined.
        stage: The stage being approved.
        actor: The user performing the approval.
        component_id: When set (a component entering a locked phase), only that component's requirements
            that target `stage` are baselined and approved. When not set and component phases are on, the
            requirements of components that have their own track for `stage` are left to those tracks.

        automated: The review deadline is approving the stage, so the automated approval checks run too.

    Returns:
        The created Baseline.

    Approving a stage also approves any requirement still in draft/reviewed
    status, since baselining a stage is the formal act of turning scoped
    requirements into the project's approved requirement set.
    """
    label, requirements = _stage_scope(db, project, stage, component_id)
    context = BaselineSnapshotContext(
        kind=BaselineKind.STAGE.value, stage_id=stage.id, component_id=component_id, actor_id=actor.id
    )
    providers = enabled_snapshot_providers(db, project)
    checked: dict[str, list[UUID]] | None = None
    checks = active_checks(db, project, "stage", automated=automated)
    configuration = configuration_failures(db, project)
    if checks:
        checked = _module_record_ids(db, project, context, providers)
        failures = [*configuration, *check_baseline(
            db, project, "stage", actor.id, _record_ids([r.id for r in requirements], checked), checks=checks,
            automated=automated,
        )]
        if failures:
            raise BaselineRefused(failures)
    elif configuration:
        raise BaselineRefused(configuration)
    _check_approved_moves(db, project, [r.id for r in requirements])
    baseline = Baseline(
        project_id=project.id, kind=BaselineKind.STAGE, stage_id=stage.id, component_id=component_id, label=label,
        created_by=actor.id,
    )
    db.add(baseline)
    db.flush()

    with moves_checked(db):
        _approve_and_capture(db, project, stage, actor, baseline, label, requirements)
    add_module_items(db, baseline, project, context, providers, checked)
    return baseline


def _check_approved_moves(db: Session, project: Project, requirement_ids: Sequence[UUID]) -> None:
    """Judges every requirement a stage baseline is about to approve by the checks that run when a record moves forward,
    before the first is approved, so the refusal lists every failure at once.

    Raises:
        BaselineRefused: When a check fails; nothing has been approved.
    """
    checks = active_checks(db, project, "move")
    if not checks or not requirement_ids:
        return
    pending = list(db.scalars(
        select(RequirementVersion.requirement_id)
        .where(
            RequirementVersion.requirement_id.in_(requirement_ids), RequirementVersion.valid_to.is_(None),
            RequirementVersion.status.in_((RequirementStatus.DRAFT, RequirementStatus.UNDER_REVIEW)),
        )
        .order_by(RequirementVersion.requirement_id)
    ))
    if not pending:
        return
    failures = check_baseline(
        db, project, "move", None, {REQUIREMENT_ITEM_TYPE: pending}, checks=checks, target_state=RequirementStatus.APPROVED.value,
    )
    if failures:
        raise BaselineRefused(failures)


def _approve_and_capture(
    db: Session, project: Project, stage: ProjectStage, actor: User, baseline: Baseline, label: str,
    requirements: Sequence[Requirement],
) -> None:
    """Approves each requirement of the stage that is still a draft or reviewed and adds every requirement to the
    baseline (the body of `create_baseline_for_stage`)."""
    for requirement in requirements:
        current_version = db.scalar(
            select(RequirementVersion).where(
                RequirementVersion.requirement_id == requirement.id, RequirementVersion.valid_to.is_(None)
            )
        )
        if current_version is None:
            continue
        if current_version.status in (RequirementStatus.DRAFT, RequirementStatus.UNDER_REVIEW):
            # Only a requirement about to be approved is locked (in id order, so two baselines cannot
            # deadlock), and it is re-read under the lock: a concurrent edit may have moved it on.
            current_version = get_current_version_for_update(db, requirement.id)
        if current_version.status in (RequirementStatus.DRAFT, RequirementStatus.UNDER_REVIEW):
            check_status_move(db, project.id, requirement.id, current_version.status, RequirementStatus.APPROVED)
            approval_separation.enforce_approval(
                db, user=actor, artefact_type="requirement", record_id=requirement.id,
                creator_id=requirement.creator_id, organization_id=project.organization_id, project_id=project.id,
                comment=label, check_record=False,
            )
            current_version = apply_new_version(
                db, requirement, current_version, actor,
                status_value=RequirementStatus.APPROVED,
                change_note=f"Approved as part of '{stage.name}' stage baseline.",
            )
            db.flush()
        db.add(
            BaselineItem(
                baseline_id=baseline.id,
                item_type=REQUIREMENT_ITEM_TYPE,
                item_id=requirement.id,
                requirement_id=requirement.id,
                requirement_version_id=current_version.id,
            )
        )


def enabled_snapshot_providers(db: Session, project: Project) -> dict[str, BaselineSnapshotProvider]:
    """The snapshot providers of the modules that are on for the project, by artefact type.

    Args:
        db: An active database session.
        project: The project being baselined.

    Returns:
        `{artefact type: provider}`; empty when no module that registered one is on for the project.
    """
    return {
        artefact_type: provider
        for artefact_type, (module_key, provider) in sorted(get_baseline_snapshot_providers().items())
        if is_module_enabled_for_project(db, project.id, module_key)
    }


def add_module_items(
    db: Session,
    baseline: Baseline,
    project: Project,
    context: BaselineSnapshotContext,
    providers: dict[str, BaselineSnapshotProvider],
    checked: Mapping[str, Sequence[UUID]] | None = None,
) -> dict[str, int]:
    """Runs the given providers and stores what they capture as items of the baseline.

    Args:
        db: An active database session (rows are added and flushed, never committed).
        baseline: The baseline being written (already flushed, so it has an id).
        project: The project being baselined.
        context: What is being baselined and for whom.
        providers: `{artefact type: provider}`, from `enabled_snapshot_providers`.
        checked: The ids the checks covered, by type (`_module_record_ids`). Only those are stored, so a record created
            while the checks ran never enters a baseline unchecked; `None` (no check ran) stores every record.

    Returns:
        The number of items stored per artefact type.
    """
    counts: dict[str, int] = {}
    for artefact_type, provider in providers.items():
        records = provider.snapshot(db, project, context)
        if checked is not None:
            allowed = set(checked.get(artefact_type, ()))
            records = [r for r in records if r.item_id in allowed]
        for record in records:
            db.add(BaselineItem(
                baseline_id=baseline.id, item_type=artefact_type, item_id=record.item_id, snapshot=record.content,
            ))
        counts[artefact_type] = len(records)
    db.flush()
    return counts


def manual_baseline_types(db: Session, project: Project, actor: User) -> list[str]:
    """The item types the person may put in a manual baseline of the project.

    Args:
        db: An active database session.
        project: The project.
        actor: The person taking the baseline.

    Returns:
        `requirement` when they manage the project, then each enabled module type whose snapshot permission they
        hold. A server administrator gets no extra: this is customer content.
    """
    types = [REQUIREMENT_ITEM_TYPE] if can_manage_project_settings(db, actor, project) else []
    providers = enabled_snapshot_providers(db, project)
    if providers:
        held = get_effective_permissions(db, actor.id, organization_id=project.organization_id, project_id=project.id)
        types.extend(t for t, p in providers.items() if permission_satisfied(held, p.permission))
    return types


def _manual_requirement_rows(db: Session, project: Project) -> tuple[list[UUID], list[tuple[UUID, UUID]]]:
    """The requirement ids and `(requirement id, current version id)` pairs a manual baseline of requirements holds."""
    rows = [
        (requirement_id, version_id)
        for requirement_id, version_id in db.execute(
            select(Requirement.id, RequirementVersion.id)
            .join(RequirementVersion, RequirementVersion.requirement_id == Requirement.id)
            .where(
                Requirement.project_id == project.id, live_requirement(),
                RequirementVersion.valid_to.is_(None),
            )
            .order_by(Requirement.id)
        ).tuples()
    ]
    return [requirement_id for requirement_id, _ in rows], rows


def create_manual_baseline(
    db: Session, project: Project, actor: User, label: str, item_types: list[str],
) -> tuple[Baseline, dict[str, int]]:
    """Takes a manual baseline: a snapshot of the chosen types as they stand, with no stage, no approval and no lock.

    Args:
        db: An active database session (changes are flushed; the caller audits and commits).
        project: The project to baseline.
        actor: The person taking it.
        label: The baseline's name.
        item_types: The types to capture, already checked against `manual_baseline_types`.

    Returns:
        The baseline and the number of items captured per type.
    """
    context = BaselineSnapshotContext(kind=BaselineKind.MANUAL.value, stage_id=None, component_id=None, actor_id=actor.id)
    providers = {t: p for t, p in enabled_snapshot_providers(db, project).items() if t in item_types}
    requirement_ids, rows = _manual_requirement_rows(db, project) if REQUIREMENT_ITEM_TYPE in item_types else ([], [])
    checked: dict[str, list[UUID]] | None = None
    checks = active_checks(db, project, "manual")
    configuration = configuration_failures(db, project)
    if checks:
        checked = _module_record_ids(db, project, context, providers)
        failures = [
            *configuration, *check_baseline(db, project, "manual", actor.id, _record_ids(requirement_ids, checked), checks=checks),
        ]
        if failures:
            raise BaselineRefused(failures)
    elif configuration:
        raise BaselineRefused(configuration)
    baseline = Baseline(project_id=project.id, kind=BaselineKind.MANUAL, label=label, created_by=actor.id)
    db.add(baseline)
    db.flush()
    counts: dict[str, int] = {}
    if REQUIREMENT_ITEM_TYPE in item_types:
        for requirement_id, version_id in rows:
            db.add(BaselineItem(
                baseline_id=baseline.id, item_type=REQUIREMENT_ITEM_TYPE, item_id=requirement_id,
                requirement_id=requirement_id, requirement_version_id=version_id,
            ))
        counts[REQUIREMENT_ITEM_TYPE] = len(rows)
    counts.update(add_module_items(db, baseline, project, context, providers, checked))
    db.flush()
    return baseline, counts
