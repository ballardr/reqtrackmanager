"""
Module: modules.traceability.bundle

Carries governance profiles in the organisation bundle and a project's choices in the project bundle, through
`ModuleOrgBundleHooks` and `ModuleProjectBundleHooks`.

Responsibilities:
- Organisation export: each profile (name, description, mode, target kind) with the policy rows of every registered
  `ProfileContributor`, then, once projects have their portable references, each profile's targets and exemptions by
  project reference.
- Organisation import: create the profiles first (projects import afterwards and name them), then add their targets and
  exemptions when every project exists. A merge keeps the organisation's own profile of the same name and adds only the
  names it lacks.
- Project export and import: the profiles the project owns (name, description, mode, target kind, the policy rows of
  every contributor but required groups, and its own target and exemption when it names itself), the project's own
  choices, by organisation profile name, its own traceability rules (link types by name) and
  the profile rules it hides (by profile and rule name), its own approval policy rows (roles by kind
  and key, a custom role by name), its own review policy rows (the default owner by email or group name), its own
  baseline policy (check keys and required field keys) and its governance health settings (mode and interval, and the
  baseline check runner by email), and its traceability exceptions with their comments and evidence
  (`exception_bundle`; imported last, once every module's records exist).
- Organisation export and import also carry the organisation's default health mode and interval, its cross-project
  counting choice and, when on, its check of the right to grant a required group's roles.
- Template copy: the choices and approval, review, baseline and health settings rows are project configuration, copied
  unchanged to a project made from a template. The check runner is a named person and is not copied: it is excluded from
  a template and the project that is made from it names its own.

Design decisions:
- An import never relaxes an Enforced profile: a project bundle carries no exemption (exemptions are organisation
  records), a choice for an Enforced profile is refused, and a merge never changes an existing profile.
- A project's own profiles travel with that project, never with the organisation's profile list, so an organisation
  import never mixes the two owners and a name may repeat across them. A target or exemption naming another project is not
  carried (a project bundle holds no reference to one), and required groups are left out because they grant access and
  need the right to grant it in each project reached.
- A profile added by a merge arrives in the mode it was exported in; an Enforced one is reported in the import warnings
  because it begins to bind projects of the target organisation.
- The profiles imported by the first phase are remembered on the session (`db.info`) so the second phase writes
  targets only for those, never for a profile the merge kept.
- Policy rows travel with their contributor; one it does not know (a module not installed here) is reported and skipped.
- A project import made with a personal access token carries no profile choice: a choice can grant access through a
  required group, which a token may not do through the profile's own screen.
- A health check runner is applied only to a person who is a member of the organisation (never an imported stand-in) and holds
  a role in the project; anyone else is reported and skipped, so an import never nominates an identity to run checks as.
- A merge keeps the organisation's own health default and adds one only where it has none; the cross-project counting
  choice likewise, with a warning when the one added counts every link for everyone.
- An import switches the required group authority check on when the bundle has it on, and never switches it off.

Dependencies: `modules.traceability.profiles` (writes, audit), `modules.registry` (contributors), `services.bundle_common`.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.organization import Organization, UserOrgRole
from app.models.project import Project
from app.models.user import User
from app.modules import registry
from app.modules.traceability import (
    approval_policy,
    baseline_policy,
    configuration_policy,
    cross_project,
    definition_control,
    exception_bundle,
    grant_authority,
    health,
    link_review_policy,
    matrices,
    profile_resolution,
    profiles,
    review_policy,
    rules,
)
from app.modules.traceability._shared import REQUIRED_GROUPS
from app.modules.traceability.enums import (
    HEALTH_INTERVAL_HOURS,
    CrossProjectCounting,
    HealthMode,
    ProfileMode,
    ProfileTargetKind,
)
from app.modules.traceability.models import (
    GovernanceProfile,
    GovernanceProfileChoice,
    GovernanceProfileExemption,
    GovernanceProfileTarget,
)
from app.services.bundle_common import IMPORT_BY_TOKEN_INFO_KEY, BundleImportWarnings, UserResolver

PROFILES_KEY = "governance_profiles"
TARGETS_KEY = "governance_profile_targets"
EXEMPTIONS_KEY = "governance_profile_exemptions"
CHOICES_KEY = "governance_profile_choices"
OWN_PROFILES_KEY = "governance_own_profiles"
APPROVAL_POLICIES_KEY = approval_policy.PROJECT_ROWS_KEY
REVIEW_POLICIES_KEY = review_policy.PROJECT_ROWS_KEY
LINK_REVIEW_POLICIES_KEY = link_review_policy.PROJECT_ROWS_KEY
CONFIGURATION_REQUIREMENTS_KEY = configuration_policy.PROJECT_ROWS_KEY
BASELINE_POLICY_KEY = baseline_policy.PROJECT_ROW_KEY
MATRICES_KEY = matrices.PROJECT_ROWS_KEY
HIDDEN_MATRICES_KEY = matrices.HIDDEN_KEY
RULES_KEY = rules.PROJECT_ROWS_KEY
HIDDEN_RULES_KEY = rules.HIDDEN_KEY
HEALTH_SETTINGS_KEY = "governance_health_settings"
HEALTH_RUNNER_KEY = "governance_health_runner"
HEALTH_DEFAULT_KEY = "governance_health_default"
CROSS_PROJECT_KEY = "governance_cross_project_setting"
GRANT_AUTHORITY_KEY = "governance_grant_authority"
EXCEPTIONS_KEY = exception_bundle.KEY
_IMPORTED_INFO_KEY = "governance_profiles_imported"


def _organization_profiles(db: Session, organization_id: uuid.UUID) -> list[GovernanceProfile]:
    """The organisation's own profiles (those no project owns), by name."""
    return list(db.scalars(
        select(GovernanceProfile).where(
            GovernanceProfile.organization_id == organization_id, GovernanceProfile.project_id.is_(None),
        ).order_by(GovernanceProfile.name)
    ))


