"""
Module: modules.stakeholders.rule_conditions

What a traceability rule may ask of an Engagement at the other end of a link, registered as
`ModuleDefinition.rule_target_conditions`.

Responsibilities:
- Judge many engagements at once for four conditions: covers a Persona, includes a Stakeholder group, is facilitated by a
  person or group, has taken place.
- Offer and name the Personas and Stakeholder groups a rule may name.

Design decisions:
- A Persona is covered as the engagement's own page lists it: recorded as covered, represented by a Stakeholder who took part
  or, while the Research extras are on, represented by an anonymous participant.
- A group is included when it, or a group beneath it, is the audience or holds a Stakeholder who took part. Membership is
  today's, as everywhere groups are read.
- A facilitator is matched as recorded: a member who facilitated alone is not the group facilitating.
- An engagement has taken place when its date is the caller's day or earlier (`services.client_date.effective_today`).

Dependencies: this module's models, `engagements`, `groups`, `service`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence

from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.relationship import ArtefactLink
from app.modules.registry import dropped_states, is_module_subcomponent_enabled
from app.modules.seams import RuleReference, RuleReferenceSource, RuleTargetCondition
from app.modules.stakeholders import engagements as eng
from app.modules.stakeholders import groups as grp
from app.modules.stakeholders.models import (
    Engagement,
    EngagementAnonymousParticipant,
    EngagementFacilitator,
    Persona,
    PersonaVersion,
    StakeholderGroup,
    StakeholderGroupMember,
)
from app.modules.stakeholders.service import (
    PERSONA_ARTEFACT_TYPE,
    REPRESENTS_FORWARD,
    STAKEHOLDER_ARTEFACT_TYPE,
    STAKEHOLDERS_MODULE_KEY,
    link_type_id_if_exists,
)
from app.services.client_date import effective_today

Named = Collection[tuple[str, uuid.UUID]]


def _linked(
    db: Session, organization_id: uuid.UUID, source_type: str, source_ids: Collection[uuid.UUID], target_type: str, forward: str,
) -> dict[uuid.UUID, set[uuid.UUID]]:
    """`{source: targets}` of the project's own links of one type from many records, in at most two statements."""
    type_id = link_type_id_if_exists(db, organization_id, forward) if source_ids else None
    found: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    if type_id is None:
        return found
    for source_id, target_id in db.execute(  # query-order-ok: collected into sets
        select(ArtefactLink.source_id, ArtefactLink.target_id).where(
            ArtefactLink.source_type == source_type, ArtefactLink.source_id.in_(source_ids),
            ArtefactLink.target_type == target_type, ArtefactLink.link_type_id == type_id,
            ArtefactLink.source_project_id.is_(None),
        )
    ).tuples():
        found[source_id].add(target_id)
    return found


def _organization_id(db: Session, project_id: uuid.UUID) -> uuid.UUID | None:
    project = db.get(Project, project_id)
    return None if project is None else project.organization_id


def _participants(db: Session, organization_id: uuid.UUID, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, set[uuid.UUID]]:
    """The Stakeholders who took part in each engagement."""
    return _linked(db, organization_id, eng.ENGAGEMENT_ARTEFACT_TYPE, ids, STAKEHOLDER_ARTEFACT_TYPE, eng.PARTICIPANT_FORWARD)


