"""
Module: services.stage_workflows

Stage workflows: the phases a project stage moves through, and what each phase kind does.

Responsibilities:
- Resolve a project's effective workflow set (own, else nearest ancestor's, plus the organisation's minus the hidden) and
  seed the organisation's "Standard"; validate and write a workflow with ordered phases.
- Move a stage, or a component's track (`services.component_stages`), between phases through one function applying the phase
  kind (baseline and approval on entering a locked phase, completion on entering a closed one); hand each move to
  `stage_phase_plans.record_move`; answer whether requirements may be reordered.

Design decisions:
- Behaviour is read from `StagePhaseKind`, never a phase name (**Decided by: User**).
- Moves are free in either direction; entering or leaving a locked phase needs the project manager role, since leaving
  would unlock requirements outside the change-request process (**Decided by: Agent**; the entering rule is the user's).
  A role the project's approval policy names for requirements also admits its holders to the locked phases
  (**Decided by: User**).
- Nested projects use the `resolve_effective_action_types` shape plus the additive organisation tier (**Decided by: Agent**).
- Governance policy (`GovernanceSeam.STAGE_WORKFLOW`) may require organisation workflows: they stay available and cannot be
  hidden, the one it names starts new stages, and a restricting policy leaves a project only those; a stage that already
  follows another workflow is never moved, and an organisation workflow that a profile requires cannot be deleted.
- A workflow in use cannot be deleted; a phase in use can be renamed but not removed or given another kind.
- The phases a stage or track may not move to are answered from the same resolved lifecycle `apply_phase_move` checks
  (`PhaseMoves`), resolved once per request, so a picker offers exactly the moves the endpoint accepts.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import ProjectRole, StagePhaseKind
from app.models.project import Project, ProjectStage
from app.models.stage_workflow import MAX_WORKFLOW_NAME_LENGTH, ComponentStageState, StageWorkflow, StageWorkflowPhase
from app.models.user import User
from app.modules.seams import GovernanceSeam, StageWorkflowPolicy
from app.services import approval_policy, definition_suppression, governance_seams, project_definitions
from app.services.audit import change_detail, log_event

#: Registered `definition_suppression` kind for hiding an organisation workflow in a project.
WORKFLOW_KIND = "stage_workflow"
definition_suppression.register_definition_kind(WORKFLOW_KIND)

#: Name and phases of the workflow every organisation starts with (the five states stages had before
#: workflows were customisable).
STANDARD_WORKFLOW_NAME = "Standard"
STANDARD_PHASES: tuple[tuple[str, StagePhaseKind], ...] = (
    ("Scoping", StagePhaseKind.OPEN),
    ("Review", StagePhaseKind.REVIEW),
    ("Approved", StagePhaseKind.LOCKED),
    ("Completed", StagePhaseKind.CLOSED),
    ("Archived", StagePhaseKind.ON_HOLD),
)


class WorkflowConflict(ValueError):
    """A request that is valid in shape but not in the current state (HTTP 409)."""


@dataclass(frozen=True)
class PhaseInput:
    """One phase of a workflow being written; `id` is set for an existing phase."""

    name: str
    kind: StagePhaseKind
    id: uuid.UUID | None = None


def seed_stage_workflow(db: Session, organization_id: uuid.UUID) -> StageWorkflow:
    """Adds the organisation's "Standard" workflow (not committed; the caller owns the transaction)."""
    workflow = StageWorkflow(organization_id=organization_id, project_id=None, name=STANDARD_WORKFLOW_NAME, sort_order=0)
    db.add(workflow)
    db.flush()
    for i, (name, kind) in enumerate(STANDARD_PHASES):
        db.add(StageWorkflowPhase(workflow_id=workflow.id, name=name, kind=kind, sort_order=i))
    db.flush()
    return workflow


