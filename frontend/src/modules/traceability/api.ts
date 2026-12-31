/**
 * Module: modules/traceability/api
 *
 * Thin wrappers over `api` (frontend/src/api/client.ts) for the Governance endpoints of
 * `backend/app/modules/traceability/{router,project_router,health_router}.py`: the organisation's governance profiles with
 * their lifecycle, approval, review and baseline policy, a project's view and choices of those profiles and its own policy,
 * and governance health with its settings. `organizationId` / `projectId` match the endpoint's scope.
 */
import { api } from "../../api/client";
import type { StaleRowInput } from "../../api/stalePolicy";
import type {
  ConfigurationApply,
  ConfigurationRequirement,
  ProfileConfiguration,
  ProjectConfiguration,
  AccessPreview,
  ApprovalPolicyValues,
  BaselineFields,
  BaselineKind,
  BaselinePreview,
  BaselineSettings,
  ExemptionValues,
  GovernanceOverview,
  Health,
  CrossProjectCounting,
  CrossProjectSettings,
  GrantAuthority,
  HealthDefault,
  HealthMode,
  HealthSettings,
  HealthSettingsValues,
  OwnProfiles,
  PolicyFile,
  PolicyImportChoices,
  PolicyPlan,
  Profile,
  ProfileApproval,
  ProfileBaseline,
  ProfileChange,
  ProfileCreateValues,
  ProfileDetail,
  ProfileLifecycle,
  ProfileRequiredGroups,
  LinkReviewRule,
  ProfileLinkReview,
  ProfileReview,
  ProfileStageWorkflow,
  ProfileTarget,
  ProfileTargetKind,
  ProfileUpdateValues,
  ProjectProfileView,
  ProjectApproval,
  ProjectBaseline,
  ProjectProfiles,
  ProjectLinkReview,
  ProjectReview,
  RequiredGroupValues,
  ReviewSettingsValues,
  SetupFile,
  SetupImportChoices,
  SetupPlan,
  SetupSection,
  StageWorkflowMode,
} from "./types";

const orgBase = (organizationId: string) => `/api/v1/orgs/${organizationId}/modules/traceability`;
const projectBase = (projectId: string) => `/api/v1/projects/${projectId}/modules/traceability`;
const profileUrl = (organizationId: string, profileId: string) => `${orgBase(organizationId)}/profiles/${profileId}`;

