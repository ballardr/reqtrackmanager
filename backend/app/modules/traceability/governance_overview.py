"""
Module: modules.traceability.governance_overview

The governance starting page of a project: every governance setting with where it comes from, whether an Enforced
profile locks part of it and who can change it.

Responsibilities:
- `build_overview`: read each setting through the same resolver its own screen uses and describe it as one row, so the
  page and the screens cannot disagree about what applies or where it comes from.
- `holders_of`, `project_holders`: name the people who hold the right that changes a setting, once per right.
- `may_see_holders`: whether the caller may be told those names.
- `profile_row_key`: the row (and section) where a policy kind of a profile is read in a project.

Design decisions:
- A row only summarises. The setting's own screen keeps every control, so no setting is edited from two places.
- A source is named in the words of the resolver (a profile's name, `project`, `parent_project`, `organization`); this
  module turns them into `OverviewSourceOut` once, so a new setting adds a row and needs no new source handling.
- A row is listed only while the part it belongs to is in effect for the project, as its section is.
- The people who can change a setting are named by display name and counted beyond the first ten
  (`services.permission_holders`), and only to a caller who may see who holds which role in the project
  (`services.member_role_visibility`). Everyone else reads the right alone, and no holder is searched for.
- Every registered profile contributor appears in `PROFILE_KIND_ROW`, so a policy kind a profile can hold is always
  reachable from the page; a test fails for a kind with no row.

Dependencies: the policy resolvers of this module (`approval_policy`, `review_policy`, `link_review_policy`,
`baseline_policy`, `configuration_policy`, `rules`, `matrices`, `health`, `lifecycle_policy`, `stage_workflow_policy`,
`profile_resolution`), `services.configuration_enforcement`, `services.end_reasons`, `services.permission_holders`,
`services.rbac`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.registry import is_module_subcomponent_enabled
from app.modules.traceability import (
    approval_policy,
    baseline_policy,
    configuration_policy,
    health,
    lifecycle_policy,
    link_review_policy,
    matrices,
    profile_resolution,
    profiles,
    review_policy,
    rules,
    stage_workflow_policy,
)
from app.modules.traceability._shared import (
    APPROVAL_POLICIES,
    BASELINE_POLICIES,
    GOVERNANCE_HEALTH,
    LIFECYCLE_POLICIES,
    MANAGE_ORG_GOVERNANCE,
    MANAGE_PROJECT_GOVERNANCE,
    MANAGE_PROJECT_TRACEABILITY,
    REVIEW_POLICIES,
    TRACEABILITY_MATRICES,
    TRACEABILITY_MODULE_KEY,
    TRACEABILITY_RULES,
)
from app.modules.traceability.enums import HealthMode, ProfileMode, ProfileOutcome
from app.modules.traceability.overview_schemas import (
    GovernanceOverviewOut,
    OverviewArea,
    OverviewChangersOut,
    OverviewLockedSettingOut,
    OverviewRowOut,
    OverviewSourceOut,
    ProfileSettingOut,
    ProjectProfileViewOut,
)
from app.modules.traceability.schemas import RequiredGroupSummaryOut
from app.services import configuration_enforcement, member_role_visibility, permission_holders
from app.services.end_reasons import END_REASONS
from app.services.rbac import (
    MANAGE_PROJECT_LIFECYCLES,
    can_manage_project_settings,
    get_effective_permissions,
    get_effective_project_roles,
    permission_satisfied,
)

# The row keys. Each is the key of the project administration section that edits the setting, except the three that are
# not sections of the Governance group (`LIFECYCLES`, `END_REASONS_KEY`, `MATRICES`), which the screen maps to their page.
PROFILES = "governance-profiles"
OWN_PROFILES = "governance-own-profiles"
APPROVAL = "governance-approval"
REVIEW = "governance-review"
LINK_REVIEW = "governance-link-review"
BASELINE = "governance-baseline"
CONFIGURATION = "governance-configuration"
HEALTH = "governance-health"
RULES = "traceability-rules"
MATRICES = "traceability-matrices"
LIFECYCLES = "lifecycles"
END_REASONS_KEY = "end-reasons"

#: Where a profile's policy kind is read in a project, by the kind's namespaced key.
PROFILE_KIND_ROW: dict[str, str] = {
    f"{TRACEABILITY_MODULE_KEY}:required_groups": PROFILES,
    f"{TRACEABILITY_MODULE_KEY}:lifecycle": LIFECYCLES,
    f"{TRACEABILITY_MODULE_KEY}:stage_workflow": LIFECYCLES,
    f"{TRACEABILITY_MODULE_KEY}:approval": APPROVAL,
    f"{TRACEABILITY_MODULE_KEY}:review": REVIEW,
    f"{TRACEABILITY_MODULE_KEY}:link_review": LINK_REVIEW,
    f"{TRACEABILITY_MODULE_KEY}:configuration_requirements": CONFIGURATION,
    f"{TRACEABILITY_MODULE_KEY}:traceability_rules": RULES,
    f"{TRACEABILITY_MODULE_KEY}:traceability_matrices": MATRICES,
    f"{TRACEABILITY_MODULE_KEY}:baseline": BASELINE,
}

_GOVERNANCE = "governance"
_TRACEABILITY = "traceability"
_LIFECYCLES = "lifecycles"
_SETTINGS = "settings"

#: Each project right a setting is changed with: its formal name.
RIGHT_LABEL: dict[str, str] = {
    _GOVERNANCE: "Manage project governance",
    _TRACEABILITY: "Manage project traceability",
    _LIFECYCLES: "Manage project lifecycles",
    _SETTINGS: "Manage project settings",
}
ORGANISATION_RIGHT_LABEL = "Manage organisation governance"

_RANK = {"profile": 1, "organisation": 2, "ancestor": 3, "project": 4, "default": 5}


def profile_row_key(kind: str) -> str:
    """The row where a profile's policy kind is read in a project.

    Args:
        kind: The kind's namespaced key (`<module key>:<key>`).

    Returns:
        The row key; the profiles row for a kind this module does not know.
    """
    return PROFILE_KIND_ROW.get(kind, PROFILES)


class _Sources:
    """Turns the source words of the resolvers into `OverviewSourceOut` entries."""

    def __init__(self, db: Session, project: Project) -> None:
        self._applied = {a.name: a for a in profile_resolution.applicable_profiles(db, project.id)}

    def one(self, raw: str, ancestor: str | None = None) -> OverviewSourceOut:
        """The source a resolver names.

        Args:
            raw: A profile's name, `project`, `parent_project`, `organization`, `organisation` or `default`.
            ancestor: The parent project's name when the source is `parent_project`.
        """
        if raw == "project":
            return OverviewSourceOut(kind="project")
        if raw == "parent_project":
            return OverviewSourceOut(kind="ancestor", name=ancestor)
        if raw in ("organization", "organisation"):
            return OverviewSourceOut(kind="organisation")
        if raw in ("default", "built_in"):
            return OverviewSourceOut(kind="default")
        applied = self._applied.get(raw)
        return OverviewSourceOut(
            kind="profile", name=raw, profile_id=None if applied is None else applied.profile_id,
            enforced=applied is not None and applied.outcome is ProfileOutcome.ENFORCED,
        )

    def many(self, raws: Iterable[str], ancestor: str | None = None) -> list[OverviewSourceOut]:
        """Each distinct source once, Enforced profiles first, then other profiles, the organisation, a parent project,
        this project; a single `default` entry when there is none."""
        found: dict[tuple[str, str | None], OverviewSourceOut] = {}
        for raw in raws:
            source = self.one(raw, ancestor)
            found.setdefault((source.kind, source.name), source)
        if not found:
            return [OverviewSourceOut(kind="default")]
        return sorted(found.values(), key=lambda s: (_RANK[s.kind], not s.enforced, (s.name or "").casefold()))


class _Rights:
    """Who holds each project right and whether the caller does, each worked out once."""

    def __init__(self, db: Session, project: Project, user: User) -> None:
        self.db = db
        self.project = project
        self.user = user
        self._held = get_effective_permissions(db, user.id, project_id=project.id)
        self._holders: dict[str, OverviewChangersOut] = {}
        self.names_visible = may_see_holders(db, user, project)

    def _atom(self, right: str) -> str | None:
        return {_GOVERNANCE: MANAGE_PROJECT_GOVERNANCE, _TRACEABILITY: MANAGE_PROJECT_TRACEABILITY,
                _LIFECYCLES: MANAGE_PROJECT_LIFECYCLES}.get(right)

    def can(self, right: str) -> bool:
        """Whether the caller holds the right."""
        atom = self._atom(right)
        if atom is None:
            return can_manage_project_settings(self.db, self.user, self.project)
        return permission_satisfied(self._held, atom)

    def holders(self, right: str) -> OverviewChangersOut:
        """The people who hold the right in this project, or the right alone when the caller may not see the names."""
        if not self.names_visible:
            return hidden_holders(RIGHT_LABEL[right])
        if right not in self._holders:
            atom = self._atom(right)
            if atom is not None:
                self._holders[right] = project_holders(self.db, self.project, atom, RIGHT_LABEL[right])
            else:
                found = permission_holders.find_holders(
                    self.db, permission_holders.project_candidates(self.db, self.project),
                    lambda person: can_manage_project_settings(self.db, person, self.project),
                )
                self._holders[right] = OverviewChangersOut(
                    right=RIGHT_LABEL[right], names=list(found.names), more=found.more, complete=found.complete,
                )
        return self._holders[right]


def may_see_holders(db: Session, user: User, project: Project) -> bool:
    """Whether the caller may be told who holds a right in `project`.

    The member role visibility setting of `project` decides, for a caller who has a role there; whoever manages the
    project's settings always may. A caller with no role in it (a profile can be owned by a parent project the caller is
    not a member of) may not, whatever the setting.

    Args:
        db: Active session (read only).
        user: The caller.
        project: The project whose holders would be named.
    """
    if can_manage_project_settings(db, user, project):
        return True
    return bool(get_effective_project_roles(db, user.id, project.id)) and member_role_visibility.caller_may_see(db, user, project)


def hidden_holders(label: str) -> OverviewChangersOut:
    """The right alone, for a caller who may not see who holds it: no name and no count.

    Args:
        label: The right in formal words.
    """
    return OverviewChangersOut(right=label, names=[], more=0, complete=True, names_hidden=True)


def project_holders(db: Session, project: Project, atom: str, label: str) -> OverviewChangersOut:
    """The people who hold a permission atom in a project.

    Args:
        db: Active session (read only).
        project: The project.
        atom: The permission atom.
        label: The right in formal words.
    """
    def holds(person: User) -> bool:
        return permission_satisfied(get_effective_permissions(db, person.id, project_id=project.id), atom)

    found = permission_holders.find_holders(db, permission_holders.project_candidates(db, project), holds)
    return OverviewChangersOut(right=label, names=list(found.names), more=found.more, complete=found.complete)


def holders_of(
    db: Session, organization_id: uuid.UUID, atoms: tuple[str, ...], label: str = ORGANISATION_RIGHT_LABEL,
) -> OverviewChangersOut:
    """The people who hold every one of the organisation permissions `atoms`.

    Args:
        db: Active session (read only).
        organization_id: The organisation.
        atoms: The permission atoms that must all be held.
        label: The right in formal words.
    """
    def holds(person: User) -> bool:
        held = get_effective_permissions(db, person.id, organization_id=organization_id)
        return all(permission_satisfied(held, atom) for atom in atoms)

    found = permission_holders.find_holders(db, permission_holders.organization_candidates(db, organization_id), holds)
    return OverviewChangersOut(right=label, names=list(found.names), more=found.more, complete=found.complete)


def profile_view(
    db: Session, project: Project, state: profile_resolution.ProfileState, user: User,
    required: list[RequiredGroupSummaryOut],
) -> ProjectProfileViewOut:
    """A profile that reaches the project, read as it applies there.

    Args:
        db: Active session (read only).
        project: The project the profile reaches.
        state: The profile with what it does for the project.
        user: The caller, whose right to open the profile's own page is reported.
        required: The groups the profile requires, read by the caller while that part is in effect.

    Returns:
        The profile's mode, effect, required groups, the kinds of policy it holds with their rows and who may change it.
    """
    profile = state.profile
    owner_name = None
    if profile.project_id is None:
        can_open = permission_satisfied(
            get_effective_permissions(db, user.id, organization_id=project.organization_id), MANAGE_ORG_GOVERNANCE,
        )
        changers = (
            holders_of(db, project.organization_id, (MANAGE_ORG_GOVERNANCE,))
            if may_see_holders(db, user, project) else hidden_holders(ORGANISATION_RIGHT_LABEL)
        )
    else:
        owner = db.get(Project, profile.project_id)
        owner_name = None if owner is None else owner.name
        changers = (
            project_holders(db, owner or project, MANAGE_PROJECT_GOVERNANCE, RIGHT_LABEL[_GOVERNANCE])
            if may_see_holders(db, user, owner or project) else hidden_holders(RIGHT_LABEL[_GOVERNANCE])
        )
        can_open = permission_satisfied(get_effective_permissions(db, user.id, project_id=profile.project_id), MANAGE_PROJECT_GOVERNANCE)
    counts = profiles.contribution_counts(db, project.organization_id, [profile.id]).get(profile.id, [])
    return ProjectProfileViewOut(
        id=profile.id, organization_id=project.organization_id, name=profile.name, description=profile.description,
        mode=ProfileMode(profile.mode), outcome=state.outcome, owner_project_id=profile.project_id, owner_project_name=owner_name,
        required_groups=required,
        settings=[
            ProfileSettingOut(key=key, name=name, count=count, row_key=profile_row_key(key))
            for key, name, count in counts if count > 0
        ],
        changers=changers, can_open=can_open,
    )


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    """`1 rule`, `2 rules`."""
    return f"{count} {singular if count == 1 else plural or singular + 's'}"


def _approval(db: Session, project: Project, sources: _Sources) -> tuple[str, list[OverviewSourceOut]]:
    """The approval policy row: how many record types have approvers set here, and from where."""
    general, *entries = approval_policy.project_policy(db, project)
    raws: list[str] = ["project"] if general.own is not None else []
    ancestor: str | None = None
    set_here = limited = 0
    for entry in entries:
        found: list[str] = []
        parts: list[approval_policy.ProjectTypePolicy | approval_policy.ProjectSubtypePolicy] = [entry, *entry.subtypes]
        for part in parts:
            found.extend(s for e in part.effective.approvers for s in e.sources)
            found.extend(part.effective.restricted_by)
            if part.own is not None:
                found.append("project")
            if part.inherited_from:
                found.append("parent_project")
                ancestor = ancestor or part.inherited_from
        if found:
            set_here += 1
        if entry.effective.only:
            limited += 1
        raws.extend(found)
    if not raws:
        return "No approvers are set beyond each record type's own right.", sources.many([])
    summary = f"{set_here} of {_plural(len(entries), 'record type')} have approvers set"
    if limited:
        summary += f"; {limited} limited to the named approvers"
    return summary + ".", sources.many(raws, ancestor)


def _review(db: Session, project: Project, sources: _Sources) -> tuple[str, list[OverviewSourceOut]]:
    """The review policy row: how many record types have a review interval, lead or default owner."""
    general, *entries = review_policy.project_policy(db, project)
    raws: list[str] = ["project"] if general.own is not None else []
    ancestor: str | None = None
    set_here = 0
    for entry in entries:
        found = [s for s in (entry.effective.interval_source, entry.effective.lead_source, entry.effective.owner_source) if s]
        if entry.own is not None:
            found.append("project")
        if entry.inherited_from:
            found.append("parent_project")
            ancestor = ancestor or entry.inherited_from
        if found:
            set_here += 1
        raws.extend(found)
    if not raws:
        return "No review interval, reminder lead or default owner is set.", sources.many([])
    return f"{set_here} of {_plural(len(entries), 'record type')} have review settings.", sources.many(raws, ancestor)


def _link_review(db: Session, project: Project, sources: _Sources) -> tuple[str, list[OverviewSourceOut]]:
    """The link review policy row: how many rules say what happens to a link whose other record left force."""
    policy = link_review_policy.project_policy(db, project)
    if not policy.effective:
        return "No link review rule is set.", sources.many([])
    summary = f"{_plural(len(policy.effective), 'link review rule')} apply."
    return summary, sources.many((i.source for i in policy.effective), policy.inherited_from)


def _baseline(db: Session, project: Project, sources: _Sources) -> tuple[str, list[OverviewSourceOut]]:
    """The baseline policy row: the checks that run before a baseline and the fields it requires."""
    policy = baseline_policy.project_policy(db, project)
    checks = [c for c in policy.checks if c.sources]
    raws = [s for c in checks for s in c.sources] + [s for f in policy.required_fields for s in f.sources]
    if policy.own is not None:
        raws.append("project")
    if not raws:
        return "No baseline check or required field is set.", sources.many([])
    summary = f"{_plural(len(checks), 'check')} and {_plural(len(policy.required_fields), 'required field')} apply."
    return summary, sources.many(raws, policy.inherited_from)


def _configuration(db: Session, project: Project, sources: _Sources) -> tuple[str, list[OverviewSourceOut]]:
    """The configuration requirements row: the modules and settings the project must have."""
    policy = configuration_policy.project_policy(db, project)
    if not policy.effective:
        return "No module or setting is required.", sources.many([])
    summary = f"{_plural(len(policy.effective), 'requirement')} apply."
    return summary, sources.many((i.source for i in policy.effective), policy.inherited_from)


def _rules(db: Session, project: Project, sources: _Sources) -> tuple[str, list[OverviewSourceOut]]:
    """The traceability rules row: how many rules are evaluated and how many the project has hidden."""
    found = rules.effective_rules(db, project)
    if not found:
        return "No traceability rule is set.", sources.many([])
    raws: list[str] = []
    ancestor: str | None = None
    for item in found:
        if item.source == "profile" and item.source_name:
            raws.append(item.source_name)
        elif item.source == "parent_project":
            raws.append("parent_project")
            ancestor = ancestor or item.source_name
        else:
            raws.append("project")
    hidden = sum(1 for item in found if item.hidden)
    summary = f"{_plural(sum(1 for item in found if item.active), 'rule')} apply"
    return summary + (f"; {hidden} hidden by this project." if hidden else "."), sources.many(raws, ancestor)


def _matrices(db: Session, project: Project, sources: _Sources) -> tuple[str, list[OverviewSourceOut]]:
    """The traceability matrices row: the matrices offered, the built-in one excluded from the sources."""
    found = matrices.effective_matrices(db, project)
    own = [item for item in found if item.source != "built_in"]
    raws: list[str] = []
    ancestor: str | None = None
    for item in own:
        if item.source == "profile" and item.source_name:
            raws.append(item.source_name)
        elif item.source == "parent_project":
            raws.append("parent_project")
            ancestor = ancestor or item.source_name
        else:
            raws.append("project")
    shown = sum(1 for item in found if not item.hidden)
    return f"{_plural(shown, 'matrix', 'matrices')} offered.", sources.many(raws, ancestor)


_HEALTH_MODE: dict[HealthMode, str] = {
    HealthMode.ON_DEMAND: "Computed when the page is opened",
    HealthMode.SNAPSHOT_INTERVAL: "Stored snapshot, refreshed on a schedule",
    HealthMode.SNAPSHOT_ON_CHANGE: "Stored snapshot, refreshed after records change",
}


def _health(db: Session, project: Project, sources: _Sources) -> tuple[str, list[OverviewSourceOut]]:
    """The health row: how the project's governance health is kept."""
    settings = health.effective_settings(db, project)
    summary = _HEALTH_MODE[settings.mode]
    if settings.mode is HealthMode.SNAPSHOT_INTERVAL:
        summary += f" (every {_plural(settings.interval_hours, 'hour')})"
    raws = [settings.mode_source, settings.interval_source] if settings.mode is HealthMode.SNAPSHOT_INTERVAL else [settings.mode_source]
    return summary + ".", sources.many(raws)


