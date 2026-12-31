"""
Module: modules.traceability.project_router

Project-scoped API of governance profiles, mounted at `/api/v1/projects/{project_id}/modules/traceability`: which
profiles reach the project and what each does for it (with the groups each requires), the profiles the project owns
(listed and created here, then managed through the organisation-prefixed profile routes), the project's opt-out of a
Default profile or opt-in to an Opt-in profile (with a preview of what a choice does to access), the project's approval
policy (the roles that may also approve a record type, with where each comes from) and its
review policy (the interval, reminder lead and default owner of a record type, with where each comes from) and its
baseline policy (the checks that run before a baseline, with where each comes from) with a preview of what they say now,
and the project's governance health with its settings (`health_router`), its traceability rules (`rules_router`), its
traceability exceptions (`exception_router`) and its traceability matrices and coverage (`matrix_router`).

Design decisions:
- Reading is open to every member of a project the module is on for, because a person asking why a policy applies needs
  the answer; changing a choice needs `manage_project_governance` with no server-administrator bypass.
- A project sees only the profiles that reach it; a profile that does not is not listed, so the organisation's other
  profiles and other projects' are not disclosed. A profile owned by a project outside the project's ancestry is a 404.
- A project's own profiles are listed and created by its governance managers, and only while the organisation lets the
  project define profiles; the list still shows them (and says why they are not in effect) when it does not.
- An Enforced profile is listed with its outcome (`enforced` or `exempt`) and no choice: only the organisation lifts it.
- A choice that would bring a required group's roles into the project, and its preview, run inside
  `managed_grants.grant_authority`: where the organisation asks for it, the person choosing must be able to grant them.
- The approval, review and baseline policy routes also need their part (`approval_policies`, `review_policies`,
  `baseline_policies`) to be in effect for the project (404 otherwise).
- The baseline preview names records by code and check, so it needs `manage_project_governance` like a change; it runs the
  checks as the caller, the person who would take the baseline.

Dependencies: `modules.traceability.profiles` (choices), `profile_resolution` (effects), `services.rbac` (gates).
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import used_personal_access_token
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules import registry
from app.modules.registry import is_module_subcomponent_enabled
from app.modules.seams import ConfigurationRequirement
from app.modules.traceability import (
    approval_policy,
    baseline_policy,
    configuration_policy,
    definition_router,
    exception_router,
    governance_overview,
    health_router,
    link_review_policy,
    matrix_router,
    policy_file_router,
    profile_resolution,
    profiles,
    required_groups,
    review_policy,
    rules_router,
)
from app.modules.traceability._shared import (
    APPROVAL_POLICIES,
    BASELINE_POLICIES,
    MANAGE_PROJECT_GOVERNANCE,
    PROFILE_DEFINITION_KIND,
    REQUIRED_GROUPS,
    REVIEW_POLICIES,
    TRACEABILITY_MODULE_KEY,
)
from app.modules.traceability.enums import ProfileMode, ProfileOutcome
from app.modules.traceability.models import GovernanceProfile
from app.modules.traceability.overview_schemas import GovernanceOverviewOut, ProjectProfileViewOut
from app.modules.traceability.profile_access import announce
from app.modules.traceability.reports_definitions import REPORT_ROUTERS
from app.modules.traceability.router import (
    access_change_outs,
    approval_policy_out,
    approver_role_outs,
    baseline_check_options_out,
    baseline_fields_out,
    baseline_settings_out,
    baseline_types_out,
    configuration_options_out,
    configuration_requirement_in,
    configuration_requirement_out,
    configuration_types_out,
    group_option_outs,
    link_review_options_out,
    link_review_rule_in,
    link_review_rule_out,
    policy_spec,
    profile_detail,
    profile_outs,
    review_settings_out,
    role_option_outs,
    rule_demands_out,
)
from app.modules.traceability.schemas import (
    AccessPreviewOut,
    ApproverGroupOut,
    ApproverSourceOut,
    BaselineFailureOut,
    BaselinePreviewOut,
    BaselineSettingsIn,
    ChoiceSet,
    ConfigurationApplyOut,
    ConfigurationApplyResultOut,
    ConfigurationFindingOut,
    ConfigurationRequirementsSet,
    ConfigurationResultOut,
    ConfigurationSourcedRowOut,
    EffectiveBaselineCheckOut,
    EffectiveBaselineFieldOut,
    EffectiveReviewOut,
    LinkReviewRulesSet,
    LinkReviewSourcedRuleOut,
    OwnProfilesOut,
    ProfileCreate,
    ProfileDetailOut,
    ProjectApprovalOut,
    ProjectApprovalRolesSet,
    ProjectApprovalTypeOut,
    ProjectBaselineOut,
    ProjectBaselineSet,
    ProjectConfigurationOut,
    ProjectLinkReviewOut,
    ProjectProfileOut,
    ProjectProfilesOut,
    ProjectReviewOut,
    ProjectReviewSettingsSet,
    ProjectReviewTypeOut,
    ProjectSubtypeApprovalOut,
    RequiredGroupSummaryOut,
)
from app.routers import setup_files as setup_files_routes
from app.schemas.principal import PrincipalOut, PrincipalRef
from app.services import baseline as core_baseline
from app.services import configuration_enforcement, configuration_requirements, managed_grants, project_definitions
from app.services import configuration_setting_values as setting_values
from app.services.lookups import project_or_404
from app.services.principals import principal_out
from app.services.project_hierarchy import get_project_chain_ids
from app.services.rbac import (
    get_effective_permissions,
    permission_satisfied,
    require_permission,
    require_project_module_enabled,
    require_project_subcomponent_enabled,
)
from app.services.request_memo import memoized_reads

setup_file_routers = setup_files_routes.routers_for(TRACEABILITY_MODULE_KEY)

router = APIRouter(
    prefix=f"/api/v1/projects/{{project_id}}/modules/{TRACEABILITY_MODULE_KEY}", tags=["traceability"],
    dependencies=[Depends(memoized_reads)],
)

router.include_router(health_router.project_routes)
router.include_router(rules_router.project_routes)
router.include_router(exception_router.project_routes)
router.include_router(matrix_router.project_routes)
router.include_router(REPORT_ROUTERS.project)
router.include_router(policy_file_router.project_routes)
router.include_router(setup_file_routers[1])
router.include_router(
    definition_router.project_routes, dependencies=[Depends(require_project_module_enabled(TRACEABILITY_MODULE_KEY))],
)

_view = require_project_module_enabled(TRACEABILITY_MODULE_KEY)
_manage = require_permission(MANAGE_PROJECT_GOVERNANCE)
_approval_view = require_project_subcomponent_enabled(TRACEABILITY_MODULE_KEY, APPROVAL_POLICIES)
_review_view = require_project_subcomponent_enabled(TRACEABILITY_MODULE_KEY, REVIEW_POLICIES)
_baseline_view = require_project_subcomponent_enabled(TRACEABILITY_MODULE_KEY, BASELINE_POLICIES)


def _required_summaries(db: Session, project: Project, profile_ids: list[UUID]) -> dict[UUID, list[RequiredGroupSummaryOut]]:
    """The groups each profile requires, with role names, while that part is in effect for the project."""
    out: dict[UUID, list[RequiredGroupSummaryOut]] = {}
    if not is_module_subcomponent_enabled(db, project.id, TRACEABILITY_MODULE_KEY, REQUIRED_GROUPS):
        return out
    labels = managed_grants.role_labels(db, project.organization_id)
    for item in required_groups.rows_of(db, profile_ids):
        out.setdefault(item.row.profile_id, []).append(RequiredGroupSummaryOut(
            name=item.org_group_name or item.row.group_name or "", defined=item.row.group_name is not None,
            roles=[labels.get((r.kind, r.key), r.key) for r in item.roles],
        ))
    return out


def _response(db: Session, project: Project, user: User) -> ProjectProfilesOut:
    """The profiles that reach the project, Enforced first and then by name, with the caller's right to choose."""
    held = get_effective_permissions(db, user.id, project_id=project.id)
    states = [s for s in profile_resolution.project_profile_states(db, project) if s.outcome is not ProfileOutcome.NOT_TARGETED]
    tier = {ProfileMode.ENFORCED.value: 0, ProfileMode.DEFAULT.value: 1, ProfileMode.OPT_IN.value: 2}
    states.sort(key=lambda s: (tier[s.profile.mode], s.profile.name.casefold(), str(s.profile.id)))
    groups = _required_summaries(db, project, [s.profile.id for s in states])
    owner_names = profile_resolution.project_names(db, {s.profile.project_id for s in states if s.profile.project_id is not None})
    return ProjectProfilesOut(
        can_manage=permission_satisfied(held, MANAGE_PROJECT_GOVERNANCE),
        profiles=[
            ProjectProfileOut(
                id=s.profile.id, owner_project_id=s.profile.project_id,
                owner_project_name=None if s.profile.project_id is None else owner_names.get(s.profile.project_id),
                name=s.profile.name, description=s.profile.description, mode=ProfileMode(s.profile.mode),
                outcome=s.outcome, applies=s.outcome.applies, choice=s.choice,
                can_choose=s.profile.mode != ProfileMode.ENFORCED.value, required_groups=groups.get(s.profile.id, []),
            )
            for s in states
        ],
    )