/** The organisation's governance profiles and each profile's policy. */
export const profileApi = {
  list: (organizationId: string) => api.get<Profile[]>(`${orgBase(organizationId)}/profiles`),
  get: (organizationId: string, profileId: string) => api.get<ProfileDetail>(profileUrl(organizationId, profileId)),
  create: (organizationId: string, values: ProfileCreateValues) =>
    api.post<ProfileDetail>(`${orgBase(organizationId)}/profiles`, values),
  update: (organizationId: string, profileId: string, values: ProfileUpdateValues) =>
    api.patch<ProfileDetail>(profileUrl(organizationId, profileId), values),
  remove: (organizationId: string, profileId: string) => api.delete<void>(profileUrl(organizationId, profileId)),
  setTargets: (organizationId: string, profileId: string, targetKind: ProfileTargetKind, targets: ProfileTarget[]) =>
    api.put<ProfileDetail>(`${profileUrl(organizationId, profileId)}/targets`, { target_kind: targetKind, targets }),
  addExemption: (organizationId: string, profileId: string, values: ExemptionValues) =>
    api.post<ProfileDetail>(`${profileUrl(organizationId, profileId)}/exemptions`, values),
  removeExemption: (organizationId: string, profileId: string, projectId: string) =>
    api.delete<ProfileDetail>(`${profileUrl(organizationId, profileId)}/exemptions/${projectId}`),
  /** Which projects' access a change would alter, without making it. */
  previewAccess: (organizationId: string, profileId: string, change: ProfileChange) =>
    api.post<AccessPreview>(`${profileUrl(organizationId, profileId)}/access-preview`, change),

  requiredGroups: (organizationId: string, profileId: string) =>
    api.get<ProfileRequiredGroups>(`${profileUrl(organizationId, profileId)}/required-groups`),
  addRequiredGroup: (organizationId: string, profileId: string, values: RequiredGroupValues) =>
    api.post<ProfileRequiredGroups>(`${profileUrl(organizationId, profileId)}/required-groups`, values),
  updateRequiredGroup: (organizationId: string, profileId: string, id: string, values: RequiredGroupValues) =>
    api.put<ProfileRequiredGroups>(`${profileUrl(organizationId, profileId)}/required-groups/${id}`, values),
  removeRequiredGroup: (organizationId: string, profileId: string, id: string) =>
    api.delete<ProfileRequiredGroups>(`${profileUrl(organizationId, profileId)}/required-groups/${id}`),

  lifecycle: (organizationId: string, profileId: string) =>
    api.get<ProfileLifecycle>(`${profileUrl(organizationId, profileId)}/lifecycle`),
  setLifecycleRequired: (organizationId: string, profileId: string, artefactType: string, required: string[]) =>
    api.put<ProfileLifecycle>(`${profileUrl(organizationId, profileId)}/lifecycle/${artefactType}`, { required }),
  setStale: (organizationId: string, profileId: string, row: StaleRowInput) =>
    api.post<ProfileLifecycle>(`${profileUrl(organizationId, profileId)}/lifecycle-stale`, row),
  removeStale: (organizationId: string, profileId: string, artefactType: string) =>
    api.delete<ProfileLifecycle>(`${profileUrl(organizationId, profileId)}/lifecycle-stale/${encodeURIComponent(artefactType)}`),
  setLifecycleSkip: (organizationId: string, profileId: string, forbidden: boolean) =>
    api.put<ProfileLifecycle>(`${profileUrl(organizationId, profileId)}/lifecycle/skip`, { forbidden }),
  stageWorkflow: (organizationId: string, profileId: string) =>
    api.get<ProfileStageWorkflow>(`${profileUrl(organizationId, profileId)}/stage-workflow`),
  setStageWorkflow: (organizationId: string, profileId: string, workflowId: string, mode: StageWorkflowMode) =>
    api.put<ProfileStageWorkflow>(`${profileUrl(organizationId, profileId)}/stage-workflow`, { workflow_id: workflowId, mode }),
  clearStageWorkflow: (organizationId: string, profileId: string) =>
    api.delete<ProfileStageWorkflow>(`${profileUrl(organizationId, profileId)}/stage-workflow`),

  approval: (organizationId: string, profileId: string) =>
    api.get<ProfileApproval>(`${profileUrl(organizationId, profileId)}/approval`),
  /** `subtype` limits the policy to one type of the record type (a workflow type, say); `null` is every record of it. */
  setApprovalPolicy: (
    organizationId: string, profileId: string, artefactType: string, policy: ApprovalPolicyValues, subtype: string | null = null,
  ) => api.put<ProfileApproval>(`${profileUrl(organizationId, profileId)}/approval/${artefactType}`, { ...policy, ...(subtype === null ? {} : { subtype }) }),

  review: (organizationId: string, profileId: string) =>
    api.get<ProfileReview>(`${profileUrl(organizationId, profileId)}/review`),
  setReview: (organizationId: string, profileId: string, artefactType: string, settings: ReviewSettingsValues) =>
    api.put<ProfileReview>(`${profileUrl(organizationId, profileId)}/review/${artefactType}`, settings),

  linkReview: (organizationId: string, profileId: string) =>
    api.get<ProfileLinkReview>(`${profileUrl(organizationId, profileId)}/link-review`),
  /** Replaces the profile's link review rows. */
  setLinkReview: (organizationId: string, profileId: string, rules: LinkReviewRule[]) =>
    api.put<ProfileLinkReview>(`${profileUrl(organizationId, profileId)}/link-review`, { rules }),

  configuration: (organizationId: string, profileId: string) =>
    api.get<ProfileConfiguration>(`${profileUrl(organizationId, profileId)}/configuration`),
  /** Replaces the profile's configuration requirements. */
  setConfiguration: (organizationId: string, profileId: string, rows: ConfigurationRequirement[]) =>
    api.put<ProfileConfiguration>(`${profileUrl(organizationId, profileId)}/configuration`, { rows }),
  /** Applies the profile's Apply once and Apply and lock requirements again to every project it reaches. */
  applyConfiguration: (organizationId: string, profileId: string) =>
    api.post<ConfigurationApply>(`${profileUrl(organizationId, profileId)}/configuration/apply`),

  baseline: (organizationId: string, profileId: string) =>
    api.get<ProfileBaseline>(`${profileUrl(organizationId, profileId)}/baseline`),
  setBaseline: (organizationId: string, profileId: string, settings: BaselineSettings) =>
    api.put<ProfileBaseline>(`${profileUrl(organizationId, profileId)}/baseline`, settings),
  baselineFields: (organizationId: string, profileId: string, projectId: string) =>
    api.get<BaselineFields>(`${profileUrl(organizationId, profileId)}/baseline/fields?project_id=${projectId}`),
};