def _entry_order(entry: Mapping[str, Any]) -> tuple[str, str]:
    """Sort key of a target or exemption entry, so an export is stable."""
    return (str(entry["profile"]), str(entry["project_ref"]))


def export_org_data(db: Session, org: Organization) -> dict[str, Any]:
    """`ModuleOrgBundleHooks.export`: the organisation's profiles with every contributor's policy rows."""
    contributors = [(f"{module_key}:{c.key}", c) for module_key, c in registry.get_profile_contributors()]
    entries = []
    for profile in _organization_profiles(db, org.id):
        entry: dict[str, Any] = {
            "name": profile.name, "description": profile.description, "mode": profile.mode, "target_kind": profile.target_kind,
        }
        contributions = {key: c.export_rows(db, profile.id) for key, c in contributors}
        entry["contributions"] = {key: rows for key, rows in contributions.items() if rows}
        entries.append(entry)
    mode, interval = health.organization_default(db, org.id)
    has_default = health.org_default_row(db, org.id) is not None
    counting = cross_project.setting_row(db, org.id)
    return {
        CROSS_PROJECT_KEY: None if counting is None else {"counting": counting.counting},
        GRANT_AUTHORITY_KEY: {"required": True} if grant_authority.is_required(db, org.id) else None,
        PROFILES_KEY: entries,
        HEALTH_DEFAULT_KEY: {"mode": mode.value, "interval_hours": interval} if has_default else None,
    }


def export_org_project_data(db: Session, org: Organization, project_ref_by_id: Mapping[uuid.UUID, str]) -> dict[str, Any]:
    """`ModuleOrgBundleHooks.export_with_projects`: each profile's targets and exemptions and the control of what projects
    define, naming projects by bundle reference (a project outside the bundle is left out)."""
    by_id = {p.id: p.name for p in _organization_profiles(db, org.id)}
    targets = [
        {"profile": by_id[t.profile_id], "project_ref": project_ref_by_id[t.project_id], "include_children": t.include_children}
        for t in db.scalars(  # query-order-ok: `_entry_order` sorts the entries
            select(GovernanceProfileTarget).where(GovernanceProfileTarget.profile_id.in_(by_id))
        )
        if t.project_id in project_ref_by_id
    ] if by_id else []
    exemptions = [
        {
            "profile": by_id[e.profile_id], "project_ref": project_ref_by_id[e.project_id],
            "include_children": e.include_children, "reason": e.reason,
        }
        for e in db.scalars(  # query-order-ok: `_entry_order` sorts the entries
            select(GovernanceProfileExemption).where(GovernanceProfileExemption.profile_id.in_(by_id))
        )
        if e.project_id in project_ref_by_id
    ] if by_id else []
    return {
        TARGETS_KEY: sorted(targets, key=_entry_order), EXEMPTIONS_KEY: sorted(exemptions, key=_entry_order),
        definition_control.BUNDLE_KEY: definition_control.export_org(db, org.id, project_ref_by_id),
    }


