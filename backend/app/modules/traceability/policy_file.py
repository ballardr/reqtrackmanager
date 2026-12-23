"""
Module: modules.traceability.policy_file

Export and import of governance policy as one versioned JSON file: an organisation's profiles, or a project's own
policy and own profiles.

Responsibilities:
- Export the profiles an organisation or a project owns (name, description, mode, reach, exemptions and the rows of every
  registered `ProfileContributor`), and a project's own policy rows, by portable key (project code, role, group and link
  type names).
- Plan an import (`run`): resolve each file profile to a destination profile, write it through the same functions the
  screens use, and report what was created, changed, removed, left unchanged, refused or skipped, with each changed row
  before and after. A preview runs the same plan inside a savepoint that is rolled back, so the preview and the apply cannot
  differ.
- Refuse, never apply, what an import must not do (see the decisions below), and skip a policy kind the importer has no
  right to change or the organisation does not let a project define.
- Fingerprint a plan (`digest`), so an apply of a plan the data has since moved away from is refused.

Design decisions:
- One file shape serves both levels. A profile of either level imports at either level; a project's own policy
  (`own_policies`) imports only into a project, because an organisation has no policy outside its profiles.
- A kind joins the file by registering a `ProfileContributor`: its `export_rows`/`import_rows` give the rows, `row_key`
  the identity that tells a changed row from a new one, `definition_kind` and the permission fields the checks of the
  screens. The file code names no kind.
- An import deletes nothing unless `replace` is chosen: a row, target or exemption the file lacks is untouched, a target
  set only grows, and a profile's reach never narrows (`all_projects` to `selected_projects` is refused).
- With `replace` the destination is made to match the file: a profile of the destination owner that the file does not name
  (after the person's destination choices; a profile left out of the import still counts as named), and on a matched
  profile each row, target and exemption the file lacks, are removed through the functions the screens use (a row through
  its contributor's `remove_rows`/`remove_project`), and a reach may narrow. A project's own policy is replaced only when
  the file carries an `own_policies` section. A kind the importer cannot change, or that is not switched on, is skipped and
  never removed from.
- An Enforced profile is never deleted or reduced by a file, with or without `replace`: removing a requirement would
  relax enforcement, and that is a change made on screen where its effect is shown. It is reported as refused (a whole
  profile) or with a warning (what was withheld).
- On a profile that is Enforced before the import only additions are applied: an existing row that differs, a mode
  change and an exemption are refused and listed, to be made on screen where the person sees their effect. Other profiles
  take every change the importer's rights allow.
- Projects are matched by project code inside the destination organisation (for a project's import, inside that project and
  its nested projects, so a name outside it is never disclosed); an unmatched project is listed and left out, and a file never
  widens a profile to every project. A project-level file's own project code stands for the destination
  project, so a profile that reached its own project reaches the one it is imported into.
- Required groups grant access, so they are not carried into a project's profile (the bundle rule): they are listed as
  skipped there.
- Row removals are audited under the importing user through the `removal_actor` context, because the contributors' removal
  hook takes no actor.
- Rows are removed after every kind has been written and in the reverse of registration order, so a kind another kind
  refers to (required groups, named by an approval policy) is removed last.
- Audit: one event per profile that an import created or changed, with row keys (written and removed) and no values (a row
  can hold a person's email address), and one event for the import or export itself with counts.

Dependencies: `modules.traceability.profiles` (writes), `profile_resolution`, `modules.registry` (contributors),
`services.project_definitions` (the organisation's control of what a project defines), `services.rbac`, `services.managed_grants`, `services.audit`.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules import registry
from app.modules.seams import ProfileContributor
from app.modules.traceability import profile_resolution, profiles
from app.modules.traceability._shared import PROFILE_DEFINITION_KIND, REQUIRED_GROUPS, removal_actor
from app.modules.traceability.enums import ProfileMode, ProfileTargetKind
from app.modules.traceability.models import (
    GovernanceProfile,
    GovernanceProfileExemption,
    GovernanceProfileTarget,
)
from app.services import managed_grants, project_definitions
from app.services.audit import log_event
from app.services.project_hierarchy import get_descendant_project_ids, get_project_chain_ids
from app.services.rbac import get_effective_permissions, permission_satisfied

FORMAT = "reqtrack-governance-policies"
VERSION = 1
FILE_AUDIT_ENTITY_TYPE = "governance_policy_file"

State = Literal["create", "change", "unchanged", "refused", "skipped", "add", "unmatched", "update", "left_out", "remove"]


@dataclass
class FieldPlan:
    """A profile field the file would change.

    Attributes:
        field: `description`, `mode` or `target_kind`.
        before: The current value as shown, `None` for a new profile.
        after: The value in the file as shown.
        state: `change`, `unchanged` or `refused`.
        reason: Why it was refused.
    """

    field: str
    before: str | None
    after: str | None
    state: State
    reason: str | None = None


@dataclass
class ReachPlan:
    """A target or exemption the file names.

    Attributes:
        kind: `target` or `exemption`.
        project_code: The project's code in the file.
        project_name: The matched project's name, `None` when unmatched.
        include_children: Whether nested projects are included.
        state: `add`, `change`, `unchanged`, `unmatched`, `refused` or `remove`.
        reason: Why it was not applied.
    """

    kind: Literal["target", "exemption"]
    project_code: str
    project_name: str | None
    include_children: bool
    state: State
    reason: str | None = None


@dataclass
class RowPlan:
    """One policy row the file holds.

    Attributes:
        policy_key: The contributor key (`traceability:approval`).
        policy_name: The kind's display name.
        row_key: The row's identity within its profile.
        state: `create`, `change`, `unchanged`, `refused`, `skipped` or `remove` (a row the file lacks, removed by `replace`).
        before: The row now, for a change or a removal.
        after: The row as it would be.
        reason: Why it was refused or skipped.
    """

    policy_key: str
    policy_name: str
    row_key: str
    state: State
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    reason: str | None = None


@dataclass
class ProfilePlan:
    """What the file does to one profile.

    Attributes:
        file_name: The profile's name in the file; empty for a profile `replace` removes because the file lacks it.
        target_name: The destination profile's name.
        owner: `organisation` or `project`.
        state: `create`, `update`, `unchanged`, `refused`, `left_out` or `remove` (a destination profile the file lacks,
            deleted by `replace`).
        reason: Why the whole profile was refused (or an Enforced profile kept).
        fields: Field changes.
        reach: Targets and exemptions.
        rows: Policy rows.
        warnings: What could not be resolved here.
    """

    file_name: str
    target_name: str
    owner: Literal["organisation", "project"]
    state: State
    reason: str | None = None
    fields: list[FieldPlan] = field(default_factory=list)
    reach: list[ReachPlan] = field(default_factory=list)
    rows: list[RowPlan] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class OwnPoliciesPlan:
    """What the file does to the project's own policy rows.

    Attributes:
        state: `update`, `unchanged`, `skipped` or `refused`.
        reason: Why it was skipped.
        rows: Policy rows.
        warnings: What could not be resolved here.
    """

    state: State
    reason: str | None = None
    rows: list[RowPlan] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class Plan:
    """The result of reading a file against a destination.

    Attributes:
        profiles: One entry per profile of the file.
        own_policies: The project's own policy, `None` when the file carries none.
        warnings: File-level notes.
        counts: Rows and profiles by state.
        digest: Fingerprint of everything above.
    """

    profiles: list[ProfilePlan]
    own_policies: OwnPoliciesPlan | None
    warnings: list[str]
    counts: dict[str, int] = field(default_factory=dict)
    digest: str = ""


@dataclass(frozen=True)
class Selection:
    """The importer's choice for one profile of the file.

    Attributes:
        file_name: The profile's name in the file.
        target_name: The destination profile's name; `None` is the same name.
        include: Whether to import it.
    """

    file_name: str
    target_name: str | None = None
    include: bool = True


def canonical(value: Any) -> str:
    """`value` as stable JSON, so two rows compare equal whatever their key order."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


