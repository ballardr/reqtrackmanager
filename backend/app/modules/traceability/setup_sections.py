"""
Module: modules.traceability.setup_sections

The sections of the Traceability & Governance setup file (`SETUP_FILE`): the module and part switches, the governance
policy (profiles and a project's own policy), the control of what projects define, the health, cross-project and group
authority settings, a project's profile choices and the profile rules and matrices it hides.

Responsibilities:
- Read each part of the module's configuration as rows keyed by a portable name (a profile name, a project code, an email
  address) and write them back through the functions the screens use, so their rights, limits and audit events apply.
- Carry the governance policy through `policy_file`, so the setup file and the policy file cannot differ, with its own plan
  shown as the section's `detail`.
- Name the project bundle keys each section carries (`bundle_keys`), so a test fails for a configuration key no section
  covers.

Design decisions:
- No section writes a record: exceptions stay in the bundles.
- Rights: a section takes the permission its screen takes (governance or traceability management) and the part it belongs to
  must be switched on, so an import never changes what the importer could not change on screen.
- Merge writes what the file names; replace also removes what it lacks, only where the screens can remove it. The control of
  what projects define is saved whole, so it is merged then subtracted row by row.
- A person named in the file (the health check runner) is applied only to a member of the organisation who holds a role in
  the project, and is otherwise reported and left out, so an import never nominates an identity.
- The health, cross-project and group-authority settings are single values: replace never resets them.

Dependencies: `modules.traceability` (policy, health, control and rule modules), `services.setup_files`,
`services.setup_module_switches`, `services.setup_sections_core`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from dataclasses import asdict
from typing import Any

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import OrgRole
from app.models.project import Project
from app.models.user import User
from app.modules.seams import SetupFileDefinition, SetupLevel, SetupOutcome, SetupRowChange, SetupScope, SetupSection, SetupState
from app.modules.traceability import (
    bundle,
    cross_project,
    definition_control,
    grant_authority,
    health,
    matrices,
    policy_file,
    profiles,
    rules,
)
from app.modules.traceability._shared import (
    CROSS_PROJECT_TRACEABILITY,
    GOVERNANCE_HEALTH,
    MANAGE_ORG_GOVERNANCE,
    MANAGE_ORG_TRACEABILITY,
    MANAGE_PROJECT_GOVERNANCE,
    MANAGE_PROJECT_TRACEABILITY,
    REQUIRED_GROUPS,
    TRACEABILITY_MATRICES,
    TRACEABILITY_MODULE_KEY,
    TRACEABILITY_RULES,
)
from app.modules.traceability.enums import HEALTH_INTERVAL_HOURS, CrossProjectCounting, HealthMode
from app.modules.traceability.models import GovernanceProfile, GovernanceProfileChoice
from app.modules.traceability.policy_file_schemas import PolicyFile
from app.services import definition_suppression
from app.services.rbac import get_effective_org_roles
from app.services.setup_files import diff_rows, rows_section
from app.services.setup_module_switches import module_switches_section
from app.services.setup_sections_core import projects_by_code

BOTH: tuple[SetupLevel, ...] = ("organisation", "project")
ORG: tuple[SetupLevel, ...] = ("organisation",)
PROJECT: tuple[SetupLevel, ...] = ("project",)
POLICY_OPTIONS_KEY = f"{TRACEABILITY_MODULE_KEY}:policy"
_PLAN_STATE: dict[str, SetupState] = {
    "create": "create", "update": "change", "unchanged": "unchanged", "refused": "refused", "remove": "remove", "left_out": "keep",
}


# --- policy -----------------------------------------------------------------------------------------------


def _policy_export(scope: SetupScope) -> dict[str, Any]:
    """The policy file of the destination's profiles, and a project's own policy."""
    return policy_file.export_file(scope.db, scope.organization, scope.project, None)


def _policy_apply(scope: SetupScope, data: Any) -> SetupOutcome:
    """Imports the policy file through `policy_file.run`, keeping its writes inside the caller's savepoint.

    Raises:
        HTTPException: 422 when the section is not a policy file.
    """
    try:
        file = PolicyFile.model_validate(data).model_dump()
    except ValidationError as error:
        message = error.errors()[0]["msg"]
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"The policy section is not a policy file: {message}") from error
    options = scope.options.get(POLICY_OPTIONS_KEY) or {}
    selections = [
        policy_file.Selection(
            str(s.get("file_name", "")), (str(s["target_name"]).strip() or None) if s.get("target_name") else None, bool(s.get("include", True)),
        )
        for s in options.get("selections") or [] if isinstance(s, Mapping)
    ]
    plan = policy_file.run(
        scope.db, organization=scope.organization, project=scope.project, user=scope.user, file=file, selections=selections,
        include_own_policies=bool(options.get("include_own_policies", True)), apply=True, replace=scope.replace,
    )
    rows = [
        SetupRowChange(
            p.file_name, p.file_name if p.target_name == p.file_name else f"{p.file_name} ({p.target_name})",
            _PLAN_STATE.get(p.state, "unchanged"), reason=p.reason,
        )
        for p in plan.profiles
    ]
    if plan.own_policies is not None:
        own = plan.own_policies
        rows.append(SetupRowChange("own_policies", "Own policies", _PLAN_STATE.get(own.state, "skipped"), reason=own.reason))
    return SetupOutcome(
        rows=rows, warnings=list(plan.warnings), detail=asdict(plan), changed=policy_file.has_changes(plan),
    )


POLICY = SetupSection(
    key="policy", name="Governance policy",
    description=(
        "Governance profiles with their reach, exemptions and every kind of policy row; at project level also the project's own "
        "policy: approval, review, baseline, traceability rules and matrices."
    ),
    levels=BOTH, export=_policy_export, apply=_policy_apply,
    bundle_keys=frozenset({
        bundle.OWN_PROFILES_KEY, bundle.APPROVAL_POLICIES_KEY, bundle.REVIEW_POLICIES_KEY, bundle.LINK_REVIEW_POLICIES_KEY,
        bundle.CONFIGURATION_REQUIREMENTS_KEY, bundle.BASELINE_POLICY_KEY,
        bundle.RULES_KEY, bundle.MATRICES_KEY,
    }),
    org_permission=MANAGE_ORG_GOVERNANCE, project_permission=MANAGE_PROJECT_GOVERNANCE,
)


# --- control of what projects define ---------------------------------------------------------------------


#: The setup file rows that give one kind a rule of its own.
_RULE_ROWS = ("allowed", "not_allowed")


def _control_read(scope: SetupScope) -> list[dict[str, Any]]:
    """The general rule when set, the kinds with a rule of their own and the project exemptions, naming projects by code."""
    control = definition_control.read(scope.db, scope.organization.id)
    codes = {
        pid: code for pid, code in scope.db.execute(select(Project.id, Project.code).where(Project.organization_id == scope.organization.id)).tuples()
    }
    rows: list[dict[str, Any]] = []
    if control.general != definition_control.KindRule():
        rows.append({"kind": "general", "allowed": control.general.allowed, "inherit": control.general.inherit})
    rows += [
        {"kind": "allowed", "policy_kind": kind} if rule.allowed
        else {"kind": "not_allowed", "policy_kind": kind, "inherit": rule.inherit}
        for kind, rule in sorted(control.rules.items())
    ]
    rows += sorted(
        (
            {
                "kind": "exemption", "project_code": codes[e.project_id], "allows": e.allows, "include_children": e.include_children,
                "inherit": e.inherit, "policy_kinds": sorted(e.kinds), "reason": e.reason,
            }
            for e in control.exemptions if e.project_id in codes
        ),
        key=lambda r: (r["project_code"], r["allows"]),
    )
    return rows


def _control_key(row: Mapping[str, Any]) -> str:
    """The identity of a control row. A kind allowed in one file and not allowed in another is one changed row."""
    if row.get("kind") == "general":
        return "general"
    if row.get("kind") in _RULE_ROWS:
        return f"policy_kind:{row.get('policy_kind', '')}"
    return f"exemption:{row.get('project_code', '')}:{'allows' if row.get('allows') else 'disallows'}"


def _control_from(
    scope: SetupScope, current: definition_control.Control, rows: list[dict[str, Any]], warn: Callable[[str], None], *, remove: bool,
) -> definition_control.Control:
    """`current` with the rows added (a merge) or taken away (`remove`)."""
    codes = projects_by_code(scope.db, scope.organization.id)
    general = current.general
    rules = dict(current.rules)
    exemptions = {(e.project_id, e.allows): e for e in current.exemptions}
    for row in rows:
        if row.get("kind") == "general":
            general = definition_control.KindRule() if remove else definition_control.KindRule(
                bool(row.get("allowed", True)), bool(row.get("inherit")),
            )
            continue
        if row.get("kind") in _RULE_ROWS:
            kind = str(row.get("policy_kind", ""))
            if remove:
                rules.pop(kind, None)
            else:
                rules[kind] = definition_control.KindRule(row.get("kind") == "allowed", bool(row.get("inherit")))
            continue
        project = codes.get(str(row.get("project_code", "")))
        if project is None:
            warn(f"No project with the code {row.get('project_code')!r} in the organisation; the exemption was left out.")
            continue
        key = (project.id, bool(row.get("allows")))
        if remove:
            exemptions.pop(key, None)
        else:
            exemptions[key] = definition_control.ExemptionSpec(
                project.id, bool(row.get("allows")), bool(row.get("include_children")), bool(row.get("inherit")),
                frozenset(str(k) for k in row.get("policy_kinds") or []), str(row.get("reason") or "").strip(),
            )
    return definition_control.Control(general, rules, tuple(exemptions.values()))


def _control_save(scope: SetupScope, after: definition_control.Control) -> None:
    """Saves the control after the importer's authority over each changed kind is checked (403 refuses the section)."""
    before = definition_control.read(scope.db, scope.organization.id)
    definition_control.require_authority(scope.held, before, definition_control.validated(scope.db, scope.organization.id, after))
    definition_control.replace(scope.db, organization_id=scope.organization.id, control=after, actor_id=scope.user.id)


