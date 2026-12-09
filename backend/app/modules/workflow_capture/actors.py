"""
Module: modules.workflow_capture.actors

Lane actors: the record of another module a lane stands for, who may be named, who may be told of it, and the link kept
between a workflow and the records its lanes name.

Responsibilities:
- `options` and `require_nameable`: what a lane may name (`records.set_lane_actor` names it).
- `fill`: the actor of each lane as one reader may see it.
- `drawing_labels`: the words on each lane of a drawing.
- `forget_record`: clears the lanes that name a record being deleted.
- `sync_links`: makes the workflow's actor links those its lanes name. Every writer of lanes calls it.
- `link_details`: the lane names shown beside an actor link.
- `organization_owned`: which actors an organisation copy of a project workflow may keep.

Design decisions:
- A lane may name a record only if the person naming it can view it from where the workflow is. A project's workflow
  names what the project sees; an organisation's names only records the organisation owns.
- A reader who may not view an actor is told only that there is one. A drawing then writes the lane's name.
- The link is an ordinary link of a type with a dedicated endpoint, so it shows on both records' Links panels and is
  changed only by changing the lane. It is found by that property and its ends, so renaming the link type does not
  duplicate it.
- A file leaves a person's name out unless `services.record_policy` allows personal data for the person downloading; the
  record's code stands in its place.
- Other modules are reached through the registry only; a type is offered while its module is enabled.

Dependencies: `modules.registry`, core `code_rules`, `services.link_graph`, `relationships`, `link_types`, `record_policy`,
`codes`, `audit`; this module's `lane_labels`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.code_rules import split_record_label
from app.models.organization import Organization
from app.models.relationship import ArtefactLink
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.models.user import User
from app.modules.registry import (
    ArtefactSummary,
    get_artefact_type_label,
    list_artefact_summaries,
    organization_summaries_for_user,
    read_artefact_summaries_for_bundle,
    read_artefact_summary,
    restricts_organization_records,
)
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import (
    ACTOR_LINK_NAME,
    ACTOR_TYPES,
    PERSONAL_ACTOR_TYPES,
    WORKFLOW_ARTEFACT_TYPE,
)
from app.modules.workflow_capture.enums import LaneLabel
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.lane_labels import lane_label
from app.modules.workflow_capture.models import Workflow, WorkflowDiagram, WorkflowLane
from app.modules.workflow_capture.schemas import DiagramOut, LaneActorOut, LaneOut
from app.services.audit import log_event
from app.services.codes import display_code
from app.services.link_graph import ArtefactResolver
from app.services.link_types import ensure_org_link_type
from app.services.record_policy import tag_decisions
from app.services.relationships import create_link, delete_link

#: One actor reference.
Ref = tuple[str, uuid.UUID]

#: Longest text shown beside a link.
_DETAIL_MAX = 200

NOT_NAMEABLE = "That record cannot be named as an actor here."

#: The sensitivity tag of a person's name.
_PERSONAL = "personal"


def _by_type(refs: Iterable[Ref]) -> dict[str, set[uuid.UUID]]:
    """The ids of `refs` by record type, in the order of `ACTOR_TYPES`; a type that is not an actor type is left out."""
    wanted = set(refs)
    return {
        artefact_type: ids for artefact_type in ACTOR_TYPES
        if (ids := {record_id for kind, record_id in wanted if kind == artefact_type})
    }


def visible(db: Session, user: User, owner: RecordOwner, refs: Iterable[Ref]) -> dict[Ref, ArtefactSummary]:
    """The actors among `refs` that `user` may view from `owner`, in a number of statements set by the types.

    Args:
        owner: Where the reader is: a project, or the organisation.
    """
    wanted = _by_type(refs)
    if not wanted:
        return {}
    found: dict[Ref, ArtefactSummary] = {}
    if owner.project is None:
        for artefact_type, ids in wanted.items():
            for summary in organization_summaries_for_user(db, owner.organization_id, artefact_type, user, ids):
                if summary.project_id is None:
                    found[(artefact_type, summary.id)] = summary
        return found
    resolver = ArtefactResolver(db, owner.project, user.id)
    resolver.resolve(wanted)
    for artefact_type, ids in wanted.items():
        for record_id in ids:
            if (seen := resolver.visible((artefact_type, record_id))) is not None:
                found[(artefact_type, record_id)] = seen
        # A record shared with the person but not with the project, such as an architecture element they administer.
        missing = {i for i in ids if (artefact_type, i) not in found}
        if missing and restricts_organization_records(artefact_type):
            for summary in organization_summaries_for_user(db, owner.organization_id, artefact_type, user, missing):
                found[(artefact_type, summary.id)] = summary
    return found


def actor_out(ref: Ref, summary: ArtefactSummary | None) -> LaneActorOut:
    """The API shape of an actor; without a summary the reader is told only that there is one."""
    if summary is None:
        return LaneActorOut(locked=True)
    artefact_type = ref[0]
    code, name = split_record_label(summary.label)
    return LaneActorOut(
        type=artefact_type, id=summary.id, type_label=get_artefact_type_label(artefact_type), code=code or "", name=name,
        organization_id=summary.organization_id if summary.project_id is None else None,
    )


def fill(db: Session, user: User, owner: RecordOwner, diagrams: Sequence[DiagramOut]) -> None:
    """Fills in, for `user`, the actor of each lane, in place."""
    fill_lanes(db, user, owner, [lane for diagram in diagrams for lane in diagram.lanes])


def fill_lanes(db: Session, user: User, owner: RecordOwner, every: Sequence[LaneOut]) -> None:
    """`fill` for lanes on their own."""
    lanes = [lane for lane in every if lane.actor_ref is not None]
    found = visible(db, user, owner, [lane.actor_ref for lane in lanes if lane.actor_ref is not None])
    for lane in lanes:
        assert lane.actor_ref is not None
        lane.actor = actor_out(lane.actor_ref, found.get(lane.actor_ref))


def options(db: Session, user: User, owner: RecordOwner) -> list[LaneActorOut]:
    """The records a lane of `owner`'s workflow may name, by type and then code. Archived records are left out."""
    summaries: list[tuple[str, ArtefactSummary]] = []
    if owner.project is None:
        for artefact_type in ACTOR_TYPES:
            summaries += [
                (artefact_type, summary)
                for summary in organization_summaries_for_user(db, owner.organization_id, artefact_type, user)
                if summary.project_id is None and not summary.is_archived
            ]
    else:
        offered = [
            (artefact_type, summary.id)
            for artefact_type in ACTOR_TYPES
            for summary in list_artefact_summaries(db, owner.project.id, artefact_type)
        ]
        found = visible(db, user, owner, offered)
        summaries = [(ref[0], found[ref]) for ref in offered if ref in found and not found[ref].is_archived]
    order = {artefact_type: number for number, artefact_type in enumerate(ACTOR_TYPES)}
    return sorted(
        (actor_out((artefact_type, summary.id), summary) for artefact_type, summary in summaries),
        key=lambda a: (order[a.type or ""], a.code, str(a.id)),
    )


