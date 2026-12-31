"""
Module: modules.traceability.link_guard

Refuses a link that breaks a Blocking traceability rule when the link is made. Registered as the
`GovernanceSeam.LINK` resolver (`services.link_gate` asks it from `services.link_authoring`).

Responsibilities:
- `may_apply`: from one statement, whether a rule of the project's organisation could refuse a link at all.
- `before` and `refusal`: the two steps of `modules.seams.LinkGuard`. A rule that limits a count is judged by comparing the
  count of each requirement before the link with the count once the link exists.

Design decisions:
- A link is refused only when every one of these holds for a record at one of its ends: an active rule of Blocking level
  with `refuse_link` on applies to the record (its scope tree holds and no approved exception covers it), the rule is unmet
  with the link, and a requirement with a maximum counts more records with the link than without it. A link the rule counts
  but does not exceed, a rule met through another branch of its `requires` tree, and a link that adds nothing to a count
  (the record at the other end was already counted) are all allowed.
- A rule enforced only at approvals (`enforce_at` names no baseline) is in force for a record only once the record is approved,
  so a link on a record that has not passed approval is never refused by it: a draft may link to drafts and the rule is
  judged when the record is approved. A record of a type with no approved state is always held to it.
- The rule, its level, its scope, its exceptions and the way links are counted are those of the status views and baseline
  checks (`status.record_statuses`), so the answer at link time and the answer at approval cannot differ. The option is only
  an extra switch on whether the answer also blocks the link.
- A rule whose requirements all lack a maximum is not evaluated: it could not refuse, and the evaluation runs twice per link.
- Each project judges the ends it holds with its own rules; a link into a related project counts only where the project
  counts links across nesting (`cross_project`), as the status views do.
- The refusal names the rule and the requirement and carries the records the maximum is counted against; the gate names only
  those the person may open.
- Reading only: the check never writes, and an approved exception lifts the refusal because it turns the rule's state to
  excepted.

Dependencies: `status`, `rules`, `modules.seams`, `models`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import cast, func, or_, select
from sqlalchemy.dialects.postgresql import JSONPATH
from sqlalchemy.orm import Session, aliased

from app.models.project import Project
from app.modules import registry
from app.modules.seams import BlockingRecord, LinkGuard, LinkRefusal, ProposedLink
from app.modules.traceability import rule_tree, rules
from app.modules.traceability.enums import EnforcementPoint, RuleLevel, TraceabilityState
from app.modules.traceability.models import GovernanceProfile, GovernanceTraceabilityRule
from app.modules.traceability.status import record_statuses
from app.services import record_summaries
from app.services.lifecycles import approved_states_in

#: `(record type, record id, rule id, requirement path)`.
_LeafKey = tuple[str, uuid.UUID, uuid.UUID, str]


@dataclass(frozen=True)
class _Snapshot:
    """What the project's refusing rules counted for the link's records before the link existed.

    Attributes:
        ends: The records at the ends of the link that this project holds, by type.
        counts: The records each requirement counted, by record, rule and requirement.
    """

    ends: dict[str, list[uuid.UUID]]
    counts: dict[_LeafKey, int]


def _refusing(entry: rules.EffectiveRule) -> bool:
    """Whether a rule in effect may refuse a link: enabled, not hidden, Blocking, with the option on and with a requirement
    that has a maximum (a link can only add to a count, so a rule of minimums never refuses one)."""
    if not (entry.active and entry.rule.refuse_link and entry.rule.level == RuleLevel.REQUIRED.value):
        return False
    trees = rules.parsed(entry.rule)
    return trees is not None and any(leaf.maximum is not None for _path, leaf in rule_tree.leaves(trees[1]))


#: Matches a stored requirement tree that holds a requirement with a maximum, at any depth.
_HAS_MAXIMUM = "$.**.max ? (@ != null)"


@registry.lookup_memo
def may_apply(db: Session, project_id: uuid.UUID, scope: str) -> bool:
    """`PolicyResolver.may_apply` for `GovernanceSeam.LINK`: whether a rule of the project's organisation could refuse a link.

    The answer is conservative: it looks at every profile of the organisation and every project in it, whether or not the
    rule reaches this project, from one statement over request-cached tables.

    Args:
        db: Active session (read only).
        project_id: The project.
        scope: `link` asks about a link being made; any other scope is answered `True`.

    Returns:
        `False` when no enabled Blocking rule of the organisation has the option on and a requirement with a maximum; `True`
        otherwise.
    """
    if scope != "link":
        return True
    owner = aliased(Project)
    organization_id = select(Project.organization_id).where(Project.id == project_id).scalar_subquery()
    refusing = (
        select(GovernanceTraceabilityRule.id)
        .outerjoin(GovernanceProfile, GovernanceProfile.id == GovernanceTraceabilityRule.profile_id)
        .outerjoin(owner, owner.id == GovernanceTraceabilityRule.project_id)
        .where(
            GovernanceTraceabilityRule.refuse_link.is_(True),
            GovernanceTraceabilityRule.enabled.is_(True),
            GovernanceTraceabilityRule.level == RuleLevel.REQUIRED.value,
            func.jsonb_path_exists(GovernanceTraceabilityRule.requires, cast(_HAS_MAXIMUM, JSONPATH)),
            or_(GovernanceProfile.organization_id == organization_id, owner.organization_id == organization_id),
        )
    )
    return bool(db.scalar(select(refusing.exists())))


_APPROVAL_POINTS = frozenset({EnforcementPoint.MANUAL_APPROVAL.value, EnforcementPoint.AUTOMATED_APPROVAL.value})


def _approval_only(rule: GovernanceTraceabilityRule) -> bool:
    """Whether a rule is enforced at approvals and nowhere else."""
    return rule.enforce_at is not None and bool(rule.enforce_at) and set(rule.enforce_at) <= _APPROVAL_POINTS


def _awaiting_approval(db: Session, project_id: uuid.UUID, artefact_type: str, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """The records of a type that have not passed approval; empty for a type with no approved state.

    Args:
        db: Active session (read only).
        project_id: The project that holds the records.
        artefact_type: The type.
        ids: The records.

    Returns:
        The ids whose state is not an approved one.
    """
    approved = approved_states_in(db, project_id, artefact_type)
    if approved is None:
        return set()
    found = record_summaries.read_summaries(db, project_id, artefact_type, sorted(ids))
    return {i for i in ids if i in found and found[i].status not in approved}


def _ends(project_id: uuid.UUID, link: ProposedLink) -> dict[str, list[uuid.UUID]]:
    """The records at the ends of `link` that `project_id` holds, by type."""
    found: dict[str, list[uuid.UUID]] = defaultdict(list)
    if link.source_project_id == project_id:
        found[link.source_type].append(link.source_id)
    if link.target_project_id == project_id:
        found[link.target_type].append(link.target_id)
    return found


def _counts(
    db: Session, project: Project, ends: dict[str, list[uuid.UUID]],
) -> dict[_LeafKey, tuple[int, int | None, str, str, TraceabilityState, tuple[BlockingRecord, ...]]]:
    """The records each requirement of a refusing rule counts for each end:
    `(count, maximum, label, rule name, rule state, the records that stand in the way)`."""
    found: dict[_LeafKey, tuple[int, int | None, str, str, TraceabilityState, tuple[BlockingRecord, ...]]] = {}
    for artefact_type, ids in sorted(ends.items()):
        result = record_statuses(
            db, project, artefact_type, ids, viewer_id=None, levels=(RuleLevel.REQUIRED,), only=_refusing,
        )
        waiting: set[uuid.UUID] | None = None
        for record_id, record in result.records.items():
            for rule in record.rules:
                if _approval_only(rule.entry.rule):
                    if waiting is None:
                        waiting = _awaiting_approval(db, project.id, artefact_type, ids)
                    if record_id in waiting:
                        continue
                for leaf in rule.leaves:
                    found[(artefact_type, record_id, rule.entry.rule.id, leaf.path)] = (
                        leaf.count, leaf.maximum, leaf.label, rule.entry.rule.name, rule.state, leaf.blocking,
                    )
    return found


def before(db: Session, project_id: uuid.UUID, link: ProposedLink) -> _Snapshot | None:
    """`LinkGuard.before`: the counts of the refusing rules for the link's records, or `None` when no such rule applies.

    Args:
        db: Active session (read only).
        link: The link about to be made.
        project_id: The project that holds at least one end of it.

    Returns:
        A snapshot, or `None` when no refusing rule of the project has the type of an end as its source type.
    """
    project = db.get(Project, project_id)
    ends = _ends(project_id, link)
    if project is None or not ends:
        return None
    if not any(_refusing(e) and e.rule.source_type in ends for e in rules.effective_rules(db, project)):
        return None
    return _Snapshot(ends, {key: value[0] for key, value in _counts(db, project, ends).items()})


def refusal(db: Session, project_id: uuid.UUID, link: ProposedLink, snapshot: _Snapshot) -> LinkRefusal | None:
    """`LinkGuard.refusal`: the refusal of the link, or `None` to allow it.

    Args:
        db: Active session in which the link has been flushed.
        project_id: The project that holds at least one end of the link.
        link: The link that was made.
        snapshot: What `before` read.

    Returns:
        The refusal for the first requirement, in rule and record order, that the link pushes past its maximum in a rule the
        record does not meet and no approved exception covers; `None` when there is none. Its log carries the rule's id and
        the count against the maximum.
    """
    project = db.get(Project, project_id)
    if project is None:
        return None
    for key, (count, maximum, label, name, state, blocking) in sorted(
        _counts(db, project, snapshot.ends).items(), key=lambda item: (item[1][3], item[0][3], str(item[0][1])),
    ):
        if state != TraceabilityState.UNMET or maximum is None or count <= maximum or count <= snapshot.counts.get(key, 0):
            continue
        return LinkRefusal(
            message=(
                f'The link was refused by the traceability rule "{name}": "{label}" allows at most {maximum} '
                f"and this link would make {count}. Remove another link, ask for an approved exception or ask for the rule to change."
            ),
            log={"rule": str(key[2]), "requirement": key[3] or "root", "count": count, "maximum": maximum},
            check_name=name, record=(key[0], key[1]), blockers=blocking,
        )
    return None


GUARD = LinkGuard(before=before, refusal=refusal)


def resolve_project_policy(db: Session, project_id: uuid.UUID) -> LinkGuard | None:
    """`PolicyResolver.resolve_project` for `GovernanceSeam.LINK`: the guard, which judges each link from the rules in effect."""
    return GUARD
