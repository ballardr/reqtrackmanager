"""
Module: modules.traceability.router

Organisation-scoped API of governance profiles, mounted at `/api/v1/orgs/{organization_id}/modules/traceability`:
create, read, rename and delete a profile, set the projects it reaches, add and remove exemptions from an Enforced
profile, see which projects a profile binds, offers or has been opted out of, and set a profile's lifecycle, approval,
review and baseline policy, the groups it requires (with a preview of what a change does to project access), its
traceability rules (`rules_router`) and matrices (`matrix_router`), the organisation's default way of keeping
governance health (`health_router`) and its cross-project counting setting (`cross_project_router`).

Design decisions:
- A profile's lifecycle, approval, review and baseline policy routes also need their sub-component to be in effect for the organisation.
- Every route needs the module to be on for the organisation (404 otherwise, as for any disabled module) and the
  `manage_org_governance` permission, with no server-administrator bypass: the policy belongs to the customer's process.
- A change that grants or withdraws project access through required groups reconciles the organisation in the same
  transaction; a personal access token may not make one (`services.managed_grants`).
- A change that can widen a required group (the group itself, or a profile's mode, targets or exemptions) and its
  preview run inside `managed_grants.grant_authority`, which refuses it where the organisation asks for the author's
  right to grant the roles. The setting is changed only by a signed-in organisation administrator.
- A profile of another organisation is a 404, never a 403, so its existence is not disclosed.
- Responses assemble targets, exemptions and policy-row counts in bulk, so the list costs a fixed number of statements
  however many profiles exist.

Dependencies: `modules.traceability.profiles` (changes), `profile_resolution` (effects), `grant_authority` (the
setting), `services.rbac` (gates).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import refuse_personal_access_token, used_personal_access_token
from app.models.enums import OrgRole
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.seams import ApproverRole, ConfigurationRequirement, LinkReviewRule
from app.modules.traceability import (
    approval_policy,
    baseline_policy,
    configuration_policy,
    cross_project_router,
    definition_router,
    grant_authority,
    health_router,
    lifecycle_policy,
    link_review_policy,
    matrix_router,
    policy_file_router,
    profile_resolution,
    profiles,
    required_groups,
    review_policy,
    rules_router,
    stage_workflow_policy,
)
from app.modules.traceability._shared import (
    APPROVAL_DEFINITION_KIND,
    APPROVAL_POLICIES,
    BASELINE_DEFINITION_KIND,
    BASELINE_POLICIES,
    CONFIGURATION_DEFINITION_KIND,
    LIFECYCLE_POLICIES,
    LINK_REVIEW_DEFINITION_KIND,
    MANAGE_ORG_GOVERNANCE,
    MANAGE_PROJECT_GOVERNANCE,
    REQUIRED_GROUPS,
    REVIEW_DEFINITION_KIND,
    REVIEW_POLICIES,
    TRACEABILITY_MODULE_KEY,
)
from app.modules.traceability.enums import ProfileMode, ProfileOutcome, ProfileTargetKind, StageWorkflowMode
from app.modules.traceability.models import GovernanceProfile
from app.modules.traceability.profile_access import announce, authority, profile_manager, require_may_write
from app.modules.traceability.profiles import TargetSpec
from app.modules.traceability.reports_definitions import REPORT_ROUTERS
from app.modules.traceability.rule_needs import RuleDemand
from app.modules.traceability.schemas import (
    AccessPreviewIn,
    AccessPreviewOut,
    ApprovalPolicyOut,
    ApprovalRolesSet,
    ApproverGroupOut,
    ApproverGroupRef,
    ApproverRoleIn,
    ApproverRoleOptionOut,
    ApproverRoleOut,
    BaselineCheckOptionOut,
    BaselineFieldOptionOut,
    BaselineFieldsOut,
    BaselineSettingsIn,
    BaselineSettingsOut,
    BaselineTypeOut,
    ConfigurationApplyOut,
    ConfigurationApplyResultOut,
    ConfigurationCheckOut,
    ConfigurationChoiceOut,
    ConfigurationEntryOut,
    ConfigurationModuleOut,
    ConfigurationPartOut,
    ConfigurationRequirementIO,
    ConfigurationRequirementsSet,
    ConfigurationSettingOut,
    ConfigurationTypeOut,
    ExemptionSet,
    GrantAuthorityGroupOut,
    GrantAuthorityOut,
    GrantAuthoritySet,
    LifecycleRequiredSet,
    LifecycleSkipSet,
    LifecycleStateOut,
    LifecycleTypePolicyOut,
    LinkReviewLinkTypeOut,
    LinkReviewRecordTypeOut,
    LinkReviewRuleIO,
    LinkReviewRulesSet,
    ProfileApprovalOut,
    ProfileApprovalTypeOut,
    ProfileBaselineOut,
    ProfileConfigurationOut,
    ProfileContributionOut,
    ProfileCreate,
    ProfileDetailOut,
    ProfileExemptionOut,
    ProfileLifecycleOut,
    ProfileLinkReviewOut,
    ProfileOut,
    ProfileProjectOut,
    ProfileRequiredGroupsOut,
    ProfileReviewOut,
    ProfileReviewTypeOut,
    ProfileStageWorkflowOut,
    ProfileSubtypePolicyOut,
    ProfileTargetIn,
    ProfileTargetOut,
    ProfileTargetsSet,
    ProfileUpdate,
    ProjectAccessChangeOut,
    RequiredFieldIn,
    RequiredGroupIn,
    RequiredGroupOut,
    ReviewSettingsIn,
    ReviewSettingsOut,
    RuleDemandOut,
    StageWorkflowOptionOut,
    StageWorkflowRequirementSet,
)
from app.routers import setup_files as setup_files_routes
from app.schemas.stale_policy import StaleReasonOut, StaleRowIn, StaleRowOut, StaleTypeOut
from app.services import approval_policy as core_approval
from app.services import configuration_enforcement, managed_grants, stale_policy
from app.services.principals import principal_out
from app.services.project_definitions import LIFECYCLE_KIND, STAGE_WORKFLOW_KIND
from app.services.rbac import (
    get_effective_org_roles,
    require_org_module_enabled,
    require_org_role,
    require_org_subcomponent_enabled,
)
from app.services.request_memo import memoized_reads

setup_file_routers = setup_files_routes.routers_for(TRACEABILITY_MODULE_KEY)

router = APIRouter(
    prefix=f"/api/v1/orgs/{{organization_id}}/modules/{TRACEABILITY_MODULE_KEY}", tags=["traceability"],
    dependencies=[Depends(memoized_reads)],
)

router.include_router(health_router.org_routes)
router.include_router(rules_router.org_routes)
router.include_router(matrix_router.org_routes)
router.include_router(cross_project_router.org_routes)
router.include_router(definition_router.org_routes)
router.include_router(policy_file_router.org_routes)
router.include_router(REPORT_ROUTERS.org)
router.include_router(setup_file_routers[0])

_module_on = require_org_module_enabled(TRACEABILITY_MODULE_KEY)
_manage = profile_manager(MANAGE_ORG_GOVERNANCE, MANAGE_PROJECT_GOVERNANCE)
_guards = [Depends(_module_on)]
_lifecycle_guards = [Depends(_module_on), Depends(require_org_subcomponent_enabled(TRACEABILITY_MODULE_KEY, LIFECYCLE_POLICIES))]
_approval_guards = [Depends(_module_on), Depends(require_org_subcomponent_enabled(TRACEABILITY_MODULE_KEY, APPROVAL_POLICIES))]
_review_guards = [Depends(_module_on), Depends(require_org_subcomponent_enabled(TRACEABILITY_MODULE_KEY, REVIEW_POLICIES))]
_baseline_guards = [Depends(_module_on), Depends(require_org_subcomponent_enabled(TRACEABILITY_MODULE_KEY, BASELINE_POLICIES))]
_required_group_guards = [Depends(_module_on), Depends(require_org_subcomponent_enabled(TRACEABILITY_MODULE_KEY, REQUIRED_GROUPS))]


def _org_or_404(db: Session, organization_id: UUID) -> Organization:
    """The organisation, or 404."""
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return org


def _profile_or_404(db: Session, organization_id: UUID, profile_id: UUID) -> GovernanceProfile:
    """The organisation's profile, or 404 (also for a profile of another organisation)."""
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None or profile.organization_id != organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not found.")
    return profile