def phases_of(db: Session, workflow_id: uuid.UUID) -> list[StageWorkflowPhase]:
    """The workflow's phases in order (the first is the starting phase)."""
    return list(
        db.scalars(
            select(StageWorkflowPhase).where(StageWorkflowPhase.workflow_id == workflow_id)
                .order_by(StageWorkflowPhase.sort_order, StageWorkflowPhase.id)
        ).all()
    )


def phases_by_workflow(db: Session, workflow_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[StageWorkflowPhase]]:
    """Phases of several workflows in one query, each list in order."""
    result: dict[uuid.UUID, list[StageWorkflowPhase]] = {wid: [] for wid in workflow_ids}
    if not workflow_ids:
        return result
    for phase in db.scalars(
        select(StageWorkflowPhase).where(StageWorkflowPhase.workflow_id.in_(workflow_ids))
            .order_by(StageWorkflowPhase.sort_order, StageWorkflowPhase.id)
    ):
        result[phase.workflow_id].append(phase)
    return result


def start_phase(db: Session, workflow_id: uuid.UUID) -> StageWorkflowPhase:
    """The workflow's starting phase (lowest `sort_order`).

    Raises:
        ValueError: If the workflow has no phases (it cannot be written that way).
    """
    phase = db.scalar(
        select(StageWorkflowPhase).where(StageWorkflowPhase.workflow_id == workflow_id)
            .order_by(StageWorkflowPhase.sort_order, StageWorkflowPhase.id).limit(1)
    )
    if phase is None:
        raise ValueError("The workflow has no statuses.")
    return phase


def workflow_policy(db: Session, project: Project) -> StageWorkflowPolicy | None:
    """What governance policy asks of the project's stage workflows, or `None` when none applies (the built-in choice)."""
    policy = governance_seams.resolve_project_policy(db, project.id, GovernanceSeam.STAGE_WORKFLOW)
    return policy if isinstance(policy, StageWorkflowPolicy) else None


def effective_workflows(db: Session, project: Project) -> list[StageWorkflow]:
    """The workflows a project may use: the organisation's (minus the ones it hid) first, then the
    project's own, or the nearest ancestor's when it has none, along the chain whose own workflows take effect
    (`project_definitions.effective_chain`). A project that may not define workflows and would be left with none sees
    every organisation workflow, hidden ones included.

    Governance policy (`workflow_policy`) adds the workflows it requires, even one the project hid, and, where it restricts
    the project, leaves only those.
    """
    org_rows = db.scalars(
        select(StageWorkflow)
        .where(StageWorkflow.organization_id == project.organization_id, StageWorkflow.project_id.is_(None))
        .order_by(StageWorkflow.sort_order, StageWorkflow.name)
    ).all()
    hidden = definition_suppression.get_suppressed_ids(db, project.id, WORKFLOW_KIND)
    policy = workflow_policy(db, project)
    required = set(policy.required) if policy is not None else set()
    result = [w for w in org_rows if w.id not in hidden or w.id in required]
    if policy is not None and policy.restricted_by:
        return [w for w in result if w.id in required]
    for pid in project_definitions.effective_chain(db, project.id, project_definitions.STAGE_WORKFLOW_KIND):
        own = db.scalars(
            select(StageWorkflow).where(StageWorkflow.project_id == pid).order_by(StageWorkflow.sort_order, StageWorkflow.name)
        ).all()
        if own:
            result.extend(own)
            break
    if not result and not project_definitions.may_define(db, project.id, project_definitions.STAGE_WORKFLOW_KIND):
        return list(org_rows)
    return result


