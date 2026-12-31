"""
Module: modules.decisions.comparisons.service

The rules of an options comparison: its type list, who may do what, its moves and the project's setting.

Responsibilities:
- `COMPARISON_TYPES`: the type vocabulary (an organisation list with a project view), its names and its sub-type hooks.
- `may_manage`, `may_edit`, `require_*`: the rights, one function per question, used by every route and import.
- `start`, `conclude`, `approve`, `return_to_work`, `reopen`, `apply_status`: the moves of `ALLOWED_TRANSITIONS`.
- `concluded_counts`, `set_concluded_counts`: whether a Concluded comparison counts as approved in a project.

Design decisions:
- A permission may be limited to one comparison type (its name as the sub-type), as for Decisions, so a person can be
  given only tender evaluations.
- The owner, a person or a group, may edit and conclude without holding a role. Ownership never gives the right to approve.
- Approval covers the whole comparison: its options, criteria and scores have no approval of their own and are locked with it.
- Nothing here commits. A move refused by the path raises `ValueError`, which the routes return as 409.

Dependencies: `services.lifecycles` (moves), `services.approval_policy` and `services.approval_separation` (approval),
`services.type_vocabulary`, `services.rbac`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.base import utcnow
from app.models.enums import PermissionLevel
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons.enums import ComparisonStatus
from app.modules.decisions.comparisons.models import (
    ComparisonFile,
    ComparisonTypeDefinition,
    OptionsComparison,
    ProjectComparisonSettings,
    ProjectComparisonType,
)
from app.modules.decisions.labels import COMPARISON_STATUS_LABEL
from app.modules.decisions.service import (
    COMPARISON_ARTEFACT_TYPE,
    COMPARISON_LEAD_ROLE,
    DECISIONS_MODULE_KEY,
)
from app.modules.registry import lookup_memo
from app.services import approval_policy, approval_separation
from app.services.audit import change_detail, log_event
from app.services.lifecycles import check_move
from app.services.permissions import encode_permission
from app.services.principals import is_principal_member, principal_ref
from app.services.project_hierarchy import get_project_chain_ids
from app.services.rbac import get_effective_permissions, permission_satisfied, user_satisfies_module_role
from app.services.type_vocabulary import TypeVocabulary

COMPARISON_CODE_PREFIX = "MCA"

#: The types every new organisation starts with; a project may rename, reorder, disable, hide or add to them.
DEFAULT_COMPARISON_TYPES: tuple[str, ...] = (
    "Solution selection", "Architecture", "Product selection", "Tender evaluation", "Prioritisation",
)

#: The audit entity of a project's comparison settings.
SETTINGS_ENTITY_TYPE = "comparison_settings"

_S = ComparisonStatus
#: Every legal move. Concluded and Approved are both in force; leaving either for more work needs a reason. An Abandoned
#: comparison starts again as a draft, and a Withdrawn one can only be reinstated.
ALLOWED_TRANSITIONS: dict[ComparisonStatus, frozenset[ComparisonStatus]] = {
    _S.DRAFT: frozenset({_S.IN_PROGRESS, _S.ABANDONED}),
    _S.IN_PROGRESS: frozenset({_S.CONCLUDED, _S.ABANDONED}),
    _S.CONCLUDED: frozenset({_S.APPROVED, _S.IN_PROGRESS, _S.WITHDRAWN}),
    _S.APPROVED: frozenset({_S.IN_PROGRESS, _S.WITHDRAWN}),
    _S.WITHDRAWN: frozenset({_S.CONCLUDED, _S.APPROVED}),
    _S.ABANDONED: frozenset({_S.DRAFT}),
}


# --- types ------------------------------------------------------------------------------------------------------------


def _project_type_in_use(db: Session, type_id: uuid.UUID) -> bool:
    """Whether any comparison references the project type row."""
    return db.scalar(select(OptionsComparison.id).where(OptionsComparison.comparison_type_id == type_id).limit(1)) is not None


# A comparison references a project row, never an organisation type directly. A project with no configuration of its own
# shows its nearest ancestor's list, else the organisation's, and its first change copies it in.
COMPARISON_TYPES = TypeVocabulary(
    kind="comparison_type", label="Comparison type", org_model=ComparisonTypeDefinition, project_model=ProjectComparisonType,
    default_names=DEFAULT_COMPARISON_TYPES, org_type_in_use=lambda db, type_id: False,
    project_type_in_use=_project_type_in_use, inherit_from_ancestors=True, subtype_of=COMPARISON_ARTEFACT_TYPE,
)


def comparison_type_names(db: Session, type_row_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
    """The names the project type rows show (the row's own, else its organisation type's), in one statement.

    Args:
        db: Active session (read only).
        type_row_ids: `ProjectComparisonType` ids.

    Returns:
        `{row id: name}`; a row with no name is absent.
    """
    ids = set(type_row_ids)
    if not ids:
        return {}
    rows = db.execute(  # query-order-ok: fills a dict keyed by row id
        select(ProjectComparisonType.id, func.coalesce(ProjectComparisonType.name_override, ComparisonTypeDefinition.name))
        .outerjoin(ComparisonTypeDefinition, ComparisonTypeDefinition.id == ProjectComparisonType.org_type_id)
        .where(ProjectComparisonType.id.in_(ids))
    ).tuples().all()
    return {row_id: name for row_id, name in rows if name is not None}


def type_name_of(db: Session, comparison: OptionsComparison) -> str | None:
    """The name of the comparison's type."""
    return comparison_type_names(db, [comparison.comparison_type_id]).get(comparison.comparison_type_id)


