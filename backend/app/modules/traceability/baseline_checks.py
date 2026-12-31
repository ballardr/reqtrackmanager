"""
Module: modules.traceability.baseline_checks

The module's baseline checks, registered as `BaselineCheckProvider`s: required fields and required approvals (the
`baseline_policies` part) and the traceability rules at the Blocking level (the `traceability_rules` part). Other modules
register their own checks through the same hook; whether a check runs is the project's baseline policy (`baseline_policy`).

Responsibilities:
- `required_fields`: every record of a type the policy names fields for has each of them filled; a field limited to one
  kind of record (a sub-type) is demanded of records of that kind only.
- `required_approvals`: a stage baseline can approve every requirement it holds that is still a draft, a manual baseline
  holds only requirements that are already approved, and either holds only approved records of the other gated types.
- `traceability_rules`: every record meets every Blocking traceability rule that applies to it.
- `links_reviewed`: no record holds a link marked for review (the record at its other end left force) that the link review policy
  requires to be handled. The check is switched on for a project by a link review row with `review_required`, whatever the
  project's baseline policy enables (`baseline_policy.resolve_project_policy`).

Design decisions:
- A field is one of the type's list columns (`RecordColumn`), read through the type's own record table with the person who
  triggers the baseline, so every type a baseline can hold is covered with no per-type code. A record the person cannot
  list is not part of what the baseline captures and is not judged. A failure names the field's label, never its value.
- A record that moves forward on its state path (`move`) is read by its code, as an approval is, and no person is needed: the
  person moving it has already opened it. A type with no way to read a record by its code is not judged at a move.
- An approval reads only the record being approved, by its code, so its cost does not grow with the project.
- A stage baseline is itself the approval act for a draft, so "required approvals" cannot demand approval before the baseline
  that grants it (the stage baseline of a requirement checks the approver instead): the person taking the baseline must be
  allowed to approve requirements, which a project manager or a holder of a role the project's approval policy names is, and
  the approval separation rule must let them approve each draft they created. The baseline refuses the first violation of
  the separation rule on its own; this check lists every one.
- A stage baseline approves requirements only. Every other type with an approval gate must already be in a state that counts
  as approved in the project (`services.lifecycles.approved_states_in`), so a new gated type is judged with no code here.
- "Required approvals" does not judge a person's approval of a record: it is the approval being asked for.
- A rule met only by carried-over links fails like an unmet one (`rule_evaluation`); a rule that cannot be evaluated fails
  nothing, and the status view reports it. A check names no viewer, so it counts every live link into a parent or child
  project when cross-project traceability is on. A rule an approved exception covers fails nothing. A failure names the rule and
  what is missing; the linked records that stand in the way travel with it as `blockers`, and the refusal names only those
  the person may open.
- A rule may be enforced at some points only (`GovernanceTraceabilityRule.enforce_at`): the check judges a rule only at the
  points the baseline or approval stands for (`status.points_of`). The records a baseline or approval holds count as
  approved when a rule asks about the approval of the record at the other end of a link, so a baseline that approves a set
  does not refuse the set for the links its members have to each other.
- At a move the check judges the rules that refuse a change of status (`refuse_move`), and only those whose chosen states
  hold the state being entered. The record counts as already in that state, so a rule that applies when a question is
  completed is judged before the question is completed. The check asks for itself to run at moves (`rules_check_moves`), so
  such a rule needs no baseline policy.
- A check only reads and never commits.

Dependencies: `baseline_policy` (the fields to require), `modules.registry` (record tables), `services.approval_policy`
and `services.approval_separation` (who may approve), `status` (rule results), `models.requirement`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.code_rules import leading_code
from app.models.enums import ProjectRole, RequirementStatus
from app.models.project import Project
from app.models.requirement import Requirement, RequirementVersion
from app.models.user import User
from app.modules import registry
from app.modules.registry import RecordFilters
from app.modules.seams import BaselineCheckContext, BaselineCheckFailure, BlockingRecord
from app.modules.traceability import baseline_policy, rules
from app.modules.traceability.baseline_check_keys import LINKS_REVIEWED_KEY
from app.modules.traceability.enums import RuleLevel, TraceabilityState
from app.modules.traceability.rule_evaluation import LeafResult
from app.modules.traceability.status import RULES_CHECK_KEY, RuleStatus, points_of, record_statuses, refuses_move
from app.services import approval_policy, approval_separation, link_review, record_summaries
from app.services.lifecycles import approved_states_in
from app.services.rbac import get_effective_project_roles
from app.services.requirement_types import requirement_subtypes

REQUIRED_FIELDS_KEY = "required_fields"
REQUIRED_APPROVALS_KEY = "required_approvals"

#: The most records that left force one failure of `links_reviewed` names.
MAX_ENDED_BLOCKERS = 10


def check_required_fields(
    db: Session, context: BaselineCheckContext, record_ids: dict[str, Sequence[uuid.UUID]],
) -> list[BaselineCheckFailure]:
    """`BaselineCheckProvider.check` for the required-fields check.

    Args:
        db: Active session (read only).
        context: The baseline being written; `actor_id` is the person whose view of each type's list is read.
        record_ids: The baseline's records by type.

    Returns:
        One failure per record and blank required field, in type and code order; empty when the policy names no field, when
        the baseline has no actor, or when every field is filled. A field the project's type has no column for is skipped.
    """
    wanted = baseline_policy.required_fields(db, context.project_id, context.kind, automated=context.automated)
    project = db.get(Project, context.project_id)
    actor = None if context.actor_id is None else db.get(User, context.actor_id)
    if not wanted or project is None or (actor is None and context.kind != "move"):
        return []
    providers = registry.get_record_table_providers()
    failures: list[BaselineCheckFailure] = []
    for artefact_type, by_subtype in sorted(wanted.items()):
        provider = providers.get(artefact_type)
        ids = set(record_ids.get(artefact_type, ()))
        if provider is None or not ids:
            continue
        columns = {c.key: c for c in provider.columns(db, project)}
        records, prepared = _prepared_records(db, context, provider, project, actor, artefact_type, ids)
        if not records:
            continue
        subtypes = (
            registry.resolve_record_subtypes(db, project.id, artefact_type, [provider.id_of(r) for r in records])
            if any(sub is not None for sub in by_subtype) else {}
        )
        for record in sorted(records, key=provider.code_of):
            keys = {*by_subtype.get(None, ()), *by_subtype.get(subtypes.get(provider.id_of(record)), ())}
            for column in (columns[k] for k in sorted(keys) if k in columns):
                if not column.get(prepared, record).strip():
                    failures.append(BaselineCheckFailure(
                        artefact_type=artefact_type, artefact_id=provider.id_of(record), check_key=REQUIRED_FIELDS_KEY,
                        message=f"The field {column.label} is required and is blank.", code=provider.code_of(record),
                    ))
    return failures


def blank_fields(
    db: Session, project: Project, actor: User, artefact_type: str, record_id: uuid.UUID,
    fields: Collection[tuple[str, str | None]],
) -> set[tuple[str, str | None]]:
    """Which required fields one record leaves blank, by the reading `check_required_fields` makes.

    Args:
        db: Active session (read only).
        project: The record's project.
        actor: The person asking, who may open the record.
        artefact_type: Its record type.
        record_id: The record.
        fields: The required fields as `(column key, sub-type or None)`.

    Returns:
        Those that apply to the record and are blank; empty for a type with no record table.
    """
    provider = registry.get_record_table_providers().get(artefact_type)
    if provider is None:
        return set()
    context = BaselineCheckContext(project_id=project.id, kind="approval", actor_id=actor.id)
    records, prepared = _prepared_records(db, context, provider, project, actor, artefact_type, {record_id})
    if not records:
        return set()
    columns = {c.key: c for c in provider.columns(db, project)}
    subtype = (
        registry.resolve_record_subtypes(db, project.id, artefact_type, [record_id]).get(record_id)
        if any(wanted is not None for _, wanted in fields) else None
    )
    return {
        (key, wanted) for key, wanted in fields
        if key in columns and (wanted is None or wanted == subtype) and not columns[key].get(prepared, records[0]).strip()
    }


def _prepared_records(
    db: Session, context: BaselineCheckContext, provider: registry.RecordTableProvider, project: Project, actor: User | None,
    artefact_type: str, ids: set[uuid.UUID],
) -> tuple[list[Any], Any]:
    """`_records_to_judge` with what the type's columns read beside them (`RecordTableProvider.prepare`).

    Inside `memoize_module_state()` the records the person can list are kept, so governance health, which judges the same
    records as each kind of baseline and approval, reads them once.
    """
    memo = registry.module_state_memo()
    key = ("required_field_records", project.id, artefact_type, context.actor_id, frozenset(ids))
    if memo is not None and context.kind != "move" and key in memo:
        return memo[key]
    records = _records_to_judge(db, context, provider, project, actor, artefact_type, ids)
    prepared = provider.prepare(db, project, records) if records and provider.prepare is not None else None
    if memo is not None and context.kind in ("stage", "manual"):
        memo[key] = (records, prepared)
    return records, prepared


def _records_to_judge(
    db: Session, context: BaselineCheckContext, provider: registry.RecordTableProvider, project: Project, actor: User | None,
    artefact_type: str, ids: set[uuid.UUID],
) -> list[Any]:
    """The records of `ids` as the type's table rows.

    A baseline judges what the person can list. An approval or a move judges the record the person is changing, which they
    can open, so it is read by its code (`find_many`) instead of reading the whole project's list for one record; a type
    with no codes to read it by is listed for the person, and is not judged at a move, which has no person.
    """
    if context.kind in ("approval", "move") and provider.find_many is not None:
        summaries = record_summaries.read_summaries(db, project.id, artefact_type, sorted(ids))
        codes = [code for code in (leading_code(s.label) for s in summaries.values()) if code is not None]
        if len(codes) == len(ids):
            found = {provider.id_of(r): r for r in provider.find_many(db, project, codes).values()}
            return [r for record_id, r in found.items() if record_id in ids]
    if actor is None:
        return []
    return [r for r in provider.list_records(db, actor, project.id, RecordFilters()) if provider.id_of(r) in ids]


def check_required_approvals(
    db: Session, context: BaselineCheckContext, record_ids: dict[str, Sequence[uuid.UUID]],
) -> list[BaselineCheckFailure]:
    """`BaselineCheckProvider.check` for the required-approvals check.

    Args:
        db: Active session (read only).
        context: The baseline being written.
        record_ids: The baseline's records by type; a type with no approval gate is not judged.

    Returns:
        For a stage baseline, one failure per draft or reviewed requirement the person taking the baseline may not approve (a
        person who may not approve requirements at all, or one the separation rule bars from approving what they created);
        for a manual baseline, one failure per requirement that is not approved; for either, one failure per record of
        another gated type that is not in an approved state. Empty when all pass, and for a person's approval of one record,
        which is the approval the check would ask for.
    """
    project = db.get(Project, context.project_id)
    if context.kind == "approval" or project is None:
        return []
    return [
        *_requirement_approvals(db, context, project, list(record_ids.get("requirement", ()))),
        *_unapproved_records(db, project, record_ids),
    ]


def _unapproved_records(
    db: Session, project: Project, record_ids: dict[str, Sequence[uuid.UUID]],
) -> list[BaselineCheckFailure]:
    """One failure per record of a gated type, the requirement apart, that is not in a state counting as approved here."""
    failures: list[BaselineCheckFailure] = []
    for artefact_type in sorted((set(approval_separation.approval_gates()) & set(record_ids)) - {"requirement"}):
        approved = approved_states_in(db, project.id, artefact_type)
        if approved is None:
            continue
        found = record_summaries.read_summaries(db, project.id, artefact_type, list(record_ids[artefact_type]))
        for record_id, summary in sorted(found.items(), key=lambda item: (item[1].label, str(item[0]))):
            if summary.status not in approved:
                state = (summary.status or "none").replace("_", " ")
                failures.append(BaselineCheckFailure(
                    artefact_type=artefact_type, artefact_id=record_id, check_key=REQUIRED_APPROVALS_KEY,
                    message=f"The record is not approved (status {state}).", code=leading_code(summary.label) or "",
                ))
    return failures


def _requirement_approvals(
    db: Session, context: BaselineCheckContext, project: Project, ids: list[uuid.UUID],
) -> list[BaselineCheckFailure]:
    """The failures of the requirements `ids`: at a stage baseline those the person may not approve, else the unapproved."""
    if not ids:
        return []
    rows = db.execute(
        select(Requirement.id, Requirement.unique_code, Requirement.creator_id, RequirementVersion.status)
        .join(RequirementVersion, RequirementVersion.requirement_id == Requirement.id)
        .where(Requirement.id.in_(ids), RequirementVersion.valid_to.is_(None))
        .order_by(Requirement.unique_code)
    ).tuples().all()

    def failure(requirement_id: uuid.UUID, code: str, message: str) -> BaselineCheckFailure:
        return BaselineCheckFailure(
            artefact_type="requirement", artefact_id=requirement_id, check_key=REQUIRED_APPROVALS_KEY, message=message, code=code,
        )

    if context.kind == "manual":
        return [
            failure(i, code, f"The requirement is not approved (status {status.value.replace('_', ' ')}).")
            for i, code, _, status in rows if status != RequirementStatus.APPROVED
        ]
    pending = [(i, code, creator) for i, code, creator, status in rows if status in (RequirementStatus.DRAFT, RequirementStatus.UNDER_REVIEW)]
    if not pending:
        return []
    actor = None if context.actor_id is None else db.get(User, context.actor_id)
    subtypes = requirement_subtypes(db, project.id, [i for i, _, _ in pending])
    held: dict[str | None, bool] = {}

    def may_approve(requirement_id: uuid.UUID) -> bool:
        """Whether the person may approve a requirement of its type (the approval policy may differ by type)."""
        subtype = subtypes.get(requirement_id)
        if subtype not in held:
            held[subtype] = actor is not None and approval_policy.may_approve(
                db, actor, artefact_type="requirement", organization_id=project.organization_id, project_id=project.id,
                default=ProjectRole.PROJECT_MANAGER in get_effective_project_roles(db, actor.id, project.id),
                subtype=subtype,
            )
        return held[subtype]

    refused = [(i, code) for i, code, _ in pending if not may_approve(i)]
    if refused:
        return [failure(i, code, "The person taking the baseline may not approve requirements.") for i, code in refused]
    separation = approval_separation.resolve_separation(
        db, artefact_type="requirement", organization_id=project.organization_id, project_id=project.id,
    )
    if not separation.separate or actor is None:
        return []
    return [
        failure(i, code, "A separate approver is required and the person taking the baseline created the requirement.")
        for i, code, creator in pending if creator == actor.id
    ]


def _needs(leaf: LeafResult) -> str:
    """One unmet requirement: what is counted, what was found and what is needed."""
    if leaf.maximum is not None and leaf.count > leaf.maximum:
        return f"{leaf.label} (found {leaf.count}, at most {leaf.maximum} allowed)"
    return f"{leaf.label} (found {leaf.count}, at least {leaf.minimum} needed)"


def _rule_message(status: RuleStatus) -> str:
    """The sentence naming the rule a record fails and why."""
    named = f'Traceability rule "{status.entry.rule.name}"'
    if status.state == TraceabilityState.INHERITED:
        carried = "; ".join(leaf.label for leaf in status.leaves if leaf.state == TraceabilityState.INHERITED)
        return f"{named} is met only by links carried over from another record: {carried}. Confirm or replace them."
    missing = "; ".join(_needs(leaf) for leaf in status.leaves if leaf.state == TraceabilityState.UNMET)
    return f"{named} is not met: {missing}."


def _blockers(status: RuleStatus) -> tuple[BlockingRecord, ...]:
    """The linked records that stand in the way of a rule, from each requirement that is not met (a record once)."""
    seen: dict[tuple[str, uuid.UUID], BlockingRecord] = {}
    for leaf in status.leaves:
        for blocker in leaf.blocking:
            seen.setdefault((blocker.artefact_type, blocker.artefact_id), blocker)
    return tuple(seen.values())


def check_traceability_rules(
    db: Session, context: BaselineCheckContext, record_ids: dict[str, Sequence[uuid.UUID]],
) -> list[BaselineCheckFailure]:
    """`BaselineCheckProvider.check` for the Blocking traceability rules.

    Args:
        db: Active session (read only).
        context: The baseline being written or the approval being made.
        record_ids: The records by type.

    Returns:
        One failure per record and Blocking rule it does not meet with links a person authored or confirmed and no approved
        exception covers; empty when every record meets, or is excepted from, every rule that applies to it. A rule enforced
        only at other points (`enforce_at`) is not judged. The records the baseline or approval holds count as approved
        where a rule asks about the approval of the record at the other end of a link. At a move only the rules that refuse
        entry to `context.target_state` are judged.
    """
    project = db.get(Project, context.project_id)
    if project is None:
        return []
    moving = context.kind == "move"
    target = context.target_state if moving else None

    def refuses_this_move(entry: rules.EffectiveRule) -> bool:
        return refuses_move(entry, target)

    points = points_of(context.kind, automated=context.automated)
    failures: list[BaselineCheckFailure] = []
    for artefact_type, ids in sorted(record_ids.items()):
        approving = not moving or target in (approved_states_in(db, project.id, artefact_type) or ())
        found = record_statuses(
            db, project, artefact_type, ids, viewer_id=None, levels=(RuleLevel.REQUIRED,), at=None if moving else points,
            only=refuses_this_move if moving else None, assume_approved=record_ids if approving else None, assume_status=target,
        )
        failing = [
            (record_id, rule)
            for record_id, status in sorted(found.records.items())
            for rule in status.rules
            if rule.state not in (TraceabilityState.MET, TraceabilityState.EXCEPTED)
        ]
        if not failing:
            continue
        summaries = record_summaries.read_summaries(db, project.id, artefact_type, sorted({i for i, _ in failing}))
        for record_id, rule in failing:
            summary = summaries.get(record_id)
            code = None if summary is None else leading_code(summary.label)
            failures.append(BaselineCheckFailure(
                artefact_type=artefact_type, artefact_id=record_id, check_key=RULES_CHECK_KEY, message=_rule_message(rule),
                code=code or "", blockers=_blockers(rule),
            ))
    return failures


def rules_check_moves(db: Session, project_id: uuid.UUID) -> bool:
    """`BaselineCheckProvider.runs_at_moves` for the traceability rules: whether a rule in effect for the project refuses a
    change of status."""
    project = db.get(Project, project_id)
    return project is not None and any(refuses_move(entry) for entry in rules.effective_rules(db, project))


def check_links_reviewed(
    db: Session, context: BaselineCheckContext, record_ids: dict[str, Sequence[uuid.UUID]],
) -> list[BaselineCheckFailure]:
    """`BaselineCheckProvider.check` for links marked for review.

    Args:
        db: Active session (read only).
        context: The baseline being written or the approval or move being made.
        record_ids: The records by type.

    Returns:
        One failure per record that holds at least one marked link the project's link review policy requires to be handled,
        naming how many and carrying the records that left force as blockers; empty when no record does.
    """
    project = db.get(Project, context.project_id)
    if project is None:
        return []
    policy = link_review.policy_for(db, project.id)
    failures: list[BaselineCheckFailure] = []
    for artefact_type, ids in sorted(record_ids.items()):
        counts: dict[uuid.UUID, int] = {}
        ended: dict[uuid.UUID, tuple[BlockingRecord, ...]] = {}
        for record_id, links in link_review.marked_links_of(db, artefact_type, list(ids)).items():
            demanded = [link for link in links if policy.effect(artefact_type, link.link_type_id).review_required]
            if demanded:
                counts[record_id] = len(demanded)
                ended[record_id] = tuple(
                    BlockingRecord(*link_review.ended_of(link), "has left force")
                    for link in demanded[:MAX_ENDED_BLOCKERS]
                )
        if not counts:
            continue
        summaries = record_summaries.read_summaries(db, project.id, artefact_type, sorted(counts))
        for record_id, required in sorted(counts.items()):
            summary = summaries.get(record_id)
            code = None if summary is None else leading_code(summary.label)
            many = required != 1
            failures.append(BaselineCheckFailure(
                artefact_type=artefact_type, artefact_id=record_id, check_key=LINKS_REVIEWED_KEY,
                message=(
                    f"{required} {'links point' if many else 'link points'} to a record that left force; "
                    f"confirm, replace or remove {'them' if many else 'it'}."
                ),
                code=code or "", blockers=ended[record_id],
            ))
    return failures
