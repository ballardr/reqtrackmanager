"""
Module: services.link_authoring

Generic link creation and removal for any artefact of a project: the one authorisation point for
`routers.artefact_links`' write endpoints.

Responsibilities:
- Offer the link types usable from an artefact (`usable_options`).
- Confirm a carried-over link or a link marked for review (`confirm_link_for_artefact`), under the same authority as removing it.
- Replace a marked link with a link to another record (`replace_link_for_artefact`).
- Create (`create_link_for_artefact`) and remove (`delete_link_for_artefact`) a link after checking: both ends
  are visible records of the project (module enabled, `view` held); the caller holds `link` or `manage` on the
  page artefact's type, or is a stakeholder, project administrator or manager linking a core record while no
  involved requirement is approved; the link type belongs to the organisation, is not dedicated, and its
  restriction and both ends' type rules allow it; and no approved requirement is linked where a change request
  is required.
- Ask the governance policy whether the link may be made (`services.link_gate`, `GovernanceSeam.LINK`) with the new link
  in a savepoint, so a refusal (409) leaves nothing behind even when the caller carries on.
- Share `require_page_artefact`, `related_project_or_404` and `linkable_types_for_project` with the finder in
  `services.link_browse`, so the picker never offers what creation would refuse.
- Link across nesting: with `other_project_id` the other end may be in an ancestor or descendant project the
  caller can open. Each end is resolved, permission-checked and change-request-gated in its own project, the
  link type's nesting scope decides the allowed direction (`services.link_nesting`), and the audit event is
  written in both projects.

Design decisions:
- `ArtefactResolver` (the link graph's visibility rule) is reused so authoring and display agree.
- Both ends of a requirement are change-request-gated, because a link on an approved requirement is what that
  rule protects. A symmetric link type counts a reversed pair as a duplicate.

Dependencies: `services.link_graph`, `link_types`, `link_nesting`, `relationships`, `requirements`, `audit`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.enums import CORE_ARTEFACT_TYPES, ArtefactType
from app.models.project import Project
from app.models.relationship import ArtefactLink
from app.models.requirement import Requirement
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.modules.registry import (
    ArtefactSummary,
    get_artefact_type_label,
    get_linkable_artefact_types,
    get_module_registry,
    get_not_linkable_types,
)
from app.modules.seams import ProposedLink
from app.services import link_gate, link_review, reading_terms
from app.services.audit import log_event
from app.services.link_graph import ArtefactResolver, is_locked_requirement
from app.services.link_nesting import is_link_live, related_projects
from app.services.link_type_scope import UNAVAILABLE_MESSAGE, assert_link_type_usable
from app.services.link_types import LinkRuleError, LinkTypeOption, list_usable_link_types
from app.services.relationships import create_link, delete_link, get_link_between
from app.services.requirements import get_current_version, is_locked, requires_change_request_for_links

_REQUIREMENT = ArtefactType.REQUIREMENT.value

#: The audit `authorised_by` value (and `require_link_authority` result) for linking by default role.
DEFAULT_ROLE_AUTHORITY = "role"

#: Stands in for a record that does not exist yet (the requirement a `new_requirement`
#: change request would create): the finder reads accept it as the page artefact so the
#: proposing form can search for link targets before the record exists. Never accepted by
#: a write; the caller must hold `link` or `manage` on the type, as for a real record.
DRAFT_ARTEFACT_ID = uuid.UUID(int=0)


@dataclass(frozen=True)
class CreatedLink:
    """A created link and how it reads from the page artefact's side."""

    link: ArtefactLink
    link_type: RequirementLinkTypeDefinition
    outgoing: bool
    other_type: str
    other: ArtefactSummary


def linkable_types_for_project(db: Session, project: Project) -> set[str]:
    """Linkable artefact types whose owning module is enabled for `project` (core types always)."""
    from app.modules.registry import is_module_enabled_for_project

    types = set(CORE_ARTEFACT_TYPES)
    for definition in get_module_registry().values():
        if definition.artefact_types and is_module_enabled_for_project(db, project.id, definition.key):
            types.update(definition.artefact_types)
    return types - set(get_not_linkable_types())


