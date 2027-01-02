"""
Module: modules.decisions.comparisons.service

The rules of an options comparison: its type list, who may do what, its moves and its settings.

Responsibilities:
- `COMPARISON_TYPES`: the type vocabulary (an organisation list with a project view), its names, its sub-type hooks and the
  template in effect for a type (`template_in_effect`).
- `may_manage`, `may_edit`, `require_*`: the rights, one function per question, used by every route and import.
- `start`, `conclude`, `approve`, `return_to_work`, `reopen`, `apply_status`: the moves of `ALLOWED_TRANSITIONS`.
- `resolve_settings`, `set_settings`: what a project and its organisation have chosen (whether a Concluded comparison counts as
  approved, who moderates independent scores).

Design decisions:
- A permission may be limited to one comparison type (its name as the sub-type), as for Decisions, so a person can be
  given only tender evaluations.
- The owner, a person or a group, may edit and conclude without holding a role. Ownership never gives the right to approve.
- Approval covers the whole comparison: its options, criteria and scores have no approval of their own and are locked with it.
- The moderator of a comparison is the person or group named, or the owner when nobody is. Moderating gives the right to open
  independent scores and record the agreed ones, and nothing else.
- Each conclusion is kept as a numbered version. Going back to work ends the present version and leaves its approval on it.
- A comparison whose independent scores are still sealed cannot be concluded or approved, because nobody has seen its result.
- Nothing here commits. A move refused by the path raises `ValueError`, which the routes return as 409.

Dependencies: `services.lifecycles` (moves), `services.approval_policy` and `services.approval_separation` (approval),
`services.type_vocabulary`, `services.rbac`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Generic, Literal, TypeVar

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.base import utcnow
from app.models.enums import PermissionLevel
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons.ceilings import criteria_problem
from app.modules.decisions.comparisons.enums import ComparisonStatus, ModerationBy, VersionEnd
from app.modules.decisions.comparisons.models import (
    ComparisonFile,
    ComparisonTypeDefinition,
    OptionsComparison,
    OrganizationComparisonSettings,
    ProjectComparisonSettings,
    ProjectComparisonType,
)
from app.modules.decisions.comparisons.type_templates import DEFAULT_TEMPLATES, TypeTemplate, clean_template, combine_templates, stored
from app.modules.decisions.comparisons.version_marks import note_approval, note_end, withdraw_approval
from app.modules.decisions.labels import COMPARISON_STATUS_LABEL
from app.modules.decisions.service import (
    COMPARISON_ARTEFACT_TYPE,
    COMPARISON_LEAD_ROLE,
    DECISIONS_MODULE_KEY,
)
from app.modules.registry import lookup_memo
from app.services import approval_policy, approval_separation
from app.services.assessment import scores_sealed
from app.services.audit import change_detail, log_event
from app.services.lifecycles import check_move, skip_requested
from app.services.permissions import encode_permission
from app.services.principals import is_principal_member, principal_ref
from app.services.project_hierarchy import get_project_chain_ids
from app.services.rbac import get_effective_permissions, permission_satisfied, user_satisfies_module_role
from app.services.type_vocabulary import TypeVocabulary

COMPARISON_CODE_PREFIX = "MCA"

#: The types every new organisation starts with; a project may rename, reorder, disable, hide or add to them.
DEFAULT_COMPARISON_TYPES: tuple[str, ...] = tuple(DEFAULT_TEMPLATES)

#: The audit entity of a project's or an organisation's comparison settings.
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


def _check_template(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None, extras: dict[str, Any]) -> None:
    """`TypeVocabulary.validate_extras`: refuses a template with more criteria than a comparison may hold on this server.

    Raises:
        ValueError: With the ceiling.
    """
    if extras.get("template") is None:
        return
    template = TypeTemplate.model_validate(extras["template"])
    problem = criteria_problem(len(template.criteria), len(template.weighted), template.weighting_method)
    if problem is not None:
        raise ValueError(problem)


# A comparison references a project row, never an organisation type directly. A project with no configuration of its own
# shows its nearest ancestor's list, else the organisation's, and its first change copies it in.
COMPARISON_TYPES = TypeVocabulary(
    kind="comparison_type", label="Comparison type", org_model=ComparisonTypeDefinition, project_model=ProjectComparisonType,
    default_names=DEFAULT_COMPARISON_TYPES, org_type_in_use=lambda db, type_id: False,
    project_type_in_use=_project_type_in_use, inherit_from_ancestors=True, subtype_of=COMPARISON_ARTEFACT_TYPE,
    extra_columns=("template",), clean_extra=clean_template, validate_extras=_check_template,
    combine_extra=combine_templates,
)


def seed_comparison_types(db: Session, organization_id: uuid.UUID) -> None:
    """Gives a new organisation the default types with their templates (not committed)."""
    COMPARISON_TYPES.seed_defaults(
        db, organization_id, extras={name: {"template": stored(template)} for name, template in DEFAULT_TEMPLATES.items()},
    )


def template_in_effect(db: Session, project: Project, type_row_id: uuid.UUID) -> TypeTemplate | None:
    """The template that the project's list gives the type of a comparison: the project's own with what the organisation enforces, else
    the organisation's.

    Args:
        db: Active session (read only).
        project: The comparison's project.
        type_row_id: The type row the comparison holds, which may be a parent project's.

    Returns:
        `None` when the type has none. A type the project has since hidden keeps the template of its row.
    """
    # The list first: it reads the project's rows, so the row below costs no statement unless it is a parent project's.
    entries = {entry.id: entry for entry in COMPARISON_TYPES.resolve_effective(db, project.id, project.organization_id)}
    row = db.get_one(ProjectComparisonType, type_row_id)
    found = entries.get(type_row_id) or (entries.get(row.org_type_id) if row.org_type_id is not None else None)
    if found is None:
        # The list may be a parent project's, whose row for the same type has another id.
        standing = COMPARISON_TYPES.rows_standing_for(db, project.id, type_row_id)
        found = next((entry for entry in entries.values() if entry.id in standing), None)
    if found is not None:
        value = found.extras["template"]
    else:
        organisation_type = db.get(ComparisonTypeDefinition, row.org_type_id) if row.org_type_id is not None else None
        value = COMPARISON_TYPES.extra_in_effect("template", row.template, None if organisation_type is None else organisation_type.template)
    return None if value is None else TypeTemplate.model_validate(value)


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


def is_moderator(db: Session, user: User, comparison: OptionsComparison) -> bool:
    """Whether `user` is the comparison's moderator, or an effective member of the group that is; the owner where no moderator
    is named."""
    named = principal_ref(comparison.moderator_type, comparison.moderator_id)
    return is_owner(db, user, comparison) if named is None else is_principal_member(db, named, user.id)


def may_moderate(db: Session, user: User, project: Project, comparison: OptionsComparison) -> bool:
    """Whether `user` may open the independent scores of this comparison and record the agreed ones: its moderator, and
    whoever may edit it unless the project leaves moderation to the moderator."""
    if is_moderator(db, user, comparison):
        return True
    by = resolve_settings(db, project.id).moderation_by.value
    return by is ModerationBy.EDITORS and may_edit(db, user, project, comparison)


def require_moderate(db: Session, user: User, project: Project, comparison: OptionsComparison) -> None:
    """Refuses a person who may not moderate this comparison.

    Raises:
        HTTPException: 403.
    """
    if not may_moderate(db, user, project, comparison):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a moderator of this comparison may do this.")


def may_approve(db: Session, user: User, project: Project, comparison: OptionsComparison) -> bool:
    """Whether `user` may approve or return this comparison, through the project's approval policy."""
    return approval_policy.may_approve(
        db, user, artefact_type=COMPARISON_ARTEFACT_TYPE, organization_id=project.organization_id, project_id=project.id,
        subtype=type_name_of(db, comparison),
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
    about: Mapping[str, Any] | None = None,
) -> None:
    """Records a move with its comment, what else is said `about` it, and whether it came through an MCP client."""
    detail: dict[str, Any] = dict(about or {})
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
    comparison that returns to Concluded has no approval in force, so none is kept on it or on its present version.

    Raises:
        ValueError: As `_enter`.
    """
    if target not in ALLOWED_TRANSITIONS[comparison.status]:
        raise ValueError(f"Cannot move from '{comparison.status.value}' to '{target.value}'.")
    _enter(db, comparison, target)
    if target is ComparisonStatus.CONCLUDED:
        _clear_approval(db, comparison)
        withdraw_approval(db, comparison)
    db.flush()


def _require_scores_open(comparison: OptionsComparison, action: str) -> None:
    """Refuses to finish a comparison whose independent scores are sealed.

    Raises:
        ValueError: When they are.
    """
    if scores_sealed(comparison.scoring_mode, comparison.scoring_opened_at):
        raise ValueError(f"The evaluators' scores have not been opened, so this comparison cannot be {action} yet.")


def start(db: Session, comparison: OptionsComparison, actor: User, *, via_mcp: bool = False) -> None:
    """Draft to In progress.

    Raises:
        ValueError: When the comparison is not a draft.
    """
    _require_from(comparison, ComparisonStatus.DRAFT, action="started")
    _enter(db, comparison, ComparisonStatus.IN_PROGRESS)
    _log(db, comparison, "started", actor.id, via_mcp=via_mcp)


def require_concludable(db: Session, comparison: OptionsComparison) -> None:
    """Refuses to conclude a comparison that is not in progress, or whose independent scores are sealed. A draft is concluded
    only by a request to skip steps, which the lifecycle settings decide on.

    Raises:
        ValueError: When it is either.
    """
    if not (comparison.status is ComparisonStatus.DRAFT and skip_requested(db)):
        _require_from(comparison, ComparisonStatus.IN_PROGRESS, action="concluded")
    _require_scores_open(comparison, "concluded")


def conclude(
    db: Session, comparison: OptionsComparison, actor: User, *, comment: str | None = None, about: Mapping[str, Any] | None = None,
    via_mcp: bool = False,
) -> None:
    """In progress to Concluded: the content is locked and may be relied on. `conclusion.conclude` calls it and stores the version.

    Args:
        db: Active session.
        comparison: The comparison.
        actor: Who concludes it.
        comment: The reason for recommending options that are not the highest ranked, for the audit event.
        about: What else the audit event says: what is recommended, the version and the warnings.
        via_mcp: The request came from an MCP client.

    Raises:
        ValueError: As `require_concludable`.
    """
    require_concludable(db, comparison)
    _enter(db, comparison, ComparisonStatus.CONCLUDED)
    comparison.concluded_at, comparison.concluded_by_id = utcnow(), actor.id
    comparison.status_reason = None
    _log(db, comparison, "concluded", actor.id, comment=comment, about=about, via_mcp=via_mcp)


def approve(
    db: Session, comparison: OptionsComparison, actor: User, *, comment: str | None, self_approved: bool = False, via_mcp: bool = False,
) -> None:
    """Concluded to Approved, for the comparison and everything in it. The caller has checked the approver's right and
    the separation from the creator, which says whether this is a self-approval. The approval is written on the present version
    too. No Decision changes.

    Raises:
        ValueError: When the comparison is not concluded, its independent scores are sealed, or the project turned approval off.
    """
    _require_from(comparison, ComparisonStatus.CONCLUDED, action="approved")
    _require_scores_open(comparison, "approved")
    _enter(db, comparison, ComparisonStatus.APPROVED)
    comparison.approved_at, comparison.approved_by_id, comparison.approval_comment = utcnow(), actor.id, comment
    note_approval(db, comparison, self_approved=self_approved)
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
    note_end(db, comparison, actor.id, VersionEnd.RETURNED, reason, utcnow())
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
    note_end(db, comparison, actor.id, VersionEnd.REOPENED, reason, utcnow())
    _log(db, comparison, "reopened", actor.id, comment=reason, via_mcp=via_mcp)


# --- settings ---------------------------------------------------------------------------------------------------------


SettingSource = Literal["project", "parent_project", "organization", "default"]
_Value = TypeVar("_Value")

#: Each setting with the value in effect where nobody has chosen one.
SETTING_DEFAULTS: dict[str, Any] = {"concluded_counts_as_approved": False, "moderation_by": ModerationBy.EDITORS}


@dataclass(frozen=True)
class SettingInEffect(Generic[_Value]):
    """One setting in one project.

    Attributes:
        value: The value in effect.
        source: Where it comes from.
        own: The project's own choice, or `None` when it has made none.
        inherited: The value the project follows without a choice of its own.
        inherited_source: Where that value comes from.
    """

    value: _Value
    source: SettingSource
    own: _Value | None
    inherited: _Value
    inherited_source: SettingSource


@dataclass(frozen=True)
class ComparisonSettings:
    """The settings of the options comparisons of one project (`models.ComparisonSettingsMixin`)."""

    concluded_counts_as_approved: SettingInEffect[bool]
    moderation_by: SettingInEffect[ModerationBy]


@lookup_memo
def resolve_settings(db: Session, project_id: uuid.UUID) -> ComparisonSettings:
    """Each setting as the project, else its nearest ancestor that has chosen, else the organisation has it, else the default.

    Args:
        db: Active session (read only).
        project_id: The project.
    """
    chain = get_project_chain_ids(db, project_id)
    chosen = {
        row.project_id: row for row in db.scalars(  # query-order-ok: fills a dict keyed by project
            select(ProjectComparisonSettings).where(ProjectComparisonSettings.project_id.in_(chain))
        )
    }
    organization = db.scalar(
        select(OrganizationComparisonSettings)
        .join(Project, Project.organization_id == OrganizationComparisonSettings.organization_id).where(Project.id == project_id)
    )

    def followed(name: str) -> tuple[Any, SettingSource]:
        """What applies without the project's own choice, and where it comes from."""
        for candidate in chain:
            value = getattr(chosen.get(candidate), name, None)
            if candidate != project_id and value is not None:
                return value, "parent_project"
        value = getattr(organization, name, None)
        return (SETTING_DEFAULTS[name], "default") if value is None else (value, "organization")

    def resolved(name: str) -> SettingInEffect[Any]:
        """The setting with the project's own choice first."""
        own = getattr(chosen.get(project_id), name, None)
        inherited, source = followed(name)
        if own is None:
            return SettingInEffect(inherited, source, None, inherited, source)
        return SettingInEffect(own, "project", own, inherited, source)

    return ComparisonSettings(resolved("concluded_counts_as_approved"), resolved("moderation_by"))