def unoffered_workflows(
    db: Session, project: Project, usable: Sequence[StageWorkflow],
) -> tuple[list[StageWorkflow], list[StageWorkflow]]:
    """The workflows outside `usable` that the project's screens still need.

    Returns:
        The project's own workflows while it may not define workflows, and any further workflow one of its stages or
        component tracks follows, whose phases are needed to move it. Each in name order.
    """
    offered = {w.id for w in usable}
    kept: list[StageWorkflow] = []
    if not project_definitions.may_define(db, project.id, project_definitions.STAGE_WORKFLOW_KIND):
        kept = [
            w for w in db.scalars(
                select(StageWorkflow).where(StageWorkflow.project_id == project.id)
                .order_by(StageWorkflow.sort_order, StageWorkflow.name)
            )
            if w.id not in offered
        ]
    listed = offered | {w.id for w in kept}
    followed_ids = select(ProjectStage.workflow_id).where(ProjectStage.project_id == project.id).union(
        select(ComponentStageState.workflow_id).where(ComponentStageState.project_id == project.id)
    )
    followed = [
        w for w in db.scalars(
            select(StageWorkflow).where(StageWorkflow.id.in_(followed_ids)).order_by(StageWorkflow.name)
        )
        if w.id not in listed
    ]
    return kept, followed


def default_workflow(db: Session, project: Project) -> StageWorkflow:
    """The workflow a new stage starts in: the one governance policy names when the project may use it, else the first
    effective one. An organisation with none at all (its Standard workflow was removed and the project has no workflow of
    its own) gets Standard again, so a stage can always be created."""
    effective = effective_workflows(db, project)
    policy = workflow_policy(db, project)
    if policy is not None and policy.default_workflow_id is not None:
        named = next((w for w in effective if w.id == policy.default_workflow_id), None)
        if named is not None:
            return named
    if effective:
        return effective[0]
    existing = db.scalar(
        select(StageWorkflow).where(
            StageWorkflow.organization_id == project.organization_id, StageWorkflow.project_id.is_(None)
        ).order_by(StageWorkflow.sort_order, StageWorkflow.id).limit(1)
    )
    return existing if existing is not None else seed_stage_workflow(db, project.organization_id)


def new_stage(db: Session, project: Project, name: str, sort_order: int, *, is_current: bool = False,
              workflow: StageWorkflow | None = None) -> ProjectStage:
    """Creates a stage at the start of `workflow` (default: the project's default workflow); flushed, not committed."""
    chosen = workflow or default_workflow(db, project)
    stage = ProjectStage(
        project_id=project.id, name=name, sort_order=sort_order, is_current=is_current,
        workflow_id=chosen.id, phase_id=start_phase(db, chosen.id).id,
    )
    db.add(stage)
    db.flush()
    return stage


def stage_name_taken(db: Session, project_id: uuid.UUID, name: str) -> bool:
    """Whether the project already has a stage called `name`, ignoring case and surrounding spaces (a retried create)."""
    wanted = name.strip().lower()
    return db.scalar(
        select(ProjectStage.id).where(ProjectStage.project_id == project_id, func.lower(func.trim(ProjectStage.name)) == wanted).limit(1)
    ) is not None


def phase_index(db: Session, phase_ids: set[uuid.UUID]) -> dict[uuid.UUID, StageWorkflowPhase]:
    """The given phases by id, in one query."""
    if not phase_ids:
        return {}
    return {p.id: p for p in db.scalars(select(StageWorkflowPhase).where(StageWorkflowPhase.id.in_(phase_ids))).all()}


def phase_kind_of(db: Session, stage: ProjectStage) -> StagePhaseKind:
    """The kind of the stage's current phase."""
    kind = db.scalar(select(StageWorkflowPhase.kind).where(StageWorkflowPhase.id == stage.phase_id))
    if kind is None:
        raise ValueError("The stage's status no longer exists.")
    return kind


def current_stage_kind(db: Session, project_id: uuid.UUID) -> StagePhaseKind | None:
    """The kind of the project's current stage's phase, or None when it has no current stage."""
    return db.scalar(
        select(StageWorkflowPhase.kind)
        .join(ProjectStage, ProjectStage.phase_id == StageWorkflowPhase.id)
        .where(ProjectStage.project_id == project_id, ProjectStage.is_current.is_(True))
    )


