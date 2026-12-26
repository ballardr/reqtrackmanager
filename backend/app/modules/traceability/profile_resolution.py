"""
Module: modules.traceability.profile_resolution

Works out what each governance profile of an organisation does for a project: whether it reaches the project, binds it,
applies by default, is opted out of, is opted in to or is merely offered.

Responsibilities:
- `outcome_for`: the one rule turning a profile, its targets, exemptions and the project's choice into a
  `ProfileOutcome`.
- `applicable_profiles`: the profiles whose policy applies to a project, in precedence order (Enforced, then Default,
  then opted-in), for the policy resolvers of the later parts to read.
- `project_profile_states`: every profile of the project's organisation with its outcome, for the project's view.
- `profile_impact`: one profile's outcome for every project of the organisation, for the organisation's view.

Design decisions:
- Policy resolution order (Enforced profiles, then the project's own Default and opted-in profiles, then its own rows,
  then the nearest ancestor project's, then the built-in default) is applied by each policy kind's resolver; this file
  gives the first two tiers and the order within them. Within a tier profiles are ordered by name and then id, so the
  order is stable; where two profiles set the same policy the kind states its own merge rule.
- Reach down the project tree is the target's or exemption's `include_children`; a project's choice never covers its
  children (see `models`).
- A project's own profile reaches only that project and the projects nested in it, whatever its targets say, so a project
  that moves out of the subtree stops being reached. It takes effect only while its owner may define profiles
  (`definition_control`): a project the organisation refuses has its profiles kept and not applied.
- An applied profile is named for its owner when a project owns it (`Name (Project)`), so every place that names the
  winning source tells an organisation profile from a project's.
- Reads load a profile's rows in bulk, never per project or per row, so an organisation-wide view costs a fixed number
  of statements. A single project's resolution reads only the rows that mention the project or its ancestors.
- A profile whose stored mode no longer matches an old choice or exemption ignores the stale row.

Dependencies: `modules.traceability.models`, `definition_control` (which owners may not define profiles),
`services.project_definitions`, `services.project_hierarchy` (ancestor chain).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.registry import lookup_memo
from app.modules.traceability import definition_control
from app.modules.traceability._shared import PROFILE_DEFINITION_KIND
from app.modules.traceability.enums import ProfileMode, ProfileOutcome, ProfileTargetKind
from app.modules.traceability.models import (
    GovernanceProfile,
    GovernanceProfileChoice,
    GovernanceProfileExemption,
    GovernanceProfileTarget,
)
from app.services import project_definitions
from app.services.project_hierarchy import get_project_chain_ids

_TIER = {ProfileOutcome.ENFORCED: 0, ProfileOutcome.DEFAULT: 1, ProfileOutcome.OPTED_IN: 2}
_ANCESTOR_WALK_CAP = 5000


@dataclass(frozen=True)
class ProfileState:
    """One profile's effect on one project.

    Attributes:
        profile: The profile.
        outcome: What it does for the project.
        choice: The project's stored choice (`opted_in`), or `None` when it has none.
    """

    profile: GovernanceProfile
    outcome: ProfileOutcome
    choice: bool | None


@dataclass(frozen=True)
class AppliedProfile:
    """A profile whose policy applies to a project.

    Attributes:
        profile_id: The profile.
        name: Its display name (`display_name`), for naming the winning source in the UI.
        mode: Its `ProfileMode` value.
        outcome: `enforced`, `default` or `opted_in`.
    """

    profile_id: uuid.UUID
    name: str
    mode: str
    outcome: ProfileOutcome
    owner_project_id: uuid.UUID | None = None


def display_name(profile: GovernanceProfile, owner_names: Mapping[uuid.UUID, str]) -> str:
    """The name a profile is shown by where several owners' profiles meet: its own name, with its owning project's when a
    project owns it."""
    if profile.project_id is None:
        return profile.name
    return f"{profile.name} ({owner_names.get(profile.project_id, '')})"


class ProfileRows:
    """The targets, exemptions and choices of a set of profiles, indexed for `outcome_for`.

    Attributes:
        profiles: The profiles, ordered by name.
        targets: Each profile's targets.
        exemptions: Each profile's exemptions.
        choices: Each `(profile, project)` choice (`opted_in`).
    """

    def __init__(
        self, profiles: Sequence[GovernanceProfile], targets: Sequence[GovernanceProfileTarget],
        exemptions: Sequence[GovernanceProfileExemption], choices: Sequence[GovernanceProfileChoice],
    ) -> None:
        self.profiles = list(profiles)
        self.targets: dict[uuid.UUID, list[GovernanceProfileTarget]] = defaultdict(list)
        self.exemptions: dict[uuid.UUID, list[GovernanceProfileExemption]] = defaultdict(list)
        self.choices: dict[tuple[uuid.UUID, uuid.UUID], bool] = {}
        for target in targets:
            self.targets[target.profile_id].append(target)
        for exemption in exemptions:
            self.exemptions[exemption.profile_id].append(exemption)
        for choice in choices:
            self.choices[(choice.profile_id, choice.project_id)] = choice.opted_in


def _covers(
    rows: Sequence[GovernanceProfileTarget] | Sequence[GovernanceProfileExemption], project_id: uuid.UUID,
    ancestors: Collection[uuid.UUID],
) -> bool:
    """Whether a row names the project, or names an ancestor and reaches its children."""
    return any(row.project_id == project_id or (row.include_children and row.project_id in ancestors) for row in rows)


def _owner_reaches(
    profile: GovernanceProfile, project_id: uuid.UUID, ancestors: Collection[uuid.UUID], blocked: Collection[uuid.UUID],
) -> bool:
    """Whether the profile's owner leaves it able to reach the project: an organisation profile always does; a project's
    reaches only that project and those nested in it, and only while the owner may define profiles."""
    owner = profile.project_id
    if owner is None:
        return True
    return (owner == project_id or owner in ancestors) and owner not in blocked


def outcome_for(
    rows: ProfileRows, profile: GovernanceProfile, project_id: uuid.UUID, ancestors: Collection[uuid.UUID],
    blocked: Collection[uuid.UUID] = (),
) -> ProfileOutcome:
    """What `profile` does for the project.

    Args:
        rows: The loaded rows of the profile (and others).
        profile: The profile.
        project_id: The project.
        ancestors: The project's ancestors (not the project itself).
        blocked: The projects that may not define profiles, whose own profiles reach nothing.

    Returns:
        `NOT_TARGETED` when the profile does not reach the project; for an Enforced profile `EXEMPT` or `ENFORCED`; for a
        Default profile `OPTED_OUT` or `DEFAULT`; for an Opt-in profile `OPTED_IN` or `AVAILABLE`.
    """
    if not _owner_reaches(profile, project_id, ancestors, blocked):
        return ProfileOutcome.NOT_TARGETED
    if profile.target_kind != ProfileTargetKind.ALL_PROJECTS.value and not _covers(
        rows.targets.get(profile.id, ()), project_id, ancestors
    ):
        return ProfileOutcome.NOT_TARGETED
    if profile.mode == ProfileMode.ENFORCED.value:
        return ProfileOutcome.EXEMPT if _covers(rows.exemptions.get(profile.id, ()), project_id, ancestors) else ProfileOutcome.ENFORCED
    choice = rows.choices.get((profile.id, project_id))
    if profile.mode == ProfileMode.DEFAULT.value:
        return ProfileOutcome.OPTED_OUT if choice is False else ProfileOutcome.DEFAULT
    return ProfileOutcome.OPTED_IN if choice is True else ProfileOutcome.AVAILABLE


def _load_rows(
    db: Session, organization_id: uuid.UUID, *, profile_id: uuid.UUID | None = None, project_id: uuid.UUID | None = None,
    chain: Sequence[uuid.UUID] = (), include_owned: bool = False,
) -> ProfileRows:
    """Loads profiles with their rows, narrowed to one profile or to the rows that mention one project (its own and, for
    targets and exemptions, its ancestors').

    Args:
        db: An active session.
        organization_id: The organisation.
        profile_id: One profile of either owner.
        project_id: A project: the organisation's profiles and those owned by it or its ancestors (`chain`).
        chain: The project's chain, itself first, with `project_id`.
        include_owned: Without `project_id` or `profile_id`, whether profiles owned by projects are loaded too; by default
            only the organisation's own are.
    """
    profile_query = select(GovernanceProfile).where(GovernanceProfile.organization_id == organization_id)
    if profile_id is not None:
        profile_query = profile_query.where(GovernanceProfile.id == profile_id)
    elif project_id is not None:
        profile_query = profile_query.where(or_(GovernanceProfile.project_id.is_(None), GovernanceProfile.project_id.in_(chain)))
    elif not include_owned:
        profile_query = profile_query.where(GovernanceProfile.project_id.is_(None))
    profiles = list(db.scalars(profile_query.order_by(GovernanceProfile.name, GovernanceProfile.id)))
    if not profiles:
        return ProfileRows([], [], [], [])
    ids = [p.id for p in profiles]
    target_query = select(GovernanceProfileTarget).where(GovernanceProfileTarget.profile_id.in_(ids)).order_by(
        GovernanceProfileTarget.created_at, GovernanceProfileTarget.id
    )
    exemption_query = select(GovernanceProfileExemption).where(GovernanceProfileExemption.profile_id.in_(ids)).order_by(
        GovernanceProfileExemption.created_at, GovernanceProfileExemption.id
    )
    choice_query = select(GovernanceProfileChoice).where(GovernanceProfileChoice.profile_id.in_(ids))
    if project_id is not None:
        target_query = target_query.where(GovernanceProfileTarget.project_id.in_(chain))
        exemption_query = exemption_query.where(GovernanceProfileExemption.project_id.in_(chain))
        choice_query = choice_query.where(GovernanceProfileChoice.project_id == project_id)
    choices = list(db.scalars(choice_query))  # query-order-ok: fills a dict keyed by profile and project
    return ProfileRows(profiles, list(db.scalars(target_query)), list(db.scalars(exemption_query)), choices)


def rows_for_project(db: Session, project: Project) -> tuple[ProfileRows, list[uuid.UUID]]:
    """The profiles that can reach one project (the organisation's and its own and its ancestors') with the rows that
    mention it or its ancestors, and those ancestors (nearest first, without the project itself)."""
    chain = get_project_chain_ids(db, project.id)
    return _load_rows(db, project.organization_id, project_id=project.id, chain=chain), chain[1:]


def require_owner_may_define(db: Session, profile: GovernanceProfile, kind: str | None = None) -> None:
    """Refuses a write to a project's profile while the organisation does not allow its owner to define profiles, or to
    define `kind` of policy in them. An organisation profile is never refused; removing a profile or policy needs no
    check.

    Args:
        db: Active session (read only).
        profile: The profile written to.
        kind: The kind of policy being set (`approval`, `review`, ...), or `None` for the profile itself.

    Raises:
        HTTPException: 409 naming what decided.
    """
    if profile.project_id is None:
        return
    owner = db.get(Project, profile.project_id)
    if owner is None:
        return
    project_definitions.require_may_define(db, owner, PROFILE_DEFINITION_KIND)
    if kind is not None:
        project_definitions.require_may_define(db, owner, kind)


def blocked_owners_of(db: Session, project_id: uuid.UUID) -> frozenset[uuid.UUID]:
    """The members of the project's chain that may not define profiles."""
    return project_definitions.excluded_owners(db, project_id, PROFILE_DEFINITION_KIND)


def project_profile_states(db: Session, project: Project) -> list[ProfileState]:
    """Every profile that can reach the project's organisation view of it, with what it does for the project.

    Args:
        db: An active session.
        project: The project.

    Returns:
        One `ProfileState` per profile of the organisation and per profile owned by the project or an ancestor, ordered by
        profile name. Profiles that do not reach the project are included (`NOT_TARGETED`) so a caller decides whether to
        show them.
    """
    rows, ancestors = rows_for_project(db, project)
    blocked = blocked_owners_of(db, project.id)
    return [
        ProfileState(
            profile=p, outcome=outcome_for(rows, p, project.id, ancestors, blocked), choice=rows.choices.get((p.id, project.id)),
        )
        for p in rows.profiles
    ]


def applicable_profiles(db: Session, project_id: uuid.UUID) -> list[AppliedProfile]:
    """The profiles whose policy applies to the project, in precedence order.

    Args:
        db: An active session.
        project_id: The project.

    Returns:
        Enforced profiles first, then Default profiles the project has not opted out of, then Opt-in profiles it chose.
        Within a tier an organisation's profiles come before projects', the outermost owning project first, then by name.
        Empty when the project does not exist or no profile applies.
    """
    return list(_applied_profiles(db, project_id))


@lookup_memo
def _applied_profiles(db: Session, project_id: uuid.UUID) -> tuple[AppliedProfile, ...]:
    """The resolution behind `applicable_profiles`, kept for the rest of a `memoize_module_state()` block: each policy
    kind, rule list and baseline check kind of one read asks it again."""
    project = db.get(Project, project_id)
    if project is None:
        return ()
    rows, ancestors = rows_for_project(db, project)
    blocked = blocked_owners_of(db, project_id)
    found = [
        (p, outcome) for p in rows.profiles
        if (outcome := outcome_for(rows, p, project.id, ancestors, blocked)).applies
    ]
    owner_ids = {p.project_id for p, _ in found if p.project_id is not None}
    owner_names = project_names(db, owner_ids)
    depth = {owner: len(ancestors) - position for position, owner in enumerate(ancestors)}
    depth[project_id] = len(ancestors) + 1

    def rank(profile: GovernanceProfile) -> int:
        return 0 if profile.project_id is None else 1 + depth.get(profile.project_id, 0)

    applied = [
        (rank(p), AppliedProfile(
            profile_id=p.id, name=display_name(p, owner_names), mode=p.mode, outcome=outcome, owner_project_id=p.project_id,
        ))
        for p, outcome in found
    ]
    applied.sort(key=lambda item: (_TIER[item[1].outcome], item[0], item[1].name.casefold(), str(item[1].profile_id)))
    return tuple(a for _, a in applied)


def ancestors_by_project(db: Session, organization_id: uuid.UUID) -> tuple[dict[uuid.UUID, Project], dict[uuid.UUID, frozenset[uuid.UUID]]]:
    """Every project of the organisation with each one's ancestors, from one read of the tree (cycle-safe)."""
    projects = {p.id: p for p in db.scalars(select(Project).where(Project.organization_id == organization_id))}
    ancestors: dict[uuid.UUID, frozenset[uuid.UUID]] = {}
    for project_id in projects:
        seen: list[uuid.UUID] = []
        parent = projects[project_id].parent_project_id
        while parent is not None and parent in projects and parent not in seen and len(seen) < _ANCESTOR_WALK_CAP:
            seen.append(parent)
            parent = projects[parent].parent_project_id
        ancestors[project_id] = frozenset(seen)
    return projects, ancestors


def blocked_owners_by_project(db: Session, organization_id: uuid.UUID) -> dict[uuid.UUID, frozenset[uuid.UUID]]:
    """For every project of the organisation that has any, the members of its chain that may not define profiles, from
    one read of the control and the project tree. A project with none is absent."""
    return definition_control.blocked_profile_owners(db, organization_id)


def profile_impact(db: Session, profile: GovernanceProfile) -> list[tuple[Project, ProfileOutcome, bool | None]]:
    """What one profile does for the projects it can reach.

    Args:
        db: An active session.
        profile: The profile.

    Returns:
        `(project, outcome, choice)` for each project, ordered by project name; `NOT_TARGETED` projects are included. An
        organisation profile is asked of every project of the organisation, a project's only of the projects nested in it
        and itself.
    """
    rows = _load_rows(db, profile.organization_id, profile_id=profile.id)
    projects, ancestors = ancestors_by_project(db, profile.organization_id)
    own = next((p for p in rows.profiles if p.id == profile.id), profile)
    blocked = blocked_owners_by_project(db, profile.organization_id) if own.project_id is not None else {}
    owner = own.project_id
    return [
        (
            project, outcome_for(rows, own, project.id, ancestors[project.id], blocked.get(project.id, ())),
            rows.choices.get((profile.id, project.id)),
        )
        for project in sorted(projects.values(), key=lambda p: (p.name.casefold(), str(p.id)))
        if owner is None or owner == project.id or owner in ancestors[project.id]
    ]


def rows_for_profiles(db: Session, organization_id: uuid.UUID) -> ProfileRows:
    """The organisation's own profiles with their targets and exemptions (choices omitted), for the organisation's list."""
    rows = _load_rows(db, organization_id)
    return ProfileRows(rows.profiles, [t for ts in rows.targets.values() for t in ts], [e for es in rows.exemptions.values() for e in es], [])


def rows_for_profile_list(db: Session, profiles: Sequence[GovernanceProfile]) -> ProfileRows:
    """The given profiles (of either owner), ordered by name, with their targets and exemptions (choices omitted)."""
    ordered = sorted(profiles, key=lambda p: (p.name, str(p.id)))
    if not ordered:
        return ProfileRows([], [], [], [])
    ids = [p.id for p in ordered]
    return ProfileRows(
        ordered,
        list(db.scalars(
            select(GovernanceProfileTarget).where(GovernanceProfileTarget.profile_id.in_(ids))
            .order_by(GovernanceProfileTarget.created_at, GovernanceProfileTarget.id)
        )),
        list(db.scalars(
            select(GovernanceProfileExemption).where(GovernanceProfileExemption.profile_id.in_(ids))
            .order_by(GovernanceProfileExemption.created_at, GovernanceProfileExemption.id)
        )),
        [],
    )


def owned_profiles(db: Session, project_id: uuid.UUID) -> list[GovernanceProfile]:
    """The profiles one project owns, ordered by name."""
    return list(db.scalars(
        select(GovernanceProfile).where(GovernanceProfile.project_id == project_id).order_by(GovernanceProfile.name, GovernanceProfile.id)
    ))


def rows_for_all_profiles(db: Session, organization_id: uuid.UUID) -> ProfileRows:
    """Every profile of the organisation, its own and those owned by projects, with targets, exemptions and every
    project choice: what a view across all projects (the hold, the reach of required groups) reads."""
    return _load_rows(db, organization_id, include_owned=True)


def project_labels(db: Session, project_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, tuple[str, str]]:
    """The name and the code of the given projects in one read.

    Args:
        db: Active session (read only).
        project_ids: The projects.

    Returns:
        `(name, code)` by project id; a project that no longer exists is absent.
    """
    if not project_ids:
        return {}
    found = db.execute(select(Project.id, Project.name, Project.code).where(Project.id.in_(project_ids))).tuples().all()
    return {project_id: (name, code) for project_id, name, code in found}


def project_names(db: Session, project_ids: Collection[uuid.UUID]) -> Mapping[uuid.UUID, str]:
    """The names of the given projects in one read."""
    if not project_ids:
        return {}
    return dict(db.execute(select(Project.id, Project.name).where(Project.id.in_(project_ids))).tuples().all())