# --- export ---------------------------------------------------------------------------------------------


def _code_by_id(db: Session, project_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """The code of each project."""
    if not project_ids:
        return {}
    return {pid: code for pid, code in db.execute(select(Project.id, Project.code).where(Project.id.in_(project_ids))).tuples()}


def _contributors(*, include_required_groups: bool) -> list[tuple[str, ProfileContributor]]:
    """The registered policy kinds as `("<module_key>:<key>", contributor)`, optionally without required groups."""
    return [
        (f"{module_key}:{c.key}", c) for module_key, c in registry.get_profile_contributors()
        if include_required_groups or c.sub_component != REQUIRED_GROUPS
    ]


def _export_profile(
    db: Session, profile: GovernanceProfile, contributors: Sequence[tuple[str, ProfileContributor]], codes: Mapping[uuid.UUID, str],
) -> dict[str, Any]:
    """One profile as a file entry."""
    targets = list(db.scalars(select(GovernanceProfileTarget).where(GovernanceProfileTarget.profile_id == profile.id)))
    exemptions = list(db.scalars(select(GovernanceProfileExemption).where(GovernanceProfileExemption.profile_id == profile.id)))
    policies = {key: rows for key, c in contributors if (rows := c.export_rows(db, profile.id))}
    return {
        "name": profile.name, "description": profile.description, "mode": profile.mode, "target_kind": profile.target_kind,
        "targets": sorted(
            ({"project_code": codes[t.project_id], "include_children": t.include_children} for t in targets if t.project_id in codes),
            key=lambda e: e["project_code"],
        ),
        "exemptions": sorted(
            (
                {"project_code": codes[e.project_id], "include_children": e.include_children, "reason": e.reason}
                for e in exemptions if e.project_id in codes
            ),
            key=lambda e: e["project_code"],
        ),
        "policies": policies,
    }


def _known_kinds(kinds: Sequence[str] | None, *, include_required_groups: bool) -> list[tuple[str, ProfileContributor]]:
    """The contributors named by `kinds` (every one when `None`).

    Raises:
        HTTPException: 422 for a kind that is not registered (or not carried at this level).
    """
    available = _contributors(include_required_groups=include_required_groups)
    if kinds is None:
        return available
    named = set(kinds)
    unknown = sorted(named - {k for k, _ in available})
    if unknown:
        raise HTTPException(422, f"Unknown policy kind: {unknown[0]}.")
    return [(k, c) for k, c in available if k in named]


def in_effect_profiles(db: Session, project: Project) -> list[GovernanceProfile]:
    """The profiles whose policy applies to the project, in precedence order: an organisation's, an ancestor project's and
    its own."""
    applied = profile_resolution.applicable_profiles(db, project.id)
    by_id = {
        p.id: p for p in db.scalars(select(GovernanceProfile).where(GovernanceProfile.id.in_([a.profile_id for a in applied])))
    } if applied else {}
    return [by_id[a.profile_id] for a in applied if a.profile_id in by_id]


def _own_rows(
    db: Session, project: Project, contributors: Sequence[tuple[str, ProfileContributor]], *, in_effect: bool,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str]]:
    """The project's own policy rows by kind, and the code of the project each kind's rows belong to. In effect, a kind the
    project has no rows of takes its nearest ancestor's."""
    chain = [project] if not in_effect else [project, *_ancestors(db, project)]
    rows: dict[str, list[dict[str, Any]]] = {}
    owners: dict[str, str] = {}
    for key, c in contributors:
        if c.export_project is None:
            continue
        for owner in chain:
            found = c.export_project(db, owner)
            if found:
                rows[key] = found
                owners[key] = owner.code
                break
    return rows, owners


