"""
Module: modules.traceability.link_review_policy

The link review policy of governance: what happens to a record's links when the record at their other end leaves force
(withdrawn, rejected, cancelled or archived), set by a governance profile or by a project. Registered as the
`GovernanceSeam.LINK_REVIEW` resolver, a profile contributor and a project bundle entry.

Responsibilities:
- Replace a profile's or a project's rows (`set_profile_rules`, `set_project_rules`), validating the record types and link
  types and recording one audit event each (type and link type keys and the three switches, never record content).
- Answer the core `GovernanceSeam.LINK_REVIEW` for a project (`resolve_project_policy`).
- Describe a profile's rows and a project's effective policy with where each row came from (`profile_rules`,
  `project_policy`), for the screens.
- Count, export and import a profile's rows (`count_rows`, `export_rows`, `import_rows`) and a project's own rows.

Design decisions:
- A row is `(dependant type, link type)` with three switches: the review is required, the link stops counting, the owner
  and managers are told. A null type or link type covers every one, so one row can say "every link of every record".
- A policy only tightens: the rows of every applicable profile and of the project's policy are all kept, and a link is
  reviewed, not counted or announced if any matching row says so. The notice is on unless every matching row that states a
  value says off (`modules.seams.LinkReviewPolicy.effect`).
- A project's own rows replace its nearest ancestor's as a whole (the effective-set rule Action Types use); `None` means the
  project follows the ancestor. Which profiles apply is `profile_resolution`'s decision.
- Link types travel in bundles by their forward name, record types by key.
- Import writes a project's rows without per-row audit events: the import itself is the recorded act.

Dependencies: `profile_resolution`, `services.project_definitions`, `services.project_hierarchy`, `modules.registry`, `models`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.modules import registry
from app.modules.seams import LinkReviewPolicy, LinkReviewRule
from app.modules.traceability._shared import LINK_REVIEW_DEFINITION_KIND, removal_actor_id
from app.modules.traceability.models import GovernanceLinkReviewPolicy, GovernanceProfile
from app.modules.traceability.profile_resolution import applicable_profiles
from app.services import project_definitions
from app.services.audit import change_detail, log_event

PROFILE_AUDIT_ENTITY_TYPE = "governance_profile"
PROJECT_AUDIT_ENTITY_TYPE = "governance_link_review_policy"
KIND_LINK_REVIEW = "link_review"
PROJECT_ROWS_KEY = "governance_link_review_policies"
#: The most rows one owner holds.
MAX_RULES = 100


@dataclass(frozen=True)
class SourcedRule:
    """A row of the effective policy with where it came from.

    Attributes:
        rule: The row.
        source: The name of a profile, `"project"` or `"parent_project"`.
    """

    rule: LinkReviewRule
    source: str


@dataclass(frozen=True)
class ProjectLinkReview:
    """A project's link review policy.

    Attributes:
        own: The project's own rows, `None` when it has none (it follows the nearest ancestor's).
        inherited_from: Name of the ancestor project whose rows apply, `None` otherwise.
        effective: Every row that applies, with its source.
    """

    own: list[LinkReviewRule] | None
    inherited_from: str | None
    effective: list[SourcedRule]


def _rule(row: GovernanceLinkReviewPolicy) -> LinkReviewRule:
    return LinkReviewRule(
        artefact_type=row.artefact_type, link_type_id=row.link_type_id, review_required=row.review_required,
        not_valid=row.not_valid, notify=row.notify,
    )


def _order_key(rule: LinkReviewRule) -> tuple[str, str]:
    return (rule.artefact_type or "", str(rule.link_type_id or ""))


def _values(rules: Sequence[LinkReviewRule] | None) -> list[dict[str, Any]] | None:
    """Rows as the audit trail records them (types and link type ids, never a name)."""
    if rules is None:
        return None
    return [
        {
            "artefact_type": r.artefact_type, "link_type_id": str(r.link_type_id) if r.link_type_id else None,
            "review_required": r.review_required, "not_valid": r.not_valid, "notify": r.notify,
        }
        for r in sorted(rules, key=_order_key)
    ]


def _validated(db: Session, rules: Sequence[LinkReviewRule], *, organization_id: uuid.UUID) -> list[LinkReviewRule]:
    """`rules` after checking the types and link types and that no pair repeats.

    Raises:
        HTTPException: 404 for a record type that cannot be linked or a link type the organisation does not have or that
            belongs to its own action; 422 for a repeated pair or too many rows.
    """
    if len(rules) > MAX_RULES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"A policy has at most {MAX_RULES} rows.")
    linkable = registry.get_linkable_artefact_types()
    link_types = {
        row.id: row for row in db.scalars(
            select(RequirementLinkTypeDefinition).where(RequirementLinkTypeDefinition.organization_id == organization_id)
            .order_by(RequirementLinkTypeDefinition.id)
        )
    }
    seen: set[tuple[str | None, uuid.UUID | None]] = set()
    kept: list[LinkReviewRule] = []
    for rule in rules:
        if rule.artefact_type is not None:
            rule = replace(rule, artefact_type=registry.resolve_retired_type_name(rule.artefact_type))
        if rule.artefact_type is not None and rule.artefact_type not in linkable:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "That record type cannot be linked.")
        if rule.link_type_id is not None:
            link_type = link_types.get(rule.link_type_id)
            if link_type is None or link_type.dedicated_endpoint:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "That link type is not available for review policies.")
        key = (rule.artefact_type, rule.link_type_id)
        if key in seen:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A record type and link type pair appears once.")
        seen.add(key)
        if rule.review_required or rule.not_valid or rule.notify is not None:
            kept.append(rule)
    return kept


def _replace(
    db: Session, *, profile_id: uuid.UUID | None, project_id: uuid.UUID | None, rules: Sequence[LinkReviewRule] | None,
) -> None:
    """Makes the owner's rows exactly `rules` (`None` removes them all; flushed, not audited)."""
    column = GovernanceLinkReviewPolicy.profile_id if profile_id is not None else GovernanceLinkReviewPolicy.project_id
    db.execute(delete(GovernanceLinkReviewPolicy).where(column == (profile_id if profile_id is not None else project_id)))
    db.flush()
    for rule in sorted(rules or (), key=_order_key):
        db.add(GovernanceLinkReviewPolicy(
            profile_id=profile_id, project_id=project_id, artefact_type=rule.artefact_type, link_type_id=rule.link_type_id,
            review_required=rule.review_required, not_valid=rule.not_valid, notify=rule.notify,
        ))
    db.flush()


