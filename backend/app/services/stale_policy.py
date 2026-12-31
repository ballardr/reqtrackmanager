"""
Module: services.stale_policy

The stale record policy: how many days without activity a record in a working state may go before a reminder and before
the automatic abandon, set by an organisation, a project and a governance profile, and the one rule that merges them.

Responsibilities:
- Store and read the organisation's and a project's threshold rows (`set_row`, `delete_row`, `list_rows`), validated
  against the registry, with one audit event per change.
- Merge the sources that apply to a record's owner into the thresholds in force (`resolve_thresholds`, `sources_for`).
- State why a record type has no threshold (`unsupported_reason`).

Design decisions:
- Off by default: no row at any source means no reminder and no automatic abandon.
- The shortest applying value wins across sources, so a project or an organisation can only shorten what a governance
  profile sets, never lengthen it (the rule the reinstate window uses). Within one source a row for a type replaces that
  source's row for every type.
- An automatic abandon always follows a reminder, so an abandon threshold is used only when a reminder threshold applies,
  and it is held at least one day after the reminder threshold.
- A project with no rows of its own follows its nearest ancestor's rows, as the other project-scoped definitions do.
- A record the organisation owns reads the organisation's rows only: it belongs to no project.
- A row names a registered record type that has a working state; a row that names an abandon threshold needs a type that
  can be abandoned.

Dependencies: `models.stale_policy`, `modules.registry`, `modules.seams`, `services.end_reasons`, `services.audit`.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.record_outcome import EndReasonDefinition
from app.models.stale_policy import ALL_TYPES, MAX_STALE_DAYS, OrganizationStalePolicy, ProjectStalePolicy
from app.modules.registry import get_lifecycles, get_not_abandonable_types, working_states
from app.modules.seams import GovernanceSeam, LifecyclePolicy
from app.services.audit import change_detail, log_event
from app.services.end_reasons import END_ABANDONED, offered_for
from app.services.project_hierarchy import get_project_chain_ids

SOURCE_PROFILE = "profile"
SOURCE_PROJECT = "project"
SOURCE_ORGANIZATION = "organization"
#: The sources in precedence order: on a tie the earlier source is named.
SOURCES: tuple[str, ...] = (SOURCE_PROFILE, SOURCE_PROJECT, SOURCE_ORGANIZATION)

AUDIT_ENTITY_TYPE = "stale_policy"


@dataclass(frozen=True)
class StaleRule:
    """One source's thresholds for a type (or for every type).

    Attributes:
        remind_after_days: Whole days before the reminder, or `None`.
        abandon_after_days: Whole days before the automatic abandon, or `None`.
        post_comment: Whether the reminder is also posted as a comment.
        abandon_reason_id: The organisation end reason the abandon names, or `None` for Inactive.
        names: The profile names behind the rule (empty for an organisation or project).
    """

    remind_after_days: int | None = None
    abandon_after_days: int | None = None
    post_comment: bool = False
    abandon_reason_id: uuid.UUID | None = None
    names: tuple[str, ...] = ()


@dataclass(frozen=True)
class StaleThresholds:
    """The thresholds in force for one record type of one owner.

    Attributes:
        remind_after_days: Whole days without activity before the reminder; `None` when no source sets one.
        abandon_after_days: Whole days before the automatic abandon; `None` for none (always later than the reminder).
        post_comment: Whether the reminder is also posted as a comment (any source asking for it).
        abandon_reason_id: The end reason the abandon names, `None` for the Inactive reason.
        remind_source / abandon_source: The source whose value won (`profile`, `project` or `organization`).
        profile_names: The names of the profiles behind a profile source.
    """

    remind_after_days: int | None = None
    abandon_after_days: int | None = None
    post_comment: bool = False
    abandon_reason_id: uuid.UUID | None = None
    remind_source: str | None = None
    abandon_source: str | None = None
    profile_names: tuple[str, ...] = ()

    @property
    def active(self) -> bool:
        """Whether any reminder applies (an abandon needs one)."""
        return self.remind_after_days is not None


#: `{record type or ALL_TYPES: rule}` of one source.
RuleSet = Mapping[str, StaleRule]


def unsupported_reason(artefact_type: str) -> str | None:
    """Why a record type has no stale threshold, or `None` when it has.

    Args:
        artefact_type: A registered record type or `ALL_TYPES`.
    """
    if artefact_type == ALL_TYPES:
        return None
    found = get_lifecycles().get(artefact_type)
    if found is None:
        return "The record type has no lifecycle."
    if not working_states(found[1]):
        return "The record type has no working state: it is in force when it is created."
    return None


def offered_reasons(db: Session, organization_id: uuid.UUID) -> list[EndReasonDefinition]:
    """The organisation's end reasons an automatic abandon may name, by name.

    Args:
        db: Active session (read only).
        organization_id: The organisation.
    """
    reasons = db.scalars(
        select(EndReasonDefinition).where(EndReasonDefinition.organization_id == organization_id)
        .order_by(EndReasonDefinition.name, EndReasonDefinition.id)
    ).all()
    return [r for r in reasons if offered_for(r.kind, END_ABANDONED, r.end_kind)]


def stale_types() -> list[tuple[str, str, bool]]:
    """The record types a threshold may be set for, as `(type, label, can_abandon)`, every type (`*`) first then by label."""
    blocked = get_not_abandonable_types()
    found = [
        (artefact_type, definition.label, artefact_type not in blocked)
        for artefact_type, (_module_key, definition) in get_lifecycles().items()
        if working_states(definition) and definition.access is not None
    ]
    found.sort(key=lambda item: item[1].casefold())
    return [(ALL_TYPES, "Every record type", True), *found]


def validate_row(
    db: Session, organization_id: uuid.UUID, artefact_type: str, remind: int | None, abandon: int | None,
    reason_id: uuid.UUID | None,
) -> None:
    """Checks a row before it is stored (the rows of an organisation, a project and a governance profile share these rules).

    Raises:
        HTTPException: 404 unknown type; 422 for a type with no working state, no reminder threshold, a threshold out of range, an abandon not
            later than the reminder, an abandon for a type that cannot be abandoned or a reason
            that is not an organisation reason offered for an abandon.
    """
    if artefact_type != ALL_TYPES and artefact_type not in get_lifecycles():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Record type not found.")
    reason = unsupported_reason(artefact_type)
    if reason is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, reason)
    if remind is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "A reminder threshold is required; remove the row to turn the policy off."
        )
    for name, value in (("reminder", remind), ("abandon", abandon)):
        if value is not None and not 1 <= value <= MAX_STALE_DAYS:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"The {name} threshold is between 1 and {MAX_STALE_DAYS} days."
            )
    if abandon is not None:
        if abandon <= remind:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "The abandon threshold must be later than the reminder threshold."
            )
        if artefact_type in get_not_abandonable_types():
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"This record type cannot be abandoned: {get_not_abandonable_types()[artefact_type]}"
            )
    if reason_id is not None:
        definition = db.get(EndReasonDefinition, reason_id)
        if definition is None or definition.organization_id != organization_id or not offered_for(
            definition.kind, END_ABANDONED, definition.end_kind
        ):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "The reason must be one of the organisation's reasons for an abandoned record."
            )
        if abandon is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A reason applies to an automatic abandon only.")


def _as_rule(row: OrganizationStalePolicy | ProjectStalePolicy) -> StaleRule:
    """The rule a stored row states."""
    return StaleRule(
        remind_after_days=row.remind_after_days, abandon_after_days=row.abandon_after_days,
        post_comment=row.post_comment, abandon_reason_id=row.abandon_reason_id,
    )


def organization_rules(db: Session, organization_id: uuid.UUID) -> dict[str, StaleRule]:
    """The organisation's rows by record type."""
    return {
        row.artefact_type: _as_rule(row) for row in db.scalars(
            select(OrganizationStalePolicy).where(OrganizationStalePolicy.organization_id == organization_id)
            .order_by(OrganizationStalePolicy.artefact_type)
        )
    }