def _lifecycles(db: Session, project: Project, sources: _Sources) -> tuple[str, list[OverviewSourceOut]]:
    """The lifecycle row: what profiles require of the states, skipping, stale records and stage workflows."""
    policy = lifecycle_policy.resolve_project_policy(db, project.id)
    workflow = stage_workflow_policy.resolve_project_policy(db, project.id)
    raws: list[str] = []
    parts: list[str] = []
    if policy is not None:
        states = sum(len(by_state) for by_state in policy.required.values())
        if states:
            parts.append(f"{_plural(states, 'state')} required")
        if policy.skip_forbidden_by:
            parts.append("skipping steps forbidden")
        if policy.stale:
            parts.append(f"stale record limits for {_plural(len(policy.stale), 'record type')}")
        raws.extend(name for by_state in policy.required.values() for names in by_state.values() for name in names)
        raws.extend(policy.skip_forbidden_by)
        raws.extend(name for rule in policy.stale.values() for name in rule.sources)
    if workflow is not None:
        parts.append("stage workflows set")
        raws.extend(name for names in workflow.required.values() for name in names)
        raws.extend(workflow.restricted_by)
    if not parts:
        return "No profile requires a state, a stale limit or a stage workflow; optional states are chosen by the project.", sources.many([])
    return "; ".join(parts).capitalize() + ".", sources.many(raws)