def workflow_in_use(db: Session, workflow_id: uuid.UUID) -> bool:
    """True when any stage, or any component's track within a stage, follows the workflow."""
    return (
        db.scalar(select(ProjectStage.id).where(ProjectStage.workflow_id == workflow_id).limit(1)) is not None
        or db.scalar(select(ComponentStageState.id).where(ComponentStageState.workflow_id == workflow_id).limit(1)) is not None
    )


@dataclass(frozen=True)
class WorkflowUsage:
    """Who follows a workflow, within the scope asked for.

    Attributes:
        stage_names: Names of the stages that follow it (only filled when the scope is one project, so one project
            never learns another's stage names).
        stage_count: How many stages follow it.
        track_count: How many component tracks follow it.
        project_count: How many projects have a stage or track following it.
    """

    stage_names: list[str]
    stage_count: int
    track_count: int
    project_count: int


def workflow_usage(db: Session, workflow_ids: Sequence[uuid.UUID], project_id: uuid.UUID | None) -> dict[uuid.UUID, WorkflowUsage]:
    """Who follows each workflow, read with two queries however many workflows are asked about.

    Args:
        db: The session (read only).
        workflow_ids: The workflows.
        project_id: Count only this project's stages and tracks (and name its stages), or `None` for every project of
            the organisation (counts only).
    """
    if not workflow_ids:
        return {}
    stage_query = select(ProjectStage.workflow_id, ProjectStage.name, ProjectStage.project_id).where(ProjectStage.workflow_id.in_(workflow_ids))
    track_query = (
        select(ComponentStageState.workflow_id, ProjectStage.project_id)
        .join(ProjectStage, ProjectStage.id == ComponentStageState.stage_id)
        .where(ComponentStageState.workflow_id.in_(workflow_ids))
    )
    if project_id is not None:
        stage_query = stage_query.where(ProjectStage.project_id == project_id)
        track_query = track_query.where(ProjectStage.project_id == project_id)
    names: dict[uuid.UUID, list[str]] = {w: [] for w in workflow_ids}
    stage_projects: dict[uuid.UUID, set[uuid.UUID]] = {w: set() for w in workflow_ids}
    for workflow_id, name, owner_project in db.execute(stage_query.order_by(ProjectStage.name)):
        names[workflow_id].append(name)
        stage_projects[workflow_id].add(owner_project)
    tracks: dict[uuid.UUID, int] = {w: 0 for w in workflow_ids}
    for workflow_id, owner_project in db.execute(track_query):  # query-order-ok: rows are counted
        tracks[workflow_id] += 1
        stage_projects[workflow_id].add(owner_project)
    return {
        w: WorkflowUsage(
            stage_names=names[w] if project_id is not None else [], stage_count=len(names[w]), track_count=tracks[w],
            project_count=len(stage_projects[w]),
        )
        for w in workflow_ids
    }


def _phase_in_use(db: Session, phase_id: uuid.UUID) -> bool:
    return (
        db.scalar(select(ProjectStage.id).where(ProjectStage.phase_id == phase_id).limit(1)) is not None
        or db.scalar(select(ComponentStageState.id).where(ComponentStageState.phase_id == phase_id).limit(1)) is not None
    )