def project_rules(db: Session, project_id: uuid.UUID) -> dict[str, StaleRule]:
    """The rows of the nearest project (the project itself, else its nearest ancestor) that has any."""
    chain = get_project_chain_ids(db, project_id)
    rows: dict[uuid.UUID, dict[str, StaleRule]] = {}
    for row in db.scalars(
        select(ProjectStalePolicy).where(ProjectStalePolicy.project_id.in_(chain)).order_by(ProjectStalePolicy.artefact_type)
    ):
        rows.setdefault(row.project_id, {})[row.artefact_type] = _as_rule(row)
    for project in chain:
        if project in rows:
            return rows[project]
    return {}


def profile_rules(db: Session, project_id: uuid.UUID) -> dict[str, StaleRule]:
    """The rules the governance profiles that apply to the project ask for (none when Governance is off)."""
    from app.services.governance_seams import resolve_project_policy

    policy = resolve_project_policy(db, project_id, GovernanceSeam.LIFECYCLE)
    if not isinstance(policy, LifecyclePolicy):
        return {}
    return {
        artefact_type: StaleRule(
            remind_after_days=rule.remind_after_days, abandon_after_days=rule.abandon_after_days,
            post_comment=rule.post_comment, abandon_reason_id=rule.abandon_reason_id, names=rule.sources,
        )
        for artefact_type, rule in policy.stale.items()
    }