def _end_reasons(db: Session, project: Project, sources: _Sources) -> tuple[str, list[OverviewSourceOut]]:
    """The end reasons row: the reasons a record may be withdrawn or abandoned for, with the organisation's hidden here."""
    organization_id = project.organization_id
    offered = [t for t in END_REASONS.resolve_effective(db, project.id, organization_id) if t.is_enabled]
    hidden = len(END_REASONS.list_hidden(db, project.id, organization_id))
    source_id = END_REASONS.configuration_source(db, project.id)
    if source_id == project.id:
        own = END_REASONS.has_own_configuration(db, project.id)
        found = [sources.one("project")] if own else [OverviewSourceOut(kind="organisation")]
    else:
        name = db.scalar(select(Project.name).where(Project.id == source_id))
        found = [sources.one("parent_project", name)]
    summary = f"{_plural(len(offered), 'reason')} offered"
    return summary + (f"; {hidden} of the organisation's hidden here." if hidden else "."), found


@dataclass(frozen=True)
class _Spec:
    """How one row is read: its key, name, area, the right that changes it, the part that must be in effect and the reader."""

    key: str
    name: str
    area: OverviewArea
    right: str
    read: Callable[[Session, Project, _Sources], tuple[str, list[OverviewSourceOut]]]
    part: str | None = None