def require_nameable(db: Session, user: User, owner: RecordOwner, ref: Ref) -> None:
    """Refuses an actor `user` may not name for `owner`, with one answer for a hidden record and a missing one.

    Raises:
        RuleError: 404.
    """
    if not any((found.type, found.id) == ref for found in options(db, user, owner)):
        raise RuleError(NOT_NAMEABLE, 404)


@dataclass(frozen=True)
class FileLabels:
    """The words on the lanes of a drawing that leaves the application.

    Attributes:
        by_lane: `{lane id: words}` for every lane.
        included / omitted: The sensitivity tags the words hold, and those the policy kept out.
    """

    by_lane: dict[uuid.UUID, str]
    included: list[str]
    omitted: list[str]


def drawing_labels(db: Session, user: User, owner: RecordOwner, diagram: DiagramOut) -> FileLabels:
    """The lane words of a downloaded drawing of `diagram`, whose actors `fill` has already given for `user`.

    A person's name needs `services.record_policy` to allow personal data; their record's code stands in its place.
    """
    mode = diagram.lane_label
    shown = mode != LaneLabel.NAME.value
    allowed: bool | None = None
    labels: dict[uuid.UUID, str] = {}
    for lane in diagram.lanes:
        actor = lane.actor if shown else None
        text: str | None = None
        if actor is not None and not actor.locked:
            text = actor.name
            if actor.type in PERSONAL_ACTOR_TYPES:
                if allowed is None:
                    allowed = tag_decisions(db, user, owner.organization_id, owner.project_id)[_PERSONAL].allowed
                if not allowed:
                    text = _file_code(db, owner, actor)
        labels[lane.id] = lane_label(mode, lane.name, text)
    return FileLabels(labels, [_PERSONAL] if allowed else [], [_PERSONAL] if allowed is False else [])


