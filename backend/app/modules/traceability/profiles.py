"""
Module: modules.traceability.profiles

Changes to governance profiles: the profiles an organisation or a project owns, the projects each reaches, the projects
exempt from an Enforced profile and each project's opt-in or opt-out.

Responsibilities:
- Create, rename, change the mode of and delete a profile; replace its targets; add and remove exemptions
  (organisation scope, or the owning project's for a project's profile).
- Record a project's choice about a profile (project scope).
- Tell the managers of the projects a project's profile reaches when it changes (`notify_reached`).
- List the kinds of policy a profile owns through the registered `ProfileContributor`s, with their row counts.
- Validate every input against the organisation and the profile's mode, and write one audit event per change with the
  values before and after.

Design decisions:
- Functions flush and never commit; the router commits so a request is one transaction.
- An Enforced profile takes no choices and a Default or Opt-in profile takes no exemptions: the stricter reading of "who
  may lift it" is stated in one place, so no path lets a project relax what the organisation enforces. Rows left from
  an earlier mode are kept and ignored (`profile_resolution`).
- A profile is deleted by deleting its row; its targets, exemptions, choices and policy rows go with it through
  `ON DELETE CASCADE`, so the deletion event records all of them: they have no events of their own.
- An exemption's reason is recorded where only the organisation reads it: the event also appears in the project's
  change log, whose readers are not shown the reason elsewhere.
- Names are unique among the organisation's own profiles ignoring case, and separately among one project's, so a lookup
  by name within an owner is unambiguous.
- A project's profile reaches only that project and its nested children: its targets and exemptions must name projects
  within that subtree. Whether its owner may define profiles is the routes' check (`profile_resolution.
  require_owner_may_define`), so an import can still store a profile that takes no effect. Its events carry the owning
  project, so they appear in that project's change log.
- Changing a project's profile tells the project managers of every other project it reaches; the owner's own managers
  are not told, nor is the actor.

Dependencies: `modules.traceability.models`, `modules.registry` (contributors and availability), `services.audit`,
`services.notifications`, `services.rbac`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules import registry
from app.modules.registry import NotificationTypeDefinition
from app.modules.seams import ProfileContributor
from app.modules.traceability import matrices, rules
from app.modules.traceability._shared import TRACEABILITY_MODULE_KEY
from app.modules.traceability.enums import ProfileMode, ProfileOutcome, ProfileTargetKind
from app.modules.traceability.models import (
    EXEMPTION_REASON_MAX_LENGTH,
    PROFILE_DESCRIPTION_MAX_LENGTH,
    PROFILE_NAME_MAX_LENGTH,
    GovernanceProfile,
    GovernanceProfileChoice,
    GovernanceProfileExemption,
    GovernanceProfileTarget,
)
from app.modules.traceability.profile_resolution import (
    blocked_owners_of,
    outcome_for,
    profile_impact,
    project_names,
    rows_for_project,
)
from app.services import notifications
from app.services.audit import ORGANIZATION_ONLY_KEY, change_detail, log_event
from app.services.project_hierarchy import get_project_chain_ids
from app.services.rbac import get_effective_project_managers

AUDIT_ENTITY_TYPE = "governance_profile"
#: The notification type sent to the managers of a project reached by another project's profile.
PROFILE_CHANGED_TYPE = "governance_profile_changed"
NOTIFICATION_TYPES: tuple[NotificationTypeDefinition, ...] = (
    NotificationTypeDefinition(
        PROFILE_CHANGED_TYPE, "Governance profile of a parent project changed", target_kinds=("project",),
    ),
)


@dataclass(frozen=True)
class TargetSpec:
    """One project a `selected_projects` profile reaches.

    Attributes:
        project_id: The targeted project.
        include_children: Whether its nested child projects are reached too.
    """

    project_id: uuid.UUID
    include_children: bool = False


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def _clean_name(name: str) -> str:
    """The trimmed name.

    Raises:
        HTTPException: 422 when it is empty or longer than the limit.
    """
    cleaned = name.strip()
    if not cleaned or len(cleaned) > PROFILE_NAME_MAX_LENGTH:
        raise _unprocessable(f"A profile name needs between 1 and {PROFILE_NAME_MAX_LENGTH} characters.")
    return cleaned


def _clean_description(description: str) -> str:
    """The trimmed description.

    Raises:
        HTTPException: 422 when it is longer than the limit.
    """
    cleaned = description.strip()
    if len(cleaned) > PROFILE_DESCRIPTION_MAX_LENGTH:
        raise _unprocessable(f"A description has at most {PROFILE_DESCRIPTION_MAX_LENGTH} characters.")
    return cleaned


def _require_unique_name(
    db: Session, organization_id: uuid.UUID, name: str, *, project_id: uuid.UUID | None = None,
    except_id: uuid.UUID | None = None,
) -> None:
    """Raises 409 when another profile of the same owner (the organisation, or `project_id`) has the name, ignoring case."""
    query = select(GovernanceProfile.id).where(
        GovernanceProfile.organization_id == organization_id, func.lower(GovernanceProfile.name) == name.lower(),
        GovernanceProfile.project_id.is_(None) if project_id is None else GovernanceProfile.project_id == project_id,
    )
    if except_id is not None:
        query = query.where(GovernanceProfile.id != except_id)
    if db.scalar(query) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A profile with this name already exists.")


def _project_in_org(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID) -> Project:
    """The project, when it belongs to the organisation.

    Raises:
        HTTPException: 422 when it does not exist or belongs to another organisation.
    """
    project = db.get(Project, project_id)
    if project is None or project.organization_id != organization_id:
        raise _unprocessable("The project does not belong to this organisation.")
    return project


def _project_in_scope(db: Session, profile: GovernanceProfile, project_id: uuid.UUID) -> Project:
    """The project, when a target or exemption of `profile` may name it: in the organisation and, for a project's
    profile, the owner or nested within it.

    Raises:
        HTTPException: 422 otherwise.
    """
    project = _project_in_org(db, profile.organization_id, project_id)
    if profile.project_id is not None and profile.project_id not in get_project_chain_ids(db, project.id):
        raise _unprocessable("A project's profile can name only that project and the projects nested in it.")
    return project


def _mode(value: str) -> ProfileMode:
    try:
        return ProfileMode(value)
    except ValueError:
        raise _unprocessable("The mode must be enforced, default or opt_in.") from None


def _target_kind(value: str) -> ProfileTargetKind:
    try:
        return ProfileTargetKind(value)
    except ValueError:
        raise _unprocessable("The target must be all_projects or selected_projects.") from None


def _target_values(db: Session, profile: GovernanceProfile) -> list[dict[str, object]]:
    """The profile's targets as the audit trail records them, by project id and name."""
    rows = list(db.scalars(  # query-order-ok: sorted by project name below
        select(GovernanceProfileTarget).where(GovernanceProfileTarget.profile_id == profile.id)
    ))
    names = project_names(db, [row.project_id for row in rows])
    return sorted(
        (
            {"project_id": str(r.project_id), "project_name": names.get(r.project_id), "include_children": r.include_children}
            for r in rows
        ),
        key=lambda value: (str(value["project_name"]).casefold(), str(value["project_id"])),
    )