def _clean_name(name: str, what: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise ValueError(f"A {what} needs a name.")
    if len(cleaned) > MAX_WORKFLOW_NAME_LENGTH:
        raise ValueError(f"A {what} name can have at most {MAX_WORKFLOW_NAME_LENGTH} characters.")
    return cleaned


def _validate_phases(phases: Sequence[PhaseInput]) -> list[PhaseInput]:
    if not phases:
        raise ValueError("A workflow needs at least one status.")
    cleaned = [PhaseInput(name=_clean_name(p.name, "phase"), kind=p.kind, id=p.id) for p in phases]
    names = [p.name.casefold() for p in cleaned]
    if len(set(names)) != len(names):
        raise ValueError("Status names must be unique within a workflow.")
    return cleaned


def _audit_values(db: Session, workflow: StageWorkflow) -> dict[str, object]:
    """A workflow's name and phases in order, as the audit trail records them."""
    return {
        "name": workflow.name,
        "phases": [{"name": p.name, "kind": p.kind.value} for p in phases_of(db, workflow.id)],
    }


def write_workflow(
    db: Session, *, organization_id: uuid.UUID, project_id: uuid.UUID | None, name: str, phases: Sequence[PhaseInput],
    workflow: StageWorkflow | None = None, actor_id: uuid.UUID | None = None,
) -> StageWorkflow:
    """Creates a workflow, or replaces `workflow`'s name and phases, in one step (flushed, not committed).

    Phases are written in the order given. An existing phase is matched by `id`; one left out is
    deleted, which is refused while a stage is in it, and a phase in use cannot change kind.

    Raises:
        ValueError: A blank, over-long or duplicate name, or no phases.
        WorkflowConflict: The name is taken in this tier, or an edit would remove or re-kind a phase in use.
    """
    cleaned = _validate_phases(phases)
    clean_name = _clean_name(name, "workflow")
    scope = [StageWorkflow.organization_id == organization_id]
    scope.append(StageWorkflow.project_id.is_(None) if project_id is None else StageWorkflow.project_id == project_id)
    clash = select(StageWorkflow.id).where(*scope, func.lower(StageWorkflow.name) == clean_name.casefold())
    if workflow is not None:
        clash = clash.where(StageWorkflow.id != workflow.id)
    if db.scalar(clash) is not None:
        raise WorkflowConflict(f"A workflow named {clean_name!r} already exists here.")

    created = workflow is None
    previous = None if workflow is None else _audit_values(db, workflow)
    if workflow is None:
        count = db.scalar(select(func.count(StageWorkflow.id)).where(*scope)) or 0
        workflow = StageWorkflow(organization_id=organization_id, project_id=project_id, name=clean_name, sort_order=count)
        db.add(workflow)
        db.flush()
    else:
        workflow.name = clean_name

    existing = {p.id: p for p in phases_of(db, workflow.id)}
    kept: set[uuid.UUID] = set()
    for p in cleaned:
        if p.id is not None and p.id not in existing:
            raise ValueError("A status does not belong to this workflow.")
        if p.id is not None:
            if p.id in kept:
                raise ValueError("A status appears twice.")
            kept.add(p.id)
    for phase_id, phase in existing.items():
        if phase_id not in kept and _phase_in_use(db, phase_id):
            raise WorkflowConflict(f"The status {phase.name!r} is in use by a stage and cannot be removed.")
    for phase_id, phase in existing.items():
        if phase_id not in kept:
            db.delete(phase)
    db.flush()  # frees names before they are reused
    for i, p in enumerate(cleaned):
        if p.id is not None:
            row = existing[p.id]
            if row.kind != p.kind and _phase_in_use(db, row.id):
                raise WorkflowConflict(f"The status {row.name!r} is in use by a stage, so its kind cannot change.")
            row.name = p.name
            row.kind = p.kind
            row.sort_order = i
        else:
            db.add(StageWorkflowPhase(workflow_id=workflow.id, name=p.name, kind=p.kind, sort_order=i))
    db.flush()
    log_event(
        db, entity_type="stage_workflow", entity_id=workflow.id, action="created" if created else "updated",
        actor_id=actor_id, project_id=project_id, organization_id=organization_id,
        detail=change_detail(previous, _audit_values(db, workflow), name=clean_name),
    )
    return workflow


def delete_workflow(db: Session, workflow: StageWorkflow, actor_id: uuid.UUID | None = None) -> None:
    """Deletes a workflow and its phases.

    Raises:
        WorkflowConflict: A stage follows it, or it is a project's last usable workflow.
    """
    if workflow_in_use(db, workflow.id):
        raise WorkflowConflict("A stage follows this workflow, so it cannot be deleted.")
    if workflow.project_id is None:
        from app.modules.registry import get_stage_workflow_references  # deferred: the registry reads core definitions

        referenced_by = get_stage_workflow_references(db, workflow.id)
        if referenced_by:
            raise WorkflowConflict(f"This workflow is required by {', '.join(referenced_by)}, so it cannot be deleted.")
    if workflow.project_id is None:
        definition_suppression.forget_definition(db, WORKFLOW_KIND, workflow.id)
    log_event(
        db, entity_type="stage_workflow", entity_id=workflow.id, action="deleted", actor_id=actor_id,
        project_id=workflow.project_id, organization_id=workflow.organization_id,
        detail=change_detail(_audit_values(db, workflow), None, name=workflow.name),
    )
    db.delete(workflow)
    db.flush()


def first_phase_of_kind(phases: Sequence[StageWorkflowPhase], kind: StagePhaseKind, after_order: int = -1) -> StageWorkflowPhase | None:
    """The first phase of `kind` after position `after_order`, else the first of that kind anywhere."""
    matching = [p for p in phases if p.kind == kind]
    later = [p for p in matching if p.sort_order > after_order]
    chosen = later or matching
    return chosen[0] if chosen else None


PhaseHolder = ProjectStage | ComponentStageState


@dataclass(frozen=True)
class UnavailablePhase:
    """A phase a stage or track cannot move to now.

    Attributes:
        phase_id: The phase.
        reason: Why, in a sentence.
        turned_off: Whether its kind is turned off in the project (rather than not reachable from the current kind).
    """

    phase_id: uuid.UUID
    reason: str
    turned_off: bool = False


class PhaseMoves:
    """Which phases a stage or a component's track may move to, resolved once for a project and a lifecycle type.

    A move to a phase of the current kind is always allowed; a move to another kind is allowed when the project's
    effective lifecycle (`services.lifecycles.lifecycle_for`) accepts it, which is the check `apply_phase_move` makes.
    The locked phases a caller may not enter (`can_lock`) are a separate rule and are not part of this answer.

    Attributes:
        db: Active session (read only).
        project_id: The project whose lifecycle applies.
        artefact_type: `project_stage` or `component_stage`.
    """

    def __init__(self, db: Session, project_id: uuid.UUID, artefact_type: str) -> None:
        self.db = db
        self.project_id = project_id
        self.artefact_type = artefact_type
        self._by_kind: dict[StagePhaseKind, dict[StagePhaseKind, tuple[str, bool]]] = {}

    def _unavailable_kinds(self, current: StagePhaseKind) -> dict[StagePhaseKind, tuple[str, bool]]:
        """The kinds a holder in a phase of kind `current` cannot move to, each with its reason and whether it is turned off."""
        if current not in self._by_kind:
            from app.services.lifecycles import lifecycle_for, next_states  # deferred: it reads the registry

            resolved = lifecycle_for(self.db, self.project_id, self.artefact_type)
            labels = resolved.definition.labels
            allowed = {current.value, *next_states(resolved, current.value)}
            reasons: dict[StagePhaseKind, tuple[str, bool]] = {}
            for kind in StagePhaseKind:
                if kind.value in allowed:
                    continue
                name = labels.get(kind.value, kind.value)
                off = kind.value in resolved.disabled
                reasons[kind] = (
                    f"{name} statuses are turned off in this project." if off
                    else f"A {labels.get(current.value, current.value)} status cannot move to a {name} status.",
                    off,
                )
            self._by_kind[current] = reasons
        return self._by_kind[current]

    def unavailable(self, phases: Sequence[StageWorkflowPhase], current_phase_id: uuid.UUID) -> list[UnavailablePhase]:
        """The phases of a workflow the holder in `current_phase_id` cannot move to.

        Args:
            phases: The holder's workflow's phases in order.
            current_phase_id: The holder's current phase (never listed).

        Returns:
            The unavailable phases in workflow order; empty when every other phase is reachable.
        """
        current = next((p for p in phases if p.id == current_phase_id), None)
        if current is None:
            return []
        reasons = self._unavailable_kinds(current.kind)
        return [UnavailablePhase(p.id, *reasons[p.kind]) for p in phases if p.id != current.id and p.kind in reasons]


def may_lock_phases(
    db: Session, user: User, project: Project, roles: Collection[ProjectRole],
) -> bool:
    """Whether `user` may enter or leave a locked phase, which approves the stage's drafts: a project manager, or someone
    the project's approval policy names for requirements (`services.approval_policy.policy_allows`). The requirement
    `approve_baseline` permission atom alone does not admit them. Where only the policy's approvers may approve
    requirements, only they may, project managers included.

    Args:
        db: Active session (read only).
        user: The person moving the stage or track.
        project: The project.
        roles: The person's effective project roles.
    """
    policy = approval_policy.project_policy(db, project.id, "requirement")
    restricted = policy is not None and policy.only
    if not restricted and ProjectRole.PROJECT_MANAGER in roles:
        return True
    return policy is not None and approval_policy.admits(
        db, user, policy, organization_id=project.organization_id, project_id=project.id,
    )


def move_touches_locked_phase(db: Session, current_phase_id: uuid.UUID, target: StageWorkflowPhase) -> bool:
    """Whether a move from the phase `current_phase_id` to `target` enters or leaves a locked phase."""
    if target.kind == StagePhaseKind.LOCKED:
        return True
    return db.scalar(select(StageWorkflowPhase.kind).where(StageWorkflowPhase.id == current_phase_id)) == StagePhaseKind.LOCKED


def move_needs_ai_approval(db: Session, current_phase_id: uuid.UUID, target: StageWorkflowPhase) -> bool:
    """Whether a move from the phase `current_phase_id` to `target` is an approval or a completion: it enters a locked or
    a closed phase, or leaves a locked one. Over the MCP channel such a move needs the AI-approval opt-in of the
    project and its organisation (`services.rbac.require_ai_approvals_enabled`); every other move is ungated."""
    return target.kind == StagePhaseKind.CLOSED or move_touches_locked_phase(db, current_phase_id, target)


def move_stage(
    db: Session, project: Project, stage: ProjectStage, phase: StageWorkflowPhase, actor: User, *,
    actor_roles: frozenset[ProjectRole] | set[ProjectRole], cascade_to_requirements: bool = False,
    reason: str | None = None, automated: bool = False, via: str | None = None,
) -> None:
    """Moves a stage to another phase of its own workflow and applies the new kind's behaviour.

    Entering a locked phase writes the baseline and records the approval; entering a closed phase records
    completion (and cascades to approved requirements if asked); leaving them clears the record. Entering or
    leaving a locked phase needs the project manager role. Flushed, not committed. `automated` marks the review
    deadline approving the stage, so the baseline also runs the automated approval checks. `via` names the channel
    (`"mcp"`) recorded on the audit event.

    Raises:
        ValueError: `phase` is not in the stage's workflow.
        PermissionError: A locked phase is entered or left without the project manager role.
        WorkflowConflict: `phase` is the current phase.
    """
    apply_phase_move(
        db, project, stage, stage, phase, actor, can_lock=may_lock_phases(db, actor, project, actor_roles),
        cascade_to_requirements=cascade_to_requirements, reason=reason, automated=automated, via=via,
    )


def apply_phase_move(
    db: Session, project: Project, stage: ProjectStage, holder: PhaseHolder, phase: StageWorkflowPhase, actor: User, *,
    can_lock: bool, cascade_to_requirements: bool = False, reason: str | None = None, component_id: uuid.UUID | None = None,
    automated: bool = False, via: str | None = None,
) -> None:
    """Moves `holder` (the stage itself, or one component's state within it) to another phase of its workflow.

    The one implementation of what a phase kind does, shared by a stage and a component's track: a locked phase
    writes a baseline (the whole stage's, or only `component_id`'s requirements for the stage) and records the
    approval; a closed phase records completion; leaving either clears the stamp and keeps the baseline as history.

    Args:
        stage: The project stage (for a component state, the stage the state belongs to).
        holder: The `ProjectStage` or `ComponentStageState` being moved.
        can_lock: Whether the actor may enter or leave a locked phase (a project manager, or for a component the
            track's owner).
        component_id: Set when `holder` is a component state.
        automated: The review deadline is moving the holder, not a person.
        via: The channel the move arrived through (`"mcp"`), recorded as `detail.via` on the audit event of the move.

    Raises:
        ValueError: `phase` is not in the holder's workflow.
        PermissionError: A locked phase is entered or left without `can_lock`.
        WorkflowConflict: `phase` is the current phase.
    """
    from app.services.baseline import create_baseline_for_stage  # deferred: baseline imports this module's callers
    from app.services.stage_phase_plans import record_move
    from app.services.stages import complete_stage

    what = "stage" if holder is stage else "component's track"
    if phase.workflow_id != holder.workflow_id:
        raise ValueError(
            f"The status is not part of the {what}'s workflow." if holder is stage else "The status is not part of the track's workflow."
        )
    old_kind = db.scalar(select(StageWorkflowPhase.kind).where(StageWorkflowPhase.id == holder.phase_id))
    if old_kind is None:
        raise ValueError("The current status no longer exists.")
    if (phase.kind == StagePhaseKind.LOCKED or old_kind == StagePhaseKind.LOCKED) and not can_lock:
        restricted = approval_policy.restriction(db, project.id, "requirement")
        raise PermissionError(
            f"Only a project manager can move a {what} into or out of a locked status." if restricted is None
            else f"Moving a {what} into or out of a locked status approves requirements. "
            f"{approval_policy.restriction_message(db, project.organization_id, restricted)}"
        )
    if phase.id == holder.phase_id:
        raise WorkflowConflict(f"The {what} is already in this status.")
    if phase.kind != old_kind:
        # Imported here: `services.lifecycles` reads the registry, which reads this package's definitions.
        from app.services.lifecycles import check_move

        try:
            check_move(
                db, project.id, "project_stage" if holder is stage else "component_stage", old_kind.value, phase.kind.value,
                record_id=holder.id,
            )
        except ValueError as exc:
            raise WorkflowConflict(str(exc)) from exc

    entity_type, entity_id = ("project_stage", stage.id) if holder is stage else ("component_stage_state", holder.id)
    old_phase_id = holder.phase_id
    holder.phase_id = phase.id
    detail: dict[str, str | None] = {"phase": phase.name, "kind": phase.kind.value}
    if component_id is not None:
        detail["component_id"] = str(component_id)
        detail["stage_id"] = str(stage.id)
    if reason:
        detail["reason"] = reason
    if via:
        detail["via"] = via
    if old_kind == StagePhaseKind.CLOSED and phase.kind != StagePhaseKind.CLOSED:
        holder.completed_at = None
        holder.completed_by = None
    if old_kind == StagePhaseKind.LOCKED and phase.kind != StagePhaseKind.LOCKED:
        holder.approved_at = None
        holder.approved_by = None
    if phase.kind == StagePhaseKind.LOCKED:
        holder.approved_at = datetime.now(UTC)
        holder.approved_by = actor.id
        create_baseline_for_stage(db, project, stage, actor, component_id=component_id, automated=automated)
        log_event(db, entity_type=entity_type, entity_id=entity_id, action="approved", actor_id=actor.id,
                  project_id=project.id, detail=detail)
    elif phase.kind == StagePhaseKind.CLOSED:
        complete_stage(
            db, project, stage, actor, cascade_to_requirements=cascade_to_requirements, holder=holder, component_id=component_id,
            via=via,
        )
    else:
        log_event(db, entity_type=entity_type, entity_id=entity_id, action="status_changed", actor_id=actor.id,
                  project_id=project.id, detail=detail)
    record_move(db, project, stage, holder, old_phase_id, phase, actor, component_id=component_id)