def comparison_record_subtypes(db: Session, project_id: uuid.UUID, record_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, str]:
    """`ModuleDefinition.record_subtypes`: the type name of each comparison of the project among `record_ids`."""
    rows = db.execute(  # query-order-ok: fills a dict keyed by record id
        select(OptionsComparison.id, OptionsComparison.comparison_type_id)
        .where(OptionsComparison.id.in_(record_ids), OptionsComparison.project_id == project_id)
    ).tuples().all()
    names = comparison_type_names(db, [type_id for _id, type_id in rows])
    return {record_id: names.get(type_id, "") for record_id, type_id in rows}


def comparison_subtype_options(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> list[str]:
    """`ModuleDefinition.record_subtype_options`: the type names a rule or policy may name: the project's list, or for the
    organisation every name used in it."""
    if project_id is None:
        return list_type_names_for_organization(db, organization_id)
    return [e.name for e in COMPARISON_TYPES.resolve_effective(db, project_id, organization_id)]


def list_type_names_for_organization(db: Session, organization_id: uuid.UUID) -> list[str]:
    """`ModuleDefinition.subtype_providers`: the type names a role limited to one type may name, sorted: the
    organisation's types and every name a project gave one."""
    names = set(db.scalars(
        select(ComparisonTypeDefinition.name).where(ComparisonTypeDefinition.organization_id == organization_id)
    ).all())
    names.update(name for name in db.scalars(
        select(ProjectComparisonType.name_override)
        .join(Project, Project.id == ProjectComparisonType.project_id)
        .where(Project.organization_id == organization_id, ProjectComparisonType.name_override.is_not(None))
        .order_by(ProjectComparisonType.name_override)
    ).all() if name)
    return sorted(names)


# --- rights -----------------------------------------------------------------------------------------------------------


def may_manage(db: Session, user: User, project: Project, subtype: str | None = None) -> bool:
    """Whether `user` may create, edit and move any comparison of the project: the Comparison Lead role (which project
    managers and organisation administrators satisfy, and a Decision role may carry), or the manage permission of a custom
    role.

    Args:
        db: Active session (read only).
        user: The person.
        project: The project.
        subtype: The comparison type's name, so that a permission limited to it also counts.
    """
    if user_satisfies_module_role(
        db, user, DECISIONS_MODULE_KEY, COMPARISON_LEAD_ROLE, organization_id=project.organization_id, project_id=project.id,
    ):
        return True
    held = get_effective_permissions(db, user.id, organization_id=project.organization_id, project_id=project.id)
    return permission_satisfied(held, encode_permission(COMPARISON_ARTEFACT_TYPE, PermissionLevel.MANAGE.value, subtype))


def may_manage_some(db: Session, user: User, project: Project) -> bool:
    """Whether `user` may manage comparisons of at least one type in the project: whether an import is offered at all. The
    right to each record is checked with its own type."""
    if may_manage(db, user, project):
        return True
    held = get_effective_permissions(db, user.id, organization_id=project.organization_id, project_id=project.id)
    limited = f"{COMPARISON_ARTEFACT_TYPE}:{PermissionLevel.MANAGE.value}:"
    return any(atom.startswith(limited) for atom in held)


def is_owner(db: Session, user: User, comparison: OptionsComparison) -> bool:
    """Whether `user` is the comparison's owner, or an effective member of the group that owns it."""
    return is_principal_member(db, principal_ref(comparison.owner_type, comparison.owner_id), user.id)


def may_edit(db: Session, user: User, project: Project, comparison: OptionsComparison) -> bool:
    """Whether `user` may edit, conclude or reopen this comparison: its owner (the person, or an effective member of the
    group), or whoever may manage comparisons of its type."""
    return is_owner(db, user, comparison) or may_manage(db, user, project, type_name_of(db, comparison))


def require_manage(db: Session, user: User, project: Project, subtype: str | None = None) -> None:
    """Refuses a person who may not manage comparisons.

    Raises:
        HTTPException: 403.
    """
    if not may_manage(db, user, project, subtype):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a Comparison Lead (or project manager) may do this.")


def require_edit(db: Session, user: User, project: Project, comparison: OptionsComparison) -> None:
    """Refuses a person who may not edit this comparison.

    Raises:
        HTTPException: 403.
    """
    if not may_edit(db, user, project, comparison):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only the comparison's owner or a Comparison Lead (or project manager) may do this.",
        )