def _stored(db: Session, *, profile_id: uuid.UUID | None, project_id: uuid.UUID | None) -> list[LinkReviewRule] | None:
    """The owner's stored rows, `None` when it has none."""
    column = GovernanceLinkReviewPolicy.profile_id if profile_id is not None else GovernanceLinkReviewPolicy.project_id
    rows = list(db.scalars(
        select(GovernanceLinkReviewPolicy).where(column == (profile_id if profile_id is not None else project_id))
        .order_by(GovernanceLinkReviewPolicy.artefact_type, GovernanceLinkReviewPolicy.link_type_id, GovernanceLinkReviewPolicy.id)
    ))
    return [_rule(row) for row in rows] if rows else None


def set_profile_rules(
    db: Session, *, profile: GovernanceProfile, rules: Sequence[LinkReviewRule], actor_id: uuid.UUID,
) -> None:
    """Replaces the rows a profile gives.

    Args:
        db: Active session (not committed).
        profile: The profile.
        rules: The rows; none removes the profile's policy.
        actor_id: The acting user.

    Raises:
        HTTPException: as `_validated`.
    """
    valid = _validated(db, rules, organization_id=profile.organization_id)
    before = _stored(db, profile_id=profile.id, project_id=None)
    _replace(db, profile_id=profile.id, project_id=None, rules=valid)
    log_event(
        db, entity_type=PROFILE_AUDIT_ENTITY_TYPE, entity_id=profile.id, action="link_review_updated", actor_id=actor_id,
        organization_id=profile.organization_id,
        detail=change_detail({"rules": _values(before)}, {"rules": _values(valid or None)}, name=profile.name),
    )