def import_org_data(
    db: Session, org: Organization, data: dict[str, Any], users: UserResolver, warnings: BundleImportWarnings,
    resolutions: dict[str, str] | None,
) -> None:
    """`ModuleOrgBundleHooks.import_`: creates the bundle's profiles and their policy rows. A name the organisation
    already has is kept as it is (only a merge can meet one)."""
    contributors = {f"{module_key}:{c.key}": c for module_key, c in registry.get_profile_contributors()}
    _import_health_default(db, org, data.get(HEALTH_DEFAULT_KEY), users, warnings)
    _import_cross_project_setting(db, org, data.get(CROSS_PROJECT_KEY), users, warnings)
    _import_grant_authority(db, org, data.get(GRANT_AUTHORITY_KEY), users)
    imported: dict[str, uuid.UUID] = db.info.setdefault(_IMPORTED_INFO_KEY, {})
    imported.clear()
    for entry in data.get(PROFILES_KEY) or []:
        name = str(entry.get("name", "")).strip()
        if not name:
            continue
        if profiles.find_profile_by_name(db, org.id, name) is not None:
            warnings.add(f"The organisation already has a governance profile named {name!r}; it was kept unchanged.")
            continue
        try:
            profile = profiles.create_profile(
                db, organization=org, name=name, description=str(entry.get("description") or ""),
                mode=str(entry.get("mode", "")),
                target_kind=str(entry.get("target_kind", "")), targets=[], actor_id=users.importing_user_id,
            )
        except HTTPException as error:
            warnings.add(f"The governance profile {name!r} was not imported: {error.detail}")
            continue
        imported[name.lower()] = profile.id
        if resolutions is not None and profile.mode == ProfileMode.ENFORCED.value:
            warnings.add(f"The governance profile {name!r} is Enforced and now binds the projects it reaches in this organisation.")
        for key, rows in (entry.get("contributions") or {}).items():
            contributor = contributors.get(key)
            if contributor is None:
                warnings.add(f"The {key!r} policy of the governance profile {name!r} was not imported: it is not available here.")
                continue
            contributor.import_rows(db, profile.id, rows, warnings.add)


def _import_grant_authority(db: Session, org: Organization, entry: Any, users: UserResolver) -> None:
    """Switches the authority check on when the bundle has it on; never switches it off."""
    if isinstance(entry, Mapping) and entry.get("required") is True:
        grant_authority.set_required(db, organization_id=org.id, required=True, actor_id=users.importing_user_id)