def require_approver(db: Session, user: User, project: Project, comparison: OptionsComparison) -> None:
    """Refuses a person who may not approve or return this comparison, through the project's approval policy.

    Raises:
        HTTPException: 403.
    """
    approval_policy.require_approver(
        db, user, artefact_type=COMPARISON_ARTEFACT_TYPE, organization_id=project.organization_id, project_id=project.id,
        subtype=type_name_of(db, comparison), denied="Only a Comparison Approver (or project manager) may do this.",
    )


# --- moves ------------------------------------------------------------------------------------------------------------


def _require_from(comparison: OptionsComparison, *states: ComparisonStatus, action: str) -> None:
    """Refuses a move made from any other state. `ALLOWED_TRANSITIONS` says where a comparison may go, and the same target can
    be reached by several moves with different rights and effects (In progress by starting, returning and reopening).

    Args:
        comparison: The comparison.
        states: The states the move starts from.
        action: The move as a past participle, for the message.

    Raises:
        ValueError: When the comparison is in another state.
    """
    if comparison.status not in states:
        names = [COMPARISON_STATUS_LABEL[s.value] for s in states]
        raise ValueError(
            f"Only a comparison that is {' or '.join(names)} can be {action}; this one is {COMPARISON_STATUS_LABEL[comparison.status.value]}."
        )


def _enter(db: Session, comparison: OptionsComparison, target: ComparisonStatus) -> None:
    """Moves the comparison to `target` after the path's own checks.

    Raises:
        ValueError: When the move is not in `ALLOWED_TRANSITIONS`, or the project's lifecycle settings refuse it.
    """
    check_move(
        db, comparison.project_id, COMPARISON_ARTEFACT_TYPE, comparison.status.value, target.value, record_id=comparison.id,
    )
    comparison.status = target
    comparison.row_version += 1