def set_project_rules(
    db: Session, *, project: Project, rules: Sequence[LinkReviewRule] | None, actor_id: uuid.UUID,
) -> None:
    """Replaces the rows a project gives.

    Args:
        db: Active session (not committed).
        project: The project.
        rules: The rows; `None` or an empty list removes them so the project follows its nearest ancestor's.
        actor_id: The acting user.

    Raises:
        HTTPException: 409 for a project that may not define its own policy of the kind; otherwise as `_validated`.
    """
    if rules:
        project_definitions.require_may_define(db, project, LINK_REVIEW_DEFINITION_KIND)
    valid = _validated(db, rules or (), organization_id=project.organization_id)
    before = _stored(db, profile_id=None, project_id=project.id)
    _replace(db, profile_id=None, project_id=project.id, rules=valid)
    log_event(
        db, entity_type=PROJECT_AUDIT_ENTITY_TYPE, entity_id=project.id, action="updated", actor_id=actor_id,
        organization_id=project.organization_id, project_id=project.id,
        detail=change_detail({"rules": _values(before)}, {"rules": _values(valid or None)}),
    )


# --- reading -------------------------------------------------------------------------------------


def profile_rules(db: Session, profile: GovernanceProfile) -> list[LinkReviewRule]:
    """The rows a profile gives, ordered by record type then link type."""
    return _stored(db, profile_id=profile.id, project_id=None) or []


def _merge(db: Session, project_id: uuid.UUID, chain: Sequence[uuid.UUID]) -> tuple[list[SourcedRule], list[LinkReviewRule] | None, uuid.UUID | None]:
    """The rows that apply to the project with their sources, the project's own rows, and the ancestor whose rows apply.
    `chain` is the project's chain, nearest first, starting with the project itself."""
    applied = applicable_profiles(db, project_id)
    effective_projects = project_definitions.effective_chain(db, project_id, LINK_REVIEW_DEFINITION_KIND)
    owners = [a.profile_id for a in applied] + list(chain)
    rows = list(db.scalars(
        select(GovernanceLinkReviewPolicy).where(
            or_(GovernanceLinkReviewPolicy.profile_id.in_([a.profile_id for a in applied]),
                GovernanceLinkReviewPolicy.project_id.in_(chain))
        ).order_by(GovernanceLinkReviewPolicy.artefact_type, GovernanceLinkReviewPolicy.link_type_id, GovernanceLinkReviewPolicy.id)
    )) if owners else []
    by_owner: dict[uuid.UUID, list[LinkReviewRule]] = defaultdict(list)
    for row in rows:
        owner = row.profile_id if row.profile_id is not None else row.project_id
        if owner is not None:
            by_owner[owner].append(_rule(row))
    sourced: list[SourcedRule] = []
    for profile in applied:
        sourced.extend(SourcedRule(rule, profile.name) for rule in by_owner.get(profile.profile_id, ()))
    own = by_owner.get(project_id)
    ancestor: uuid.UUID | None = None
    for owner in effective_projects:
        if owner in by_owner:
            if owner != project_id:
                ancestor = owner
            sourced.extend(SourcedRule(rule, "project" if owner == project_id else "parent_project") for rule in by_owner[owner])
            break
    return sourced, own, ancestor


def resolve_project_policy(db: Session, project_id: uuid.UUID) -> LinkReviewPolicy | None:
    """`PolicyResolver.resolve_project` for `GovernanceSeam.LINK_REVIEW`: every row that applies to the project.

    Args:
        db: Active session (read only).
        project_id: The project.

    Returns:
        The rows of the profiles that apply and of the project's own policy (else the nearest ancestor's); `None` when
        there are none, so the default applies (the link is marked and the owner and managers are told).
    """
    from app.services.project_hierarchy import get_project_chain_ids

    sourced, _, _ = _merge(db, project_id, get_project_chain_ids(db, project_id))
    return LinkReviewPolicy(rules=tuple(item.rule for item in sourced)) if sourced else None