@router.get("/profiles", response_model=ProjectProfilesOut)
def get_project_profiles(
    project_id: UUID, current_user: User = Depends(_view), db: Session = Depends(get_db),
) -> ProjectProfilesOut:
    """The governance profiles that reach the project and what each does for it."""
    return _response(db, project_or_404(db, project_id), current_user)


@router.get("/governance-overview", response_model=GovernanceOverviewOut)
def get_governance_overview(
    project_id: UUID, current_user: User = Depends(_view), db: Session = Depends(get_db),
) -> GovernanceOverviewOut:
    """Every governance setting of the project with where it comes from, what an Enforced profile locks and who can change it."""
    return governance_overview.build_overview(db, project_or_404(db, project_id), current_user)


@router.get("/profiles/{profile_id}/in-project", response_model=ProjectProfileViewOut)
def get_profile_in_project(
    project_id: UUID, profile_id: UUID, current_user: User = Depends(_view), db: Session = Depends(get_db),
) -> ProjectProfileViewOut:
    """A governance profile that reaches the project, read as it applies there: what it holds, what it requires and who can
    change it. A profile that does not reach the project is a 404, so the organisation's other profiles are not disclosed."""
    project = project_or_404(db, project_id)
    state = next(
        (s for s in profile_resolution.project_profile_states(db, project)
         if s.profile.id == profile_id and s.outcome is not ProfileOutcome.NOT_TARGETED),
        None,
    )
    if state is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not found.")
    required = _required_summaries(db, project, [profile_id]).get(profile_id, [])
    return governance_overview.profile_view(db, project, state, current_user, required)