def _file_code(db: Session, owner: RecordOwner, actor: LaneActorOut) -> str:
    """The code that stands for an actor in a file: qualified as an export qualifies it, never by a viewer's setting."""
    organization = db.get(Organization, owner.organization_id)
    assert organization is not None
    own = owner.project.code if owner.project is not None else None
    holder = organization.code if actor.organization_id is not None else own
    return display_code(
        actor.code, holder, own_project_code=own, enforced=organization.enforce_code_everywhere,
        organization_owned=actor.organization_id is not None,
    )


def _read(db: Session, owner: RecordOwner, refs: Iterable[Ref]) -> dict[Ref, ArtefactSummary]:
    """The records among `refs` that `owner` or its organisation holds, whether or not their module is on or they are
    shared with the project. It applies no visibility rule, so nothing of a summary is shown to a person."""
    found: dict[Ref, ArtefactSummary] = {}
    for artefact_type, ids in _by_type(refs).items():
        if owner.project is not None:
            for summary in read_artefact_summaries_for_bundle(db, owner.project, artefact_type, sorted(ids)):
                found[(artefact_type, summary.id)] = summary
        for record_id in sorted(ids):
            if (artefact_type, record_id) in found:
                continue
            other = read_artefact_summary(db, artefact_type, record_id)
            if other is not None and other.project_id is None and other.organization_id == owner.organization_id:
                found[(artefact_type, record_id)] = other
    return found


def existing(db: Session, owner: RecordOwner, refs: Iterable[Ref]) -> set[Ref]:
    """The records among `refs` that exist where the workflow may name them."""
    return set(_read(db, owner, refs))


def _audit_link(db: Session, owner: RecordOwner, actor: User, link: ArtefactLink, action: str) -> None:
    log_event(
        db, entity_type="artefact_link", entity_id=link.id, action=action, actor_id=actor.id,
        organization_id=owner.organization_id, project_id=owner.project_id,
        detail={
            "source_type": link.source_type, "source_id": str(link.source_id), "target_type": link.target_type,
            "target_id": str(link.target_id), "link_type_id": str(link.link_type_id), "via": "lane_actor",
        },
    )


def sync_links(db: Session, owner: RecordOwner, actor: User, workflow: Workflow) -> None:
    """Makes the links between the workflow and the records its lanes name exactly those. The caller commits.

    An existing link stays while a lane names its record, even one that can no longer be read.
    """
    db.flush()
    # query-order-ok: a set
    rows = db.execute(
        select(WorkflowLane.actor_type, WorkflowLane.actor_id)
        .join(WorkflowDiagram, WorkflowDiagram.id == WorkflowLane.diagram_id)
        .where(WorkflowDiagram.workflow_id == workflow.id, WorkflowLane.actor_id.is_not(None))
    ).tuples()
    wanted: set[Ref] = {(actor_type, actor_id) for actor_type, actor_id in rows if actor_type and actor_id}
    held = list(db.scalars(
        select(ArtefactLink)
        .join(RequirementLinkTypeDefinition, RequirementLinkTypeDefinition.id == ArtefactLink.link_type_id)
        .where(
            ArtefactLink.source_type == WORKFLOW_ARTEFACT_TYPE, ArtefactLink.source_id == workflow.id,
            ArtefactLink.target_type.in_(ACTOR_TYPES), RequirementLinkTypeDefinition.dedicated_endpoint.is_(True),
        )
        .order_by(ArtefactLink.created_at, ArtefactLink.id)
    ))
    linked: set[Ref] = set()
    for link in held:
        ref = (link.target_type, link.target_id)
        if ref in wanted:
            linked.add(ref)
            continue
        _audit_link(db, owner, actor, link, "deleted")
        delete_link(db, link)
    missing = wanted - linked
    if missing:
        link_type = ensure_org_link_type(db, owner.organization_id, ACTOR_LINK_NAME)
        for artefact_type, record_id in sorted(existing(db, owner, missing), key=lambda ref: (ref[0], str(ref[1]))):
            link = create_link(
                db, source_type=WORKFLOW_ARTEFACT_TYPE, source_id=workflow.id, target_type=artefact_type,
                target_id=record_id, link_type_id=link_type.id, created_by=actor.id, project_id=owner.project_id,
                enforce_rules=False,  # a fixed meaning: the lane, not a link rule, says what is named
            )
            _audit_link(db, owner, actor, link, "created")
    db.flush()