def _log(
    db: Session, comparison: OptionsComparison, action: str, actor_id: uuid.UUID, *, comment: str | None = None, via_mcp: bool = False,
) -> None:
    """Records a move with its comment and whether it came through an MCP client."""
    detail: dict[str, str] = {}
    if comment:
        detail["comment"] = comment
    if via_mcp:
        detail["via"] = "mcp"
    log_event(
        db, entity_type=COMPARISON_ARTEFACT_TYPE, entity_id=comparison.id, action=action, actor_id=actor_id,
        project_id=comparison.project_id, detail=detail or None,
    )
    db.flush()


def _clear_approval(db: Session, comparison: OptionsComparison) -> None:
    """Removes who approved the comparison and the self-approval mark."""
    comparison.approved_at = comparison.approved_by_id = comparison.approval_comment = None
    approval_separation.forget_approval_mark(db, COMPARISON_ARTEFACT_TYPE, comparison.id)


def _clear_conclusion_marks(db: Session, comparison: OptionsComparison) -> None:
    """Removes who concluded and approved the comparison when it goes back to work: the new work needs its own conclusion
    and approval."""
    comparison.concluded_at = comparison.concluded_by_id = None
    _clear_approval(db, comparison)


def apply_status(db: Session, comparison: OptionsComparison, target: ComparisonStatus) -> None:
    """Moves the comparison without an audit event of its own: the move `services.withdrawal` makes and records. A
    comparison that returns to Concluded has no approval in force, so none is kept on it.

    Raises:
        ValueError: As `_enter`.
    """
    if target not in ALLOWED_TRANSITIONS[comparison.status]:
        raise ValueError(f"Cannot move from '{comparison.status.value}' to '{target.value}'.")
    _enter(db, comparison, target)
    if target is ComparisonStatus.CONCLUDED:
        _clear_approval(db, comparison)
    db.flush()


def start(db: Session, comparison: OptionsComparison, actor: User, *, via_mcp: bool = False) -> None:
    """Draft to In progress.

    Raises:
        ValueError: When the comparison is not a draft.
    """
    _require_from(comparison, ComparisonStatus.DRAFT, action="started")
    _enter(db, comparison, ComparisonStatus.IN_PROGRESS)
    _log(db, comparison, "started", actor.id, via_mcp=via_mcp)


def conclude(db: Session, comparison: OptionsComparison, actor: User, *, via_mcp: bool = False) -> None:
    """In progress to Concluded: the content is locked and may be relied on.

    Raises:
        ValueError: When the comparison is not in progress.
    """
    _require_from(comparison, ComparisonStatus.IN_PROGRESS, action="concluded")
    _enter(db, comparison, ComparisonStatus.CONCLUDED)
    comparison.concluded_at, comparison.concluded_by_id = utcnow(), actor.id
    comparison.status_reason = None
    _log(db, comparison, "concluded", actor.id, via_mcp=via_mcp)


def approve(db: Session, comparison: OptionsComparison, actor: User, *, comment: str | None, via_mcp: bool = False) -> None:
    """Concluded to Approved, for the comparison and everything in it. The caller has checked the approver's right and
    the separation from the creator. No Decision changes.

    Raises:
        ValueError: When the comparison is not concluded, or the project turned approval off.
    """
    _require_from(comparison, ComparisonStatus.CONCLUDED, action="approved")
    _enter(db, comparison, ComparisonStatus.APPROVED)
    comparison.approved_at, comparison.approved_by_id, comparison.approval_comment = utcnow(), actor.id, comment
    _log(db, comparison, "approved", actor.id, comment=comment, via_mcp=via_mcp)


def return_to_work(db: Session, comparison: OptionsComparison, actor: User, *, reason: str, via_mcp: bool = False) -> None:
    """Concluded to In progress by an approver who does not accept it.

    Raises:
        ValueError: When the comparison is not concluded.
    """
    _require_from(comparison, ComparisonStatus.CONCLUDED, action="returned")
    _enter(db, comparison, ComparisonStatus.IN_PROGRESS)
    _clear_conclusion_marks(db, comparison)
    comparison.status_reason = reason
    _log(db, comparison, "returned", actor.id, comment=reason, via_mcp=via_mcp)