def _control_write(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """Adds the file's restrictions and exemptions to the stored control."""
    current = definition_control.read(scope.db, scope.organization.id)
    _control_save(scope, _control_from(scope, current, rows, warn, remove=False))


def _control_remove(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """Takes the rows the file lacks out of the stored control."""
    current = definition_control.read(scope.db, scope.organization.id)
    _control_save(scope, _control_from(scope, current, rows, warn, remove=True))


CONTROL = rows_section(
    key="project_control", name="Control of project policy",
    description="Which kinds of policy projects may define for themselves, and the projects exempt from that.",
    levels=ORG, read=_control_read, write=_control_write, remove=_control_remove, row_key=_control_key,
    label=lambda r: str(r.get("policy_kind") or r.get("project_code") or "All kinds"), org_permission=MANAGE_ORG_GOVERNANCE,
)


# --- organisation settings -------------------------------------------------------------------------------


def _health_default_read(scope: SetupScope) -> list[dict[str, Any]]:
    """The organisation's default health mode and snapshot interval."""
    mode, interval = health.organization_default(scope.db, scope.organization.id)
    return [{"mode": mode.value, "interval_hours": interval}]


def _health_default_write(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> dict[str, str]:
    """Sets the default when the file's differs."""
    refused: dict[str, str] = {}
    for row in rows[:1]:
        if row == _health_default_read(scope)[0]:
            continue
        try:
            health.set_organization_default(
                scope.db, organization=scope.organization, mode=HealthMode(str(row.get("mode", ""))),
                interval_hours=int(row.get("interval_hours") or 0), actor_id=scope.user.id,
            )
        except (ValueError, HTTPException) as error:
            refused["health_default"] = str(getattr(error, "detail", "The mode or interval is not valid here."))
            warn(refused["health_default"])
    return refused


HEALTH_DEFAULT = rows_section(
    key="health_default", name="Governance health default",
    description="The mode and interval new projects' governance health follows unless a project sets its own.",
    levels=ORG, read=_health_default_read, write=_health_default_write, row_key=lambda r: "health_default",
    org_permission=MANAGE_ORG_GOVERNANCE, sub_component=GOVERNANCE_HEALTH,
)


def _counting_read(scope: SetupScope) -> list[dict[str, Any]]:
    """The organisation's cross-project counting choice."""
    return [{"counting": cross_project.counting_mode(scope.db, scope.organization.id).value}]


def _counting_write(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> dict[str, str]:
    """Sets the counting choice when the file's differs."""
    refused: dict[str, str] = {}
    for row in rows[:1]:
        if row == _counting_read(scope)[0]:
            continue
        try:
            counting = CrossProjectCounting(str(row.get("counting", "")))
        except ValueError:
            refused["cross_project"] = "The counting choice is not valid here."
            warn(refused["cross_project"])
            continue
        cross_project.set_counting_mode(scope.db, organization=scope.organization, counting=counting, actor_id=scope.user.id)
    return refused


CROSS_PROJECT = rows_section(
    key="cross_project", name="Cross-project counting",
    description="Whose access decides which links into parent and child projects a traceability status screen counts.",
    levels=ORG, read=_counting_read, write=_counting_write, row_key=lambda r: "cross_project",
    org_permission=MANAGE_ORG_TRACEABILITY, sub_component=CROSS_PROJECT_TRACEABILITY,
)


def _authority_read(scope: SetupScope) -> list[dict[str, Any]]:
    """Whether granting a required group's roles needs the right to grant them."""
    return [{"required": grant_authority.is_required(scope.db, scope.organization.id)}]


def _authority_write(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """Sets the check when the file's differs."""
    for row in rows[:1]:
        grant_authority.set_required(scope.db, organization_id=scope.organization.id, required=bool(row.get("required")), actor_id=scope.user.id)


def _organization_admin(scope: SetupScope) -> str | None:
    """Only an organisation administrator changes the check, as on its screen."""
    if OrgRole.ORG_ADMIN in get_effective_org_roles(scope.db, scope.user.id, scope.organization.id):
        return None
    return "Changing the check of the right to grant needs an organisation administrator."


GRANT_AUTHORITY = rows_section(
    key="grant_authority", name="Right to grant required groups",
    description="Whether requiring a group in projects needs the right to grant that group's roles in every project reached.",
    levels=ORG, read=_authority_read, write=_authority_write, row_key=lambda r: "grant_authority", allowed=_organization_admin,
    sub_component=REQUIRED_GROUPS,
)


# --- a project's choices, hidden defaults and health ------------------------------------------------------


def _choices_read(scope: SetupScope) -> list[dict[str, Any]]:
    """The project's choices about the organisation's profiles."""
    assert scope.project is not None
    rows = scope.db.execute(
        select(GovernanceProfile.name, GovernanceProfileChoice.opted_in)
        .join(GovernanceProfileChoice, GovernanceProfileChoice.profile_id == GovernanceProfile.id)
        .where(GovernanceProfileChoice.project_id == scope.project.id, GovernanceProfile.project_id.is_(None))
        .order_by(GovernanceProfile.name)
    ).tuples().all()
    return [{"profile": name, "opted_in": opted_in} for name, opted_in in rows]


def _choices_write(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> dict[str, str]:
    """Records each choice against the organisation's profile of the same name."""
    assert scope.project is not None
    refused: dict[str, str] = {}
    for row in rows:
        name = str(row.get("profile", ""))
        profile = profiles.find_profile_by_name(scope.db, scope.organization.id, name)
        if profile is None:
            refused[name.casefold()] = f"The organisation has no governance profile named {name!r}."
            warn(refused[name.casefold()])
            continue
        savepoint = scope.db.begin_nested()
        try:
            profiles.set_choice(
                scope.db, profile=profile, project=scope.project, opted_in=bool(row.get("opted_in")), actor_id=scope.user.id,
                require_reach=False,
            )
        except HTTPException as error:
            savepoint.rollback()
            refused[name.casefold()] = str(error.detail)
            warn(f"{name}: {error.detail}")
            continue
        savepoint.commit()
    return refused


def _choices_remove(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """Clears the choices the file lacks, returning the project to each profile's own behaviour."""
    assert scope.project is not None
    for row in rows:
        profile = profiles.find_profile_by_name(scope.db, scope.organization.id, str(row.get("profile", "")))
        if profile is None:
            continue
        savepoint = scope.db.begin_nested()
        try:
            profiles.set_choice(scope.db, profile=profile, project=scope.project, opted_in=None, actor_id=scope.user.id, require_reach=False)
        except HTTPException as error:
            savepoint.rollback()
            warn(f"{row.get('profile')}: {error.detail}")
            continue
        savepoint.commit()


CHOICES = rows_section(
    key="choices", name="Profile choices",
    description="Which Default profiles the project leaves and which Opt-in profiles it applies.",
    levels=PROJECT, read=_choices_read, write=_choices_write, remove=_choices_remove, row_key=lambda r: str(r.get("profile", "")).casefold(),
    label=lambda r: str(r.get("profile", "")), bundle_keys=frozenset({bundle.CHOICES_KEY}), project_permission=MANAGE_PROJECT_GOVERNANCE,
)


def _hidden_ids(
    db: Session, organization_id: uuid.UUID, model: Any, name_column: Any, kind: str, project_id: uuid.UUID,
) -> dict[tuple[str, str], uuid.UUID]:
    """The ids of the organisation profile rows the project hides, by `(profile name, row name)` lower-cased."""
    hidden = definition_suppression.get_suppressed_ids(db, project_id, kind)
    if not hidden:
        return {}
    found = db.execute(
        select(GovernanceProfile.name, name_column, model.id).join(model, model.profile_id == GovernanceProfile.id)
        .where(model.id.in_(hidden), GovernanceProfile.organization_id == organization_id, GovernanceProfile.project_id.is_(None))
    ).tuples().all()
    return {(p.casefold(), n.casefold()): row_id for p, n, row_id in found}


def _hidden_rules_read(scope: SetupScope) -> list[dict[str, Any]]:
    """The profile rules the project hides."""
    assert scope.project is not None
    return list(rules.export_hidden(scope.db, scope.project))


def _hidden_rules_write(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """Hides the rules the file names (a missing rule or an Enforced profile's is reported and left visible)."""
    assert scope.project is not None
    rules.import_hidden(scope.db, scope.project, rows, warn)


def _hidden_rules_remove(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """Shows the rules the file lacks again."""
    assert scope.project is not None
    ids = _hidden_ids(
        scope.db, scope.organization.id, rules.GovernanceTraceabilityRule, rules.GovernanceTraceabilityRule.name, rules.RULE_KIND, scope.project.id,
    )
    pairs = [(str(r.get("profile", "")).casefold(), str(r.get("rule", "")).casefold()) for r in rows]
    wanted = {ids[pair] for pair in pairs if pair in ids}
    if wanted:
        rules.restore_rules(scope.db, project=scope.project, rule_ids=wanted, actor_id=scope.user.id)


HIDDEN_RULES = rows_section(
    key="hidden_rules", name="Hidden profile rules",
    description="The traceability rules of Default and Opt-in profiles the project hides.",
    levels=PROJECT, read=_hidden_rules_read, write=_hidden_rules_write, remove=_hidden_rules_remove,
    row_key=lambda r: f"{str(r.get('profile', '')).casefold()}/{str(r.get('rule', '')).casefold()}",
    label=lambda r: f"{r.get('profile', '')}: {r.get('rule', '')}", bundle_keys=frozenset({bundle.HIDDEN_RULES_KEY}),
    project_permission=MANAGE_PROJECT_TRACEABILITY, sub_component=TRACEABILITY_RULES,
)


def _hidden_matrices_read(scope: SetupScope) -> list[dict[str, Any]]:
    """The matrix definitions the project hides."""
    assert scope.project is not None
    return list(matrices.export_hidden(scope.db, scope.project))


def _hidden_matrices_write(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """Hides the matrices the file names."""
    assert scope.project is not None
    matrices.import_hidden(scope.db, scope.project, rows, warn)


def _hidden_matrices_remove(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """Shows the matrices the file lacks again."""
    assert scope.project is not None
    ids = _hidden_ids(
        scope.db, scope.organization.id, matrices.GovernanceTraceabilityMatrix, matrices.GovernanceTraceabilityMatrix.name, matrices.MATRIX_KIND,
        scope.project.id,
    )
    wanted = {matrices.BUILT_IN_ID} if any(r.get("built_in") for r in rows) else set()
    for r in rows:
        found = ids.get((str(r.get("profile", "")).casefold(), str(r.get("matrix", "")).casefold()))
        if found is not None:
            wanted.add(found)
    if wanted:
        matrices.restore_matrices(scope.db, project=scope.project, matrix_ids=wanted, actor_id=scope.user.id)


HIDDEN_MATRICES = rows_section(
    key="hidden_matrices", name="Hidden matrix definitions",
    description="The built-in matrix and the matrices of Default and Opt-in profiles the project hides.",
    levels=PROJECT, read=_hidden_matrices_read, write=_hidden_matrices_write, remove=_hidden_matrices_remove,
    row_key=lambda r: "built_in" if r.get("built_in") else f"{str(r.get('profile', '')).casefold()}/{str(r.get('matrix', '')).casefold()}",
    label=lambda r: "Built-in matrix" if r.get("built_in") else f"{r.get('profile', '')}: {r.get('matrix', '')}",
    bundle_keys=frozenset({bundle.HIDDEN_MATRICES_KEY}), project_permission=MANAGE_PROJECT_TRACEABILITY, sub_component=TRACEABILITY_MATRICES,
)


def _health_read(scope: SetupScope) -> list[dict[str, Any]]:
    """The project's own health settings (all empty when it follows the organisation) and its check runner by email."""
    assert scope.project is not None
    row = health.project_settings_row(scope.db, scope.project.id)
    runner = None if row is None or row.checks_runner_id is None else scope.db.get(User, row.checks_runner_id)
    return [{
        "mode": None if row is None else row.mode, "interval_hours": None if row is None else row.interval_hours,
        "runner_email": None if runner is None else runner.email,
    }]


def _health_write(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> dict[str, str]:
    """Sets the project's health settings; a runner who is not a member of the project is reported and left out."""
    assert scope.project is not None
    refused: dict[str, str] = {}
    for row in rows[:1]:
        if row == _health_read(scope)[0]:
            continue
        runner_id: uuid.UUID | None = None
        email = str(row.get("runner_email") or "").strip()
        if email:
            runner_id = bundle.organization_member_id(scope.db, scope.organization.id, email)
            if runner_id is None or health.runner_problem(scope.db, scope.project, runner_id) is not None:
                warn("The health check runner in the file is not a member of this project and was not applied.")
                runner_id = None
        try:
            mode = HealthMode(str(row["mode"])) if row.get("mode") else None
            interval = int(row["interval_hours"]) if row.get("interval_hours") else None
            if interval is not None and interval not in HEALTH_INTERVAL_HOURS:
                raise ValueError(interval)
            health.set_project_settings(
                scope.db, project=scope.project, mode=mode, interval_hours=interval, checks_runner_id=runner_id, actor_id=scope.user.id,
            )
        except (ValueError, HTTPException):
            refused["health"] = "The project's governance health settings are not valid here."
            warn(refused["health"])
    return refused


HEALTH = rows_section(
    key="health", name="Governance health settings",
    description="The project's own health mode and interval, and the person its baseline checks run as (by email address).",
    levels=PROJECT, read=_health_read, write=_health_write, row_key=lambda r: "health",
    bundle_keys=frozenset({bundle.HEALTH_SETTINGS_KEY, bundle.HEALTH_RUNNER_KEY}), project_permission=MANAGE_PROJECT_GOVERNANCE,
    sub_component=GOVERNANCE_HEALTH,
)


SETUP_FILE = SetupFileDefinition(
    org_permission=MANAGE_ORG_GOVERNANCE, project_permission=MANAGE_PROJECT_GOVERNANCE,
    sections=(
        module_switches_section(TRACEABILITY_MODULE_KEY), POLICY, CONTROL, HEALTH_DEFAULT, CROSS_PROJECT, GRANT_AUTHORITY, CHOICES,
        HIDDEN_RULES, HIDDEN_MATRICES, HEALTH,
    ),
    core_sections=("requirement_types", "lifecycle", "stage_workflows"),
)

__all__ = ["SETUP_FILE", "diff_rows"]