def _ancestors(db: Session, project: Project) -> list[Project]:
    """The project's ancestors, nearest first."""
    ids = [pid for pid in get_project_chain_ids(db, project.id) if pid != project.id]
    by_id = {p.id: p for p in db.scalars(select(Project).where(Project.id.in_(ids)))} if ids else {}
    return [by_id[i] for i in ids if i in by_id]


def export_file(
    db: Session, organization: Organization, project: Project | None, profile_ids: Sequence[uuid.UUID] | None,
    *, include_own_policies: bool = True, kinds: Sequence[str] | None = None, scope: Literal["own", "in_effect"] = "own",
) -> dict[str, Any]:
    """The policy file of an organisation's profiles or of a project's profiles and policy.

    Args:
        db: Active session (read only).
        organization: The organisation.
        project: The project for a project-level file, `None` for the organisation's.
        profile_ids: The profiles to carry, or `None` for every profile of the scope.
        include_own_policies: Whether a project-level file also carries the project's own policy rows.
        kinds: The policy kinds (`<module>:<key>`) to carry, or `None` for every kind. With kinds named and no profile
            named, a profile with no row of those kinds is left out.
        scope: `own` carries the profiles the owner holds; `in_effect` (a project only) carries every profile whose policy
            applies to the project (an organisation's, an ancestor's and its own) and the own policy rows the project
            follows, so the file states everything in force.

    Returns:
        The file as a JSON-serialisable mapping.

    Raises:
        HTTPException: 422 when a named profile is not in the scope, a kind is unknown or `in_effect` is asked of an
            organisation.
    """
    if scope == "in_effect" and project is None:
        raise HTTPException(422, "Only a project's file can carry the policy in effect.")
    in_effect = scope == "in_effect"
    if in_effect and project is not None:
        owned = in_effect_profiles(db, project)
    elif project is not None:
        owned = profile_resolution.owned_profiles(db, project.id)
    else:
        owned = list(db.scalars(
            select(GovernanceProfile).where(
                GovernanceProfile.organization_id == organization.id, GovernanceProfile.project_id.is_(None),
            ).order_by(GovernanceProfile.name)
        ))
    if profile_ids is not None:
        by_id = {p.id: p for p in owned}
        missing = [pid for pid in profile_ids if pid not in by_id]
        if missing:
            raise HTTPException(422, "A profile named for export is not one of this scope's profiles.")
        owned = [by_id[pid] for pid in profile_ids]
    contributors = _known_kinds(kinds, include_required_groups=project is None)
    project_ids: set[uuid.UUID] = set()
    for profile in owned:
        project_ids |= {t.project_id for t in db.scalars(select(GovernanceProfileTarget).where(GovernanceProfileTarget.profile_id == profile.id))}
        project_ids |= {
            e.project_id
            for e in db.scalars(select(GovernanceProfileExemption).where(GovernanceProfileExemption.profile_id == profile.id))
        }
    owners = {p.project_id for p in owned if p.project_id is not None}
    codes = _code_by_id(db, project_ids | owners)
    entries = []
    for profile in owned:
        entry = _export_profile(db, profile, contributors, codes)
        if kinds is not None and profile_ids is None and not entry["policies"]:
            continue
        if in_effect:
            entry["owner_project_code"] = codes.get(profile.project_id) if profile.project_id is not None else None
        entries.append(entry)
    file: dict[str, Any] = {
        "format": FORMAT, "version": VERSION,
        "source": {
            "level": "project" if project is not None else "organisation", "project_code": None if project is None else project.code,
            "scope": scope,
        },
        "profiles": entries,
    }
    if project is not None and include_own_policies:
        file["own_policies"], own_owner = _own_rows(db, project, contributors, in_effect=in_effect)
        if in_effect:
            file["own_policies_owner"] = own_owner
    return file


def log_export(
    db: Session, *, organization: Organization, project: Project | None, file: Mapping[str, Any], actor_id: uuid.UUID,
    by_token: bool,
) -> None:
    """Records one export event with counts only (a file can hold a person's email address, which an event never holds)."""
    log_event(
        db, entity_type=FILE_AUDIT_ENTITY_TYPE, entity_id=(project.id if project is not None else organization.id),
        action="exported", actor_id=actor_id, organization_id=organization.id, project_id=None if project is None else project.id,
        detail={
            "profiles": len(file.get("profiles") or []),
            "rows": sum(len(rows) for p in file.get("profiles") or [] for rows in p.get("policies", {}).values())
            + sum(len(rows) for rows in (file.get("own_policies") or {}).values()),
            "by_token": by_token, "scope": (file.get("source") or {}).get("scope", "own"),
            "kinds": sorted(
                {k for p in file.get("profiles") or [] for k in p.get("policies", {})} | set(file.get("own_policies") or {})
            ),
        },
    )


# --- import ---------------------------------------------------------------------------------------------