/** The profiles a project owns: listed and created through the project, managed through `profileApi`. */
export const ownProfileApi = {
  list: (projectId: string) => api.get<OwnProfiles>(`${projectBase(projectId)}/own-profiles`),
  create: (projectId: string, values: ProfileCreateValues) =>
    api.post<ProfileDetail>(`${projectBase(projectId)}/own-profiles`, values),
};

/** The organisation's choice of which links into parent and child projects status screens count. */
export const crossProjectApi = {
  get: (organizationId: string) => api.get<CrossProjectSettings>(`${orgBase(organizationId)}/cross-project-settings`),
  set: (organizationId: string, counting: CrossProjectCounting) =>
    api.put<CrossProjectSettings>(`${orgBase(organizationId)}/cross-project-settings`, { counting }),
};

/** Whether widening a required group needs the right to grant its roles. */
export const grantAuthorityApi = {
  get: (organizationId: string) => api.get<GrantAuthority>(`${orgBase(organizationId)}/required-group-authority`),
  set: (organizationId: string, required: boolean) =>
    api.put<GrantAuthority>(`${orgBase(organizationId)}/required-group-authority`, { required }),
};

/** The organisation's default way of keeping governance health. */
export const healthDefaultApi = {
  get: (organizationId: string) => api.get<HealthDefault>(`${orgBase(organizationId)}/health-defaults`),
  set: (organizationId: string, mode: HealthMode, intervalHours: number) =>
    api.put<HealthDefault>(`${orgBase(organizationId)}/health-defaults`, { mode, interval_hours: intervalHours }),
};