def _profile_values(db: Session, profile: GovernanceProfile) -> dict[str, object]:
    """The profile itself as the audit trail records it."""
    return {
        "name": profile.name, "description": profile.description, "mode": profile.mode, "target_kind": profile.target_kind,
        "targets": _target_values(db, profile),
    }


def _removed_values(db: Session, profile: GovernanceProfile) -> dict[str, object]:
    """Everything that goes with a deleted profile: itself, its exemptions and every kind of policy row it owns."""
    exemptions = list(db.scalars(  # query-order-ok: sorted by project id below
        select(GovernanceProfileExemption).where(GovernanceProfileExemption.profile_id == profile.id)
    ))
    names = project_names(db, [row.project_id for row in exemptions])
    policies = {
        f"{module_key}:{c.key}": rows
        for module_key, c in registry.get_profile_contributors()
        if (rows := (c.audit_rows or c.export_rows)(db, profile.id))
    }
    return {
        **_profile_values(db, profile),
        "exemptions": [
            {
                "project_id": str(r.project_id), "project_name": names.get(r.project_id),
                "include_children": r.include_children, "reason": r.reason,
            }
            for r in sorted(exemptions, key=lambda r: str(r.project_id))
        ],
        "policies": policies,
    }


def create_profile(
    db: Session, *, organization: Organization, name: str, description: str, mode: str, target_kind: str,
    targets: Sequence[TargetSpec], actor_id: uuid.UUID, project: Project | None = None,
) -> GovernanceProfile:
    """Creates a profile.

    Args:
        db: Active session (not committed).
        organization: The owning organisation.
        project: The owning project for a project's profile, `None` for the organisation's.
        name: Unique among the owner's profiles, ignoring case.
        description: A short summary.
        mode: A `ProfileMode` value.
        target_kind: A `ProfileTargetKind` value.
        targets: The reached projects of a `selected_projects` profile; ignored for `all_projects`.
        actor_id: The acting user.

    Returns:
        The new profile.

    Raises:
        HTTPException: 409 duplicate name; 422 an invalid name, description, mode or target, a project of another
            organisation, or (for a project's profile) a target outside the owner's subtree.
    """
    cleaned = _clean_name(name)
    _require_unique_name(db, organization.id, cleaned, project_id=None if project is None else project.id)
    profile = GovernanceProfile(
        organization_id=organization.id, project_id=None if project is None else project.id, name=cleaned,
        description=_clean_description(description), mode=_mode(mode).value, target_kind=_target_kind(target_kind).value,
    )
    db.add(profile)
    db.flush()
    _replace_targets(db, profile, targets)
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=profile.id, action="created", actor_id=actor_id,
        organization_id=organization.id, project_id=profile.project_id,
        detail=change_detail(None, _profile_values(db, profile), name=profile.name),
    )
    return profile