def _import_health_default(
    db: Session, org: Organization, entry: Any, users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """Applies the bundle's health default when the organisation has none; an organisation's own default is kept."""
    if not isinstance(entry, Mapping) or health.org_default_row(db, org.id) is not None:
        return
    try:
        health.set_organization_default(
            db, organization=org, mode=HealthMode(str(entry.get("mode", ""))),
            interval_hours=int(entry.get("interval_hours") or 0), actor_id=users.importing_user_id,
        )
    except (ValueError, HTTPException):
        warnings.add("The organisation's governance health default in the bundle was not imported: it is not valid here.")


def _import_cross_project_setting(
    db: Session, org: Organization, entry: Any, users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """Applies the bundle's counting choice when the organisation has made none; its own choice is kept."""
    if not isinstance(entry, Mapping) or cross_project.setting_row(db, org.id) is not None:
        return
    try:
        counting = CrossProjectCounting(str(entry.get("counting", "")))
    except ValueError:
        warnings.add("The cross-project counting setting in the bundle was not imported: it is not valid here.")
        return
    cross_project.set_counting_mode(db, organization=org, counting=counting, actor_id=users.importing_user_id)
    if counting == CrossProjectCounting.EVERYONE:
        warnings.add("Traceability status screens now count links into every parent and child project for everyone.")


def import_org_project_data(
    db: Session, org: Organization, data: dict[str, Any], project_id_by_ref: Mapping[str, uuid.UUID], users: UserResolver,
    warnings: BundleImportWarnings, resolutions: dict[str, str] | None,
) -> None:
    """`ModuleOrgBundleHooks.import_with_projects`: writes the control of what projects define, and the targets and
    exemptions of the profiles `import_org_data` created, once every project of the bundle exists. An entry naming a
    project that was not imported is skipped."""
    definition_control.import_org(
        db, org.id, data.get(definition_control.BUNDLE_KEY), project_id_by_ref, users.importing_user_id, warnings,
    )
    imported: dict[str, uuid.UUID] = db.info.pop(_IMPORTED_INFO_KEY, {})
    if not imported:
        return
    specs: dict[uuid.UUID, list[profiles.TargetSpec]] = {pid: [] for pid in imported.values()}
    for entry in data.get(TARGETS_KEY) or []:
        profile_id = imported.get(str(entry.get("profile", "")).lower())
        project_id = project_id_by_ref.get(str(entry.get("project_ref", "")))
        if profile_id is not None and project_id is not None:
            specs[profile_id].append(profiles.TargetSpec(project_id=project_id, include_children=bool(entry.get("include_children"))))
    for profile_id, targets in specs.items():
        profile = db.get(GovernanceProfile, profile_id)
        if profile is not None and profile.target_kind == ProfileTargetKind.SELECTED_PROJECTS.value and targets:
            profiles.set_targets(
                db, profile=profile, target_kind=profile.target_kind, targets=targets, actor_id=users.importing_user_id,
            )
    for entry in data.get(EXEMPTIONS_KEY) or []:
        profile_id = imported.get(str(entry.get("profile", "")).lower())
        project_id = project_id_by_ref.get(str(entry.get("project_ref", "")))
        profile = None if profile_id is None else db.get(GovernanceProfile, profile_id)
        if profile is None or project_id is None:
            continue
        try:
            profiles.add_exemption(
                db, profile=profile, project_id=project_id, include_children=bool(entry.get("include_children")),
                reason=str(entry.get("reason") or ""), actor_id=users.importing_user_id,
            )
        except HTTPException as error:
            warnings.add(f"An exemption from the governance profile {profile.name!r} was not imported: {error.detail}")


def export_project_data(db: Session, project: Project) -> tuple[dict[str, Any], dict[uuid.UUID, Any]]:
    """`ModuleProjectBundleHooks.export`: the project's choices, policies, rules, matrices, settings and exceptions."""
    rows = db.execute(
        select(GovernanceProfile.name, GovernanceProfileChoice.opted_in)
        .join(GovernanceProfileChoice, GovernanceProfileChoice.profile_id == GovernanceProfile.id)
        .where(GovernanceProfileChoice.project_id == project.id, GovernanceProfile.project_id.is_(None))
        .order_by(GovernanceProfile.name)
    ).tuples().all()
    exception_entries, files = exception_bundle.export_exceptions(db, project)
    return {
        EXCEPTIONS_KEY: exception_entries,
        CHOICES_KEY: [{"profile": name, "opted_in": opted_in} for name, opted_in in rows],
        OWN_PROFILES_KEY: _export_own_profiles(db, project),
        APPROVAL_POLICIES_KEY: approval_policy.export_project_rows(db, project),
        REVIEW_POLICIES_KEY: review_policy.export_project_rows(db, project),
        LINK_REVIEW_POLICIES_KEY: link_review_policy.export_project_rows(db, project),
        CONFIGURATION_REQUIREMENTS_KEY: configuration_policy.export_project_rows(db, project),
        BASELINE_POLICY_KEY: baseline_policy.export_project_row(db, project),
        RULES_KEY: rules.export_project_rows(db, project),
        HIDDEN_RULES_KEY: rules.export_hidden(db, project),
        MATRICES_KEY: matrices.export_project_rows(db, project),
        HIDDEN_MATRICES_KEY: matrices.export_hidden(db, project),
        **_export_health_settings(db, project),
    }, files


def _policy_contributors() -> list[tuple[str, Any]]:
    """The profile contributors a project's own profile carries: every kind but required groups, which grant access."""
    return [
        (f"{module_key}:{c.key}", c) for module_key, c in registry.get_profile_contributors() if c.sub_component != REQUIRED_GROUPS
    ]


def _export_own_profiles(db: Session, project: Project) -> list[dict[str, Any]]:
    """The profiles the project owns, with the policy rows of every contributor and the project's own target and exemption."""
    contributors = _policy_contributors()
    entries = []
    for profile in profile_resolution.owned_profiles(db, project.id):
        contributions = {key: c.export_rows(db, profile.id) for key, c in contributors}
        own_target = db.scalar(select(GovernanceProfileTarget).where(
            GovernanceProfileTarget.profile_id == profile.id, GovernanceProfileTarget.project_id == project.id,
        ))
        own_exemption = db.scalar(select(GovernanceProfileExemption).where(
            GovernanceProfileExemption.profile_id == profile.id, GovernanceProfileExemption.project_id == project.id,
        ))
        entries.append({
            "name": profile.name, "description": profile.description, "mode": profile.mode, "target_kind": profile.target_kind,
            "own_target": None if own_target is None else {"include_children": own_target.include_children},
            "own_exemption": (
                None if own_exemption is None
                else {"include_children": own_exemption.include_children, "reason": own_exemption.reason}
            ),
            "contributions": {key: rows for key, rows in contributions.items() if rows},
        })
    return entries


def _import_own_profiles(
    db: Session, project: Project, entries: Any, current_user: User, warnings: BundleImportWarnings,
) -> None:
    """Creates the profiles the bundle's project owned, owned by `project`. A name the project already has is kept as it
    is; a profile that cannot be created, a kind of policy not available here and required groups are reported."""
    contributors = dict(_policy_contributors())
    organization = db.get_one(Organization, project.organization_id)
    for entry in entries or []:
        if not isinstance(entry, Mapping):
            continue
        name = str(entry.get("name", "")).strip()
        if not name:
            continue
        if profiles.find_profile_by_name(db, project.organization_id, name, project.id) is not None:
            warnings.add(f"The project already has a governance profile named {name!r}; it was kept unchanged.")
            continue
        own_target = entry.get("own_target")
        targets = (
            [profiles.TargetSpec(project.id, bool(own_target.get("include_children")))] if isinstance(own_target, Mapping) else []
        )
        try:
            profile = profiles.create_profile(
                db, organization=organization, project=project, name=name, description=str(entry.get("description") or ""),
                mode=str(entry.get("mode", "")), target_kind=str(entry.get("target_kind", "")), targets=targets,
                actor_id=current_user.id,
            )
            own_exemption = entry.get("own_exemption")
            if isinstance(own_exemption, Mapping) and profile.mode == ProfileMode.ENFORCED.value:
                profiles.add_exemption(
                    db, profile=profile, project_id=project.id, include_children=bool(own_exemption.get("include_children")),
                    reason=str(own_exemption.get("reason") or ""), actor_id=current_user.id,
                )
        except HTTPException as error:
            warnings.add(f"The project's governance profile {name!r} was not imported: {error.detail}")
            continue
        if profile.mode == ProfileMode.ENFORCED.value:
            warnings.add(f"The governance profile {name!r} is Enforced and binds the projects nested in this project.")
        for key, rows in (entry.get("contributions") or {}).items():
            contributor = contributors.get(key)
            if contributor is None:
                warnings.add(f"The {key!r} policy of the governance profile {name!r} was not imported: it is not available here.")
                continue
            contributor.import_rows(db, profile.id, rows, warnings.add)


def _export_health_settings(db: Session, project: Project) -> dict[str, Any]:
    """The project's own health settings (null when it follows the organisation) and its check runner by email."""
    row = health.project_settings_row(db, project.id)
    runner = None if row is None or row.checks_runner_id is None else db.get(User, row.checks_runner_id)
    return {
        HEALTH_SETTINGS_KEY: None if row is None else {"mode": row.mode, "interval_hours": row.interval_hours},
        HEALTH_RUNNER_KEY: None if runner is None else {"email": runner.email},
    }


def organization_member_id(db: Session, organization_id: uuid.UUID, email: str) -> uuid.UUID | None:
    """The id of the organisation's own member with this address; never an imported stand-in."""
    user = db.scalar(
        select(User).join(UserOrgRole, UserOrgRole.user_id == User.id)
        .where(func.lower(User.email) == email.strip().lower(), UserOrgRole.organization_id == organization_id,
               User.imported_organization_id.is_(None))
        .limit(1)
    )
    return None if user is None else user.id


def _import_health_settings(db: Session, project: Project, data: dict[str, Any], current_user: User, warnings: BundleImportWarnings) -> None:
    """Applies the bundle's health settings and, when it names one, a check runner who is a member of the project."""
    entry = data.get(HEALTH_SETTINGS_KEY)
    runner_entry = data.get(HEALTH_RUNNER_KEY)
    if not isinstance(entry, Mapping) and not isinstance(runner_entry, Mapping):
        return
    entry = entry if isinstance(entry, Mapping) else {}
    runner_id: uuid.UUID | None = None
    if isinstance(runner_entry, Mapping) and runner_entry.get("email"):
        runner_id = organization_member_id(db, project.organization_id, str(runner_entry["email"]))
        if runner_id is None or health.runner_problem(db, project, runner_id) is not None:
            warnings.add("The governance health check runner in the bundle is not a member of this project and was not applied.")
            runner_id = None
    try:
        mode = HealthMode(str(entry["mode"])) if entry.get("mode") else None
        interval = int(entry["interval_hours"]) if entry.get("interval_hours") else None
        if interval is not None and interval not in HEALTH_INTERVAL_HOURS:
            raise ValueError(interval)
        health.set_project_settings(
            db, project=project, mode=mode, interval_hours=interval, checks_runner_id=runner_id, actor_id=current_user.id,
        )
    except (ValueError, HTTPException):
        warnings.add("The project's governance health settings in the bundle were not imported: they are not valid here.")


def import_project_data(
    db: Session, project: Project, data: dict[str, Any], file_bytes: dict[str, bytes], current_user: User,
    users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """`ModuleProjectBundleHooks.import_`: records the bundle's choices against the organisation's profiles of the same
    name. A name the organisation lacks, an Enforced profile and a choice the profile's mode does not take are reported
    and skipped, so an import never relaxes what the organisation enforces. The project's own approval policy rows are
    written as exported; they only add approvers, so no organisation policy is relaxed. The review policy rows likewise only
    tighten (the shortest interval and longest lead apply); the link review rows likewise only add reviews and the
    configuration requirements only add requirements. The baseline policy only adds checks and required fields. A
    project's own rules add expectations and a hidden rule is skipped for an Enforced profile, so neither relaxes what is
    enforced.
    Matrices only describe what to show and enforce nothing."""
    _import_own_profiles(db, project, data.get(OWN_PROFILES_KEY), current_user, warnings)
    approval_policy.import_project_rows(db, project, data.get(APPROVAL_POLICIES_KEY) or [], warnings.add)
    review_policy.import_project_rows(db, project, data.get(REVIEW_POLICIES_KEY) or [], warnings.add)
    link_review_policy.import_project_rows(db, project, data.get(LINK_REVIEW_POLICIES_KEY) or [], warnings.add)
    configuration_policy.import_project_rows(db, project, data.get(CONFIGURATION_REQUIREMENTS_KEY) or [], warnings.add)
    baseline_policy.import_project_row(db, project, data.get(BASELINE_POLICY_KEY), warnings.add)
    rules.import_project_rows(db, project, data.get(RULES_KEY) or [], warnings.add)
    rules.import_hidden(db, project, data.get(HIDDEN_RULES_KEY) or [], warnings.add)
    matrices.import_project_rows(db, project, data.get(MATRICES_KEY) or [], warnings.add)
    matrices.import_hidden(db, project, data.get(HIDDEN_MATRICES_KEY) or [], warnings.add)
    _import_health_settings(db, project, data, current_user, warnings)
    by_token = bool(db.info.get(IMPORT_BY_TOKEN_INFO_KEY))
    if by_token and data.get(CHOICES_KEY):
        warnings.add(
            "The project's governance profile choices were not imported: a personal access token cannot choose a "
            "profile, as a choice can grant access. Choose them in the project's governance settings."
        )
    for entry in [] if by_token else data.get(CHOICES_KEY) or []:
        name = str(entry.get("profile", ""))
        profile = profiles.find_profile_by_name(db, project.organization_id, name)
        if profile is None:
            warnings.add(f"The governance profile {name!r} does not exist in this organisation; the project's choice was not imported.")
            continue
        try:
            profiles.set_choice(
                db, profile=profile, project=project, opted_in=bool(entry.get("opted_in")), actor_id=current_user.id,
                require_reach=False,
            )
        except HTTPException as error:
            warnings.add(f"The project's choice about the governance profile {name!r} was not imported: {error.detail}")


def reset_for_template(data: dict[str, Any]) -> None:
    """`ModuleProjectBundleHooks.template_reset`: exceptions become undecided requests."""
    exception_bundle.reset_for_template(data.get(EXCEPTIONS_KEY) or [])


def import_late_project_data(
    db: Session, project: Project, data: dict[str, Any], file_bytes: dict[str, bytes], current_user: User,
    users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """`ModuleProjectBundleHooks.import_late`: the approval policies and the required fields limited to one kind of record,
    which name kinds every module has now imported, and the exceptions, which name records every module has now created."""
    approval_policy.import_project_rows(db, project, data.get(APPROVAL_POLICIES_KEY) or [], warnings.add, limited=True)
    baseline_policy.import_project_limited_fields(db, project, data.get(BASELINE_POLICY_KEY), warnings.add)
    exception_bundle.import_exceptions(
        db, project, data.get(EXCEPTIONS_KEY) or [], file_bytes, current_user, users, warnings,
    )