def _profiles_row(db: Session, project: Project, sources: _Sources) -> tuple[str, list[OverviewSourceOut]]:
    """The profiles row: how many profiles apply and how many are only offered."""
    states = [s for s in profile_resolution.project_profile_states(db, project) if s.outcome is not ProfileOutcome.NOT_TARGETED]
    applying = [s for s in states if s.outcome.applies]
    enforced = sum(1 for s in applying if s.outcome is ProfileOutcome.ENFORCED)
    offered = len(states) - len(applying)
    if not states:
        return "No governance profile reaches this project.", sources.many([])
    summary = f"{_plural(len(applying), 'profile')} apply"
    if enforced:
        summary += f" ({enforced} Enforced)"
    if offered:
        summary += f"; {offered} offered and not in use"
    raws = [applied.name for applied in profile_resolution.applicable_profiles(db, project.id)]
    return summary + ".", sources.many(raws)


def _own_profiles_row(db: Session, project: Project, sources: _Sources) -> tuple[str, list[OverviewSourceOut]]:
    """The own profiles row: the profiles this project defines."""
    owned = profile_resolution.owned_profiles(db, project.id)
    if not owned:
        return "This project defines no profile of its own.", [OverviewSourceOut(kind="project")]
    return f"{_plural(len(owned), 'profile')} defined by this project.", [OverviewSourceOut(kind="project")]