/** A project's profiles, choices, policy and governance health. */
export const projectGovernanceApi = {
  profiles: (projectId: string) => api.get<ProjectProfiles>(`${projectBase(projectId)}/profiles`),
  /** Every governance setting of the project with its source, lock and the people who can change it. */
  overview: (projectId: string) => api.get<GovernanceOverview>(`${projectBase(projectId)}/governance-overview`),
  /** A profile that reaches the project, read as it applies there. */
  profileInProject: (projectId: string, profileId: string) =>
    api.get<ProjectProfileView>(`${projectBase(projectId)}/profiles/${profileId}/in-project`),
  /** Opts out of a Default profile (`false`), in to an Opt-in profile (`true`) or clears the choice (`null`). */
  setChoice: (projectId: string, profileId: string, optedIn: boolean | null) =>
    api.put<ProjectProfiles>(`${projectBase(projectId)}/profiles/${profileId}/choice`, { opted_in: optedIn }),
  /** What a choice would do to the project's access, without making it. */
  previewChoice: (projectId: string, profileId: string, optedIn: boolean | null) =>
    api.post<AccessPreview>(`${projectBase(projectId)}/profiles/${profileId}/access-preview`, { opted_in: optedIn }),

  approval: (projectId: string) => api.get<ProjectApproval>(`${projectBase(projectId)}/approval-policies`),
  /** Sets the project's own approvers of a type; `null` follows the nearest ancestor project. */
  /** `subtype` limits the policy to one type of the record type; `null` for `policy` follows the inherited value. */
  setApprovalPolicy: (projectId: string, artefactType: string, policy: ApprovalPolicyValues | null, subtype: string | null = null) =>
    api.put<ProjectApproval>(`${projectBase(projectId)}/approval-policies/${artefactType}`, { ...(policy ?? { roles: null }), ...(subtype === null ? {} : { subtype }) }),

  review: (projectId: string) => api.get<ProjectReview>(`${projectBase(projectId)}/review-policies`),
  /** Sets the project's own review settings for a type; `null` follows the nearest ancestor project. */
  setReview: (projectId: string, artefactType: string, settings: ReviewSettingsValues | null) =>
    api.put<ProjectReview>(`${projectBase(projectId)}/review-policies/${artefactType}`, { settings }),

  linkReview: (projectId: string) => api.get<ProjectLinkReview>(`${projectBase(projectId)}/link-review-policies`),
  /** Replaces the project's own link review rows; `null` follows the nearest ancestor project. */
  setLinkReview: (projectId: string, rules: LinkReviewRule[] | null) =>
    api.put<ProjectLinkReview>(`${projectBase(projectId)}/link-review-policies`, { rules }),

  configuration: (projectId: string) => api.get<ProjectConfiguration>(`${projectBase(projectId)}/configuration-requirements`),
  /** Replaces the project's own configuration requirements; `null` follows the nearest ancestor project. */
  setConfiguration: (projectId: string, rows: ConfigurationRequirement[] | null) =>
    api.put<ProjectConfiguration>(`${projectBase(projectId)}/configuration-requirements`, { rows }),
  /** Applies the project's Apply once and Apply and lock requirements again, including a value the project has changed. */
  applyConfiguration: (projectId: string) =>
    api.post<ConfigurationApply>(`${projectBase(projectId)}/configuration-requirements/apply`),

  baseline: (projectId: string) => api.get<ProjectBaseline>(`${projectBase(projectId)}/baseline-policy`),
  /** Sets the project's own baseline policy; `null` follows the nearest ancestor project. */
  setBaseline: (projectId: string, settings: BaselineSettings | null) =>
    api.put<ProjectBaseline>(`${projectBase(projectId)}/baseline-policy`, { settings }),
  previewBaseline: (projectId: string, kind: BaselineKind, stageId?: string) =>
    api.get<BaselinePreview>(
      `${projectBase(projectId)}/baseline-checks?kind=${kind}${stageId ? `&stage_id=${stageId}` : ""}`,
    ),

  health: (projectId: string) => api.get<Health>(`${projectBase(projectId)}/health`),
  refreshHealth: (projectId: string) => api.post<Health>(`${projectBase(projectId)}/health/refresh`),
  healthSettings: (projectId: string) => api.get<HealthSettings>(`${projectBase(projectId)}/health/settings`),
  setHealthSettings: (projectId: string, values: HealthSettingsValues) =>
    api.put<HealthSettings>(`${projectBase(projectId)}/health/settings`, values),
};