def _specs(targets: Sequence[ProfileTargetIn]) -> list[TargetSpec]:
    return [TargetSpec(project_id=t.project_id, include_children=t.include_children) for t in targets]


def profile_outs(db: Session, organization_id: UUID, wanted: Sequence[GovernanceProfile] | None = None) -> list[ProfileOut]:
    """The organisation's own profiles (or `wanted`, of either owner) with targets, exemptions and policy-row counts, in
    bulk."""
    rows = (
        profile_resolution.rows_for_profiles(db, organization_id) if wanted is None
        else profile_resolution.rows_for_profile_list(db, wanted)
    )
    chosen = rows.profiles
    project_ids = (
        {t.project_id for ts in rows.targets.values() for t in ts} | {e.project_id for es in rows.exemptions.values() for e in es}
        | {p.project_id for p in chosen if p.project_id is not None}
    )
    labels = profile_resolution.project_labels(db, project_ids)
    names = {project_id: name for project_id, (name, _) in labels.items()}
    contributions = profiles.contribution_counts(db, organization_id, [p.id for p in chosen])
    return [
        ProfileOut(
            id=p.id, owner_project_id=p.project_id, owner_project_name=None if p.project_id is None else names.get(p.project_id),
            name=p.name, description=p.description, mode=ProfileMode(p.mode), target_kind=ProfileTargetKind(p.target_kind),
            targets=sorted(
                (
                    ProfileTargetOut(project_id=t.project_id, project_name=names.get(t.project_id, ""), include_children=t.include_children)
                    for t in rows.targets.get(p.id, ())
                ),
                key=lambda t: (t.project_name.casefold(), str(t.project_id)),
            ),
            exemptions=sorted(
                (
                    ProfileExemptionOut(
                        project_id=e.project_id, project_name=names.get(e.project_id, ""),
                        project_code=labels.get(e.project_id, ("", ""))[1], include_children=e.include_children, reason=e.reason,
                    )
                    for e in rows.exemptions.get(p.id, ())
                ),
                key=lambda e: (e.project_name.casefold(), str(e.project_id)),
            ),
            contributions=[ProfileContributionOut(key=k, name=n, count=c) for k, n, c in contributions.get(p.id, [])],
            created_at=p.created_at, updated_at=p.updated_at,
        )
        for p in chosen
    ]


def profile_detail(db: Session, profile: GovernanceProfile) -> ProfileDetailOut:
    """The profile with its effect on every project of the organisation it reaches."""
    base = profile_outs(db, profile.organization_id, [profile])[0]
    reached = [
        (project, outcome, choice) for project, outcome, choice in profile_resolution.profile_impact(db, profile)
        if outcome is not ProfileOutcome.NOT_TARGETED
    ]
    gaps = profiles.effect_gaps(db, profile.id, [project.id for project, outcome, _ in reached if outcome.applies])
    projects = [
        ProfileProjectOut(
            project_id=project.id, project_name=project.name, project_code=project.code, outcome=outcome, applies=outcome.applies,
            choice=choice,
            module_on=gaps.get(project.id, (True, []))[0], parts_off=gaps.get(project.id, (True, []))[1],
        )
        for project, outcome, choice in reached
    ]
    return ProfileDetailOut(**base.model_dump(), projects=projects)


@router.get("/profiles", response_model=list[ProfileOut], dependencies=_guards)
def list_profiles(organization_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db)) -> list[ProfileOut]:
    """The organisation's governance profiles with their targets, exemptions and policy-row counts."""
    _org_or_404(db, organization_id)
    return profile_outs(db, organization_id)