def project_policy(db: Session, project: Project) -> ProjectLinkReview:
    """A project's link review policy for the screen: its own rows, the ancestor it follows and every row in effect."""
    from app.services.project_hierarchy import get_project_chain_ids

    chain = get_project_chain_ids(db, project.id)
    sourced, own, ancestor = _merge(db, project.id, chain)
    name = None
    if ancestor is not None:
        name = db.scalar(select(Project.name).where(Project.id == ancestor))
    return ProjectLinkReview(own=own, inherited_from=name, effective=sourced)


def options(db: Session, organization_id: uuid.UUID) -> tuple[list[tuple[str, str]], list[RequirementLinkTypeDefinition]]:
    """What a row may name: the linkable record types (type key and label, ordered by label) and the organisation's link
    types that a person can handle (not dedicated), ordered by name."""
    types = sorted(
        ((t, registry.get_artefact_type_label(t)) for t in registry.get_linkable_artefact_types()), key=lambda item: item[1].casefold(),
    )
    link_types = list(db.scalars(
        select(RequirementLinkTypeDefinition).where(
            RequirementLinkTypeDefinition.organization_id == organization_id,
            RequirementLinkTypeDefinition.dedicated_endpoint.is_(False),
        ).order_by(RequirementLinkTypeDefinition.forward_name, RequirementLinkTypeDefinition.id)
    ))
    return types, link_types


# --- the profile contributor ---------------------------------------------------------------------