_SPECS: tuple[_Spec, ...] = (
    _Spec(PROFILES, "Profiles", "profiles", _GOVERNANCE, _profiles_row),
    _Spec(OWN_PROFILES, "Own profiles", "profiles", _GOVERNANCE, _own_profiles_row),
    _Spec(APPROVAL, "Approval policy", "policies", _GOVERNANCE, _approval, APPROVAL_POLICIES),
    _Spec(REVIEW, "Review policy", "policies", _GOVERNANCE, _review, REVIEW_POLICIES),
    _Spec(LINK_REVIEW, "Link review policy", "policies", _GOVERNANCE, _link_review, REVIEW_POLICIES),
    _Spec(BASELINE, "Baseline policy", "policies", _GOVERNANCE, _baseline, BASELINE_POLICIES),
    _Spec(CONFIGURATION, "Configuration requirements", "policies", _GOVERNANCE, _configuration, BASELINE_POLICIES),
    _Spec(HEALTH, "Health", "policies", _GOVERNANCE, _health, GOVERNANCE_HEALTH),
    _Spec(RULES, "Traceability rules", "traceability", _TRACEABILITY, _rules, TRACEABILITY_RULES),
    _Spec(MATRICES, "Traceability matrices", "traceability", _TRACEABILITY, _matrices, TRACEABILITY_MATRICES),
    _Spec(LIFECYCLES, "Lifecycles", "lifecycle", _LIFECYCLES, _lifecycles, LIFECYCLE_POLICIES),
    _Spec(END_REASONS_KEY, "End reasons", "lifecycle", _SETTINGS, _end_reasons),
)