def forget_record(db: Session, artefact_type: str, record_id: uuid.UUID, actor_id: uuid.UUID) -> None:
    """`ModuleDefinition.on_record_deleted`: no lane keeps naming a record that is deleted for good. The deleting
    code removes the links."""
    if artefact_type not in ACTOR_TYPES:
        return
    rows = db.execute(
        select(WorkflowLane, Workflow)
        .join(WorkflowDiagram, WorkflowDiagram.id == WorkflowLane.diagram_id)
        .join(Workflow, Workflow.id == WorkflowDiagram.workflow_id)
        .where(WorkflowLane.actor_type == artefact_type, WorkflowLane.actor_id == record_id)
        .order_by(WorkflowLane.id)
    ).all()
    for lane, workflow in rows:
        lane.actor_type = lane.actor_id = None
        log_event(
            db, entity_type=WORKFLOW_ARTEFACT_TYPE, entity_id=workflow.id, action="lane_updated", actor_id=actor_id,
            organization_id=workflow.organization_id, project_id=workflow.project_id,
            detail={"lane_id": str(lane.id), "actor_cleared": "record_deleted"},
        )
    db.flush()


def link_details(
    db: Session, links: Sequence[tuple[uuid.UUID, uuid.UUID, str, uuid.UUID]],
) -> dict[uuid.UUID, str]:
    """`ModuleDefinition.link_detail_providers` for a workflow's actor links: the lanes that name the record.

    Args:
        links: `(link id, workflow id, record type, record id)`.

    Returns:
        `{link id: "Lane: Customer"}` for each link a lane accounts for.
    """
    rows = db.execute(
        select(WorkflowDiagram.workflow_id, WorkflowLane.actor_type, WorkflowLane.actor_id, WorkflowLane.name)
        .join(WorkflowDiagram, WorkflowDiagram.id == WorkflowLane.diagram_id)
        .where(
            WorkflowDiagram.workflow_id.in_([workflow_id for _, workflow_id, _, _ in links]),
            WorkflowLane.actor_id.is_not(None),
        )
        .order_by(WorkflowDiagram.position, WorkflowDiagram.id, WorkflowLane.position, WorkflowLane.id)
    ).all()
    names: dict[tuple[uuid.UUID, str, uuid.UUID], list[str]] = {}
    for workflow_id, actor_type, actor_id, name in rows:
        held = names.setdefault((workflow_id, actor_type, actor_id), [])
        if name not in held:
            held.append(name)
    details: dict[uuid.UUID, str] = {}
    for link_id, workflow_id, target_type, target_id in links:
        lanes = names.get((workflow_id, target_type, target_id))
        if lanes:
            text = f"{'Lane' if len(lanes) == 1 else 'Lanes'}: {', '.join(lanes)}"
            details[link_id] = text if len(text) <= _DETAIL_MAX else f"{text[:_DETAIL_MAX - 1]}…"
    return details


def organization_owned(db: Session, owner: RecordOwner, refs: Iterable[Ref]) -> set[Ref]:
    """The actors among `refs`, named from `owner`, that the organisation itself owns."""
    return {ref for ref, summary in _read(db, owner, refs).items() if summary.project_id is None}