def concluded_counts(db: Session, project_id: uuid.UUID) -> bool:
    """`LifecycleDefinition.unapproved_counts`: whether a Concluded comparison counts as approved in the project."""
    return resolve_settings(db, project_id).concluded_counts_as_approved.value


def own_settings(db: Session, owner: Project | Organization) -> dict[str, Any]:
    """What the project or the organisation has chosen itself, `None` for a setting it has not chosen."""
    row = _settings_row(db, owner)
    return {name: getattr(row, name, None) for name in SETTING_DEFAULTS}


def _settings_row(db: Session, owner: Project | Organization) -> ProjectComparisonSettings | OrganizationComparisonSettings | None:
    if isinstance(owner, Project):
        return db.scalar(select(ProjectComparisonSettings).where(ProjectComparisonSettings.project_id == owner.id))
    return db.scalar(select(OrganizationComparisonSettings).where(OrganizationComparisonSettings.organization_id == owner.id))


def set_settings(db: Session, owner: Project | Organization, changes: Mapping[str, Any], *, actor_id: uuid.UUID | None) -> None:
    """Stores choices of a project or an organisation. Not committed; choices that change nothing write no audit event.

    Args:
        db: Active session.
        owner: Whose choices they are.
        changes: `{setting: value}`; `None` removes the choice, so the next level applies. A setting left out is kept.
        actor_id: Who made them, `None` for the system.
    """
    before = own_settings(db, owner)
    after = {**before, **changes}
    changed = sorted(name for name in after if after[name] != before[name])
    if not changed:
        return
    row = _settings_row(db, owner)
    is_project = isinstance(owner, Project)
    if all(value is None for value in after.values()):
        db.delete(row)
    elif row is None:
        db.add(
            ProjectComparisonSettings(project_id=owner.id, **after) if is_project
            else OrganizationComparisonSettings(organization_id=owner.id, **after)
        )
    else:
        for name in changed:
            setattr(row, name, after[name])
    db.flush()

    def said(values: Mapping[str, Any]) -> dict[str, Any]:
        return {name: value.value if isinstance(value := values[name], ModerationBy) else value for name in changed}

    log_event(
        db, entity_type=SETTINGS_ENTITY_TYPE, entity_id=owner.id, action="updated", actor_id=actor_id,
        project_id=owner.id if is_project else None, organization_id=owner.organization_id if isinstance(owner, Project) else owner.id,
        detail=change_detail(said(before), said(after)),
    )


# --- files and organisation clean-up ----------------------------------------------------------------------------------


def comparison_file_project_id(db: Session, file_id: uuid.UUID) -> uuid.UUID | None:
    """The project of the comparison a file is attached to, or `None` for a file no comparison holds."""
    return db.scalar(
        select(OptionsComparison.project_id).join(ComparisonFile, ComparisonFile.comparison_id == OptionsComparison.id)
        .where(ComparisonFile.file_id == file_id).limit(1)
    )