def count_rows(db: Session, profile_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
    """`ProfileContributor.count_rows`: per profile, the rows it gives."""
    return {
        profile_id: count
        for profile_id, count in db.execute(
            select(GovernanceLinkReviewPolicy.profile_id, func.count())
            .where(GovernanceLinkReviewPolicy.profile_id.in_(profile_ids))
            .group_by(GovernanceLinkReviewPolicy.profile_id)
        ).tuples()
        if profile_id is not None
    }


def _link_type_names(db: Session, organization_id: uuid.UUID) -> dict[uuid.UUID, str]:
    return dict(db.execute(
        select(RequirementLinkTypeDefinition.id, RequirementLinkTypeDefinition.forward_name)
        .where(RequirementLinkTypeDefinition.organization_id == organization_id)
    ).tuples().all())


def _export(db: Session, organization_id: uuid.UUID, rules: Sequence[LinkReviewRule]) -> list[dict[str, Any]]:
    """The rows as bundle entries ordered by type; the link type by its forward name."""
    names = _link_type_names(db, organization_id)
    return [
        {
            "artefact_type": r.artefact_type, "link_type": names.get(r.link_type_id) if r.link_type_id else None,
            "review_required": r.review_required, "not_valid": r.not_valid, "notify": r.notify,
        }
        for r in sorted(rules, key=lambda r: (r.artefact_type or "", names.get(r.link_type_id, "") if r.link_type_id else ""))
    ]


def export_rows(db: Session, profile_id: uuid.UUID) -> list[dict[str, Any]]:
    """`ProfileContributor.export_rows`: one `link_review` entry per row of the profile."""
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None:
        return []
    return [{"kind": KIND_LINK_REVIEW, **entry} for entry in _export(db, profile.organization_id, profile_rules(db, profile))]


def _import_rules(
    db: Session, entries: Sequence[Mapping[str, Any]], organization_id: uuid.UUID, warn: Callable[[str], None],
) -> list[LinkReviewRule]:
    """Bundle entries as rows. A record type that cannot be linked, a link type the organisation does not have and a
    repeated pair are reported through `warn` and left out."""
    linkable = registry.get_linkable_artefact_types()
    by_name = {
        row.forward_name.lower(): row for row in db.scalars(
            select(RequirementLinkTypeDefinition).where(RequirementLinkTypeDefinition.organization_id == organization_id)
            .order_by(RequirementLinkTypeDefinition.id)
        )
    }
    rules: list[LinkReviewRule] = []
    seen: set[tuple[str | None, uuid.UUID | None]] = set()
    for entry in entries:
        artefact_type = entry.get("artefact_type")
        if artefact_type is not None:
            artefact_type = registry.resolve_retired_type_name(artefact_type)
        if artefact_type is not None and artefact_type not in linkable:
            warn(f"A link review policy for {artefact_type} was not imported: the type cannot be linked here.")
            continue
        link_type_id = None
        name = entry.get("link_type")
        if name:
            link_type = by_name.get(str(name).lower())
            if link_type is None or link_type.dedicated_endpoint:
                warn(f"A link review policy for the link type {name} was not imported: the organisation has no such link type.")
                continue
            link_type_id = link_type.id
        if (artefact_type, link_type_id) in seen:
            warn("A repeated link review policy row was not imported.")
            continue
        seen.add((artefact_type, link_type_id))
        notify = entry.get("notify")
        rules.append(LinkReviewRule(
            artefact_type, link_type_id, bool(entry.get("review_required")), bool(entry.get("not_valid")),
            notify if isinstance(notify, bool) else None,
        ))
    return rules


def import_rows(db: Session, profile_id: uuid.UUID, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.import_rows`: writes the bundle's `link_review` entries into the profile, keeping the rows the
    profile already has for other pairs."""
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None:
        return
    entries = [e for e in rows if e.get("kind") == KIND_LINK_REVIEW]
    if len(entries) != len(rows):
        warn("A link review policy entry of an unknown kind was not imported.")
    incoming = _import_rules(db, entries, profile.organization_id, warn)
    given = {(r.artefact_type, r.link_type_id) for r in incoming}
    kept = [r for r in profile_rules(db, profile) if (r.artefact_type, r.link_type_id) not in given]
    _replace(db, profile_id=profile_id, project_id=None, rules=[*kept, *incoming])


def export_project_rows(db: Session, project: Project) -> list[dict[str, Any]]:
    """The project's own rows as bundle entries."""
    return _export(db, project.organization_id, _stored(db, profile_id=None, project_id=project.id) or [])


def import_project_rows(db: Session, project: Project, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """Writes the bundle's entries as the project's own rows."""
    if rows:
        _replace(db, profile_id=None, project_id=project.id, rules=_import_rules(db, rows, project.organization_id, warn))


def row_key(row: Mapping[str, Any]) -> str:
    """`ProfileContributor.row_key`: a row is identified by its record type and link type."""
    return f"{row.get('artefact_type') or '*'}|{(row.get('link_type') or '*')}"


def export_project(db: Session, project: Project) -> list[dict[str, Any]]:
    """`ProfileContributor.export_project`: the project's own rows in the profile row shape."""
    return [{"kind": KIND_LINK_REVIEW, **entry} for entry in export_project_rows(db, project)]


def remove_rows(db: Session, profile_id: uuid.UUID, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.remove_rows`: removes the profile's rows named by `rows` through `set_profile_rules`, so the
    removal is audited as on the screen."""
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None:
        return
    gone = {row_key(r) for r in rows}
    names = _link_type_names(db, profile.organization_id)
    keep = [
        r for r in profile_rules(db, profile)
        if row_key({"artefact_type": r.artefact_type, "link_type": names.get(r.link_type_id) if r.link_type_id else None}) not in gone
    ]
    try:
        set_profile_rules(db, profile=profile, rules=keep, actor_id=removal_actor_id())
    except HTTPException as error:
        warn(f"The link review policy was not changed: {error.detail}")


def remove_project(db: Session, project: Project, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.remove_project`: removes the project's own rows named by `rows` through `set_project_rules`."""
    gone = {row_key(r) for r in rows}
    names = _link_type_names(db, project.organization_id)
    own = _stored(db, profile_id=None, project_id=project.id) or []
    keep = [
        r for r in own
        if row_key({"artefact_type": r.artefact_type, "link_type": names.get(r.link_type_id) if r.link_type_id else None}) not in gone
    ]
    try:
        set_project_rules(db, project=project, rules=keep or None, actor_id=removal_actor_id())
    except HTTPException as error:
        warn(f"The link review policy was not changed: {error.detail}")