@dataclass
class _Context:
    """What one run reads from."""

    db: Session
    organization: Organization
    project: Project | None
    user: User
    held: set[str]
    remap: dict[str, str]
    codes: dict[str, Project]
    replace: bool = False
    announce: list[tuple[GovernanceProfile, str]] = field(default_factory=list)
    removed: list[tuple[GovernanceProfile, list[Project]]] = field(default_factory=list)


def _held_permissions(db: Session, organization: Organization, project: Project | None, user: User) -> set[str]:
    """The permissions the importer holds at the destination's level."""
    if project is not None:
        return get_effective_permissions(db, user.id, project_id=project.id)
    return get_effective_permissions(db, user.id, organization_id=organization.id)


def _kind_unavailable(ctx: _Context, key: str, c: ProfileContributor, *, own: bool, profile: GovernanceProfile | None) -> str | None:
    """Why a kind of policy cannot be written at this destination, or `None` when it can."""
    module_key = key.split(":", 1)[0]
    if c.sub_component == REQUIRED_GROUPS and ctx.project is not None:
        return "Required groups grant access, so they are set on screen by someone who can grant the roles in every project reached."
    if c.sub_component is None:
        in_effect = True
    elif ctx.project is not None:
        in_effect = registry.is_module_subcomponent_enabled(ctx.db, ctx.project.id, module_key, c.sub_component)
    else:
        in_effect = registry.is_org_module_subcomponent_enabled(ctx.db, ctx.organization.id, module_key, c.sub_component)
    if not in_effect:
        return f"{c.name} is not switched on here."
    needed = c.project_permission if ctx.project is not None else c.org_permission
    if needed is not None and not permission_satisfied(ctx.held, needed):
        return f"Changing {c.name.lower()} needs a right the importer does not hold."
    if ctx.project is not None and c.definition_kind is not None:
        try:
            if own:
                project_definitions.require_may_define(ctx.db, ctx.project, c.definition_kind)
            elif profile is not None:
                profile_resolution.require_owner_may_define(ctx.db, profile, c.definition_kind)
        except HTTPException as error:
            return str(error.detail)
    return None