def covers_persona(
    db: Session, project_id: uuid.UUID, artefact_type: str, ids: Collection[uuid.UUID], named: Named,
) -> set[uuid.UUID]:
    """`RuleTargetCondition.matches`: the engagements that cover any of the named Personas."""
    organization_id = _organization_id(db, project_id)
    wanted = {record_id for _type, record_id in named}
    if organization_id is None:
        return set()
    covered = _linked(db, organization_id, eng.ENGAGEMENT_ARTEFACT_TYPE, ids, PERSONA_ARTEFACT_TYPE, eng.COVERS_FORWARD)
    met = {i for i, personas in covered.items() if personas & wanted}
    participants = _participants(db, organization_id, ids)
    people = set().union(*participants.values())
    represents = _linked(db, organization_id, STAKEHOLDER_ARTEFACT_TYPE, people, PERSONA_ARTEFACT_TYPE, REPRESENTS_FORWARD)
    speaking = {i for i, personas in represents.items() if personas & wanted}
    met |= {i for i, present in participants.items() if present & speaking}
    if is_module_subcomponent_enabled(db, project_id, STAKEHOLDERS_MODULE_KEY, eng.RESEARCH_SUBCOMPONENT):
        met |= set(db.scalars(  # query-order-ok: collected into a set
            select(EngagementAnonymousParticipant.engagement_id).where(
                EngagementAnonymousParticipant.engagement_id.in_(ids), EngagementAnonymousParticipant.persona_id.in_(wanted),
            )
        ))
    return met


def includes_group(
    db: Session, project_id: uuid.UUID, artefact_type: str, ids: Collection[uuid.UUID], named: Named,
) -> set[uuid.UUID]:
    """`RuleTargetCondition.matches`: the engagements aimed at any of the named groups, or that a member of one took part in."""
    organization_id = _organization_id(db, project_id)
    if organization_id is None:
        return set()
    universe = grp.load_groups(db, organization_id, project_id)
    wanted = {group_id for _type, group_id in named}
    wanted |= set().union(*(grp.descendant_ids(universe, group_id) for group_id in wanted))
    audiences = _linked(db, organization_id, eng.ENGAGEMENT_ARTEFACT_TYPE, ids, grp.GROUP_ARTEFACT_TYPE, eng.AUDIENCE_FORWARD)
    met = {i for i, groups in audiences.items() if groups & wanted}
    participants = _participants(db, organization_id, ids)
    people = set().union(*participants.values())
    if people:
        members = set(db.scalars(  # query-order-ok: collected into a set
            select(StakeholderGroupMember.stakeholder_id).where(
                StakeholderGroupMember.group_id.in_(wanted), StakeholderGroupMember.stakeholder_id.in_(people),
            )
        ))
        met |= {i for i, present in participants.items() if present & members}
    return met


def facilitated_by(
    db: Session, project_id: uuid.UUID, artefact_type: str, ids: Collection[uuid.UUID], named: Named,
) -> set[uuid.UUID]:
    """`RuleTargetCondition.matches`: the engagements that list any of the named people or groups as a facilitator."""
    return set(db.scalars(  # query-order-ok: collected into a set
        select(EngagementFacilitator.engagement_id).where(
            EngagementFacilitator.engagement_id.in_(ids),
            or_(*(
                and_(EngagementFacilitator.facilitator_type == kind, EngagementFacilitator.facilitator_id == principal_id)
                for kind, principal_id in named
            )),
        )
    ))


def has_taken_place(
    db: Session, project_id: uuid.UUID, artefact_type: str, ids: Collection[uuid.UUID], named: Named,
) -> set[uuid.UUID]:
    """`RuleTargetCondition.matches`: the engagements dated the caller's day or earlier."""
    return set(db.scalars(  # query-order-ok: collected into a set
        select(Engagement.id).where(Engagement.id.in_(ids), Engagement.engagement_date <= effective_today())
    ))


# --- what a rule may name -------------------------------------------------------------------------


def _personas(db: Session, *where) -> list[RuleReference]:
    """Personas with their current names, by name."""
    dropped = dropped_states(PERSONA_ARTEFACT_TYPE)
    rows = db.execute(
        select(Persona.id, PersonaVersion.name, Persona.organization_id, Persona.project_id, cast(PersonaVersion.status, String))
        .join(PersonaVersion, and_(PersonaVersion.persona_id == Persona.id, PersonaVersion.valid_to.is_(None)))
        .where(*where).order_by(func.lower(PersonaVersion.name), Persona.id)
    ).tuples()
    return [RuleReference(i, name, org, project, ended=status in dropped) for i, name, org, project, status in rows]