/** Export and import of governance policy files, for the organisation's profiles and for a project's own profiles and policy. */
export const policyFileApi = {
  exportOrganization: (organizationId: string, profileIds: string[], kinds: string[] = []) =>
    api.get<PolicyFile>(`${orgBase(organizationId)}/policy-files/export${profileQuery(profileIds, kindQuery(kinds))}`),
  previewOrganization: (organizationId: string, file: PolicyFile, choices: PolicyImportChoices) =>
    api.post<PolicyPlan>(`${orgBase(organizationId)}/policy-files/preview`, { file, ...choices }),
  applyOrganization: (organizationId: string, file: PolicyFile, choices: PolicyImportChoices, digest: string) =>
    api.post<PolicyPlan>(`${orgBase(organizationId)}/policy-files/apply`, { file, ...choices, preview_digest: digest }),
  exportProject: (projectId: string, profileIds: string[], includeOwnPolicies: boolean, options: PolicyExportOptions = {}) =>
    api.get<PolicyFile>(
      `${projectBase(projectId)}/policy-files/export${profileQuery(profileIds, [
        `include_own_policies=${includeOwnPolicies}`, ...kindQuery(options.kinds ?? []), ...(options.scope ? [`scope=${options.scope}`] : []),
      ])}`,
    ),
  previewProject: (projectId: string, file: PolicyFile, choices: PolicyImportChoices) =>
    api.post<PolicyPlan>(`${projectBase(projectId)}/policy-files/preview`, { file, ...choices }),
  applyProject: (projectId: string, file: PolicyFile, choices: PolicyImportChoices, digest: string) =>
    api.post<PolicyPlan>(`${projectBase(projectId)}/policy-files/apply`, { file, ...choices, preview_digest: digest }),
};

/** Export and import of the module's setup file (several sections at once), at the organisation and at a project. */
export const setupFileApi = {
  sectionsOrganization: (organizationId: string) => api.get<SetupSection[]>(`${orgBase(organizationId)}/setup-files/sections`),
  exportOrganization: (organizationId: string, sections: string[]) =>
    api.get<SetupFile>(`${orgBase(organizationId)}/setup-files/export${sectionQuery(sections)}`),
  previewOrganization: (organizationId: string, file: SetupFile, choices: SetupImportChoices) =>
    api.post<SetupPlan>(`${orgBase(organizationId)}/setup-files/preview`, { file, ...choices }),
  applyOrganization: (organizationId: string, file: SetupFile, choices: SetupImportChoices, digest: string) =>
    api.post<SetupPlan>(`${orgBase(organizationId)}/setup-files/apply`, { file, ...choices, preview_digest: digest }),
  sectionsProject: (projectId: string) => api.get<SetupSection[]>(`${projectBase(projectId)}/setup-files/sections`),
  exportProject: (projectId: string, sections: string[]) =>
    api.get<SetupFile>(`${projectBase(projectId)}/setup-files/export${sectionQuery(sections)}`),
  previewProject: (projectId: string, file: SetupFile, choices: SetupImportChoices) =>
    api.post<SetupPlan>(`${projectBase(projectId)}/setup-files/preview`, { file, ...choices }),
  applyProject: (projectId: string, file: SetupFile, choices: SetupImportChoices, digest: string) =>
    api.post<SetupPlan>(`${projectBase(projectId)}/setup-files/apply`, { file, ...choices, preview_digest: digest }),
};

/** @param sections The section keys to export (none exports all). @returns The query string. */
function sectionQuery(sections: string[]): string {
  return sections.length > 0 ? `?${sections.map((key) => `section=${encodeURIComponent(key)}`).join("&")}` : "";
}

/** What a project's policy file export is limited to: the policy kinds (none is every kind) and whether it carries the policy in effect. */
export interface PolicyExportOptions {
  kinds?: string[];
  scope?: "own" | "in_effect";
}

/** @param kinds The policy kinds to export (none exports every kind). @returns The `kind` query parameters. */
function kindQuery(kinds: string[]): string[] {
  return kinds.map((kind) => `kind=${encodeURIComponent(kind)}`);
}

/** @param profileIds The profiles to export (none exports all). @param extra More query parameters. @returns The query string. */
function profileQuery(profileIds: string[], extra: string[] = []): string {
  const parts = [...profileIds.map((id) => `profile_id=${id}`), ...extra];
  return parts.length > 0 ? `?${parts.join("&")}` : "";
}