def related_project_or_404(db: Session, project: Project, user_id: uuid.UUID, other_project_id: uuid.UUID) -> Project:
    """The ancestor/descendant project the caller can open, else 404.

    The same answer for "does not exist", "not in this nesting chain" and "you cannot
    open it", so a probe learns nothing about projects it has no access to.

    Raises:
        HTTPException: 404 when `other_project_id` is not `project` or an ancestor or
            descendant of it that the caller can open (see `related_projects`).
    """
    related, _ = related_projects(db, project, user_id)
    for entry in related:
        if entry.project.id == other_project_id:
            return entry.project
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Linked record not found.")


def usable_options(
    db: Session, project: Project, artefact_type: str, other_type: str | None, other_project: Project | None = None
) -> list[LinkTypeOption]:
    """Link types usable from an artefact of `artefact_type` in `project`.

    Args:
        db: Active session (read only).
        project: The project; supplies the organisation and enabled modules.
        artefact_type: The page artefact's type.
        other_type: Narrow to options that can reach this type.
        other_project: The ancestor/descendant project of the other end (already
            authorised by the caller); `None` for the same project. Narrows the
            options to types whose nesting scope permits the pair, with the right
            orientation, and offers the artefact types enabled in that project.

    Returns:
        The usable options (dedicated types are never offered).
    """
    return list_usable_link_types(
        db, project, artefact_type, candidate_types=linkable_types_for_project(db, other_project or project),
        other_type=other_type, other_project=other_project,
    )


def gate_requirement(db: Session, project: Project, artefact_type: str, artefact_id: uuid.UUID, verb: str) -> None:
    """409 when `artefact_id` is an approved requirement and the project needs a change request for its links."""
    if artefact_type != _REQUIREMENT:
        return
    requirement = db.get(Requirement, artefact_id)
    if requirement is None:
        return
    if is_locked(get_current_version(db, requirement.id)) and requires_change_request_for_links(db, project):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"An approved requirement is involved and this project requires links to be {verb} via a change request.",
        )


def require_page_artefact(
    db: Session, resolver: ArtefactResolver, project: Project, artefact_type: str, artefact_id: uuid.UUID
) -> ArtefactSummary:
    """The page artefact's summary, or 404 unless it is a visible record of the project."""
    if artefact_type not in get_linkable_artefact_types():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artefact not found.")
    resolver.resolve({artefact_type: {artefact_id}})
    summary = resolver.visible((artefact_type, artefact_id))
    if summary is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artefact not found.")
    return summary


def require_finder_artefact(
    db: Session, resolver: ArtefactResolver, project: Project, artefact_type: str, artefact_id: uuid.UUID
) -> None:
    """Authorises the page artefact of a finder read (types, candidates, browse).

    Like `require_page_artefact`, but `DRAFT_ARTEFACT_ID` stands for a record not created
    yet and is accepted when the type is registered and the user may set links on it.

    Raises:
        HTTPException: 404 the type is unregistered or the artefact is not a visible record
            of the project; 403 a draft was named by a user who may not link that type.
    """
    if artefact_id == DRAFT_ARTEFACT_ID:
        if artefact_type not in get_linkable_artefact_types():
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Artefact not found.")
        require_link_authority(resolver, artefact_type)
        return
    require_page_artefact(db, resolver, project, artefact_type, artefact_id)


def require_link_authority(resolver: ArtefactResolver, artefact_type: str) -> str:
    """How the user may change `artefact_type` links in the project: `"manage"` or `"link"` (any
    state, approved included), or `"role"` (a stakeholder, project administrator or manager on a
    core type, only while no requirement involved is approved; see `require_unlocked_for_role`).

    Raises:
        HTTPException: 403 when none of them applies.
    """
    authority = resolver.link_authority(artefact_type)
    if authority is not None:
        return authority
    if resolver.has_default_link_role(artefact_type):
        return DEFAULT_ROLE_AUTHORITY
    raise HTTPException(
        status.HTTP_403_FORBIDDEN,
        f"You do not have permission to change {reading_terms.type_noun(get_artefact_type_label(artefact_type))} links.",
    )


