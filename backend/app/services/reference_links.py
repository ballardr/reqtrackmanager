"""
Module: services.reference_links

Ordinary links that follow a field: a record that names other records in fields of its own (the options of a comparison, the
sources of its criteria) is linked to each of them, so the named record shows where it is used.

Responsibilities:
- `add_links`: links one record to those it names, skipping a pair already linked and saying which link a rule refused.
- `remove_links`: removes links made here, except one the project lets only a change request remove.

Design decisions:
- Naming a record is allowed or refused by the caller; a link is a consequence of it. So a link that a rule refuses (the
  organisation's link rules, a change request being required for an approved requirement, a governance policy) is left out
  and reported, and the naming stands. No rule is bypassed.
- The person's right to change the naming record is the caller's gate. They need no right to link the named one, because the
  link says only what the naming record says.
- Every rule is read once for all the records of a type and project, and links are written together, so naming a thousand
  records costs the statements of naming one. A governance policy counts links, so where one may apply each link is made and
  judged on its own.

Dependencies: `services.link_types`, `link_type_scope`, `link_gate`, `link_review`, `link_authoring.audit_link`,
`requirements`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping, Sequence

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import ArtefactType
from app.models.project import Project
from app.models.relationship import ArtefactLink
from app.models.requirement import RequirementVersion
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.modules.registry import ArtefactSummary, RecordRef, get_linkable_artefact_types
from app.modules.seams import GovernanceSeam, ProposedLink
from app.services import governance_seams, link_gate
from app.services.link_authoring import audit_link
from app.services.link_review import mark_new_link
from app.services.link_types import LinkRuleError, ensure_org_link_type, validate_link_allowed
from app.services.requirements import LOCKED_STATUSES, requires_change_request_for_links

_REQUIREMENT = ArtefactType.REQUIREMENT.value


def _held_by_change_request(db: Session, targets: Mapping[RecordRef, Project]) -> set[RecordRef]:
    """The approved requirements among `targets` whose project lets only a change request change their links."""
    ids = [record_id for artefact_type, record_id in targets if artefact_type == _REQUIREMENT]
    if not ids:
        return set()
    strict = {p.id: requires_change_request_for_links(db, p) for p in {p.id: p for p in targets.values()}.values()}
    if not any(strict.values()):
        return set()
    locked = db.scalars(  # query-order-ok: a set
        select(RequirementVersion.requirement_id).where(
            RequirementVersion.requirement_id.in_(ids), RequirementVersion.valid_to.is_(None),
            RequirementVersion.status.in_(LOCKED_STATUSES),
        )
    )
    return {(_REQUIREMENT, i) for i in locked if strict[targets[(_REQUIREMENT, i)].id]}


def _refused_by_rules(
    db: Session, project: Project, link_type: RequirementLinkTypeDefinition, source_type: str,
    targets: Mapping[RecordRef, Project],
) -> set[RecordRef]:
    """The targets whose type, project or requirement rules forbid the link."""
    linkable = get_linkable_artefact_types()
    verdicts: dict[tuple[str, uuid.UUID], bool] = {}
    for (artefact_type, _), home in targets.items():
        key = (artefact_type, home.id)
        if key in verdicts:
            continue
        verdicts[key] = artefact_type in linkable and not (home.id != project.id and home.is_archived)
        if verdicts[key]:
            try:
                validate_link_allowed(
                    db, link_type=link_type, source_type=source_type, target_type=artefact_type, project_id=project.id,
                    source_project_id=project.id, target_project_id=home.id,
                )
            except LinkRuleError:
                verdicts[key] = False
    refused = {ref for ref, home in targets.items() if not verdicts[(ref[0], home.id)]}
    return refused | _held_by_change_request(db, targets)


def add_links(
    db: Session, *, project: Project, actor_id: uuid.UUID, source: RecordRef, source_state: str, link_name: str,
    targets: Iterable[tuple[str, ArtefactSummary]], via: str,
) -> tuple[dict[RecordRef, uuid.UUID], set[RecordRef]]:
    """Links `source` to each of `targets` with the organisation's link type named `link_name`. Does not commit.

    Args:
        db: Active session.
        project: The project of `source`.
        actor_id: Who named the records.
        source: The naming record.
        source_state: Its state, for the review mark of a link to a record that left force.
        link_name: The forward name of a registered `LinkTypeSeed`.
        targets: `(artefact type, summary)` of records the person may view: of the project, of its organisation, or of an
            ancestor or descendant project.
        via: What made the link, for the audit event.

    Returns:
        `(created, refused)`: the id of each link made, by record, and the records a rule kept unlinked. A record already
        linked this way is in neither.
    """
    db.flush()
    summaries = {(artefact_type, s.id): s for artefact_type, s in targets if (artefact_type, s.id) != source}
    if not summaries:
        return {}, set()
    link_type = ensure_org_link_type(db, project.organization_id, link_name)
    already = {
        (artefact_type, record_id) for artefact_type, record_id in db.execute(  # query-order-ok: a set
            select(ArtefactLink.target_type, ArtefactLink.target_id).where(
                ArtefactLink.source_type == source[0], ArtefactLink.source_id == source[1],
                ArtefactLink.link_type_id == link_type.id, ArtefactLink.target_id.in_([i for _, i in summaries]),
            )
        )
    }
    homes = {project.id: project}
    others = {s.project_id for s in summaries.values() if s.project_id is not None} - set(homes)
    if others:
        homes.update({p.id: p for p in db.scalars(select(Project).where(Project.id.in_(others)))})  # query-order-ok: a map
    wanted = {ref: homes[s.project_id or project.id] for ref, s in summaries.items() if ref not in already}
    refused = _refused_by_rules(db, project, link_type, source[0], wanted)
    guarded = {
        project_id for project_id in {project.id, *(home.id for home in wanted.values())}
        if governance_seams.policy_may_apply(db, project_id, GovernanceSeam.LINK, link_gate.SCOPE)
    }

    made: dict[RecordRef, ArtefactLink] = {}
    for ref, home in wanted.items():
        if ref in refused:
            continue
        cross = home.id != project.id
        link = ArtefactLink(
            source_type=source[0], source_id=source[1], target_type=ref[0], target_id=ref[1], link_type_id=link_type.id,
            created_by=actor_id, source_project_id=project.id if cross else None, target_project_id=home.id if cross else None,
        )
        if guarded & {project.id, home.id}:
            gate = link_gate.begin(db, ProposedLink(
                source_type=source[0], source_id=source[1], source_project_id=project.id, target_type=ref[0],
                target_id=ref[1], target_project_id=home.id, link_type_id=link_type.id,
            ))
            try:
                with db.begin_nested():
                    db.add(link)
                    db.flush()
                    gate.assert_allowed(db)
            except HTTPException:
                refused.add(ref)
                continue
        else:
            db.add(link)
        made[ref] = link
    db.flush()
    for ref, link in made.items():
        mark_new_link(db, link, (("source", source_state), ("target", summaries[ref].status)))
        audit_link(db, link, action="created", actor_id=actor_id, projects=(project, wanted[ref]),
                   via_detail={"link_type_id": str(link_type.id), "via": via})
    return {ref: link.id for ref, link in made.items()}, refused


def remove_links(
    db: Session, *, project: Project, actor_id: uuid.UUID, link_ids: Sequence[uuid.UUID], via: str,
) -> set[RecordRef]:
    """Removes links `add_links` made. Does not commit.

    Args:
        db: Active session.
        project: The project of the naming record.
        actor_id: Who stopped naming the records.
        link_ids: The links.
        via: What removed the link, for the audit event.

    Returns:
        The records whose link stays, because their project lets only a change request remove a link of an approved
        requirement.
    """
    if not link_ids:
        return set()
    links = list(db.scalars(
        select(ArtefactLink).where(ArtefactLink.id.in_(link_ids)).order_by(ArtefactLink.created_at, ArtefactLink.id)
    ))
    homes = {project.id: project}
    others = {link.target_project_id for link in links if link.target_project_id is not None} - set(homes)
    if others:
        homes.update({p.id: p for p in db.scalars(select(Project).where(Project.id.in_(others)))})  # query-order-ok: a map
    targets = {
        (link.target_type, link.target_id): homes.get(link.target_project_id or project.id, project) for link in links
    }
    kept = _held_by_change_request(db, targets)
    for link in links:
        ref = (link.target_type, link.target_id)
        if ref in kept:
            continue
        audit_link(db, link, action="deleted", actor_id=actor_id, projects=(project, targets[ref]),
                   via_detail={"link_type_id": str(link.link_type_id), "via": via})
        db.delete(link)
    db.flush()
    return kept