def reopen(db: Session, comparison: OptionsComparison, actor: User, *, reason: str, via_mcp: bool = False) -> None:
    """Concluded or Approved to In progress because something changed.

    Raises:
        ValueError: When the comparison is neither concluded nor approved.
    """
    _require_from(comparison, ComparisonStatus.CONCLUDED, ComparisonStatus.APPROVED, action="reopened")
    _enter(db, comparison, ComparisonStatus.IN_PROGRESS)
    _clear_conclusion_marks(db, comparison)
    comparison.status_reason = reason
    _log(db, comparison, "reopened", actor.id, comment=reason, via_mcp=via_mcp)


# --- the project's setting --------------------------------------------------------------------------------------------


SettingSource = Literal["project", "parent_project", "default"]


@dataclass(frozen=True)
class CountsSetting:
    """Whether a Concluded comparison counts as approved in one project.

    Attributes:
        value: The answer in effect.
        source: Where it comes from.
        own: The project's own choice, or `None` when it has made none.
    """

    value: bool
    source: SettingSource
    own: bool | None


@lookup_memo
def resolve_concluded_counts(db: Session, project_id: uuid.UUID) -> CountsSetting:
    """The project's own choice, else its nearest ancestor's, else that only an Approved comparison counts.

    Args:
        db: Active session (read only).
        project_id: The project.
    """
    chain = get_project_chain_ids(db, project_id)
    chosen = {
        row.project_id: row.concluded_counts_as_approved
        for row in db.scalars(  # query-order-ok: fills a dict keyed by project
            select(ProjectComparisonSettings).where(ProjectComparisonSettings.project_id.in_(chain))
        )
    }
    own = chosen.get(project_id)
    for candidate in chain:
        if candidate in chosen:
            return CountsSetting(chosen[candidate], "project" if candidate == project_id else "parent_project", own)
    return CountsSetting(False, "default", own)


def concluded_counts(db: Session, project_id: uuid.UUID) -> bool:
    """`LifecycleDefinition.unapproved_counts`: whether a Concluded comparison counts as approved in the project."""
    return resolve_concluded_counts(db, project_id).value


def set_concluded_counts(db: Session, project: Project, value: bool | None, *, actor_id: uuid.UUID | None) -> None:
    """Stores the project's own choice, or removes it (`None`) so the project follows its ancestors. Not committed; a
    choice that changes nothing writes no audit event.

    Args:
        db: Active session.
        project: The project.
        value: The choice.
        actor_id: Who made it, `None` for the system.
    """
    row = db.scalar(select(ProjectComparisonSettings).where(ProjectComparisonSettings.project_id == project.id))
    before = None if row is None else row.concluded_counts_as_approved
    if before == value:
        return
    if row is None:
        db.add(ProjectComparisonSettings(project_id=project.id, concluded_counts_as_approved=bool(value)))
    elif value is None:
        db.delete(row)
    else:
        row.concluded_counts_as_approved = value
    db.flush()
    log_event(
        db, entity_type=SETTINGS_ENTITY_TYPE, entity_id=project.id, action="updated", actor_id=actor_id, project_id=project.id,
        detail=change_detail({"concluded_counts_as_approved": before}, {"concluded_counts_as_approved": value}),
    )


# --- files and organisation clean-up ----------------------------------------------------------------------------------


def comparison_file_project_id(db: Session, file_id: uuid.UUID) -> uuid.UUID | None:
    """The project of the comparison a file is attached to, or `None` for a file no comparison holds."""
    return db.scalar(
        select(OptionsComparison.project_id).join(ComparisonFile, ComparisonFile.comparison_id == OptionsComparison.id)
        .where(ComparisonFile.file_id == file_id).limit(1)
    )