def require_unlocked_for_role(
    db: Session, authority: str, ends: list[tuple[str, uuid.UUID]], *, adding: bool = True,
) -> None:
    """When the user links by default role alone, none of the `ends` may be an approved requirement.

    Holders of `link` or `manage` are not asked: the Link permission exists to link records in any
    state. Everyone else adds a link to an approved requirement through a change request; a change request
    cannot remove or confirm a link, so the refusal of those names the Link permission as the way forward.

    Args:
        db: Active session (read only).
        authority: The authority the person acts under.
        ends: The records at the two ends of the link.
        adding: `True` when the link is being added, `False` when it is removed or confirmed.

    Raises:
        HTTPException: 403 when `authority` is the default role and an end is approved.
    """
    if authority != DEFAULT_ROLE_AUTHORITY:
        return
    if any(is_locked_requirement(db, artefact_type, artefact_id) for artefact_type, artefact_id in ends):
        way_forward = (
            "otherwise propose the change in a change request."
            if adding
            else "a change request cannot remove or confirm a link, so ask a person who holds the Link permission."
        )
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"An approved requirement's links can be changed directly only with the Link permission; {way_forward}",
        )


def create_link_for_artefact(
    db: Session,
    *,
    project: Project,
    user_id: uuid.UUID,
    artefact_type: str,
    artefact_id: uuid.UUID,
    link_type_id: uuid.UUID,
    outgoing: bool,
    other_type: str,
    other_id: uuid.UUID,
    other_project_id: uuid.UUID | None = None,
) -> CreatedLink:
    """Links the page artefact to another record of the project, or of an ancestor or
    descendant project.

    Args:
        db: Active session; the link and audit event are added, not committed.
        project: The project the request is scoped to (membership already checked).
        user_id: The acting user.
        artefact_type / artefact_id: The page artefact; a retired record type name stands for the type that holds its
            records now.
        link_type_id: The link type to use.
        outgoing: True when the page artefact is the link's source.
        other_type / other_id: The record at the other end.
        other_project_id: The project of the other end when it is an ancestor or
            descendant of `project`; `None` (or `project`'s id) for the same project.

    Returns:
        The created link with the far end's summary.

    Raises:
        HTTPException: 404 an end is not a visible record of its project, or
            `other_project_id` is not a related project the caller can open; 403
            neither `link` nor `manage` held; 400 the link type is not usable (not available to the
            project, hidden, dedicated, a rule forbids the pair, or its nesting scope
            forbids this pair of projects) or it is a self-link or the other project is
            archived; 409 a duplicate, a change request is required for an
            approved requirement, or the governance policy refuses the link (`services.link_gate`).
    """
    from app.modules.registry import resolve_retired_type_name

    artefact_type, other_type = resolve_retired_type_name(artefact_type), resolve_retired_type_name(other_type)
    resolver = ArtefactResolver(db, project, user_id)
    page = require_page_artefact(db, resolver, project, artefact_type, artefact_id)
    authority = require_link_authority(resolver, artefact_type)
    if other_type not in get_linkable_artefact_types():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Linked record not found.")
    other_project = project
    other_resolver = resolver
    if other_project_id is not None and other_project_id != project.id:
        other_project = related_project_or_404(db, project, user_id, other_project_id)
        other_resolver = ArtefactResolver(db, other_project, user_id)
    other_resolver.resolve({other_type: {other_id}})
    other = other_resolver.visible((other_type, other_id))
    if other is None or (other_project is not project and other.project_id != other_project.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Linked record not found.")
    if other_project is not project and other_project.is_archived:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That project is archived, so it cannot take new links.")
    if (other_type, other_id) == (artefact_type, artefact_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A record cannot be linked to itself.")
    require_unlocked_for_role(db, authority, [(artefact_type, artefact_id), (other_type, other_id)])

    link_type = db.get(RequirementLinkTypeDefinition, link_type_id)
    if link_type is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, UNAVAILABLE_MESSAGE)
    try:
        assert_link_type_usable(db, project, link_type, enforce_offered=True)
    except LinkRuleError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if link_type.dedicated_endpoint:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f'"{link_type.forward_name}" links are made with their own action, not as a general link.',
        )
    source_type, source_id, target_type, target_id = (
        (artefact_type, artefact_id, other_type, other_id) if outgoing else (other_type, other_id, artefact_type, artefact_id)
    )
    gate_requirement(db, project, artefact_type, artefact_id, "added")
    gate_requirement(db, other_project, other_type, other_id, "added")
    if existing_duplicate(
        db, source_type=source_type, source_id=source_id, target_type=target_type, target_id=target_id,
        link_type=link_type,
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "These records are already linked this way.")
    page_project_id, far_project_id = project.id, other_project.id
    source_project_id = page_project_id if outgoing else far_project_id
    target_project_id = far_project_id if outgoing else page_project_id
    gate = link_gate.begin(db, ProposedLink(
        source_type=source_type, source_id=source_id, source_project_id=source_project_id,
        target_type=target_type, target_id=target_id, target_project_id=target_project_id, link_type_id=link_type.id,
    ))
    try:
        with db.begin_nested():
            link = create_link(
                db, source_type=source_type, source_id=source_id, target_type=target_type, target_id=target_id,
                link_type_id=link_type.id, created_by=user_id, project_id=project.id, enforce_offered=True,
                source_project_id=source_project_id, target_project_id=target_project_id,
            )
            gate.assert_allowed(db)
    except LinkRuleError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    link_review.mark_new_link(db, link, (
        ("source" if outgoing else "target", page.status),
        ("target" if outgoing else "source", other.status),
    ))
    audit_link(db, link, action="created", actor_id=user_id, projects=(project, other_project), via_detail={
        "link_type_id": str(link_type.id), "authorised_by": authority,
        **({"review_kind": link.review_kind} if link.review_kind else {}),
    })
    return CreatedLink(link=link, link_type=link_type, outgoing=outgoing, other_type=other_type, other=other)