def update_profile(
    db: Session, *, profile: GovernanceProfile, name: str | None, description: str | None, mode: str | None,
    actor_id: uuid.UUID,
) -> GovernanceProfile:
    """Renames a profile, changes its description or changes its mode; `None` leaves a field as it is.

    A mode change keeps the exemptions and choices already recorded: those that no longer apply to the new mode are
    ignored until the mode changes back.

    Raises:
        HTTPException: 409 duplicate name; 422 an invalid value.
    """
    before: dict[str, str] = {}
    after: dict[str, str] = {}
    if name is not None and name.strip() != profile.name:
        cleaned = _clean_name(name)
        _require_unique_name(db, profile.organization_id, cleaned, project_id=profile.project_id, except_id=profile.id)
        before["name"], after["name"] = profile.name, cleaned
        profile.name = cleaned
    if description is not None and description.strip() != profile.description:
        before["description"] = profile.description
        profile.description = after["description"] = _clean_description(description)
    if mode is not None and mode != profile.mode:
        before["mode"] = profile.mode
        profile.mode = after["mode"] = _mode(mode).value
    if after:
        db.flush()
        log_event(
            db, entity_type=AUDIT_ENTITY_TYPE, entity_id=profile.id, action="updated", actor_id=actor_id,
            organization_id=profile.organization_id, project_id=profile.project_id,
            detail=change_detail(before, after, name=profile.name),
        )
    return profile


def _replace_targets(db: Session, profile: GovernanceProfile, targets: Sequence[TargetSpec]) -> None:
    """Makes the profile's target rows equal `targets` (none for `all_projects`). A repeated project keeps its last
    entry."""
    wanted: dict[uuid.UUID, bool] = {}
    if profile.target_kind == ProfileTargetKind.SELECTED_PROJECTS.value:
        for spec in targets:
            _project_in_scope(db, profile, spec.project_id)
            wanted[spec.project_id] = spec.include_children
    existing = {t.project_id: t for t in db.scalars(select(GovernanceProfileTarget).where(GovernanceProfileTarget.profile_id == profile.id))}
    for project_id, row in existing.items():
        if project_id not in wanted:
            db.delete(row)
        else:
            row.include_children = wanted[project_id]
    for project_id, include_children in wanted.items():
        if project_id not in existing:
            db.add(GovernanceProfileTarget(profile_id=profile.id, project_id=project_id, include_children=include_children))
    db.flush()