@router.post("/profiles", response_model=ProfileDetailOut, status_code=status.HTTP_201_CREATED, dependencies=_guards)
def create_profile(
    organization_id: UUID, payload: ProfileCreate, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileDetailOut:
    """Creates a profile."""
    org = _org_or_404(db, organization_id)
    profile = profiles.create_profile(
        db, organization=org, name=payload.name, description=payload.description, mode=payload.mode.value,
        target_kind=payload.target_kind.value, targets=_specs(payload.targets), actor_id=current_user.id,
    )
    db.commit()
    return profile_detail(db, profile)


@router.get("/profiles/{profile_id}", response_model=ProfileDetailOut, dependencies=_guards)
def get_profile(
    organization_id: UUID, profile_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileDetailOut:
    """One profile with its effect on each project it reaches."""
    return profile_detail(db, _profile_or_404(db, organization_id, profile_id))


@router.patch("/profiles/{profile_id}", response_model=ProfileDetailOut, dependencies=_guards)
def update_profile(
    organization_id: UUID, profile_id: UUID, payload: ProfileUpdate,
    current_user: User = Depends(_manage), by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
) -> ProfileDetailOut:
    """Renames a profile or changes its description or mode."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile)
    with (
        approval_policy.loosening_guard(db, organization_id, by_token=by_token),
        authority(db, profile, current_user),
    ):
        profiles.update_profile(
            db, profile=profile, name=payload.name, description=payload.description,
            mode=None if payload.mode is None else payload.mode.value, actor_id=current_user.id,
        )
    managed_grants.sync_organization(db, organization_id, actor=current_user, by_token=by_token)
    announce(db, profile, current_user, "was changed")
    db.commit()
    return profile_detail(db, profile)


@router.delete("/profiles/{profile_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=_guards)
def delete_profile(
    organization_id: UUID, profile_id: UUID, current_user: User = Depends(_manage), by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
) -> None:
    """Deletes a profile with its targets, exemptions, choices and policy rows."""
    profile = _profile_or_404(db, organization_id, profile_id)
    reached = profiles.reached_projects(db, profile)
    with approval_policy.loosening_guard(db, organization_id, by_token=by_token):
        profiles.delete_profile(db, profile=profile, actor_id=current_user.id)
    managed_grants.sync_organization(db, organization_id, actor=current_user, by_token=by_token)
    announce(db, profile, current_user, "was deleted", reached)
    db.commit()


@router.put("/profiles/{profile_id}/targets", response_model=ProfileDetailOut, dependencies=_guards)
def set_profile_targets(
    organization_id: UUID, profile_id: UUID, payload: ProfileTargetsSet,
    current_user: User = Depends(_manage), by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
) -> ProfileDetailOut:
    """Replaces the projects a profile reaches."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile)
    with (
        approval_policy.loosening_guard(db, organization_id, by_token=by_token),
        authority(db, profile, current_user),
    ):
        profiles.set_targets(
            db, profile=profile, target_kind=payload.target_kind.value, targets=_specs(payload.targets),
            actor_id=current_user.id,
        )
    managed_grants.sync_organization(db, organization_id, actor=current_user, by_token=by_token)
    announce(db, profile, current_user, "now reaches different projects")
    db.commit()
    return profile_detail(db, profile)


@router.post("/profiles/{profile_id}/exemptions", response_model=ProfileDetailOut, dependencies=_guards)
def add_profile_exemption(
    organization_id: UUID, profile_id: UUID, payload: ExemptionSet,
    current_user: User = Depends(_manage), by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
) -> ProfileDetailOut:
    """Exempts a project from an Enforced profile."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile)
    with (
        approval_policy.loosening_guard(db, organization_id, by_token=by_token),
        authority(db, profile, current_user),
    ):
        profiles.add_exemption(
            db, profile=profile, project_id=payload.project_id, include_children=payload.include_children,
            reason=payload.reason, actor_id=current_user.id,
        )
    managed_grants.sync_organization(db, organization_id, actor=current_user, by_token=by_token)
    announce(db, profile, current_user, "now exempts a project")
    db.commit()
    return profile_detail(db, profile)


@router.delete("/profiles/{profile_id}/exemptions/{project_id}", response_model=ProfileDetailOut, dependencies=_guards)
def remove_profile_exemption(
    organization_id: UUID, profile_id: UUID, project_id: UUID,
    current_user: User = Depends(_manage), by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
) -> ProfileDetailOut:
    """Removes a project's exemption from a profile."""
    profile = _profile_or_404(db, organization_id, profile_id)
    with (
        approval_policy.loosening_guard(db, organization_id, by_token=by_token),
        authority(db, profile, current_user),
    ):
        profiles.remove_exemption(db, profile=profile, project_id=project_id, actor_id=current_user.id)
    managed_grants.sync_organization(db, organization_id, actor=current_user, by_token=by_token)
    announce(db, profile, current_user, "no longer exempts a project")
    db.commit()
    return profile_detail(db, profile)


def _lifecycle_out(db: Session, profile: GovernanceProfile) -> ProfileLifecycleOut:
    """The profile's lifecycle policy as the API shape."""
    org = _org_or_404(db, profile.organization_id)
    policy = lifecycle_policy.profile_policy(db, org, profile)
    return ProfileLifecycleOut(
        types=[
            LifecycleTypePolicyOut(
                artefact_type=t.artefact_type, label=t.definition.label, module_key=t.module_key,
                states=[LifecycleStateOut(key=k, label=t.definition.labels.get(k, k)) for k in t.definition.optional],
                required=t.required,
            )
            for t in policy.types
        ],
        skip_forbidden=policy.skip_forbidden,
        stale=[
            StaleRowOut(
                artefact_type=r.artefact_type, remind_after_days=r.remind_after_days, abandon_after_days=r.abandon_after_days,
                post_comment=r.post_comment, abandon_reason_id=r.abandon_reason_id,
            )
            for r in policy.stale
        ],
        stale_types=[StaleTypeOut(artefact_type=t, label=label, can_abandon=can) for t, label, can in stale_policy.stale_types()],
        stale_reasons=[StaleReasonOut(id=r.id, name=r.name) for r in stale_policy.offered_reasons(db, org.id)],
    )


@router.get("/profiles/{profile_id}/lifecycle", response_model=ProfileLifecycleOut, dependencies=_lifecycle_guards)
def get_profile_lifecycle(
    organization_id: UUID, profile_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileLifecycleOut:
    """The states a profile requires of each record type and whether it forbids skipping steps."""
    return _lifecycle_out(db, _profile_or_404(db, organization_id, profile_id))


@router.put("/profiles/{profile_id}/lifecycle/skip", response_model=ProfileLifecycleOut, dependencies=_lifecycle_guards)
def set_profile_lifecycle_skip(
    organization_id: UUID, profile_id: UUID, payload: LifecycleSkipSet,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileLifecycleOut:
    """Sets whether a profile forbids skipping steps in the projects it applies to."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile, LIFECYCLE_KIND)
    lifecycle_policy.set_skip_forbidden(db, profile=profile, forbidden=payload.forbidden, actor_id=current_user.id)
    announce(db, profile, current_user, "has a changed lifecycle policy")
    db.commit()
    return _lifecycle_out(db, profile)


@router.put("/profiles/{profile_id}/lifecycle/{artefact_type}", response_model=ProfileLifecycleOut, dependencies=_lifecycle_guards)
def set_profile_lifecycle_required(
    organization_id: UUID, profile_id: UUID, artefact_type: str, payload: LifecycleRequiredSet,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileLifecycleOut:
    """Sets the states a profile requires of one record type (an empty list removes the requirement)."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile, LIFECYCLE_KIND)
    lifecycle_policy.set_required(
        db, profile=profile, artefact_type=artefact_type, required=payload.required, actor_id=current_user.id,
    )
    announce(db, profile, current_user, "has a changed lifecycle policy")
    db.commit()
    return _lifecycle_out(db, profile)


@router.post("/profiles/{profile_id}/lifecycle-stale", response_model=ProfileLifecycleOut, dependencies=_lifecycle_guards)
def set_profile_stale(
    organization_id: UUID, profile_id: UUID, payload: StaleRowIn, current_user: User = Depends(_manage),
    db: Session = Depends(get_db),
) -> ProfileLifecycleOut:
    """Sets the days without activity after which a profile asks for a reminder, and an automatic abandon, of one record type."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile, LIFECYCLE_KIND)
    lifecycle_policy.set_stale(
        db, profile=profile, artefact_type=payload.artefact_type, remind_after_days=payload.remind_after_days,
        abandon_after_days=payload.abandon_after_days, post_comment=payload.post_comment,
        abandon_reason_id=payload.abandon_reason_id, actor_id=current_user.id,
    )
    announce(db, profile, current_user, "has a changed lifecycle policy")
    db.commit()
    return _lifecycle_out(db, profile)


@router.delete(
    "/profiles/{profile_id}/lifecycle-stale/{artefact_type}", response_model=ProfileLifecycleOut, dependencies=_lifecycle_guards,
)
def delete_profile_stale(
    organization_id: UUID, profile_id: UUID, artefact_type: str, current_user: User = Depends(_manage),
    db: Session = Depends(get_db),
) -> ProfileLifecycleOut:
    """Removes the stale thresholds a profile sets for one record type (or `*`)."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile, LIFECYCLE_KIND)
    if lifecycle_policy.delete_stale(db, profile=profile, artefact_type=artefact_type, actor_id=current_user.id):
        announce(db, profile, current_user, "has a changed lifecycle policy")
    db.commit()
    return _lifecycle_out(db, profile)


def _stage_workflow_out(db: Session, profile: GovernanceProfile) -> ProfileStageWorkflowOut:
    """The profile's stage workflow policy as the API shape."""
    policy = stage_workflow_policy.profile_policy(db, profile)
    return ProfileStageWorkflowOut(
        workflow_id=policy.workflow_id, workflow_name=policy.workflow_name,
        mode="restrict" if policy.mode is StageWorkflowMode.RESTRICT else "default",
        options=[StageWorkflowOptionOut(id=o.id, name=o.name) for o in policy.options],
    )


@router.get("/profiles/{profile_id}/stage-workflow", response_model=ProfileStageWorkflowOut, dependencies=_lifecycle_guards)
def get_profile_stage_workflow(
    organization_id: UUID, profile_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileStageWorkflowOut:
    """The organisation stage workflow a profile requires of the projects it applies to, and how it binds them."""
    return _stage_workflow_out(db, _profile_or_404(db, organization_id, profile_id))


@router.put("/profiles/{profile_id}/stage-workflow", response_model=ProfileStageWorkflowOut, dependencies=_lifecycle_guards)
def set_profile_stage_workflow(
    organization_id: UUID, profile_id: UUID, payload: StageWorkflowRequirementSet,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileStageWorkflowOut:
    """Makes a profile require an organisation workflow: new stages of the projects it applies to start in it and the
    project cannot hide it; in `restrict` mode the project may use only the workflows its profiles name."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile, STAGE_WORKFLOW_KIND)
    stage_workflow_policy.set_requirement(
        db, profile=profile, workflow_id=payload.workflow_id, mode=StageWorkflowMode(payload.mode), actor_id=current_user.id,
    )
    announce(db, profile, current_user, "has a changed stage workflow requirement")
    db.commit()
    return _stage_workflow_out(db, profile)


@router.delete("/profiles/{profile_id}/stage-workflow", response_model=ProfileStageWorkflowOut, dependencies=_lifecycle_guards)
def clear_profile_stage_workflow(
    organization_id: UUID, profile_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileStageWorkflowOut:
    """Removes a profile's stage workflow requirement."""
    profile = _profile_or_404(db, organization_id, profile_id)
    stage_workflow_policy.clear_requirement(db, profile=profile, actor_id=current_user.id)
    announce(db, profile, current_user, "no longer requires a stage workflow")
    db.commit()
    return _stage_workflow_out(db, profile)


def _required_groups_out(db: Session, profile: GovernanceProfile) -> ProfileRequiredGroupsOut:
    """The groups a profile requires, with the roles it may name."""
    options = required_groups.role_options(db, profile.organization_id)
    labels: dict[tuple[str, str], str] = {(o.role.kind, o.role.key): o.label for o in options}
    return ProfileRequiredGroupsOut(
        groups=[
            RequiredGroupOut(
                id=item.row.id, org_group_id=item.row.org_group_id, org_group_name=item.org_group_name,
                group_name=item.row.group_name, roles=approver_role_outs(item.roles, labels),
            )
            for item in required_groups.rows_of(db, [profile.id])
        ],
        role_options=[ApproverRoleOptionOut(kind=o.role.kind, key=o.role.key, label=o.label, scope=o.scope) for o in options],
    )


def _spec(group: RequiredGroupIn) -> required_groups.RequiredGroupSpec:
    return required_groups.RequiredGroupSpec(
        org_group_id=group.org_group_id, group_name=group.group_name,
        roles=tuple(ApproverRole(kind=r.kind, key=r.key) for r in group.roles),
    )


@router.get("/profiles/{profile_id}/required-groups", response_model=ProfileRequiredGroupsOut, dependencies=_required_group_guards)
def get_profile_required_groups(
    organization_id: UUID, profile_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileRequiredGroupsOut:
    """The groups a profile requires the projects it applies to to hold, and the roles a required group may be given."""
    return _required_groups_out(db, _profile_or_404(db, organization_id, profile_id))


@router.post(
    "/profiles/{profile_id}/required-groups", response_model=ProfileRequiredGroupsOut, status_code=status.HTTP_201_CREATED,
    dependencies=[*_required_group_guards, Depends(refuse_personal_access_token)],
)
def add_profile_required_group(
    organization_id: UUID, profile_id: UUID, payload: RequiredGroupIn,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileRequiredGroupsOut:
    """Requires a group of every project the profile applies to, and grants it there at once. Needs a signed-in person:
    it grants project access."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile)
    with authority(db, profile, current_user):
        required_groups.add(db, profile=profile, spec=_spec(payload), actor_id=current_user.id)
    managed_grants.sync_organization(db, organization_id, actor=current_user)
    announce(db, profile, current_user, "now requires a group")
    db.commit()
    return _required_groups_out(db, profile)


@router.put(
    "/profiles/{profile_id}/required-groups/{required_group_id}", response_model=ProfileRequiredGroupsOut,
    dependencies=[*_required_group_guards, Depends(refuse_personal_access_token)],
)
def update_profile_required_group(
    organization_id: UUID, profile_id: UUID, required_group_id: UUID, payload: RequiredGroupIn,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileRequiredGroupsOut:
    """Changes a required group's name or roles in every project the profile applies to."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile)
    row = required_groups.get_or_404(db, profile, required_group_id)
    with authority(db, profile, current_user):
        required_groups.update(db, profile=profile, row=row, spec=_spec(payload), actor_id=current_user.id)
    managed_grants.sync_organization(db, organization_id, actor=current_user)
    announce(db, profile, current_user, "has a changed required group")
    db.commit()
    return _required_groups_out(db, profile)


@router.delete(
    "/profiles/{profile_id}/required-groups/{required_group_id}", response_model=ProfileRequiredGroupsOut,
    dependencies=[*_required_group_guards, Depends(refuse_personal_access_token)],
)
def remove_profile_required_group(
    organization_id: UUID, profile_id: UUID, required_group_id: UUID,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileRequiredGroupsOut:
    """Stops requiring a group: the roles it gave are withdrawn and a project group the profile defined stays, without
    them, for the project to manage."""
    profile = _profile_or_404(db, organization_id, profile_id)
    required_groups.remove(db, profile=profile, row=required_groups.get_or_404(db, profile, required_group_id), actor_id=current_user.id)
    managed_grants.sync_organization(db, organization_id, actor=current_user)
    announce(db, profile, current_user, "no longer requires a group")
    db.commit()
    return _required_groups_out(db, profile)


def access_change_outs(changes: Sequence[managed_grants.ProjectAccessChange]) -> list[ProjectAccessChangeOut]:
    """Access changes as the API shape."""
    return [ProjectAccessChangeOut.model_validate(asdict(c)) for c in changes]


def _apply_previewed(db: Session, profile: GovernanceProfile, payload: AccessPreviewIn, actor_id: UUID) -> None:
    """Makes the one change of a preview, through the function the change's own route calls."""
    if payload.required_group is not None:
        spec = _spec(payload.required_group.group)
        if payload.required_group.required_group_id is None:
            required_groups.add(db, profile=profile, spec=spec, actor_id=actor_id)
        else:
            row = required_groups.get_or_404(db, profile, payload.required_group.required_group_id)
            required_groups.update(db, profile=profile, row=row, spec=spec, actor_id=actor_id)
    elif payload.remove_required_group_id is not None:
        row = required_groups.get_or_404(db, profile, payload.remove_required_group_id)
        required_groups.remove(db, profile=profile, row=row, actor_id=actor_id)
    elif payload.mode is not None:
        profiles.update_profile(db, profile=profile, name=None, description=None, mode=payload.mode.value, actor_id=actor_id)
    elif payload.targets is not None:
        profiles.set_targets(
            db, profile=profile, target_kind=payload.targets.target_kind.value, targets=_specs(payload.targets.targets),
            actor_id=actor_id,
        )
    elif payload.exemption is not None:
        profiles.add_exemption(
            db, profile=profile, project_id=payload.exemption.project_id,
            include_children=payload.exemption.include_children, reason=payload.exemption.reason, actor_id=actor_id,
        )
    elif payload.remove_exemption_project_id is not None:
        profiles.remove_exemption(db, profile=profile, project_id=payload.remove_exemption_project_id, actor_id=actor_id)
    else:
        profiles.delete_profile(db, profile=profile, actor_id=actor_id)


@router.post("/profiles/{profile_id}/access-preview", response_model=AccessPreviewOut, dependencies=_guards)
def preview_profile_access(
    organization_id: UUID, profile_id: UUID, payload: AccessPreviewIn,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> AccessPreviewOut:
    """Which projects' access a change to the profile would alter, without making the change. A change the caller may
    not make is refused here as it is when saved."""
    profile = _profile_or_404(db, organization_id, profile_id)

    def change() -> None:
        with authority(db, profile, current_user):
            _apply_previewed(db, profile, payload, current_user.id)

    changes = managed_grants.preview(db, organization_id, change)
    return AccessPreviewOut(projects=access_change_outs(changes))


def _grant_authority_out(db: Session, organization_id: UUID, user: User) -> GrantAuthorityOut:
    """The setting with the required groups in place."""
    options = required_groups.role_options(db, organization_id)
    labels = {(o.role.kind, o.role.key): o.label for o in options}
    owners = {p.id: p for p in profile_resolution.rows_for_profiles(db, organization_id).profiles}
    items = required_groups.rows_of(db, list(owners))
    return GrantAuthorityOut(
        required=grant_authority.is_required(db, organization_id),
        can_change=OrgRole.ORG_ADMIN in get_effective_org_roles(db, user.id, organization_id),
        groups=[
            GrantAuthorityGroupOut(
                required_group_id=item.row.id, profile_id=item.row.profile_id,
                profile_name=owners[item.row.profile_id].name, mode=ProfileMode(owners[item.row.profile_id].mode),
                group_name=item.org_group_name or item.row.group_name or "", defined=item.row.group_name is not None,
                roles=[labels.get((r.kind, r.key), r.key) for r in item.roles],
            )
            for item in items
        ],
    )


@router.get("/required-group-authority", response_model=GrantAuthorityOut, dependencies=_required_group_guards)
def get_required_groupauthority(
    organization_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> GrantAuthorityOut:
    """Whether widening a required group needs the right to grant its roles, with the required groups in place."""
    _org_or_404(db, organization_id)
    return _grant_authority_out(db, organization_id, current_user)


@router.put(
    "/required-group-authority", response_model=GrantAuthorityOut,
    dependencies=[*_required_group_guards, Depends(refuse_personal_access_token)],
)
def set_required_groupauthority(
    organization_id: UUID, payload: GrantAuthoritySet,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)), db: Session = Depends(get_db),
) -> GrantAuthorityOut:
    """Switches the check on or off. Needs a signed-in organisation administrator. Switching it on withdraws nothing
    already granted."""
    _org_or_404(db, organization_id)
    grant_authority.set_required(db, organization_id=organization_id, required=payload.required, actor_id=current_user.id)
    db.commit()
    return _grant_authority_out(db, organization_id, current_user)


def approver_role_outs(roles: Sequence[ApproverRole], labels: dict[tuple[str, str], str]) -> list[ApproverRoleOut]:
    """The roles with their display names (the key for a role that is no longer offered)."""
    return [ApproverRoleOut(kind=r.kind, key=r.key, label=labels.get((r.kind, r.key), r.key)) for r in roles]


def role_option_outs(db: Session, organization_id: UUID) -> tuple[list[ApproverRoleOptionOut], dict[tuple[str, str], str]]:
    """The roles a policy of the organisation may name, and their labels by `(kind, key)`."""
    options = core_approval.role_options(db, organization_id)
    outs = [ApproverRoleOptionOut(kind=o.role.kind, key=o.role.key, label=o.label, scope=o.scope) for o in options]
    return outs, {(o.role.kind, o.role.key): o.label for o in options}


def group_option_outs(options: Sequence[approval_policy.GroupOption]) -> list[ApproverGroupOut]:
    """The groups a policy may name, as the API shape."""
    return [
        ApproverGroupOut(kind=o.ref.kind, id=o.ref.id, name=o.name, member_count=o.member_count) for o in options
    ]


def policy_spec(roles: Sequence[ApproverRoleIn], groups: Sequence[ApproverGroupRef], *, only: bool, covers: bool) -> approval_policy.PolicySpec:
    """The request's approvers as the policy to store."""
    return approval_policy.PolicySpec(
        roles=tuple(ApproverRole(kind=r.kind, key=r.key) for r in roles),
        groups=tuple(approval_policy.GroupRef(g.kind, g.id) for g in groups),
        only=only, change_requests=covers,
    )


def approval_policy_out(
    spec: approval_policy.PolicySpec, labels: dict[tuple[str, str], str], options: Sequence[ApproverGroupOut],
) -> ApprovalPolicyOut:
    """One owner's policy as the API shape, its groups named from the owner's group options."""
    by_ref = {(o.kind, o.id): o for o in options}
    groups = [
        by_ref.get((g.kind, g.id)) or ApproverGroupOut(kind=g.kind, id=g.id, name=str(g.id)) for g in spec.groups
    ]
    return ApprovalPolicyOut(
        roles=approver_role_outs(spec.roles, labels), groups=sorted(groups, key=lambda g: g.name.casefold()),
        only_these_may_approve=spec.only, covers_change_requests=spec.change_requests,
    )


def _approval_out(db: Session, profile: GovernanceProfile) -> ProfileApprovalOut:
    """The profile's approval policy as the API shape."""
    options, labels = role_option_outs(db, profile.organization_id)
    groups = group_option_outs(approval_policy.group_options(db, profile.organization_id, profile_id=profile.id))
    return ProfileApprovalOut(
        types=[
            ProfileApprovalTypeOut(
                artefact_type=entry.gate.artefact_type, label=entry.gate.label, module_key=entry.gate.module_key,
                policy=None if entry.policy is None else approval_policy_out(entry.policy, labels, groups),
                subtypes=[
                    ProfileSubtypePolicyOut(subtype=name, policy=approval_policy_out(spec, labels, groups))
                    for name, spec in entry.subtypes
                ],
                subtype_options=list(entry.subtype_options),
            )
            for entry in approval_policy.profile_policy(db, profile)
        ],
        role_options=options,
        group_options=groups,
    )


@router.get("/profiles/{profile_id}/approval", response_model=ProfileApprovalOut, dependencies=_approval_guards)
def get_profile_approval(
    organization_id: UUID, profile_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileApprovalOut:
    """The approvers a profile sets for each record type, with the roles and groups a policy may name."""
    return _approval_out(db, _profile_or_404(db, organization_id, profile_id))


@router.put("/profiles/{profile_id}/approval/{artefact_type}", response_model=ProfileApprovalOut, dependencies=_approval_guards)
def set_profile_approval(
    organization_id: UUID, profile_id: UUID, artefact_type: str, payload: ApprovalRolesSet,
    current_user: User = Depends(_manage), by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
) -> ProfileApprovalOut:
    """Sets the approvers a profile gives one record type, or one kind of record of it (`subtype`): beside the usual
    approvers, or only these. Naming nobody without a restriction removes the profile's policy for it. A personal access
    token cannot loosen a restriction."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile, APPROVAL_DEFINITION_KIND)
    with approval_policy.loosening_guard(db, organization_id, by_token=by_token):
        approval_policy.set_profile_policy(
            db, profile=profile, artefact_type=artefact_type,
            spec=policy_spec(
                payload.roles, payload.groups, only=payload.only_these_may_approve, covers=payload.covers_change_requests,
            ),
            actor_id=current_user.id, subtype=payload.subtype,
        )
    announce(db, profile, current_user, "has a changed approval policy")
    db.commit()
    return _approval_out(db, profile)


def review_settings_out(db: Session, settings: review_policy.ReviewSettings) -> ReviewSettingsOut:
    """Review settings with the default owner resolved for display."""
    owner = settings.default_owner
    return ReviewSettingsOut(
        interval_days=settings.interval_days, lead_days=settings.lead_days,
        default_owner=None if owner is None else principal_out(db, owner.type.value, owner.id),
    )


def _review_out(db: Session, profile: GovernanceProfile) -> ProfileReviewOut:
    """The profile's review policy as the API shape."""
    return ProfileReviewOut(
        types=[
            ProfileReviewTypeOut(
                artefact_type=t.artefact_type, label=t.label, module_key=t.module_key,
                settings=review_settings_out(db, settings),
            )
            for t, settings in review_policy.profile_policy(db, profile)
        ],
    )


@router.get("/profiles/{profile_id}/review", response_model=ProfileReviewOut, dependencies=_review_guards)
def get_profile_review(
    organization_id: UUID, profile_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileReviewOut:
    """The review interval, reminder lead and default owner a profile gives each record type with a review schedule."""
    return _review_out(db, _profile_or_404(db, organization_id, profile_id))


@router.put("/profiles/{profile_id}/review/{artefact_type}", response_model=ProfileReviewOut, dependencies=_review_guards)
def set_profile_review(
    organization_id: UUID, profile_id: UUID, artefact_type: str, payload: ReviewSettingsIn,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileReviewOut:
    """Sets the review settings a profile gives one record type (settings with nothing set remove them)."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile, REVIEW_DEFINITION_KIND)
    review_policy.set_profile_settings(
        db, profile=profile, artefact_type=artefact_type,
        settings=review_policy.ReviewSettings(payload.interval_days, payload.lead_days, payload.default_owner),
        actor_id=current_user.id,
    )
    announce(db, profile, current_user, "has a changed review policy")
    db.commit()
    return _review_out(db, profile)


def link_review_rule_out(rule: LinkReviewRule) -> LinkReviewRuleIO:
    """A link review row as the API shape."""
    return LinkReviewRuleIO(
        artefact_type=rule.artefact_type, link_type_id=rule.link_type_id, review_required=rule.review_required,
        not_valid=rule.not_valid, notify=rule.notify,
    )


def link_review_options_out(db: Session, organization_id: UUID) -> tuple[list[LinkReviewRecordTypeOut], list[LinkReviewLinkTypeOut]]:
    """The record types and link types a link review row may name, as the API shape."""
    types, link_types = link_review_policy.options(db, organization_id)
    return (
        [LinkReviewRecordTypeOut(artefact_type=t, label=label) for t, label in types],
        [LinkReviewLinkTypeOut(id=lt.id, forward_name=lt.forward_name, reverse_name=lt.reverse_name) for lt in link_types],
    )


def link_review_rule_in(rule: LinkReviewRuleIO) -> LinkReviewRule:
    """A link review row from the API shape."""
    return LinkReviewRule(rule.artefact_type, rule.link_type_id, rule.review_required, rule.not_valid, rule.notify)


def _link_review_out(db: Session, profile: GovernanceProfile) -> ProfileLinkReviewOut:
    """The profile's link review policy as the API shape."""
    record_types, link_types = link_review_options_out(db, profile.organization_id)
    return ProfileLinkReviewOut(
        rules=[link_review_rule_out(r) for r in link_review_policy.profile_rules(db, profile)],
        record_types=record_types, link_types=link_types,
    )


@router.get("/profiles/{profile_id}/link-review", response_model=ProfileLinkReviewOut, dependencies=_review_guards)
def get_profile_link_review(
    organization_id: UUID, profile_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileLinkReviewOut:
    """What the profile does with a link whose other record left force, per record type and link type."""
    return _link_review_out(db, _profile_or_404(db, organization_id, profile_id))


@router.put("/profiles/{profile_id}/link-review", response_model=ProfileLinkReviewOut, dependencies=_review_guards)
def set_profile_link_review(
    organization_id: UUID, profile_id: UUID, payload: LinkReviewRulesSet,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileLinkReviewOut:
    """Replaces the link review rows of a profile (none removes its policy)."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile, LINK_REVIEW_DEFINITION_KIND)
    link_review_policy.set_profile_rules(
        db, profile=profile, rules=[link_review_rule_in(r) for r in payload.rules or []], actor_id=current_user.id,
    )
    announce(db, profile, current_user, "has a changed link review policy")
    db.commit()
    return _link_review_out(db, profile)


def baseline_settings_out(settings: baseline_policy.BaselineSettings) -> BaselineSettingsOut:
    """Baseline settings as the API shape."""
    return BaselineSettingsOut(
        applies_to_stage=settings.applies_to_stage, applies_to_manual=settings.applies_to_manual,
        approval_checks=settings.approval_checks, applies_to_moves=settings.applies_to_moves,
        notify_managers=settings.notify_managers, checks=list(settings.checks),
        required_fields=[
            RequiredFieldIn(artefact_type=f.artefact_type, field_key=f.field_key, subtype=f.subtype) for f in settings.required_fields
        ],
    )


def baseline_check_options_out(options: Sequence[baseline_policy.CheckOption]) -> list[BaselineCheckOptionOut]:
    """The checks an organisation can enable as the API shape."""
    return [
        BaselineCheckOptionOut(key=o.key, name=o.name, module_key=o.module_key, artefact_types=list(o.artefact_types))
        for o in options
    ]


def baseline_types_out(types: Sequence[baseline_policy.BaselineType]) -> list[BaselineTypeOut]:
    """The record types a baseline can hold as the API shape."""
    return [BaselineTypeOut(artefact_type=t.artefact_type, label=t.label, module_key=t.module_key) for t in types]


def baseline_fields_out(options: dict[str, list[baseline_policy.FieldOption]]) -> dict[str, list[BaselineFieldOptionOut]]:
    """The requirable fields of each type as the API shape."""
    return {t: [BaselineFieldOptionOut(key=o.key, label=o.label) for o in fields] for t, fields in options.items()}


def _baseline_out(db: Session, profile: GovernanceProfile) -> ProfileBaselineOut:
    """The profile's baseline policy as the API shape."""
    return ProfileBaselineOut(
        settings=baseline_settings_out(baseline_policy.profile_policy(db, profile)),
        check_options=baseline_check_options_out(baseline_policy.check_options(db, profile.organization_id)),
        types=baseline_types_out(baseline_policy.required_field_types(db, profile.organization_id)),
        subtype_options=baseline_policy.subtype_options_by_type(db, profile.organization_id),
    )


def configuration_requirement_out(row: ConfigurationRequirement) -> ConfigurationRequirementIO:
    """A configuration requirement as the API shape."""
    return ConfigurationRequirementIO(
        kind=row.kind, key=row.key, sub_component=row.sub_component, level=row.level, enforcement=row.enforcement, value=row.value,
    )


def configuration_requirement_in(row: ConfigurationRequirementIO) -> ConfigurationRequirement:
    """A configuration requirement from the API shape."""
    return ConfigurationRequirement(
        row.kind, row.key, row.level, row.sub_component, (), row.value if row.kind == "setting" else None, row.enforcement,
    )


def configuration_options_out(
    db: Session, organization_id: UUID,
) -> tuple[list[ConfigurationModuleOut], list[ConfigurationCheckOut], list[ConfigurationSettingOut]]:
    """The modules, checks and settings a configuration requirement may name, as the API shape."""
    modules, checks, settings = configuration_policy.options(db, organization_id)
    return (
        [
            ConfigurationModuleOut(key=m.key, name=m.name, parts=[ConfigurationPartOut(key=k, name=n) for k, n in m.parts])
            for m in modules
        ],
        [ConfigurationCheckOut(key=c.key, name=c.name, description=c.description, module_name=c.module_name) for c in checks],
        [
            ConfigurationSettingOut(
                key=o.key, name=o.name, description=o.description, module_name=o.module_name, value_type=o.value_type,
                ordered=o.ordered, choices=[ConfigurationChoiceOut(value=v, label=label) for v, label in o.choices],
                entries=[
                    ConfigurationEntryOut(key=k, label=label, choices=[ConfigurationChoiceOut(value=v, label=n) for v, n in choices])
                    for k, label, choices in o.entries
                ],
                check_only_reason=o.check_only_reason,
            )
            for o in settings
        ],
    )


def configuration_types_out(db: Session, organization_id: UUID, project: Project | None = None) -> list[ConfigurationTypeOut]:
    """The record types whose sub-types a configuration requirement may name, as the API shape."""
    return [
        ConfigurationTypeOut(key=o.key, name=o.name, names=list(o.names))
        for o in configuration_policy.type_options(db, organization_id, project)
    ]


def rule_demands_out(demands: Sequence[RuleDemand], rows: Sequence[ConfigurationRequirement]) -> list[RuleDemandOut]:
    """What traceability rules ask for as the API shape, marking what one of `rows` already names."""
    named = {configuration_policy.requirement_key(row) for row in rows}
    return [
        RuleDemandOut(
            requirement=configuration_requirement_out(d.requirement), name=d.name, level=d.level, rules=d.rules, available=d.available,
            covered=configuration_policy.requirement_key(d.requirement) in named,
        )
        for d in demands
    ]


def _configuration_out(db: Session, profile: GovernanceProfile) -> ProfileConfigurationOut:
    """The profile's configuration requirements as the API shape."""
    modules, checks, settings = configuration_options_out(db, profile.organization_id)
    rows = configuration_policy.profile_rows(db, profile)
    return ProfileConfigurationOut(
        rows=[configuration_requirement_out(r) for r in rows],
        rule_demands=rule_demands_out(configuration_policy.profile_rule_demands(db, profile), rows),
        modules=modules, checks=checks, settings=settings, types=configuration_types_out(db, profile.organization_id),
    )


@router.get("/profiles/{profile_id}/configuration", response_model=ProfileConfigurationOut, dependencies=_baseline_guards)
def get_profile_configuration(
    organization_id: UUID, profile_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileConfigurationOut:
    """The modules and configuration checks the profile requires of the projects it applies to."""
    return _configuration_out(db, _profile_or_404(db, organization_id, profile_id))


@router.put("/profiles/{profile_id}/configuration", response_model=ProfileConfigurationOut, dependencies=_baseline_guards)
def set_profile_configuration(
    organization_id: UUID, profile_id: UUID, payload: ConfigurationRequirementsSet,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileConfigurationOut:
    """Replaces the configuration requirements of a profile (none removes its policy)."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile, CONFIGURATION_DEFINITION_KIND)
    configuration_policy.set_profile_rows(
        db, profile=profile, rows=[configuration_requirement_in(r) for r in payload.rows or []], actor_id=current_user.id,
    )
    announce(db, profile, current_user, "has changed configuration requirements")
    configuration_enforcement.sync_organization(db, organization_id, actor=current_user)
    db.commit()
    return _configuration_out(db, profile)


@router.post("/profiles/{profile_id}/configuration/apply", response_model=ConfigurationApplyOut, dependencies=_baseline_guards)
def apply_profile_configuration(
    organization_id: UUID, profile_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ConfigurationApplyOut:
    """Applies the profile's `apply` and `lock` requirements again to every project it reaches, writing a value the
    projects have changed since it was applied. A project the caller may not manage the settings of is skipped."""
    profile = _profile_or_404(db, organization_id, profile_id)
    results = configuration_enforcement.reconcile_organization(
        db, organization_id, actor=current_user, reapply=frozenset({profile.name}),
    )
    db.commit()
    return ConfigurationApplyOut(results=[
        ConfigurationApplyResultOut(project_id=r.project_id, key=r.key, outcome=r.outcome, message=r.message) for r in results
    ])


@router.get("/profiles/{profile_id}/baseline", response_model=ProfileBaselineOut, dependencies=_baseline_guards)
def get_profile_baseline(
    organization_id: UUID, profile_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileBaselineOut:
    """The checks a profile enables before baselines, the baseline kinds they run before and the fields it requires."""
    return _baseline_out(db, _profile_or_404(db, organization_id, profile_id))


@router.put("/profiles/{profile_id}/baseline", response_model=ProfileBaselineOut, dependencies=_baseline_guards)
def set_profile_baseline(
    organization_id: UUID, profile_id: UUID, payload: BaselineSettingsIn,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> ProfileBaselineOut:
    """Sets a profile's baseline policy (one that enables no check and requires no field removes it)."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile, BASELINE_DEFINITION_KIND)
    baseline_policy.set_profile_settings(
        db, profile=profile, actor_id=current_user.id,
        settings=baseline_policy.BaselineSettings(
            payload.applies_to_stage, payload.applies_to_manual, tuple(payload.checks),
            tuple(baseline_policy.RequiredField(f.artefact_type, f.field_key, f.subtype) for f in payload.required_fields),
            payload.notify_managers, payload.approval_checks, payload.applies_to_moves,
        ),
    )
    announce(db, profile, current_user, "has a changed baseline policy")
    db.commit()
    return _baseline_out(db, profile)


@router.get("/profiles/{profile_id}/baseline/fields", response_model=BaselineFieldsOut, dependencies=_baseline_guards)
def get_profile_baseline_fields(
    organization_id: UUID, profile_id: UUID, project_id: UUID, current_user: User = Depends(_manage),
    db: Session = Depends(get_db),
) -> BaselineFieldsOut:
    """The fields each baseline type offers in one of the organisation's projects, for choosing a profile's required fields
    (a profile's fields are not checked against any project, since custom fields differ between projects)."""
    _profile_or_404(db, organization_id, profile_id)
    project = db.get(Project, project_id)
    if project is None or project.organization_id != organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return BaselineFieldsOut(types=baseline_fields_out(baseline_policy.field_options(db, project)))