def sources_for(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> list[tuple[str, RuleSet]]:
    """The rule sets that apply to a record's owner, in precedence order.

    Args:
        db: Active session (read only).
        organization_id: The owning organisation.
        project_id: The owning project, `None` for a record the organisation owns (only the organisation's rows apply).
    """
    sources: list[tuple[str, RuleSet]] = []
    if project_id is not None:
        sources.append((SOURCE_PROFILE, profile_rules(db, project_id)))
        sources.append((SOURCE_PROJECT, project_rules(db, project_id)))
    sources.append((SOURCE_ORGANIZATION, organization_rules(db, organization_id)))
    return sources


def _rule_of(rules: RuleSet, artefact_type: str) -> StaleRule | None:
    """A source's rule for a type: its own row, else its row for every type."""
    return rules.get(artefact_type) or rules.get(ALL_TYPES)


def resolve_thresholds(sources: Sequence[tuple[str, RuleSet]], artefact_type: str) -> StaleThresholds:
    """Merges the sources into the thresholds in force for a record type.

    The shortest threshold wins, a tie going to the earlier source; the reminder comment is posted when any source asks;
    the abandon reason is the one of the source whose abandon threshold won. An abandon with no reminder is dropped, and one
    that is not later than the reminder is held one day after it.

    Args:
        sources: `(source, rules)` in precedence order (`sources_for`).
        artefact_type: The registered record type.
    """
    remind: tuple[int, str] | None = None
    abandon: tuple[int, str, uuid.UUID | None] | None = None
    comment = False
    names: list[str] = []
    for source, rules in sources:
        rule = _rule_of(rules, artefact_type)
        if rule is None:
            continue
        comment = comment or rule.post_comment
        if rule.remind_after_days is not None and (remind is None or rule.remind_after_days < remind[0]):
            remind = (rule.remind_after_days, source)
        if rule.abandon_after_days is not None and (abandon is None or rule.abandon_after_days < abandon[0]):
            abandon = (rule.abandon_after_days, source, rule.abandon_reason_id)
        if source == SOURCE_PROFILE:
            names.extend(rule.names)
    if remind is None:
        return StaleThresholds()
    abandon_days = None if abandon is None else max(abandon[0], remind[0] + 1)
    return StaleThresholds(
        remind_after_days=remind[0], abandon_after_days=abandon_days, post_comment=comment,
        abandon_reason_id=None if abandon is None else abandon[2], remind_source=remind[1],
        abandon_source=None if abandon is None else abandon[1], profile_names=tuple(dict.fromkeys(names)),
    )


def thresholds_for(
    db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None, artefact_type: str,
) -> StaleThresholds:
    """The thresholds in force for one record type of one owner (`sources_for` then `resolve_thresholds`)."""
    return resolve_thresholds(sources_for(db, organization_id, project_id), artefact_type)


def _row_for(
    db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None, artefact_type: str,
) -> OrganizationStalePolicy | ProjectStalePolicy | None:
    """The stored row of the tier for a type."""
    if project_id is None:
        return db.scalar(select(OrganizationStalePolicy).where(
            OrganizationStalePolicy.organization_id == organization_id, OrganizationStalePolicy.artefact_type == artefact_type,
        ))
    return db.scalar(select(ProjectStalePolicy).where(
        ProjectStalePolicy.project_id == project_id, ProjectStalePolicy.artefact_type == artefact_type,
    ))


def list_rows(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> list[OrganizationStalePolicy | ProjectStalePolicy]:
    """The stored rows of the tier (the organisation's, or the project's own), by record type."""
    if project_id is None:
        return list(db.scalars(
            select(OrganizationStalePolicy).where(OrganizationStalePolicy.organization_id == organization_id)
            .order_by(OrganizationStalePolicy.artefact_type)
        ))
    return list(db.scalars(
        select(ProjectStalePolicy).where(ProjectStalePolicy.project_id == project_id).order_by(ProjectStalePolicy.artefact_type)
    ))


def set_row(
    db: Session, *, organization_id: uuid.UUID, project_id: uuid.UUID | None, artefact_type: str, remind_after_days: int | None,
    abandon_after_days: int | None, post_comment: bool, abandon_reason_id: uuid.UUID | None, actor_id: uuid.UUID,
) -> OrganizationStalePolicy | ProjectStalePolicy:
    """Creates or replaces the tier's row for a record type (flushed, audited, not committed).

    A row always states a reminder threshold; removing the row (`delete_row`) is the one way to say "off".

    Args:
        db: Active session.
        organization_id: The organisation.
        project_id: The project for a project row, `None` for the organisation's.
        artefact_type: The registered record type, or `ALL_TYPES`.
        remind_after_days / abandon_after_days / post_comment / abandon_reason_id: The row's values.
        actor_id: The person changing it.

    Raises:
        HTTPException: As `validate_row`.
    """
    validate_row(db, organization_id, artefact_type, remind_after_days, abandon_after_days, abandon_reason_id)
    row = _row_for(db, organization_id, project_id, artefact_type)
    before = None if row is None else {
        "remind_after_days": row.remind_after_days, "abandon_after_days": row.abandon_after_days,
        "post_comment": row.post_comment, "has_reason": row.abandon_reason_id is not None,
    }
    if row is None:
        row = (
            OrganizationStalePolicy(organization_id=organization_id, artefact_type=artefact_type) if project_id is None
            else ProjectStalePolicy(project_id=project_id, artefact_type=artefact_type)
        )
        db.add(row)
    row.remind_after_days, row.abandon_after_days = remind_after_days, abandon_after_days
    row.post_comment, row.abandon_reason_id = post_comment, abandon_reason_id
    db.flush()
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=project_id or organization_id, action="updated", actor_id=actor_id,
        organization_id=organization_id, project_id=project_id,
        detail=change_detail(before, {
            "remind_after_days": remind_after_days, "abandon_after_days": abandon_after_days, "post_comment": post_comment,
            "has_reason": abandon_reason_id is not None,
        }, artefact_type=artefact_type),
    )
    return row


def delete_row(
    db: Session, *, organization_id: uuid.UUID, project_id: uuid.UUID | None, artefact_type: str, actor_id: uuid.UUID,
) -> bool:
    """Removes the tier's row for a type (audited, not committed).

    Returns:
        Whether a row existed.
    """
    row = _row_for(db, organization_id, project_id, artefact_type)
    if row is None:
        return False
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=project_id or organization_id, action="removed", actor_id=actor_id,
        organization_id=organization_id, project_id=project_id,
        detail=change_detail({
            "remind_after_days": row.remind_after_days, "abandon_after_days": row.abandon_after_days,
            "post_comment": row.post_comment,
        }, None, artefact_type=artefact_type),
    )
    db.delete(row)
    db.flush()
    return True