def set_targets(
    db: Session, *, profile: GovernanceProfile, target_kind: str, targets: Sequence[TargetSpec], actor_id: uuid.UUID,
) -> None:
    """Replaces the projects a profile reaches.

    Args:
        db: Active session (not committed).
        profile: The profile.
        target_kind: A `ProfileTargetKind` value; `all_projects` removes the listed targets.
        targets: The projects of a `selected_projects` profile (each optionally with its children).
        actor_id: The acting user.

    Raises:
        HTTPException: 422 an invalid target kind, a project of another organisation or, for a project's profile, outside
            its subtree.
    """
    before = {"target_kind": profile.target_kind, "targets": _target_values(db, profile)}
    profile.target_kind = _target_kind(target_kind).value
    _replace_targets(db, profile, targets)
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=profile.id, action="targets_set", actor_id=actor_id,
        organization_id=profile.organization_id, project_id=profile.project_id,
        detail=change_detail(
            before, {"target_kind": profile.target_kind, "targets": _target_values(db, profile)}, name=profile.name,
        ),
    )


def delete_profile(db: Session, *, profile: GovernanceProfile, actor_id: uuid.UUID) -> None:
    """Deletes a profile with its targets, exemptions, choices and policy rows, and every project's hiding of its rules."""
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=profile.id, action="deleted", actor_id=actor_id,
        organization_id=profile.organization_id, project_id=profile.project_id,
        detail=change_detail(_removed_values(db, profile), None, name=profile.name),
    )
    rules.forget_profile_rules(db, profile.id)
    matrices.forget_profile_matrices(db, profile.id)
    db.delete(profile)
    db.flush()


def add_exemption(
    db: Session, *, profile: GovernanceProfile, project_id: uuid.UUID, include_children: bool, reason: str,
    actor_id: uuid.UUID,
) -> GovernanceProfileExemption:
    """Exempts a project (optionally with its nested children) from an Enforced profile, or updates the exemption.

    Raises:
        HTTPException: 409 when the profile is not Enforced; 422 a project of another organisation or a reason longer
            than the limit.
    """
    if profile.mode != ProfileMode.ENFORCED.value:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only an Enforced profile has exemptions.")
    project = _project_in_scope(db, profile, project_id)
    cleaned = reason.strip()
    if len(cleaned) > EXEMPTION_REASON_MAX_LENGTH:
        raise _unprocessable(f"A reason has at most {EXEMPTION_REASON_MAX_LENGTH} characters.")
    row = db.scalar(
        select(GovernanceProfileExemption).where(
            GovernanceProfileExemption.profile_id == profile.id, GovernanceProfileExemption.project_id == project.id
        )
    )
    before = None if row is None else {"include_children": row.include_children}
    reason_before = None if row is None else row.reason
    if row is None:
        row = GovernanceProfileExemption(
            profile_id=profile.id, project_id=project.id, include_children=include_children, reason=cleaned
        )
        db.add(row)
    else:
        row.include_children = include_children
        row.reason = cleaned
    db.flush()
    detail = change_detail(before, {"include_children": include_children}, name=profile.name)
    detail[ORGANIZATION_ONLY_KEY] = {"reason_before": reason_before, "reason_after": cleaned}
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=profile.id, action="exemption_added", actor_id=actor_id,
        organization_id=profile.organization_id, project_id=project.id, detail=detail, organization_control=True,
    )
    return row


def remove_exemption(db: Session, *, profile: GovernanceProfile, project_id: uuid.UUID, actor_id: uuid.UUID) -> None:
    """Removes a project's exemption from a profile.

    Raises:
        HTTPException: 404 when the project has no exemption from the profile.
    """
    row = db.scalar(
        select(GovernanceProfileExemption).where(
            GovernanceProfileExemption.profile_id == profile.id, GovernanceProfileExemption.project_id == project_id
        )
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That project has no exemption from this profile.")
    detail = change_detail({"include_children": row.include_children}, None, name=profile.name)
    detail[ORGANIZATION_ONLY_KEY] = {"reason_before": row.reason, "reason_after": None}
    db.delete(row)
    db.flush()
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=profile.id, action="exemption_removed", actor_id=actor_id,
        organization_id=profile.organization_id, project_id=project_id, detail=detail, organization_control=True,
    )