def offered_personas(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> Sequence[RuleReference]:
    """`RuleReferenceSource.offered`: the organisation's Personas and, for a project, its own."""
    owned = Persona.organization_id == organization_id
    return _personas(db, owned if project_id is None else or_(owned, Persona.project_id == project_id))


def named_personas(db: Session, ids: Collection[uuid.UUID]) -> Mapping[uuid.UUID, RuleReference]:
    """`RuleReferenceSource.named` for Personas."""
    return {r.id: r for r in _personas(db, Persona.id.in_(ids))}


def _group_reference(group: StakeholderGroup, universe: dict[uuid.UUID, StakeholderGroup]) -> RuleReference:
    """A group named by its path ("Client > Acme"), since two branches may hold groups of one name."""
    path = [*reversed(grp.ancestor_chain(universe, group.id)), group]
    return RuleReference(group.id, " > ".join(g.name for g in path), group.organization_id, group.project_id)


def offered_groups(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> Sequence[RuleReference]:
    """`RuleReferenceSource.offered`: the organisation's Stakeholder groups and, for a project, its own."""
    universe = grp.load_groups(db, organization_id, project_id)
    return sorted((_group_reference(g, universe) for g in universe.values()), key=lambda r: (r.name.casefold(), str(r.id)))


def named_groups(db: Session, ids: Collection[uuid.UUID]) -> Mapping[uuid.UUID, RuleReference]:
    """`RuleReferenceSource.named` for Stakeholder groups. The ancestors are read one level at a time."""
    universe: dict[uuid.UUID, StakeholderGroup] = {}
    wanted = set(ids)
    while wanted:
        rows = db.scalars(select(StakeholderGroup).where(StakeholderGroup.id.in_(wanted))).all()  # query-order-ok: keyed by id
        universe.update({g.id: g for g in rows})
        wanted = {g.parent_group_id for g in rows if g.parent_group_id is not None} - set(universe)
    return {i: _group_reference(universe[i], universe) for i in ids if i in universe}


CONDITIONS: tuple[RuleTargetCondition, ...] = (
    RuleTargetCondition(
        key="engagement_covers_persona", label="Covers persona",
        help=(
            "Counts an Engagement only when it covers at least one of the Personas chosen: recorded as covered, or represented "
            "by a participant."
        ),
        phrase="covers persona", unmet="does not cover persona", artefact_types=(eng.ENGAGEMENT_ARTEFACT_TYPE,),
        matches=covers_persona, references=RuleReferenceSource(PERSONA_ARTEFACT_TYPE, offered_personas, named_personas),
    ),
    RuleTargetCondition(
        key="engagement_includes_group", label="Includes stakeholder group",
        help=(
            "Counts an Engagement only when at least one of the groups chosen, or a group beneath it, is the audience or has a "
            "member who took part."
        ),
        phrase="includes stakeholder group", unmet="does not include stakeholder group",
        artefact_types=(eng.ENGAGEMENT_ARTEFACT_TYPE,), matches=includes_group,
        references=RuleReferenceSource(grp.GROUP_ARTEFACT_TYPE, offered_groups, named_groups),
    ),
    RuleTargetCondition(
        key="engagement_facilitated_by", label="Facilitated by",
        help=(
            "Counts an Engagement only when at least one of the people or groups chosen is listed as its facilitator. A member "
            "who facilitated alone does not count as the group."
        ),
        phrase="is facilitated by", unmet="is not facilitated by", artefact_types=(eng.ENGAGEMENT_ARTEFACT_TYPE,),
        matches=facilitated_by, names_principals=True,
    ),
    RuleTargetCondition(
        key="engagement_has_taken_place", label="Has taken place",
        help="Counts an Engagement only when its date is today or earlier, so one that is planned does not count.",
        phrase="has taken place", unmet="has not taken place", artefact_types=(eng.ENGAGEMENT_ARTEFACT_TYPE,),
        matches=has_taken_place,
    ),
)