def build_overview(db: Session, project: Project, user: User) -> GovernanceOverviewOut:
    """Describes every governance setting of the project.

    Args:
        db: Active session (read only).
        project: The project.
        user: The caller, whose right to change each setting is reported.

    Returns:
        The rows of the settings whose part is in effect, the project settings a profile locks and, when anything is
        locked, the people who may change an Enforced profile.
    """
    sources = _Sources(db, project)
    rights = _Rights(db, project, user)
    rows: list[OverviewRowOut] = []
    for spec in _SPECS:
        if spec.part is not None and not is_module_subcomponent_enabled(db, project.id, TRACEABILITY_MODULE_KEY, spec.part):
            continue
        summary, found = spec.read(db, project, sources)
        rows.append(OverviewRowOut(
            key=spec.key, name=spec.name, area=spec.area, summary=summary, sources=found,
            locked_by=[s.name for s in found if s.kind == "profile" and s.enforced and s.name is not None],
            changers=rights.holders(spec.right), can_change=rights.can(spec.right),
        ))
    locked: list[OverviewLockedSettingOut] = []
    if is_module_subcomponent_enabled(db, project.id, TRACEABILITY_MODULE_KEY, BASELINE_POLICIES):
        locked = [
            OverviewLockedSettingOut(key=lock.key, name=lock.name, sources=list(lock.sources), required=lock.required)
            for lock in sorted(configuration_enforcement.locked_settings(db, project.id).values(), key=lambda s: s.name.casefold())
        ]
    changers = None
    if locked or any(row.locked_by for row in rows):
        changers = (
            holders_of(db, project.organization_id, (MANAGE_ORG_GOVERNANCE,))
            if rights.names_visible else hidden_holders(ORGANISATION_RIGHT_LABEL)
        )
    return GovernanceOverviewOut(rows=rows, locked_settings=locked, organisation_changers=changers)