def _touching_link_or_404(db: Session, link_id: uuid.UUID, artefact_type: str, artefact_id: uuid.UUID) -> ArtefactLink:
    """The link `link_id` when it has the page artefact at one end, else 404."""
    link = db.get(ArtefactLink, link_id)
    if link is None or (artefact_type, artefact_id) not in (
        (link.source_type, link.source_id), (link.target_type, link.target_id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found.")
    return link


def _other_end_project(
    db: Session, project: Project, user_id: uuid.UUID, link: ArtefactLink, artefact_type: str, artefact_id: uuid.UUID,
) -> Project:
    """The project of the far end of a link the page artefact is changing: `project` for a same-project link.

    Raises:
        HTTPException: 404 for a cross-level link unless the page end is in this project, the other end's project is one
            the caller can open and the other record is still visible there.
    """
    if link.source_project_id is None or link.target_project_id is None:
        return project
    page_is_source = (artefact_type, artefact_id) == (link.source_type, link.source_id)
    page_project_id, far_project_id = (
        (link.source_project_id, link.target_project_id) if page_is_source
        else (link.target_project_id, link.source_project_id)
    )
    if page_project_id != project.id or not is_link_live(db, link):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found.")
    try:
        other_project = related_project_or_404(db, project, user_id, far_project_id)
    except HTTPException as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found.") from exc
    far_type, far_id = (link.target_type, link.target_id) if page_is_source else (link.source_type, link.source_id)
    far_resolver = ArtefactResolver(db, other_project, user_id)
    far_resolver.resolve({far_type: {far_id}})
    if far_resolver.visible((far_type, far_id)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found.")
    return other_project


def confirm_link_for_artefact(
    db: Session,
    *,
    project: Project,
    user_id: uuid.UUID,
    artefact_type: str,
    artefact_id: uuid.UUID,
    link_id: uuid.UUID,
) -> None:
    """Confirms a carried-over link touching the page artefact: removes its `note`, so it reads as a link a person
    stands behind (a traceability rule no longer reports it as inherited), and the review mark of a link to a record that
    left force, so the link is kept as it is.

    Needs the same authority as removing the link, structural and dedicated links included, since the link itself does
    not change. For the same reason a project that sends link changes to approved requirements through a change request
    does not require one here; a person with only the default role still cannot touch an approved requirement's links.

    Args:
        db: Active session; the change and audit event are added, not committed.
        project: The project the request is scoped to (membership already checked).
        user_id: The acting user.
        artefact_type / artefact_id: The page artefact; the link must touch it.
        link_id: The link to confirm.

    Raises:
        HTTPException: 404 the artefact is not visible or the link does not touch it; 403 neither `link` nor `manage`
            held, or the default role and an end is approved; 409 the link carries no note and no review mark to confirm.
    """
    resolver = ArtefactResolver(db, project, user_id)
    require_page_artefact(db, resolver, project, artefact_type, artefact_id)
    authority = require_link_authority(resolver, artefact_type)
    link = _touching_link_or_404(db, link_id, artefact_type, artefact_id)
    other_project = _other_end_project(db, project, user_id, link, artefact_type, artefact_id)
    require_unlocked_for_role(
        db, authority, [(link.source_type, link.source_id), (link.target_type, link.target_id)], adding=False,
    )
    if link.note is None and link.review_end is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This link was not carried over and is not marked for review, so there is nothing to confirm.",
        )
    audit_link(db, link, action="link_confirmed", actor_id=user_id, projects=(project, other_project), via_detail={
        "note": link.note, "authorised_by": authority,
        **({"review_kind": link.review_kind, "review_state": link.review_state} if link.review_end else {}),
    })
    link.note = None
    link.review_end = link.review_kind = link.review_state = link.review_marked_at = None
    db.flush()


def replace_link_for_artefact(
    db: Session,
    *,
    project: Project,
    user_id: uuid.UUID,
    artefact_type: str,
    artefact_id: uuid.UUID,
    link_id: uuid.UUID,
    other_type: str,
    other_id: uuid.UUID,
    other_project_id: uuid.UUID | None = None,
) -> CreatedLink:
    """Replaces a link marked for review with a link of the same type and direction to another record.

    The page artefact is the record that depends on the one that left force. The new link goes through every check of
    `create_link_for_artefact` and the old one through every check of `delete_link_for_artefact`, in one transaction.

    Args:
        db: Active session; both changes and their audit events are added, not committed.
        project: The project the request is scoped to (membership already checked).
        user_id: The acting user.
        artefact_type / artefact_id: The page artefact, the record that depends on the one that left force.
        link_id: The marked link.
        other_type / other_id: The record the new link points to (a Superseded record's successor, for instance).
        other_project_id: The project of that record when it is an ancestor or descendant project's.

    Returns:
        The new link.

    Raises:
        HTTPException: 404 the artefact or link is not visible; 409 the link is not marked, or the page artefact is the
            record that left force; otherwise as `create_link_for_artefact` and `delete_link_for_artefact`.
    """
    link = _touching_link_or_404(db, link_id, artefact_type, artefact_id)
    if link.review_end is None or link.link_type_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This link is not marked for review, so there is nothing to replace.")
    if link_review.dependant_of(link) != (artefact_type, artefact_id):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Open the record that depends on the one that left force to replace this link.",
        )
    outgoing = (link.source_type, link.source_id) == (artefact_type, artefact_id)
    created = create_link_for_artefact(
        db, project=project, user_id=user_id, artefact_type=artefact_type, artefact_id=artefact_id,
        link_type_id=link.link_type_id, outgoing=outgoing, other_type=other_type, other_id=other_id,
        other_project_id=other_project_id,
    )
    delete_link_for_artefact(
        db, project=project, user_id=user_id, artefact_type=artefact_type, artefact_id=artefact_id, link_id=link_id,
    )
    return created


def delete_link_for_artefact(
    db: Session,
    *,
    project: Project,
    user_id: uuid.UUID,
    artefact_type: str,
    artefact_id: uuid.UUID,
    link_id: uuid.UUID,
) -> None:
    """Removes a link touching the page artefact.

    Args:
        db: Active session; the deletion and audit event are added, not committed.
        project: The project the request is scoped to (membership already checked).
        user_id: The acting user.
        artefact_type / artefact_id: The page artefact; the link must touch it.
        link_id: The link to remove.

    Raises:
        HTTPException: 404 the artefact is not visible or the link does not touch
            it; 403 neither `link` nor `manage` held; 400 the link is structural (untyped) or its type is dedicated; 409 an
            approved requirement is involved and a change request is required.
    """
    resolver = ArtefactResolver(db, project, user_id)
    require_page_artefact(db, resolver, project, artefact_type, artefact_id)
    authority = require_link_authority(resolver, artefact_type)
    link = _touching_link_or_404(db, link_id, artefact_type, artefact_id)
    if link.link_type_id is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This is a structural link (such as an action's membership of a requirement) and is managed from its own section.",
        )
    link_type = db.get(RequirementLinkTypeDefinition, link.link_type_id)
    if link_type is not None and link_type.dedicated_endpoint:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f'"{link_type.forward_name}" links belong to their own action and cannot be removed here.',
        )
    other_project = _other_end_project(db, project, user_id, link, artefact_type, artefact_id)
    require_unlocked_for_role(
        db, authority, [(link.source_type, link.source_id), (link.target_type, link.target_id)], adding=False,
    )
    source_project, target_project = (
        (project, project) if other_project is project
        else ((project, other_project) if (artefact_type, artefact_id) == (link.source_type, link.source_id) else (other_project, project))
    )
    gate_requirement(db, source_project, link.source_type, link.source_id, "removed")
    gate_requirement(db, target_project, link.target_type, link.target_id, "removed")
    audit_link(db, link, action="deleted", actor_id=user_id, projects=(project, other_project), via_detail={
        "link_type_id": str(link.link_type_id) if link.link_type_id else None, "authorised_by": authority,
    })
    delete_link(db, link)