def set_choice(
    db: Session, *, profile: GovernanceProfile, project: Project, opted_in: bool | None, actor_id: uuid.UUID,
    require_reach: bool = True,
) -> None:
    """Records a project's choice about a profile, or clears it.

    A Default profile takes an opt-out (`False`) and an Opt-in profile takes an opt-in (`True`); `None` clears the
    project's choice and returns it to the profile's own behaviour.

    Args:
        db: Active session (not committed).
        profile: The profile.
        project: The choosing project.
        opted_in: The choice, or `None` to clear it.
        actor_id: The acting user.
        require_reach: Whether the profile must already reach the project. A bundle import passes `False` because the
            targets of a profile are written after the projects exist; a choice for a project the profile does not reach
            is ignored when policy is resolved.

    Raises:
        HTTPException: 409 when the profile is Enforced or (with `require_reach`) does not reach the project; 422 a
            project of another organisation or a choice the profile's mode does not take.
    """
    if project.organization_id != profile.organization_id:
        raise _unprocessable("The project does not belong to this organisation.")
    if profile.mode == ProfileMode.ENFORCED.value:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "An Enforced profile applies to every project it reaches. An organisation administrator can exempt a project.",
        )
    if require_reach:
        rows, ancestors = rows_for_project(db, project)
        if outcome_for(rows, profile, project.id, ancestors, blocked_owners_of(db, project.id)) is ProfileOutcome.NOT_TARGETED:
            raise HTTPException(status.HTTP_409_CONFLICT, "This profile does not reach the project.")
    row = db.scalar(
        select(GovernanceProfileChoice).where(
            GovernanceProfileChoice.profile_id == profile.id, GovernanceProfileChoice.project_id == project.id
        )
    )
    before = None if row is None else row.opted_in
    if opted_in is None:
        if row is not None:
            db.delete(row)
            db.flush()
        action = "choice_cleared"
    else:
        expected = profile.mode == ProfileMode.OPT_IN.value
        if opted_in != expected:
            raise _unprocessable(
                "An Opt-in profile takes an opt-in." if expected else "A Default profile takes an opt-out."
            )
        if row is None:
            db.add(GovernanceProfileChoice(profile_id=profile.id, project_id=project.id, opted_in=opted_in))
        else:
            row.opted_in = opted_in
        db.flush()
        action = "choice_set"
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=profile.id, action=action, actor_id=actor_id,
        organization_id=profile.organization_id, project_id=project.id, organization_control=True,
        detail=change_detail({"opted_in": before}, {"opted_in": opted_in}, name=profile.name),
    )


def contributors_for_organization(db: Session, organization_id: uuid.UUID) -> list[tuple[str, ProfileContributor]]:
    """The policy kinds profiles can own that are in effect for the organisation, as `("<module_key>:<key>",
    contributor)` in registry order. A kind whose sub-component is off is left out of the screens; its rows are kept."""
    return [
        (f"{module_key}:{contributor.key}", contributor)
        for module_key, contributor in registry.get_profile_contributors()
        if (
            registry.is_module_enabled(db, organization_id, module_key)
            if contributor.sub_component is None
            else registry.is_org_module_subcomponent_enabled(db, organization_id, module_key, contributor.sub_component)
        )
    ]


def contribution_counts(db: Session, organization_id: uuid.UUID, profile_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[tuple[str, str, int]]]:
    """For each profile, `(namespaced key, name, row count)` of every policy kind in effect for the organisation."""
    out: dict[uuid.UUID, list[tuple[str, str, int]]] = {pid: [] for pid in profile_ids}
    if not profile_ids:
        return out
    for key, contributor in contributors_for_organization(db, organization_id):
        counts = contributor.count_rows(db, profile_ids)
        for pid in profile_ids:
            out[pid].append((key, contributor.name, counts.get(pid, 0)))
    return out