def _row_map(c: ProfileContributor, rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """The rows by identity (`row_key`, else the whole content); a repeated identity keeps its last row."""
    return {(c.row_key(r) if c.row_key is not None else canonical(r)): dict(r) for r in rows}


def _row_plans(
    key: str, c: ProfileContributor, file_rows: Sequence[Mapping[str, Any]], before: Sequence[Mapping[str, Any]],
    after: Sequence[Mapping[str, Any]], refused: Mapping[str, str], warnings: Sequence[str],
) -> list[RowPlan]:
    """Classifies each file row against the rows before and after the write."""
    before_map, after_map = _row_map(c, before), _row_map(c, after)
    plans: list[RowPlan] = []
    for row_key, row in _row_map(c, file_rows).items():
        if row_key in refused:
            plans.append(RowPlan(key, c.name, row_key, "refused", before_map.get(row_key), row, refused[row_key]))
        elif row_key not in after_map:
            reason = warnings[0] if warnings else "The row could not be written here."
            plans.append(RowPlan(key, c.name, row_key, "refused", before_map.get(row_key), row, reason))
        elif row_key not in before_map:
            plans.append(RowPlan(key, c.name, row_key, "create", None, after_map[row_key]))
        elif canonical(before_map[row_key]) == canonical(after_map[row_key]):
            plans.append(RowPlan(key, c.name, row_key, "unchanged", None, after_map[row_key]))
        else:
            plans.append(RowPlan(key, c.name, row_key, "change", before_map[row_key], after_map[row_key]))
    return plans


def _reader(ctx: _Context, c: ProfileContributor, profile: GovernanceProfile | None, *, own: bool) -> Callable[[], list[dict[str, Any]]]:
    """A function returning the rows now held: the project's own, or the profile's."""
    project = ctx.project
    if own and project is not None and c.export_project is not None:
        export_project = c.export_project
        return lambda: export_project(ctx.db, project)
    if profile is not None:
        return lambda: c.export_rows(ctx.db, profile.id)
    return lambda: []


def _key_of(c: ProfileContributor, row: Mapping[str, Any]) -> str:
    """The identity of `row` within its profile or project: `row_key`, else the whole content."""
    return c.row_key(row) if c.row_key is not None else canonical(row)


def _remove_plans(
    ctx: _Context, key: str, c: ProfileContributor, profile: GovernanceProfile | None, *, own: bool,
    gone: Sequence[dict[str, Any]], read: Callable[[], list[dict[str, Any]]],
) -> tuple[list[RowPlan], list[str]]:
    """Removes the rows of one kind the file lacks and classifies each (`remove`, or `refused` when it is still held)."""
    local: list[str] = []
    if own and c.remove_project is not None and ctx.project is not None:
        c.remove_project(ctx.db, ctx.project, gone, local.append)
    elif profile is not None and c.remove_rows is not None:
        c.remove_rows(ctx.db, profile.id, gone, local.append)
    ctx.db.flush()
    held = _row_map(c, read())
    plans: list[RowPlan] = []
    for row in gone:
        row_key = _key_of(c, row)
        if row_key in held:
            plans.append(RowPlan(key, c.name, row_key, "refused", row, None, local[0] if local else "The row could not be removed."))
        else:
            plans.append(RowPlan(key, c.name, row_key, "remove", row))
    return plans, local


def _write_rows(
    ctx: _Context, profile: GovernanceProfile | None, *, entry_policies: Mapping[str, Sequence[Mapping[str, Any]]],
    enforced_before: bool, is_new: bool, own: bool, replace: bool = False,
) -> tuple[list[RowPlan], list[str], bool]:
    """Writes the file's rows for a profile (or the project's own policy) and classifies them.

    On a profile that was Enforced before the import only rows it lacks are written; a row it has that differs is refused.
    With `replace`, the rows the file lacks are then removed (kinds in reverse registration order), except on a profile
    that was Enforced before the import, where they are only counted as withheld.

    Returns:
        The row plans, the warnings, and whether `replace` would have removed a row but the profile's Enforced mode
        withheld it.
    """
    plans: list[RowPlan] = []
    warnings: list[str] = []
    withheld = False
    known = dict(_contributors(include_required_groups=True))
    for key in entry_policies:
        if key not in known:
            warnings.append(f"The policy kind {key!r} is not available here and was not imported.")
    pending: list[tuple[str, ProfileContributor, list[dict[str, Any]], Callable[[], list[dict[str, Any]]]]] = []
    for key, c in known.items():
        rows = [dict(r) for r in entry_policies.get(key) or []]
        if not rows and not replace:
            continue
        if own and (c.export_project is None or c.import_project is None):
            continue
        reason = _kind_unavailable(ctx, key, c, own=own, profile=profile)
        if reason is not None:
            plans += [RowPlan(key, c.name, _key_of(c, r), "skipped", None, r, reason) for r in rows]
            continue
        read = _reader(ctx, c, profile, own=own)
        before = read()
        if rows:
            refused: dict[str, str] = {}
            to_write = rows
            if enforced_before and not is_new:
                before_map = _row_map(c, before)
                to_write = []
                for row in rows:
                    row_key = _key_of(c, row)
                    if row_key not in before_map:
                        to_write.append(row)
                    elif canonical(before_map[row_key]) != canonical(row):
                        refused[row_key] = "The profile is Enforced; an existing row is changed on screen, not by a file."
            local: list[str] = []
            if own and c.import_project is not None and ctx.project is not None:
                c.import_project(ctx.db, ctx.project, to_write, local.append)
            elif profile is not None:
                c.import_rows(ctx.db, profile.id, to_write, local.append)
            ctx.db.flush()
            plans += _row_plans(key, c, rows, before, read(), refused, local)
            warnings += local
        if replace and (c.remove_project if own else c.remove_rows) is not None:
            in_file = {_key_of(c, r) for r in rows}
            gone = [r for r in before if _key_of(c, r) not in in_file]
            if gone and enforced_before and not is_new:
                withheld = True
            elif gone:
                pending.append((key, c, gone, read))
    for key, c, gone, read in reversed(pending):
        removed, local = _remove_plans(ctx, key, c, profile, own=own, gone=gone, read=read)
        plans += removed
        warnings += local
    return plans, warnings, withheld


def _resolve_project(ctx: _Context, code: str) -> Project | None:
    """The destination organisation's project for a code in the file, remapped when the file's source project is another."""
    return ctx.codes.get(ctx.remap.get(code, code))


def _apply_reach(
    ctx: _Context, profile: GovernanceProfile, entry: Mapping[str, Any], *, was_enforced: bool, is_new: bool,
) -> tuple[list[FieldPlan], list[ReachPlan]]:
    """Applies a file profile's mode, reach and exemptions to the destination profile and classifies each.

    With `replace`, on a profile that was not Enforced, the reach may narrow and the targets and exemptions the file lacks
    are removed; an Enforced profile keeps them (the caller warns).
    """
    fields: list[FieldPlan] = []
    reach: list[ReachPlan] = []
    db = ctx.db
    actor = ctx.user.id
    replacing = ctx.replace and not was_enforced and not is_new
    description = str(entry.get("description") or "").strip()
    if not is_new and description != profile.description:
        fields.append(FieldPlan("description", profile.description, description, "change"))
        profiles.update_profile(db, profile=profile, name=None, description=description, mode=None, actor_id=actor)
    file_mode = str(entry.get("mode", ""))
    if not is_new and file_mode != profile.mode:
        if was_enforced:
            fields.append(FieldPlan("mode", profile.mode, file_mode, "refused", "The profile is Enforced; its mode is changed on screen."))
        else:
            fields.append(FieldPlan("mode", profile.mode, file_mode, "change"))
            profiles.update_profile(db, profile=profile, name=None, description=None, mode=file_mode, actor_id=actor)
    file_kind = str(entry.get("target_kind", ""))
    current_specs = {
        t.project_id: t.include_children
        for t in db.scalars(select(GovernanceProfileTarget).where(GovernanceProfileTarget.profile_id == profile.id))
    }
    wanted: dict[uuid.UUID, bool] = dict(current_specs)
    kind_now = profile.target_kind
    kind_after = kind_now
    if not is_new and file_kind != kind_now:
        if kind_now == ProfileTargetKind.ALL_PROJECTS.value and not replacing:
            fields.append(FieldPlan(
                "target_kind", kind_now, file_kind, "refused", "An import never narrows the projects a profile reaches.",
            ))
        else:
            fields.append(FieldPlan("target_kind", kind_now, file_kind, "change"))
            kind_after = file_kind
    in_file: set[uuid.UUID] = set()
    for target in entry.get("targets") or []:
        code = str(target.get("project_code", ""))
        project = _resolve_project(ctx, code)
        children = bool(target.get("include_children"))
        if kind_after != ProfileTargetKind.SELECTED_PROJECTS.value:
            continue
        if project is None:
            reach.append(ReachPlan("target", code, None, children, "unmatched", "No project with this code in the organisation."))
        elif ctx.project is not None and ctx.project.id not in get_project_chain_ids(db, project.id):
            reach.append(ReachPlan(
                "target", code, project.name, children, "refused",
                "A project's profile reaches only that project and the projects nested in it.",
            ))
        elif project.id not in wanted:
            in_file.add(project.id)
            wanted[project.id] = children
            reach.append(ReachPlan("target", code, project.name, children, "add"))
        elif (children and not wanted[project.id]) or (replacing and children != wanted[project.id]):
            in_file.add(project.id)
            wanted[project.id] = children
            reach.append(ReachPlan("target", code, project.name, children, "change"))
        else:
            in_file.add(project.id)
            reach.append(ReachPlan("target", code, project.name, children, "unchanged"))
    if replacing and kind_after == ProfileTargetKind.SELECTED_PROJECTS.value:
        for project_id in [pid for pid in wanted if pid not in in_file]:
            removed_project = db.get(Project, project_id)
            code = "" if removed_project is None else removed_project.code
            name = None if removed_project is None else removed_project.name
            reach.append(ReachPlan("target", code, name, wanted.pop(project_id), "remove"))
    if kind_after != kind_now or wanted != current_specs:
        profiles.set_targets(
            db, profile=profile, target_kind=kind_after,
            targets=[profiles.TargetSpec(pid, children) for pid, children in wanted.items()], actor_id=actor,
        )
    existing_exemptions = {
        e.project_id: e for e in db.scalars(select(GovernanceProfileExemption).where(GovernanceProfileExemption.profile_id == profile.id))
    }
    exempt_in_file: set[uuid.UUID] = set()
    for exemption in entry.get("exemptions") or []:
        code = str(exemption.get("project_code", ""))
        project = _resolve_project(ctx, code)
        children = bool(exemption.get("include_children"))
        reason = str(exemption.get("reason") or "")
        if project is None:
            reach.append(ReachPlan("exemption", code, None, children, "unmatched", "No project with this code in the organisation."))
            continue
        exempt_in_file.add(project.id)
        held = existing_exemptions.get(project.id)
        if held is not None and held.include_children == children and held.reason == reason.strip():
            reach.append(ReachPlan("exemption", code, project.name, children, "unchanged"))
        elif was_enforced:
            reach.append(ReachPlan(
                "exemption", code, project.name, children, "refused",
                "The profile is Enforced; an exemption is added on screen, where its reason is recorded.",
            ))
        elif profile.mode != ProfileMode.ENFORCED.value:
            reach.append(ReachPlan("exemption", code, project.name, children, "refused", "Only an Enforced profile has exemptions."))
        else:
            try:
                profiles.add_exemption(db, profile=profile, project_id=project.id, include_children=children, reason=reason, actor_id=actor)
            except HTTPException as error:
                reach.append(ReachPlan("exemption", code, project.name, children, "refused", str(error.detail)))
            else:
                reach.append(ReachPlan("exemption", code, project.name, children, "add" if held is None else "change"))
    if replacing:
        for project_id, lapsed in existing_exemptions.items():
            if project_id in exempt_in_file:
                continue
            lapsed_project = db.get(Project, project_id)
            profiles.remove_exemption(db, profile=profile, project_id=project_id, actor_id=actor)
            reach.append(ReachPlan(
                "exemption", "" if lapsed_project is None else lapsed_project.code,
                None if lapsed_project is None else lapsed_project.name, lapsed.include_children, "remove",
            ))
    return fields, reach


def _plan_profile(ctx: _Context, entry: Mapping[str, Any], selection: Selection) -> ProfilePlan:
    """Reads one file profile against the destination, writing it (inside the caller's savepoint) when it can be."""
    db = ctx.db
    owner: Literal["organisation", "project"] = "project" if ctx.project is not None else "organisation"
    file_name = str(entry.get("name", ""))
    target_name = (selection.target_name or file_name).strip()
    plan = ProfilePlan(file_name, target_name, owner, "update")
    if not selection.include:
        plan.state = "left_out"
        return plan
    owner_id = None if ctx.project is None else ctx.project.id
    existing = profiles.find_profile_by_name(db, ctx.organization.id, target_name, owner_id)
    if ctx.project is not None:
        try:
            project_definitions.require_may_define(db, ctx.project, PROFILE_DEFINITION_KIND)
        except HTTPException as error:
            plan.state, plan.reason = "refused", str(error.detail)
            return plan
    was_enforced = existing is not None and existing.mode == ProfileMode.ENFORCED.value
    policies = entry.get("policies") or {}
    savepoint = db.begin_nested()
    try:
        if existing is None:
            profile = profiles.create_profile(
                db, organization=ctx.organization, project=ctx.project, name=target_name,
                description=str(entry.get("description") or ""), mode=str(entry.get("mode", "")),
                target_kind=str(entry.get("target_kind", "")), targets=[], actor_id=ctx.user.id,
            )
            plan.state = "create"
            plan.fields = [
                FieldPlan("mode", None, profile.mode, "change"), FieldPlan("target_kind", None, profile.target_kind, "change"),
            ]
            _, plan.reach = _apply_reach(ctx, profile, entry, was_enforced=False, is_new=True)
            if profile.mode == ProfileMode.ENFORCED.value:
                plan.warnings.append("The profile is Enforced and binds every project it reaches.")
        else:
            profile = existing
            plan.fields, plan.reach = _apply_reach(ctx, profile, entry, was_enforced=was_enforced, is_new=False)
        plan.rows, row_warnings, withheld = _write_rows(
            ctx, profile, entry_policies=policies, enforced_before=was_enforced, is_new=existing is None, own=False,
            replace=ctx.replace,
        )
        plan.warnings += row_warnings
        if ctx.replace and was_enforced and (withheld or _reach_withheld(ctx, profile, entry)):
            plan.warnings.append(
                "The profile is Enforced, so nothing the file lacks was removed. Remove it on screen, where its effect is shown."
            )
        changed = [r for r in plan.rows if r.state in ("create", "change")]
        removed = [r for r in plan.rows if r.state == "remove"]
        field_changes = [f for f in plan.fields if f.state == "change"]
        reach_changes = [r for r in plan.reach if r.state in ("add", "change", "remove")]
        if existing is not None:
            plan.state = "update" if changed or removed or field_changes or reach_changes else "unchanged"
        if changed or removed or field_changes or reach_changes:
            log_event(
                db, entity_type=profiles.AUDIT_ENTITY_TYPE, entity_id=profile.id, action="policy_imported",
                actor_id=ctx.user.id, organization_id=ctx.organization.id, project_id=profile.project_id,
                detail={
                    "name": profile.name, "created_rows": [f"{r.policy_key}:{r.row_key}" for r in changed if r.state == "create"],
                    "changed_rows": [f"{r.policy_key}:{r.row_key}" for r in changed if r.state == "change"],
                    "removed_rows": [f"{r.policy_key}:{r.row_key}" for r in removed],
                    "fields": [f.field for f in field_changes], "reach": len(reach_changes),
                },
            )
            ctx.announce.append((profile, "was created by a file import" if existing is None else "was changed by a file import"))
    except HTTPException as error:
        savepoint.rollback()
        plan.state, plan.reason, plan.rows, plan.reach, plan.fields = "refused", str(error.detail), [], [], []
        return plan
    savepoint.commit()
    return plan


def _reach_withheld(ctx: _Context, profile: GovernanceProfile, entry: Mapping[str, Any]) -> bool:
    """Whether `replace` would have removed a target or exemption of an Enforced profile, which the file never removes."""
    db = ctx.db
    in_file = {
        p.id for t in entry.get("targets") or [] if (p := _resolve_project(ctx, str(t.get("project_code", "")))) is not None
    }
    exempt_in_file = {
        p.id for e in entry.get("exemptions") or [] if (p := _resolve_project(ctx, str(e.get("project_code", "")))) is not None
    }
    targets = set(db.scalars(select(GovernanceProfileTarget.project_id).where(GovernanceProfileTarget.profile_id == profile.id)))
    exemptions = set(db.scalars(select(GovernanceProfileExemption.project_id).where(GovernanceProfileExemption.profile_id == profile.id)))
    return bool(targets - in_file) or bool(exemptions - exempt_in_file)


def _plan_removals(ctx: _Context, named: set[str]) -> list[ProfilePlan]:
    """Deletes the destination owner's profiles the file does not name and reports each.

    Args:
        ctx: The run.
        named: The destination names (case-folded) of every file profile, including one left out of the import.

    Returns:
        One plan per unnamed profile: `remove`, or `refused` for an Enforced profile or one that cannot be deleted.
    """
    db = ctx.db
    owner: Literal["organisation", "project"] = "project" if ctx.project is not None else "organisation"
    owned = (
        profile_resolution.owned_profiles(db, ctx.project.id) if ctx.project is not None
        else list(db.scalars(
            select(GovernanceProfile).where(
                GovernanceProfile.organization_id == ctx.organization.id, GovernanceProfile.project_id.is_(None),
            ).order_by(GovernanceProfile.name, GovernanceProfile.id)
        ))
    )
    plans: list[ProfilePlan] = []
    for profile in owned:
        if profile.name.casefold() in named:
            continue
        plan = ProfilePlan("", profile.name, owner, "remove")
        plans.append(plan)
        if profile.mode == ProfileMode.ENFORCED.value:
            plan.state, plan.reason = "refused", "An Enforced profile is never removed by a file; delete it on screen, where its effect is shown."
            continue
        if ctx.project is not None:
            try:
                project_definitions.require_may_define(db, ctx.project, PROFILE_DEFINITION_KIND)
            except HTTPException as error:
                plan.state, plan.reason = "refused", str(error.detail)
                continue
        reached = profiles.reached_projects(db, profile)
        savepoint = db.begin_nested()
        try:
            profiles.delete_profile(db, profile=profile, actor_id=ctx.user.id)
        except HTTPException as error:
            savepoint.rollback()
            plan.state, plan.reason = "refused", str(error.detail)
            continue
        savepoint.commit()
        ctx.removed.append((profile, reached))
    return plans


def _plan_own_policies(ctx: _Context, policies: Mapping[str, Sequence[Mapping[str, Any]]]) -> OwnPoliciesPlan:
    """Writes the file's own-policy rows as the project's own."""
    if ctx.project is None:
        return OwnPoliciesPlan(
            "skipped", "An organisation has no policy outside its profiles. Import the file in a project to apply it.",
        )
    savepoint = ctx.db.begin_nested()
    try:
        rows, warnings, _ = _write_rows(
            ctx, None, entry_policies=policies, enforced_before=False, is_new=False, own=True, replace=ctx.replace,
        )
    except HTTPException as error:
        savepoint.rollback()
        return OwnPoliciesPlan("refused", str(error.detail))
    savepoint.commit()
    changed = [r for r in rows if r.state in ("create", "change")]
    removed = [r for r in rows if r.state == "remove"]
    if changed or removed:
        log_event(
            ctx.db, entity_type=FILE_AUDIT_ENTITY_TYPE, entity_id=ctx.project.id, action="own_policy_imported",
            actor_id=ctx.user.id, organization_id=ctx.organization.id, project_id=ctx.project.id,
            detail={
                "created_rows": [f"{r.policy_key}:{r.row_key}" for r in changed if r.state == "create"],
                "changed_rows": [f"{r.policy_key}:{r.row_key}" for r in changed if r.state == "change"],
                "removed_rows": [f"{r.policy_key}:{r.row_key}" for r in removed],
            },
        )
    return OwnPoliciesPlan("update" if changed or removed else "unchanged", None, rows, warnings)


def _counts(plan: Plan) -> dict[str, int]:
    """Profiles and rows by state."""
    counts: dict[str, int] = {}
    for p in plan.profiles:
        counts[f"profile_{p.state}"] = counts.get(f"profile_{p.state}", 0) + 1
        for r in p.rows:
            counts[f"row_{r.state}"] = counts.get(f"row_{r.state}", 0) + 1
        for reach in p.reach:
            if reach.state == "remove":
                counts["reach_remove"] = counts.get("reach_remove", 0) + 1
    if plan.own_policies is not None:
        for r in plan.own_policies.rows:
            counts[f"row_{r.state}"] = counts.get(f"row_{r.state}", 0) + 1
    return counts


def digest_of(plan: Plan) -> str:
    """The fingerprint of a plan: what it would create, change, refuse and skip."""
    body = asdict(plan)
    body.pop("digest", None)
    return hashlib.sha256(canonical(body).encode("utf-8")).hexdigest()


def has_changes(plan: Plan) -> bool:
    """Whether applying the plan would write anything."""
    counts = plan.counts
    keys = ("profile_create", "profile_update", "profile_remove", "row_create", "row_change", "row_remove", "reach_remove")
    return any(counts.get(key, 0) for key in keys)


def run(
    db: Session, *, organization: Organization, project: Project | None, user: User, file: Mapping[str, Any],
    selections: Sequence[Selection], include_own_policies: bool, apply: bool, replace: bool = False,
) -> Plan:
    """Reads a file against the destination and, when `apply`, keeps the writes it makes.

    A preview (`apply` false) makes the same writes inside a savepoint it always rolls back, so the plan is what an apply
    would do. The caller commits an apply.

    Args:
        db: Active session.
        organization: The destination organisation.
        project: The destination project, or `None` for the organisation's profiles.
        user: The importer (their rights decide what is skipped).
        file: A validated policy file (`policy_file_schemas.PolicyFile` dumped).
        selections: Per file profile, where it goes and whether to import it; a profile with none goes to its own name.
        include_own_policies: Whether the file's own-policy rows are applied (a project destination only).
        apply: Keep the writes.
        replace: Also remove what the file lacks (see the module's decisions); a merge when false.

    Returns:
        The plan, with its fingerprint.

    Raises:
        HTTPException: 403 when a change widens what the importer may grant (`managed_grants.grant_authority`).
    """
    source = file.get("source") or {}
    remap: dict[str, str] = {}
    if project is not None and source.get("level") == "project" and source.get("project_code") and source["project_code"] != project.code:
        remap[str(source["project_code"])] = project.code
    reachable = None if project is None else {project.id, *get_descendant_project_ids(db, project.id)}
    codes = {
        p.code: p for p in db.scalars(select(Project).where(Project.organization_id == organization.id))
        if reachable is None or p.id in reachable
    }
    ctx = _Context(db, organization, project, user, _held_permissions(db, organization, project, user), remap, codes, replace)
    by_name = {s.file_name: s for s in selections}
    plan = Plan(profiles=[], own_policies=None, warnings=[])
    db.flush()
    outer = db.begin_nested()
    try:
        with removal_actor(user.id), managed_grants.grant_authority(db, organization.id, user, always=project is not None):
            named: set[str] = set()
            for entry in file.get("profiles") or []:
                name = str(entry.get("name", ""))
                selection = by_name.get(name, Selection(name))
                named.add((selection.target_name or name).strip().casefold())
                plan.profiles.append(_plan_profile(ctx, entry, selection))
            own = file.get("own_policies")
            if own is not None and include_own_policies and (own or replace):
                plan.own_policies = _plan_own_policies(ctx, own)
            elif own:
                plan.own_policies = OwnPoliciesPlan("skipped", "Left out of this import.")
            if replace:
                plan.profiles += _plan_removals(ctx, named)
        if apply:
            for profile, what in ctx.announce:
                profiles.notify_reached(
                    db, profile=profile, reached=profiles.reached_projects(db, profile), actor=user, what=what,
                )
            for profile, reached in ctx.removed:
                profiles.notify_reached(db, profile=profile, reached=reached, actor=user, what="was deleted by a file import")
            if ctx.announce or ctx.removed:
                managed_grants.sync_organization(db, organization.id, actor=user)
            log_event(
                db, entity_type=FILE_AUDIT_ENTITY_TYPE, entity_id=(project.id if project is not None else organization.id),
                action="imported", actor_id=user.id, organization_id=organization.id,
                project_id=None if project is None else project.id,
                detail={
                    "profiles": len(plan.profiles), "changed": len(ctx.announce), "removed_profiles": len(ctx.removed),
                    "replace": replace,
                },
            )
    except BaseException:
        outer.rollback()
        raise
    if apply:
        outer.commit()
    else:
        outer.rollback()
    plan.counts = _counts(plan)
    plan.digest = digest_of(plan)
    return plan