def audit_link(
    db: Session, link: ArtefactLink, *, action: str, actor_id: uuid.UUID, projects: tuple[Project, Project],
    via_detail: dict,
) -> None:
    """Writes the link's audit event in each project it touches (once when both ends share one)."""
    detail = {
        "source_type": link.source_type, "source_id": str(link.source_id), "target_type": link.target_type,
        "target_id": str(link.target_id), "via": "generic", **via_detail,
    }
    seen: set[uuid.UUID] = set()
    for audited in projects:
        if audited.id in seen:
            continue
        seen.add(audited.id)
        extra = {} if len(set(p.id for p in projects)) == 1 else {
            "cross_project": True, "source_project_id": str(link.source_project_id),
            "target_project_id": str(link.target_project_id),
        }
        log_event(
            db, entity_type="artefact_link", entity_id=link.id, action=action, actor_id=actor_id,
            organization_id=audited.organization_id, project_id=audited.id, detail={**detail, **extra},
        )


def existing_duplicate(
    db: Session, *, source_type: str, source_id: uuid.UUID, target_type: str, target_id: uuid.UUID,
    link_type: RequirementLinkTypeDefinition,
) -> bool:
    """Whether this link (or, for a symmetric type, its mirror) already exists."""
    if get_link_between(
        db, source_type=source_type, source_id=source_id, target_type=target_type, target_id=target_id,
        link_type_id=link_type.id,
    ) is not None:
        return True
    return link_type.forward_name == link_type.reverse_name and get_link_between(
        db, source_type=target_type, source_id=target_id, target_type=source_type, target_id=source_id,
        link_type_id=link_type.id,
    ) is not None
