"""
Module: services.change_request_copy

Copy for a change request: a new draft that proposes the same change, optionally against another requirement
(`RecordCopier` for `change_request`, called by `services.record_copy`).

Responsibilities:
- `copy_change_request`: reads the source's latest version and raises a new change request from it through the create
  route's own validation (`routers.change_requests.core.draft_change_request`), so a copy meets every rule a request
  raised by hand meets (the requirement must be approved, a proposed link must be creatable, and so on).
- Resolve the target override: `overrides["requirement"]` is the code of the requirement the copy is raised against; a
  copy with no override keeps the source's requirement.

Design decisions:
- A copy proposes the same content: fields, reason, custom values, attachments, reviewer and the proposed action and
  links. It never carries votes, tasks, comments, decision, status or the version history of the source; the copy is a
  draft with its own code.
- Only a new requirement's proposed name gets " (copy)" after it. A modification keeps its proposed values as they are,
  because a suffix on a proposed rename would propose a different name; an explicit title still replaces the proposed
  name.
- A request that removes a particular linked action or link names a row of the source's requirement, so it is refused by
  the create rules when copied against another requirement. That is the create rules' answer, not a copy rule.

Dependencies: `routers.change_requests.core` (imported when a copy runs, as the router imports the services),
`requirement_aliases`, `models.change_request`.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping

from fastapi import HTTPException, status

from app.models.change_request import ChangeRequest, ChangeRequestVersion
from app.models.enums import ChangeRequestKind, PrincipalType
from app.modules.registry import RecordCopier, RecordImportContext
from app.schemas.artefact_links import LinkOrientation
from app.schemas.change_request import ChangeRequestCreate, ProposedLinkIn
from app.schemas.principal import PrincipalRef
from app.services import requirement_aliases

#: The column a copy can be pointed at another record through.
TARGET_COLUMN = "requirement"
_SUFFIX = " (copy)"


def _principal(type_value: str | None, principal_id: uuid.UUID | None) -> PrincipalRef | None:
    """The principal two columns name, or `None` for an empty field."""
    if type_value is None or principal_id is None:
        return None
    return PrincipalRef(type=PrincipalType(type_value), id=principal_id)


def _target_id(ctx: RecordImportContext, source: ChangeRequest, overrides: Mapping[str, str]) -> uuid.UUID | None:
    """The requirement the copy is raised against: the override's, else the source's.

    Raises:
        HTTPException: 422 when the override names no requirement of this project.
    """
    code = (overrides.get(TARGET_COLUMN) or "").strip()
    if not code:
        return source.requirement_id
    assert ctx.project is not None  # a change request belongs to a project
    match = requirement_aliases.find_by_code(ctx.db, ctx.project.id, code)
    if match is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"No requirement with the code {code} in this project.")
    return match.requirement.id


def _proposed_name(source: ChangeRequest, version: ChangeRequestVersion, title: str | None, asked: bool) -> str | None:
    """The copy's proposed name: the requested title, else the source's (with the suffix for a new requirement)."""
    if version.proposed_name is None:
        return None
    if asked and title:
        return title
    return f"{version.proposed_name}{_SUFFIX}" if source.kind == ChangeRequestKind.NEW_REQUIREMENT else version.proposed_name


def copy_change_request(
    ctx: RecordImportContext, source: ChangeRequest, title: str | None, overrides: Mapping[str, str],
) -> ChangeRequest:
    """Raises a draft change request that proposes what `source` proposes.

    Args:
        ctx: The copy's session, project and actor.
        source: The change request to copy (the project's own).
        title: The person's title for the copy (replaces the proposed name), or `None`.
        overrides: `{"requirement": code}` to raise the copy against another requirement.

    Returns:
        The new change request, flushed and not committed.

    Raises:
        HTTPException: 422 for a requirement code that names nothing; whatever the create rules refuse (403 without
            the right to submit, 400 for a requirement that is not approved or content that cannot be proposed).
    """
    from app.routers.change_requests.core import _latest_version, draft_change_request

    assert ctx.project is not None  # a change request belongs to a project
    version = _latest_version(ctx.db, source)
    payload = ChangeRequestCreate(
        kind=source.kind, requirement_id=_target_id(ctx, source, overrides), changed_fields=list(version.changed_fields),
        proposed_name=_proposed_name(source, version, title, asked=bool(title)),
        proposed_reasoning=version.proposed_reasoning, proposed_clarification=version.proposed_clarification,
        proposed_description=version.proposed_description, proposed_component_id=version.proposed_component_id,
        proposed_category_id=version.proposed_category_id, proposed_target_stage_id=version.proposed_target_stage_id,
        proposed_level=version.proposed_level, proposed_type_id=version.proposed_project_type_id,
        proposed_attachment_file_ids=[uuid.UUID(file_id) for file_id in version.proposed_attachment_file_ids],
        reason=version.reason, custom_fields=dict(version.custom_fields), proposed_review_date=version.proposed_review_date,
        proposed_review_lead_days=version.proposed_review_lead_days,
        proposed_reviewer=_principal(version.proposed_reviewer_type, version.proposed_reviewer_id),
        proposed_action_link_id=version.proposed_action_link_id, proposed_action_title=version.proposed_action_title,
        proposed_action_description=version.proposed_action_description, proposed_action_type_id=version.proposed_action_type_id,
        proposed_action_assignee=_principal(version.proposed_action_assignee_type, version.proposed_action_assignee_id),
        proposed_action_due_date=version.proposed_action_due_date,
        proposed_links=[
            ProposedLinkIn(
                link_type_id=link.link_type_id, direction=LinkOrientation(link.direction), other_type=link.other_type, other_id=link.other_id,
                other_project_id=link.other_project_id,
            )
            for link in version.proposed_links if link.link_type_id is not None
        ],
        proposed_link_id=version.proposed_link_id,
    )
    created, _ = draft_change_request(ctx.db, ctx.project, ctx.user, payload)
    return created


CHANGE_REQUEST_COPIER = RecordCopier(create=copy_change_request, target=TARGET_COLUMN)

__all__ = ["CHANGE_REQUEST_COPIER", "TARGET_COLUMN", "copy_change_request"]