def _own_response(db: Session, project: Project) -> OwnProfilesOut:
    """The profiles the project owns, and whether the organisation lets it define profiles."""
    found = project_definitions.restriction(db, project.id, PROFILE_DEFINITION_KIND)
    return OwnProfilesOut(
        organization_id=project.organization_id, can_define=found is None, decided_by=None if found is None else found.decided_by,
        profiles=profile_outs(db, project.organization_id, profile_resolution.owned_profiles(db, project.id)),
    )


@router.get("/own-profiles", response_model=OwnProfilesOut, dependencies=[Depends(_view)])
def get_own_profiles(
    project_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> OwnProfilesOut:
    """The governance profiles the project owns, each reaching the project and the projects nested in it."""
    return _own_response(db, project_or_404(db, project_id))


@router.post(
    "/own-profiles", response_model=ProfileDetailOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(_view)],
)
def create_own_profile(
    project_id: UUID, payload: ProfileCreate, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileDetailOut:
    """Creates a profile the project owns. It reaches only the project and its nested projects, whose managers are told;
    it needs the organisation to let the project define profiles."""
    project = project_or_404(db, project_id)
    project_definitions.require_may_define(db, project, PROFILE_DEFINITION_KIND)
    organization = db.get_one(Organization, project.organization_id)
    profile = profiles.create_profile(
        db, organization=organization, project=project, name=payload.name, description=payload.description,
        mode=payload.mode.value, target_kind=payload.target_kind.value,
        targets=[profiles.TargetSpec(project_id=t.project_id, include_children=t.include_children) for t in payload.targets],
        actor_id=current_user.id,
    )
    announce(db, profile, current_user, "was created")
    db.commit()
    return profile_detail(db, profile)


@router.put("/profiles/{profile_id}/choice", response_model=ProjectProfilesOut, dependencies=[Depends(_view)])
def set_project_profile_choice(
    project_id: UUID, profile_id: UUID, payload: ChoiceSet,
    current_user: User = Depends(_manage), by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
) -> ProjectProfilesOut:
    """Opts the project out of a Default profile or in to an Opt-in profile, or clears its choice (`null`). A choice that
    would grant or withdraw access through required groups needs a signed-in person."""
    project = project_or_404(db, project_id)
    profile = _project_profile_or_404(db, project, profile_id)
    with (
        approval_policy.loosening_guard(db, project.organization_id, by_token=by_token),
        managed_grants.grant_authority(db, project.organization_id, current_user),
    ):
        profiles.set_choice(db, profile=profile, project=project, opted_in=payload.opted_in, actor_id=current_user.id)
    managed_grants.sync_project(db, project, actor=current_user, by_token=by_token)
    db.commit()
    return _response(db, project, current_user)


def _project_profile_or_404(db: Session, project: Project, profile_id: UUID) -> GovernanceProfile:
    """A profile that can reach the project (the organisation's, or owned by the project or an ancestor), or 404."""
    profile = db.get(GovernanceProfile, profile_id)
    if (
        profile is None or profile.organization_id != project.organization_id
        or (profile.project_id is not None and profile.project_id not in get_project_chain_ids(db, project.id))
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not found.")
    return profile


@router.post("/profiles/{profile_id}/access-preview", response_model=AccessPreviewOut, dependencies=[Depends(_view)])
def preview_project_profile_choice(
    project_id: UUID, profile_id: UUID, payload: ChoiceSet,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> AccessPreviewOut:
    """What a choice would do to this project's access, without making it."""
    project = project_or_404(db, project_id)
    profile = _project_profile_or_404(db, project, profile_id)

    def choose() -> None:
        with managed_grants.grant_authority(db, project.organization_id, current_user):
            profiles.set_choice(db, profile=profile, project=project, opted_in=payload.opted_in, actor_id=current_user.id)

    changes = managed_grants.preview(db, project.organization_id, choose)
    return AccessPreviewOut(projects=access_change_outs([c for c in changes if c.project_id == project.id]))


def _approval_response(db: Session, project: Project, user: User) -> ProjectApprovalOut:
    """The project's approval policy for each record type, with the roles and groups a policy may name."""
    held = get_effective_permissions(db, user.id, project_id=project.id)
    options, labels = role_option_outs(db, project.organization_id)
    groups = group_option_outs(approval_policy.group_options(db, project.organization_id, project_id=project.id))
    entries = approval_policy.project_policy(db, project)
    # A policy can name a group that is not one of this project's options (an ancestor's or a required group).
    names = approval_policy.group_name_map(
        db, [spec for p in entries for spec in (p.own, *(s.own for s in p.subtypes)) if spec is not None],
    )
    known = {(g.kind, g.id) for g in groups}
    own_groups = groups + [
        ApproverGroupOut(kind=ref.kind, id=ref.id, name=name) for ref, name in names.items() if (ref.kind, ref.id) not in known
    ]

    def source(entry: approval_policy.ApproverSource) -> ApproverSourceOut:
        group = None
        if entry.group is not None:
            group = next(
                (g for g in groups if g.id == entry.group.group_id),
                ApproverGroupOut(kind=entry.group.kind, id=entry.group.group_id, name=entry.group.name),
            )
        return ApproverSourceOut(
            role=None if entry.role is None else approver_role_outs([entry.role], labels)[0], group=group,
            sources=list(entry.sources), applies=entry.applies,
        )

    def subtype_out(entry: approval_policy.ProjectSubtypePolicy) -> ProjectSubtypeApprovalOut:
        return ProjectSubtypeApprovalOut(
            subtype=entry.subtype, own=None if entry.own is None else approval_policy_out(entry.own, labels, own_groups),
            inherited_from=entry.inherited_from, effective=[source(e) for e in entry.effective.approvers],
            only_these_may_approve=entry.effective.only, restricted_by=list(entry.effective.restricted_by),
            covers_change_requests=entry.effective.only and entry.effective.change_requests,
            no_approver=entry.no_approver, available=entry.available,
        )

    return ProjectApprovalOut(
        can_manage=permission_satisfied(held, MANAGE_PROJECT_GOVERNANCE),
        types=[
            ProjectApprovalTypeOut(
                artefact_type=p.gate.artefact_type, label=p.gate.label, module_key=p.gate.module_key,
                own=None if p.own is None else approval_policy_out(p.own, labels, own_groups),
                inherited_from=p.inherited_from,
                effective=[source(e) for e in p.effective.approvers],
                only_these_may_approve=p.effective.only, restricted_by=list(p.effective.restricted_by),
                covers_change_requests=p.effective.only and p.effective.change_requests, no_approver=p.no_approver,
                subtypes=[subtype_out(sub) for sub in p.subtypes], subtype_options=list(p.subtype_options), specific=p.specific,
            )
            for p in entries
        ],
        role_options=options,
        group_options=groups,
    )


@router.get("/approval-policies", response_model=ProjectApprovalOut, dependencies=[Depends(_approval_view)])
def get_project_approval_policies(
    project_id: UUID, current_user: User = Depends(_view), db: Session = Depends(get_db),
) -> ProjectApprovalOut:
    """The roles that may also approve each record type in the project, with where each comes from."""
    return _approval_response(db, project_or_404(db, project_id), current_user)


@router.put(
    "/approval-policies/{artefact_type}", response_model=ProjectApprovalOut, dependencies=[Depends(_approval_view)],
)
def set_project_approval_policy(
    project_id: UUID, artefact_type: str, payload: ProjectApprovalRolesSet,
    current_user: User = Depends(_manage), by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
) -> ProjectApprovalOut:
    """Sets the project's own approvers of one record type, or of one kind of record of it (`subtype`): beside the usual
    approvers or only these; naming nobody without a restriction means no extra approvers, and `roles: null` follows the
    nearest ancestor project. A personal access token cannot loosen a restriction."""
    project = project_or_404(db, project_id)
    with approval_policy.loosening_guard(db, project.organization_id, by_token=by_token):
        approval_policy.set_project_policy(
            db, project=project, artefact_type=artefact_type,
            spec=None if payload.roles is None else policy_spec(
                payload.roles, payload.groups, only=payload.only_these_may_approve, covers=payload.covers_change_requests,
            ),
            actor_id=current_user.id, subtype=payload.subtype,
        )
    db.commit()
    return _approval_response(db, project, current_user)


def _review_response(db: Session, project: Project, user: User) -> ProjectReviewOut:
    """The project's review policy for each record type with a review schedule."""
    held = get_effective_permissions(db, user.id, project_id=project.id)

    def owner_out(owner: PrincipalRef | None) -> PrincipalOut | None:
        return None if owner is None else principal_out(db, owner.type.value, owner.id)

    return ProjectReviewOut(
        can_manage=permission_satisfied(held, MANAGE_PROJECT_GOVERNANCE),
        types=[
            ProjectReviewTypeOut(
                artefact_type=p.review_type.artefact_type, label=p.review_type.label, module_key=p.review_type.module_key,
                own=None if p.own is None else review_settings_out(db, p.own), inherited_from=p.inherited_from, specific=p.specific,
                effective=EffectiveReviewOut(
                    interval_days=p.effective.interval_days, interval_source=p.effective.interval_source,
                    lead_days=p.effective.lead_days, lead_source=p.effective.lead_source,
                    default_owner=owner_out(p.effective.default_owner), owner_source=p.effective.owner_source,
                ),
            )
            for p in review_policy.project_policy(db, project)
        ],
    )


@router.get("/review-policies", response_model=ProjectReviewOut, dependencies=[Depends(_review_view)])
def get_project_review_policies(
    project_id: UUID, current_user: User = Depends(_view), db: Session = Depends(get_db),
) -> ProjectReviewOut:
    """The review interval, reminder lead and default owner of each record type in the project, with where each comes from."""
    return _review_response(db, project_or_404(db, project_id), current_user)


@router.put("/review-policies/{artefact_type}", response_model=ProjectReviewOut, dependencies=[Depends(_review_view)])
def set_project_review_policy(
    project_id: UUID, artefact_type: str, payload: ProjectReviewSettingsSet,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProjectReviewOut:
    """Sets the review settings the project gives one record type: settings (none set for no policy here), or `null` to
    follow the nearest ancestor project."""
    project = project_or_404(db, project_id)
    given = payload.settings
    review_policy.set_project_settings(
        db, project=project, artefact_type=artefact_type,
        settings=None if given is None else review_policy.ReviewSettings(given.interval_days, given.lead_days, given.default_owner),
        actor_id=current_user.id,
    )
    db.commit()
    return _review_response(db, project, current_user)


def _link_review_response(db: Session, project: Project, user: User) -> ProjectLinkReviewOut:
    """The project's link review policy: its own rows, the ancestor it follows and every row in effect."""
    held = get_effective_permissions(db, user.id, project_id=project.id)
    policy = link_review_policy.project_policy(db, project)
    record_types, link_types = link_review_options_out(db, project.organization_id)
    return ProjectLinkReviewOut(
        can_manage=permission_satisfied(held, MANAGE_PROJECT_GOVERNANCE),
        own=None if policy.own is None else [link_review_rule_out(r) for r in policy.own],
        inherited_from=policy.inherited_from,
        effective=[LinkReviewSourcedRuleOut(rule=link_review_rule_out(i.rule), source=i.source) for i in policy.effective],
        record_types=record_types, link_types=link_types,
    )


@router.get("/link-review-policies", response_model=ProjectLinkReviewOut, dependencies=[Depends(_review_view)])
def get_project_link_review_policy(
    project_id: UUID, current_user: User = Depends(_view), db: Session = Depends(get_db),
) -> ProjectLinkReviewOut:
    """What the project does with a link whose other record left force, with where each row comes from."""
    return _link_review_response(db, project_or_404(db, project_id), current_user)


@router.put("/link-review-policies", response_model=ProjectLinkReviewOut, dependencies=[Depends(_review_view)])
def set_project_link_review_policy(
    project_id: UUID, payload: LinkReviewRulesSet, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProjectLinkReviewOut:
    """Replaces the project's own link review rows; `null` or none follows the nearest ancestor project."""
    project = project_or_404(db, project_id)
    link_review_policy.set_project_rules(
        db, project=project, rules=None if not payload.rules else [link_review_rule_in(r) for r in payload.rules],
        actor_id=current_user.id,
    )
    db.commit()
    return _link_review_response(db, project, current_user)


def _baseline_response(db: Session, project: Project, user: User) -> ProjectBaselineOut:
    """The project's baseline policy: its own row, what applies with its sources, and what can be chosen."""
    held = get_effective_permissions(db, user.id, project_id=project.id)
    policy = baseline_policy.project_policy(db, project)
    fields = baseline_policy.field_options(db, project)
    labels = {(t, o.key): o.label for t, options in fields.items() for o in options}
    kinds = baseline_policy.subtype_options_by_type(db, project.organization_id, project.id)
    return ProjectBaselineOut(
        can_manage=permission_satisfied(held, MANAGE_PROJECT_GOVERNANCE),
        own=None if policy.own is None else baseline_settings_out(policy.own), inherited_from=policy.inherited_from,
        checks=[
            EffectiveBaselineCheckOut(
                key=c.key, name=c.name, available=c.available, stage=c.stage, manual=c.manual,
                manual_approval=c.manual_approval, automated_approval=c.automated_approval, move=c.move,
                sources=list(c.sources),
            )
            for c in policy.checks
        ],
        required_fields=[
            EffectiveBaselineFieldOut(
                artefact_type=f.field.artefact_type, field_key=f.field.field_key,
                field_label=labels.get((f.field.artefact_type, f.field.field_key)), stage=f.stage, manual=f.manual,
                manual_approval=f.manual_approval, automated_approval=f.automated_approval, move=f.move,
                subtype=f.field.subtype, subtype_available=f.field.subtype is None or f.field.subtype in kinds.get(f.field.artefact_type, ()),
                sources=list(f.sources),
            )
            for f in policy.required_fields
        ],
        notify_managers=policy.notify_managers,
        check_options=baseline_check_options_out(baseline_policy.check_options(db, project.organization_id)),
        types=baseline_types_out(baseline_policy.required_field_types(db, project.organization_id)),
        field_options=baseline_fields_out(fields),
        subtype_options=kinds,
    )


@router.get("/baseline-policy", response_model=ProjectBaselineOut, dependencies=[Depends(_baseline_view)])
def get_project_baseline_policy(
    project_id: UUID, current_user: User = Depends(_view), db: Session = Depends(get_db),
) -> ProjectBaselineOut:
    """The checks that run before the project's baselines and the fields it requires, with where each comes from."""
    return _baseline_response(db, project_or_404(db, project_id), current_user)


@router.put("/baseline-policy", response_model=ProjectBaselineOut, dependencies=[Depends(_baseline_view)])
def set_project_baseline_policy(
    project_id: UUID, payload: ProjectBaselineSet, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProjectBaselineOut:
    """Sets the project's own baseline policy: settings (no check for none), or `null` to follow the nearest ancestor."""
    project = project_or_404(db, project_id)
    given: BaselineSettingsIn | None = payload.settings
    baseline_policy.set_project_settings(
        db, project=project, actor_id=current_user.id,
        settings=None if given is None else baseline_policy.BaselineSettings(
            given.applies_to_stage, given.applies_to_manual, tuple(given.checks),
            tuple(baseline_policy.RequiredField(f.artefact_type, f.field_key, f.subtype) for f in given.required_fields),
            given.notify_managers, given.approval_checks, given.applies_to_moves,
        ),
    )
    db.commit()
    return _baseline_response(db, project, current_user)


def _setting_words(db: Session, project: Project, row: ConfigurationRequirement) -> tuple[str, str]:
    """The value a setting requirement asks for and the project's value, in words; empty for a module or a check."""
    entry = registry.get_configuration_settings().get(row.key) if row.kind == "setting" else None
    if entry is None:
        return "", ""
    _, labels = configuration_enforcement.setting_context(db, project.organization_id, entry[1])
    return (
        setting_values.describe(entry[1], row.value, labels),
        setting_values.describe(entry[1], entry[1].read(db, project), labels),
    )


def _configuration_response(db: Session, project: Project, user: User) -> ProjectConfigurationOut:
    """The project's configuration requirements: its own rows, the ancestor it follows, every row in effect and how each
    stands now (for a person who may manage the project's governance, since a failure names records)."""
    held = get_effective_permissions(db, user.id, project_id=project.id)
    can_manage = permission_satisfied(held, MANAGE_PROJECT_GOVERNANCE)
    policy = configuration_policy.project_policy(db, project)
    modules, checks, settings = configuration_options_out(db, project.organization_id)
    results: list[ConfigurationResultOut] = []
    if can_manage:
        for result in configuration_requirements.evaluate(db, project.id):
            row = result.requirement
            required, current = _setting_words(db, project, row)
            results.append(ConfigurationResultOut(
                kind=row.kind, key=row.key, sub_component=row.sub_component, level=row.level, enforcement=row.enforcement,
                name=result.name, required=required, current=current, sources=list(row.sources), state=result.state,
                failures=[
                    ConfigurationFindingOut(
                        message=f.message, artefact_type=f.artefact_type, artefact_id=f.artefact_id, code=f.code,
                    )
                    for f in result.failures
                ],
            ))
    return ProjectConfigurationOut(
        can_manage=can_manage,
        own=None if policy.own is None else [configuration_requirement_out(r) for r in policy.own],
        inherited_from=policy.inherited_from,
        effective=[
            ConfigurationSourcedRowOut(requirement=configuration_requirement_out(i.requirement), source=i.source)
            for i in policy.effective
        ],
        results=results,
        rule_demands=rule_demands_out(
            configuration_policy.project_rule_demands(db, project), [item.requirement for item in policy.effective],
        ),
        modules=modules, checks=checks, settings=settings, types=configuration_types_out(db, project.organization_id, project),
    )


@router.get("/configuration-requirements", response_model=ProjectConfigurationOut, dependencies=[Depends(_baseline_view)])
def get_project_configuration_requirements(
    project_id: UUID, current_user: User = Depends(_view), db: Session = Depends(get_db),
) -> ProjectConfigurationOut:
    """The modules and configuration checks the project is required to have, with where each comes from and how each
    stands now."""
    return _configuration_response(db, project_or_404(db, project_id), current_user)


@router.put("/configuration-requirements", response_model=ProjectConfigurationOut, dependencies=[Depends(_baseline_view)])
def set_project_configuration_requirements(
    project_id: UUID, payload: ConfigurationRequirementsSet, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProjectConfigurationOut:
    """Replaces the project's own configuration requirements; `null` or none follows the nearest ancestor project."""
    project = project_or_404(db, project_id)
    configuration_policy.set_project_rows(
        db, project=project, rows=None if not payload.rows else [configuration_requirement_in(r) for r in payload.rows],
        actor_id=current_user.id,
    )
    configuration_enforcement.sync_project_tree(db, project, actor=current_user)
    db.commit()
    return _configuration_response(db, project, current_user)


@router.post("/configuration-requirements/apply", response_model=ConfigurationApplyOut, dependencies=[Depends(_baseline_view)])
def apply_project_configuration_requirements(
    project_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ConfigurationApplyOut:
    """Applies the requirements that write a value again to this project, including a value the project has changed since
    it was applied. Needs the right to manage the project's settings."""
    project = project_or_404(db, project_id)
    results = configuration_enforcement.reconcile_project(db, project, actor=current_user, reapply="all")
    db.commit()
    return ConfigurationApplyOut(results=[
        ConfigurationApplyResultOut(project_id=r.project_id, key=r.key, outcome=r.outcome, message=r.message) for r in results
    ])


@router.get("/baseline-checks", response_model=BaselinePreviewOut, dependencies=[Depends(_baseline_view)])
def preview_baseline_checks(
    project_id: UUID, kind: Literal["stage", "manual"], stage_id: UUID | None = None, component_id: UUID | None = None,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> BaselinePreviewOut:
    """Runs the enabled checks against what a baseline taken now would hold and lists every failure, writing nothing.

    Args:
        project_id: The project.
        kind: `stage` (needs `stage_id`) or `manual`.
        stage_id: The stage whose baseline is previewed.
        component_id: A component's own baseline of the stage.

    Raises:
        HTTPException: 422 for a stage preview that names no stage of the project.
    """
    project = project_or_404(db, project_id)
    try:
        checks, failures = core_baseline.preview_checks(
            db, project, current_user, kind, stage_id=stage_id, component_id=component_id,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return BaselinePreviewOut(
        kind=kind, checks=[{"key": key, "name": provider.name} for key, provider in checks],
        failures=[
            BaselineFailureOut(
                check_key=f.check_key, check_name=f.check_name, artefact_type=f.artefact_type, artefact_id=f.artefact_id,
                code=f.code, message=f.message,
            )
            for f in failures
        ],
    )