def effect_gaps(db: Session, profile_id: uuid.UUID, project_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, tuple[bool, list[str]]]:
    """Where a profile that applies has no effect because of what is switched off.

    Args:
        db: An active session (read only).
        profile_id: The profile.
        project_ids: The projects it applies to.

    Returns:
        For each project, whether the module is on there and, when it is, the names of the parts the profile holds
        policy for that are not in effect.
    """
    definition = registry.get_module(TRACEABILITY_MODULE_KEY)
    names = {sub.key: sub.name for sub in definition.sub_components} if definition is not None else {}
    held: list[str] = []
    for module_key, contributor in registry.get_profile_contributors():
        part = contributor.sub_component
        if module_key == TRACEABILITY_MODULE_KEY and part is not None and part not in held:
            if contributor.count_rows(db, [profile_id]).get(profile_id, 0):
                held.append(part)
    out: dict[uuid.UUID, tuple[bool, list[str]]] = {}
    with registry.memoize_module_state():
        registry.prefetch_project_module_state(db, project_ids)
        for project_id in project_ids:
            module_on = registry.is_module_enabled_for_project(db, project_id, TRACEABILITY_MODULE_KEY)
            out[project_id] = module_on, [
                names.get(part, part) for part in held
                if module_on and not registry.is_module_subcomponent_enabled(db, project_id, TRACEABILITY_MODULE_KEY, part)
            ]
    return out


def find_profile_by_name(
    db: Session, organization_id: uuid.UUID, name: str, project_id: uuid.UUID | None = None,
) -> GovernanceProfile | None:
    """The organisation's own profile (or, with `project_id`, that project's) with this name, ignoring case, or `None`."""
    return db.scalar(
        select(GovernanceProfile).where(
            GovernanceProfile.organization_id == organization_id, func.lower(GovernanceProfile.name) == name.strip().lower(),
            GovernanceProfile.project_id.is_(None) if project_id is None else GovernanceProfile.project_id == project_id,
        )
    )


# --- telling the projects a profile reaches ----------------------------------------------------------


def reached_projects(db: Session, profile: GovernanceProfile) -> list[Project]:
    """The projects other than its owner that a project's profile reaches (also those where it is only offered), by name.
    Empty for an organisation profile, whose reach the organisation administers."""
    if profile.project_id is None:
        return []
    return [
        project for project, outcome, _choice in profile_impact(db, profile)
        if outcome is not ProfileOutcome.NOT_TARGETED and project.id != profile.project_id
    ]


def notify_reached(
    db: Session, *, profile: GovernanceProfile, reached: Sequence[Project], actor: User, what: str,
) -> None:
    """Tells the project managers of the projects a project's profile reaches that it changed.

    Args:
        db: Active session (the notifications are added, not committed).
        profile: The profile (an organisation profile, which has no `reached`, notifies nobody).
        reached: The projects reached, as `reached_projects` returned them before a deletion or after any other change.
        actor: The person who made the change; never told.
        what: What happened, as a short past-tense phrase ("was created", "now binds these projects").

    Side effects:
        One notification per recipient, naming the profile, its owner and the recipient's own reached projects.
    """
    if profile.project_id is None or not reached:
        return
    owner = db.get(Project, profile.project_id)
    owner_name = "" if owner is None else owner.name
    managed: dict[uuid.UUID, list[Project]] = {}
    for project in reached:
        for user_id in get_effective_project_managers(db, project.id):
            if user_id != actor.id:
                managed.setdefault(user_id, []).append(project)
    if not managed:
        return
    for user in db.scalars(select(User).where(User.id.in_(managed), User.is_active.is_(True)).order_by(User.id)):
        projects = managed[user.id]
        names = ", ".join(p.name for p in projects[:5]) + (f" and {len(projects) - 5} more" if len(projects) > 5 else "")
        notifications.notify(
            db, user, notification_type=PROFILE_CHANGED_TYPE,
            title=f'The governance profile "{profile.name}" of {owner_name} {what}',
            body=f"It reaches: {names}. Open Governance in the project to see what applies.",
            project_id=projects[0].id, entity_type="project", entity_id=str(projects[0].id), actor_id=actor.id,
        )

