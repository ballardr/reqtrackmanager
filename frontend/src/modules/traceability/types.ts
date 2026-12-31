/**
 * Module: modules/traceability/types
 *
 * TypeScript shapes and enum label maps of the Traceability & Governance module (Governance policy and health, and
 * traceability exceptions), mirroring `backend/app/modules/traceability/schemas.py`, `exception_schemas.py` and
 * `enums.py` field for field. They live in the module's directory, not
 * `frontend/src/api/types.ts`, because a module's enums and label maps are its own display concern.
 *
 * Every enum value shown to a person goes through a label map here (docs/ux-style-guide.md, Principle 12).
 */
import { RULE_LEVEL_LABEL } from "./ruleTypes";
import type { ProjectScopedRow } from "../../api/projectScope";
import type { StaleReason, StaleRow, StaleType } from "../../api/stalePolicy";
import type { BadgeTone, FileAsset, Principal, PrincipalRef } from "../../api/types";

// --- Profiles ---------------------------------------------------------------------------------------------------

/** How a profile reaches the projects it targets. */
export type ProfileMode = "enforced" | "default" | "opt_in";

export const PROFILE_MODE_LABEL: Record<ProfileMode, string> = {
  enforced: "Enforced",
  default: "Default",
  opt_in: "Opt-in",
};

export const PROFILE_MODE_DESCRIPTION: Record<ProfileMode, string> = {
  enforced: "Binds every targeted project and keeps this module on there. Only a named exemption lifts it.",
  default: "Applies to every targeted project unless the project opts out.",
  opt_in: "Applies only to a targeted project that chooses it.",
};

export const PROFILE_MODE_TONE: Record<ProfileMode, BadgeTone> = { enforced: "accent", default: "info", opt_in: "muted" };

/** Which projects a profile reaches. */
export type ProfileTargetKind = "all_projects" | "selected_projects";

export const PROFILE_TARGET_KIND_LABEL: Record<ProfileTargetKind, string> = {
  all_projects: "All projects",
  selected_projects: "Selected projects",
};

/** What one profile does for one project. */
export type ProfileOutcome = "enforced" | "exempt" | "default" | "opted_out" | "opted_in" | "available" | "not_targeted";

export const PROFILE_OUTCOME_LABEL: Record<ProfileOutcome, string> = {
  enforced: "Enforced",
  exempt: "Exempt",
  default: "Applies by default",
  opted_out: "Opted out",
  opted_in: "Opted in",
  available: "Available to opt in",
  not_targeted: "Not targeted",
};

export const PROFILE_OUTCOME_TONE: Record<ProfileOutcome, BadgeTone> = {
  enforced: "accent",
  exempt: "muted",
  default: "info",
  opted_out: "muted",
  opted_in: "info",
  available: "muted",
  not_targeted: "muted",
};

export interface ProfileTarget {
  project_id: string;
  include_children: boolean;
}

export interface ProfileTargetOut extends ProfileTarget {
  project_name: string;
}

export interface ProfileExemption {
  project_id: string;
  project_name: string;
  project_code: string;
  include_children: boolean;
  reason: string;
}

/** How many policy rows of one kind a profile holds. */
export interface ProfileContribution {
  /** The kind, qualified by the module that declares it (`traceability:approval`). */
  key: string;
  name: string;
  count: number;
}

export interface Profile {
  id: string;
  /** The project that owns the profile; `null` for an organisation profile. */
  owner_project_id: string | null;
  owner_project_name: string | null;
  name: string;
  description: string;
  mode: ProfileMode;
  target_kind: ProfileTargetKind;
  targets: ProfileTargetOut[];
  exemptions: ProfileExemption[];
  contributions: ProfileContribution[];
  created_at: string;
  updated_at: string;
}

/** What a profile does for one project it reaches. */
export interface ProfileProject {
  project_id: string;
  project_name: string;
  project_code: string;
  outcome: ProfileOutcome;
  applies: boolean;
  /** The project's stored choice: `true` opted in, `false` opted out, `null` none. */
  choice: boolean | null;
  /** Whether the module is switched on for the project; `false` means an applying profile has no effect there. */
  module_on: boolean;
  /** The names of the parts the profile holds policy for that are not in effect in the project. */
  parts_off: string[];
}

export interface ProfileDetail extends Profile {
  projects: ProfileProject[];
}

export interface ProfileCreateValues {
  name: string;
  description: string;
  mode: ProfileMode;
  target_kind: ProfileTargetKind;
  targets: ProfileTarget[];
}

export interface ProfileUpdateValues {
  name?: string;
  description?: string;
  mode?: ProfileMode;
}

export interface ExemptionValues {
  project_id: string;
  include_children: boolean;
  reason: string;
}

/** One profile as it concerns a project. */
export interface ProjectProfile {
  id: string;
  /** The project that owns the profile; `null` for an organisation profile. */
  owner_project_id: string | null;
  owner_project_name: string | null;
  name: string;
  description: string;
  mode: ProfileMode;
  outcome: ProfileOutcome;
  applies: boolean;
  choice: boolean | null;
  can_choose: boolean;
  /** The groups the profile requires of the projects it applies to; empty while that part is off. */
  required_groups: RequiredGroupSummary[];
}

export interface ProjectProfiles {
  can_manage: boolean;
  profiles: ProjectProfile[];
}

/** The profiles a project owns, and whether the organisation lets it define them. */
export interface OwnProfiles {
  /** The project's organisation, whose profile routes manage each profile. */
  organization_id: string;
  can_define: boolean;
  /** What does not allow it, when it does not. */
  decided_by: string | null;
  profiles: Profile[];
}

// --- Lifecycle (a profile's requirements) -----------------------------------------------------------------------

export interface LifecycleStateOption {
  key: string;
  label: string;
}

export interface LifecycleTypePolicy {
  artefact_type: string;
  label: string;
  module_key: string;
  states: LifecycleStateOption[];
  required: string[];
}

export interface ProfileLifecycle {
  types: LifecycleTypePolicy[];
  skip_forbidden: boolean;
  /** The inactivity thresholds the profile sets, by record type (`*` for every type). */
  stale: StaleRow[];
  /** The record types a threshold may be set for. */
  stale_types: StaleType[];
  /** The organisation reasons an automatic abandon may name. */
  stale_reasons: StaleReason[];
}

/** How a profile's required stage workflow binds a project. */
export type StageWorkflowMode = "default" | "restrict";

export const STAGE_WORKFLOW_MODE_LABEL: Record<StageWorkflowMode, string> = {
  default: "Start new stages in it",
  restrict: "Start new stages in it and allow only the named workflows",
};

export interface StageWorkflowOption {
  id: string;
  name: string;
}

export interface ProfileStageWorkflow {
  workflow_id: string | null;
  workflow_name: string | null;
  mode: StageWorkflowMode;
  options: StageWorkflowOption[];
}

// --- Approval ---------------------------------------------------------------------------------------------------

/** Where an approver role is defined: a fixed project role, a module's role or an organisation's custom role. */
export type ApproverRoleKind = "project" | "module" | "custom";

export interface ApproverRole {
  kind: ApproverRoleKind;
  key: string;
}

export interface ApproverRoleOut extends ApproverRole {
  label: string;
}

export interface ApproverRoleOption extends ApproverRoleOut {
  /** `project` when the role is granted within a project, `org` when it is granted for the organisation. */
  scope: "org" | "project";
}

/** An organisation group, a project's group (a project's policy) or a group the profile requires (a profile's). */
export type ApproverGroupKind = "org_group" | "project_group" | "required_group";

export interface ApproverGroupRef {
  kind: ApproverGroupKind;
  id: string;
}

export interface ApproverGroupOut extends ApproverGroupRef {
  name: string;
  /** Effective members; `null` where members differ by project or were not counted. */
  member_count: number | null;
}

/** The approvers of one record type, as sent. */
export interface ApprovalPolicyValues {
  roles: ApproverRole[];
  groups: ApproverGroupRef[];
  /** Nobody but these may approve; otherwise they approve beside the type's usual approvers. */
  only_these_may_approve: boolean;
  /** With `only_these_may_approve` on requirements: approving a change request also needs one of these. */
  covers_change_requests: boolean;
}

export interface ApprovalPolicyOut extends ApprovalPolicyValues {
  roles: ApproverRoleOut[];
  groups: ApproverGroupOut[];
}

/** A profile's policy limited to one type of record (a requirement, decision or workflow type). */
export interface ProfileSubtypeApproval {
  subtype: string;
  policy: ApprovalPolicyOut;
}

export interface ProfileApprovalType {
  artefact_type: string;
  label: string;
  module_key: string;
  /** `null` when the profile sets nothing for the whole record type. */
  policy: ApprovalPolicyOut | null;
  /** The policies limited to one type of record, by name. */
  subtypes: ProfileSubtypeApproval[];
  /** The type names the organisation offers for the record type; empty when it has none. */
  subtype_options: string[];
}

export interface ProfileApproval {
  types: ProfileApprovalType[];
  role_options: ApproverRoleOption[];
  group_options: ApproverGroupOut[];
}

/** One effective approver with where it comes from; exactly one of `role` and `group` is set. */
export interface ApproverSource {
  role: ApproverRoleOut | null;
  group: ApproverGroupOut | null;
  /** Names of the profiles that give it, then `project` and `parent_project`. */
  sources: string[];
  /** `false` when another source allows only its own approvers, so this one is ignored. */
  applies: boolean;
}

/** What applies to the records of one type (or, with no `subtype`, of a whole record type) in a project. */
export interface ProjectApprovalPolicy {
  /** The project's own policy; `null` when it has no row (it follows the nearest ancestor project or the whole type). */
  own: ApprovalPolicyOut | null;
  inherited_from: string | null;
  effective: ApproverSource[];
  only_these_may_approve: boolean;
  restricted_by: string[];
  covers_change_requests: boolean;
  /** Nobody in the project may approve the type. */
  no_approver: boolean;
}

/** A project's policy limited to one type of record. */
export interface ProjectSubtypeApproval extends ProjectApprovalPolicy {
  subtype: string;
  /** `false` when the project's list does not have the name, so the row matches no record. */
  available: boolean;
}

export interface ProjectApprovalType extends ProjectApprovalPolicy {
  artefact_type: string;
  /** Whether an applicable profile or project gives the type a row of its own. */
  specific: boolean;
  label: string;
  module_key: string;
  /** The policies limited to one type of record that apply in the project. */
  subtypes: ProjectSubtypeApproval[];
  /** The type names the project's list offers for the record type; empty when it has none. */
  subtype_options: string[];
}

export interface ProjectApproval {
  can_manage: boolean;
  types: ProjectApprovalType[];
  role_options: ApproverRoleOption[];
  group_options: ApproverGroupOut[];
}

// --- Review -----------------------------------------------------------------------------------------------------

/** What a policy row sets; a field left `null` sets nothing. */
export interface ReviewSettingsValues {
  interval_days: number | null;
  lead_days: number | null;
  default_owner: PrincipalRef | null;
}

export interface ReviewSettings {
  interval_days: number | null;
  lead_days: number | null;
  default_owner: Principal | null;
}

export interface ProfileReviewType {
  artefact_type: string;
  label: string;
  module_key: string;
  settings: ReviewSettings;
}

export interface ProfileReview {
  types: ProfileReviewType[];
}

export interface EffectiveReview {
  interval_days: number | null;
  interval_source: string | null;
  lead_days: number | null;
  lead_source: string | null;
  default_owner: Principal | null;
  owner_source: string | null;
}

export interface ProjectReviewType {
  artefact_type: string;
  /** Whether an applicable profile or project gives the type a row of its own. */
  specific: boolean;
  label: string;
  module_key: string;
  own: ReviewSettings | null;
  inherited_from: string | null;
  effective: EffectiveReview;
}

export interface ProjectReview {
  can_manage: boolean;
  types: ProjectReviewType[];
}

// --- Link review ------------------------------------------------------------------------------------------------

/** One row of a link review policy: what happens to a link of a record type, of a link type, whose other record left force. */
export interface LinkReviewRule {
  /** The record that holds the link; `null` for every record type. */
  artefact_type: string | null;
  /** The link type; `null` for every link type. */
  link_type_id: string | null;
  review_required: boolean;
  not_valid: boolean;
  /** `null` states nothing: the owner and the project managers are told. */
  notify: boolean | null;
}

export interface LinkReviewRecordType {
  artefact_type: string;
  label: string;
}

export interface LinkReviewLinkType {
  id: string;
  forward_name: string;
  reverse_name: string;
}

export interface ProfileLinkReview {
  rules: LinkReviewRule[];
  record_types: LinkReviewRecordType[];
  link_types: LinkReviewLinkType[];
}

export interface LinkReviewSourcedRule {
  rule: LinkReviewRule;
  /** A profile's name, `project` or `parent_project`. */
  source: string;
}

export interface ProjectLinkReview {
  can_manage: boolean;
  own: LinkReviewRule[] | null;
  inherited_from: string | null;
  effective: LinkReviewSourcedRule[];
  record_types: LinkReviewRecordType[];
  link_types: LinkReviewLinkType[];
}

// --- Baseline ---------------------------------------------------------------------------------------------------

export interface RequiredField {
  artefact_type: string;
  field_key: string;
  /** The record sub-type the field is limited to; `null` for every record of the type. */
  subtype: string | null;
}

/** Which approvals a baseline policy's checks also run before. */
export type ApprovalCheckMode = "off" | "manual" | "automated" | "manual_and_automated";

export const APPROVAL_CHECK_LABEL: Record<ApprovalCheckMode, string> = {
  off: "Off",
  manual: "Manual approvals only",
  automated: "Automated approvals only",
  manual_and_automated: "Manual and automated approvals",
};

/** The baseline policy one owner (a profile or a project) gives. */
export interface BaselineSettings {
  applies_to_stage: boolean;
  applies_to_manual: boolean;
  /** Whether the checks also run before a record moves forward along its status path. */
  applies_to_moves: boolean;
  approval_checks: ApprovalCheckMode;
  notify_managers: boolean;
  checks: string[];
  required_fields: RequiredField[];
}

export interface BaselineCheckOption {
  key: string;
  name: string;
  module_key: string;
  /** The types it inspects; empty for every type the baseline holds. */
  artefact_types: string[];
}

export interface BaselineType {
  artefact_type: string;
  label: string;
  module_key: string;
}

export interface BaselineFieldOption {
  key: string;
  label: string;
}

export interface ProfileBaseline {
  settings: BaselineSettings;
  check_options: BaselineCheckOption[];
  types: BaselineType[];
  /** The record sub-types a required field can be limited to, keyed by record type. */
  subtype_options: Record<string, string[]>;
}

export interface BaselineFields {
  types: Record<string, BaselineFieldOption[]>;
}

export interface EffectiveBaselineCheck {
  key: string;
  name: string | null;
  available: boolean;
  stage: boolean;
  manual: boolean;
  manual_approval: boolean;
  automated_approval: boolean;
  move: boolean;
  sources: string[];
}

export interface EffectiveBaselineField {
  artefact_type: string;
  field_key: string;
  field_label: string | null;
  /** The record sub-type the field is limited to; `null` for every record of the type. */
  subtype: string | null;
  /** Whether the sub-type is still defined for the project. */
  subtype_available: boolean;
  stage: boolean;
  manual: boolean;
  manual_approval: boolean;
  automated_approval: boolean;
  move: boolean;
  sources: string[];
}

export interface ProjectBaseline {
  can_manage: boolean;
  own: BaselineSettings | null;
  inherited_from: string | null;
  checks: EffectiveBaselineCheck[];
  required_fields: EffectiveBaselineField[];
  notify_managers: boolean;
  check_options: BaselineCheckOption[];
  types: BaselineType[];
  field_options: Record<string, BaselineFieldOption[]>;
  subtype_options: Record<string, string[]>;
}

export type BaselineKind = "stage" | "manual";

export const BASELINE_KIND_LABEL: Record<BaselineKind, string> = { stage: "Stage baseline", manual: "Manual baseline" };

export interface BaselineFailure {
  check_key: string;
  check_name: string;
  artefact_type: string;
  artefact_id: string;
  code: string;
  message: string;
}

export interface BaselinePreview {
  kind: BaselineKind;
  checks: { key: string; name: string }[];
  failures: BaselineFailure[];
}

// --- Health -----------------------------------------------------------------------------------------------------

/** Whose access decides which links into parent and child projects traceability status screens count. */
export type CrossProjectCounting = "viewer" | "everyone";

export const CROSS_PROJECT_COUNTING_LABEL: Record<CrossProjectCounting, string> = {
  viewer: "Projects the person can open",
  everyone: "Every parent and child project",
};

export interface CrossProjectSettings {
  counting: CrossProjectCounting;
}

/** How a project's governance health is produced. */
export type HealthMode = "on_demand" | "snapshot_interval" | "snapshot_on_change";

export const HEALTH_MODE_LABEL: Record<HealthMode, string> = {
  on_demand: "On demand",
  snapshot_interval: "Snapshot at an interval",
  snapshot_on_change: "Snapshot on change",
};

export const HEALTH_MODE_DESCRIPTION: Record<HealthMode, string> = {
  on_demand: "Computed for each viewer when they open it. Nothing is stored.",
  snapshot_interval: "A stored snapshot, refreshed at the chosen interval.",
  snapshot_on_change: "A stored snapshot, recomputed on the first read after the project's records change.",
};

/** Where a health setting in force comes from. */
export type HealthSettingSource = "project" | "organization" | "default";

export const HEALTH_SETTING_SOURCE_LABEL: Record<HealthSettingSource, string> = {
  project: "Set by this project",
  organization: "Inherited from the organisation",
  default: "Built-in default",
};

export interface HealthRunner {
  id: string;
  name: string;
}

export interface HealthSettings {
  can_manage: boolean;
  mode: HealthMode;
  mode_source: HealthSettingSource;
  interval_hours: number;
  interval_source: HealthSettingSource;
  own_mode: HealthMode | null;
  own_interval_hours: number | null;
  organization_mode: HealthMode;
  organization_interval_hours: number;
  checks_runner: HealthRunner | null;
  runner_problem: string | null;
  interval_options: number[];
  on_demand_record_limit: number;
  checks_enabled: boolean;
}

export interface HealthSettingsValues {
  mode: HealthMode | null;
  interval_hours: number | null;
  checks_runner_id: string | null;
}

export interface HealthDefault {
  mode: HealthMode;
  interval_hours: number;
  interval_options: number[];
}

export interface HealthCategory {
  key: string;
  label: string;
  artefact_type: string;
  kind: "completion" | "outstanding";
  total: number;
  done: number;
  outstanding: number;
  percent: number | null;
}

export interface HealthReview {
  artefact_type: string;
  label: string;
  due: number;
}

export interface HealthCheckType {
  artefact_type: string;
  checked: number;
  failing: number;
  percent_passing: number | null;
}

export interface HealthCheck {
  key: string;
  name: string;
  types: HealthCheckType[];
}

export type HealthChecksStatus = "not_enabled" | "current" | "carried_forward" | "not_run" | "runner_unavailable";

export const HEALTH_CHECKS_STATUS_LABEL: Record<HealthChecksStatus, string> = {
  not_enabled: "No baseline checks are enabled.",
  current: "Current",
  carried_forward: "Carried forward from the last run",
  not_run: "Not run yet",
  runner_unavailable: "The configured person cannot run the checks",
};

export interface HealthChecks {
  status: HealthChecksStatus;
  run_by: HealthRunner | null;
  run_at: string | null;
  checks: HealthCheck[];
}

/** Records without activity for one record type under the stale policy in force. */
export interface HealthStale {
  artefact_type: string;
  label: string;
  /** Records in a working state past the reminder threshold. */
  stale: number;
  /** Those among them past the automatic abandon threshold. */
  due_to_abandon: number;
}

export interface Health {
  mode: HealthMode;
  source: "live" | "snapshot";
  computed_at: string;
  stale: boolean;
  can_refresh: boolean;
  categories: HealthCategory[];
  reviews: HealthReview[];
  /** Records without activity per record type that has a stale threshold; empty when no policy applies. */
  stale_records?: HealthStale[];
  checks: HealthChecks;
  /** Record types nobody in the project can approve, as the approval policy stands now. */
  approval_warnings?: HealthApprovalWarning[];
}

/** A record type only named approvers may approve, and the names the policy gives. */
export interface HealthApprovalWarning {
  /** The type of record the restriction is limited to, `null` for the whole record type. */
  subtype?: string | null;
  artefact_type: string;
  label: string;
  approvers: string[];
}

/** The label of a snapshot interval in hours: hours up to a day, then whole days. */
export function healthIntervalLabel(hours: number): string {
  if (hours < 24) return hours === 1 ? "Every hour" : `Every ${hours} hours`;
  const days = hours / 24;
  return days === 1 ? "Every day" : `Every ${days} days`;
}

// --- Traceability exceptions ------------------------------------------------------------------------------------

export type ExceptionStatus = "under_review" | "approved" | "rejected" | "withdrawn" | "abandoned";

export const EXCEPTION_STATUS_LABEL: Record<ExceptionStatus, string> = {
  under_review: "Under review",
  approved: "Approved",
  rejected: "Rejected",
  withdrawn: "Withdrawn",
  abandoned: "Abandoned",
};

export const EXCEPTION_STATUS_DESCRIPTION: Record<ExceptionStatus, string> = {
  under_review: "Awaiting a decision. The record is not yet excepted.",
  approved: "Approved. The record is excepted from the rule until the exception expires or is withdrawn.",
  rejected: "Refused. It can be requested again.",
  withdrawn: "The approval was withdrawn, with a reason. It can be reinstated or requested again.",
  abandoned: "Ended by the requester before a decision. It can be requested again.",
};

export const EXCEPTION_STATUS_TONE: Record<ExceptionStatus, BadgeTone> = {
  under_review: "info",
  approved: "accent",
  rejected: "danger",
  withdrawn: "muted",
  abandoned: "muted",
};

/** Why an exception does not cover its rule for its record. */
export type ExceptionNoCoverReason = "not_approved" | "expired" | "rule_removed" | "needs_organisation_approval";

export const EXCEPTION_NO_COVER_LABEL: Record<ExceptionNoCoverReason, string> = {
  not_approved: "Not approved",
  expired: "Expired",
  rule_removed: "Rule no longer applies",
  needs_organisation_approval: "Needs organisation approval",
};

export interface ExceptionRecordRef {
  artefact_type: string;
  artefact_type_label: string;
  id: string;
  code: string;
  label: string;
  removed: boolean;
}

export interface TraceabilityException extends ProjectScopedRow {
  id: string;
  project_id: string;
  unique_code: string;
  title: string;
  status: ExceptionStatus;
  record: ExceptionRecordRef;
  rule_id: string | null;
  rule_name: string;
  reason: string;
  requester: Principal | null;
  approver: Principal | null;
  expires_on: string | null;
  review_date: string | null;
  creator_id: string;
  decided_by_id: string | null;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_comment: string;
  covers: boolean;
  no_cover_reason: ExceptionNoCoverReason | null;
  expired: boolean;
  rule_changed: boolean;
  needs_organisation_approval: boolean;
  is_ended: boolean;
  created_at: string;
  updated_at: string;
}

/** What a person may do to an exception now. */
export type ExceptionPermittedAction =
  | "edit" | "approve" | "reject" | "cancel" | "withdraw" | "reinstate" | "resubmit" | "review" | "archive" | "unarchive";

export interface ExceptionDetail extends TraceabilityException {
  actions: ExceptionPermittedAction[];
}

export interface ExceptionComment {
  id: string;
  exception_id: string;
  author_id: string | null;
  author_display_name: string;
  body: string;
  created_at: string;
  edited_at: string | null;
  attachments: FileAsset[];
  /** Whether the viewer may delete it: its author, or a manager of the record type. */
  can_delete: boolean;
  /** How many people reacted, and whether the viewer did. */
  reaction_count: number;
  reacted_by_me: boolean;
}

/** Whether an exception covers its record, in words: "Covering", or why it does not. */
export function exceptionCoverLabel(exception: Pick<TraceabilityException, "covers" | "no_cover_reason" | "record">): string {
  if (exception.covers) return "Covering";
  if (exception.no_cover_reason) return EXCEPTION_NO_COVER_LABEL[exception.no_cover_reason];
  return "Record removed";
}

/** A group a profile requires, as a project sees it. */
export interface RequiredGroupSummary {
  name: string;
  /** The profile defines a project group, whose members the project manages. */
  defined: boolean;
  roles: string[];
}

/** One group a profile requires: an organisation group, or a project group it defines. */
export interface RequiredGroup {
  id: string;
  org_group_id: string | null;
  org_group_name: string | null;
  group_name: string | null;
  roles: ApproverRoleOut[];
}

export interface ProfileRequiredGroups {
  groups: RequiredGroup[];
  role_options: ApproverRoleOption[];
}

/** What a required group is saved as: exactly one of `org_group_id` and `group_name`. */
/** One required group in place, as the organisation's authority setting lists it. */
export interface GrantAuthorityGroup {
  required_group_id: string;
  profile_id: string;
  profile_name: string;
  mode: ProfileMode;
  group_name: string;
  /** The profile defines a project group (otherwise it names an organisation group). */
  defined: boolean;
  /** The display names of the roles the group holds. */
  roles: string[];
}

/** Whether widening a required group needs the right to grant its roles. */
export interface GrantAuthority {
  required: boolean;
  /** The caller may switch it: an organisation administrator. */
  can_change: boolean;
  groups: GrantAuthorityGroup[];
}

export interface RequiredGroupValues {
  org_group_id: string | null;
  group_name: string | null;
  roles: ApproverRole[];
}

/** One role a group gains, loses or keeps in a project. */
export interface RoleChange {
  group_name: string;
  role_label: string;
  source_name: string;
}

/** What a change does to one project's access. */
export interface ProjectAccessChange {
  project_id: string;
  project_name: string;
  created_groups: string[];
  added: RoleChange[];
  removed: RoleChange[];
  /** Project manager roles left in place so the project keeps a manager. */
  kept: RoleChange[];
}

export interface AccessPreview {
  projects: ProjectAccessChange[];
}

/** One change to a profile whose effect on access is asked for: exactly one property. */
export type ProfileChange =
  | { required_group: { required_group_id?: string; group: RequiredGroupValues } }
  | { remove_required_group_id: string }
  | { mode: ProfileMode }
  | { targets: { target_kind: ProfileTargetKind; targets: ProfileTarget[] } }
  | { exemption: ExemptionValues }
  | { remove_exemption_project_id: string }
  | { delete: true };

// --- policy files --------------------------------------------------------------------------------

/** A governance policy file as the server exports it; the browser only passes it back, so its rows stay opaque. */
export interface PolicyFile {
  format: string;
  version: number;
  source: { level: "organisation" | "project"; project_code: string | null; scope?: "own" | "in_effect" };
  profiles: Array<{ name: string } & Record<string, unknown>>;
  own_policies?: Record<string, unknown[]> | null;
  own_policies_owner?: Record<string, string> | null;
}

/** What an import does to one profile, field, target, exemption or policy row. */
export type PolicyPlanState =
  | "create" | "change" | "unchanged" | "refused" | "skipped" | "add" | "unmatched" | "update" | "left_out" | "remove";

export const POLICY_PLAN_STATE_LABEL: Record<PolicyPlanState, string> = {
  create: "New",
  change: "Changed",
  unchanged: "Unchanged",
  refused: "Refused",
  skipped: "Skipped",
  add: "Added",
  unmatched: "Not found",
  update: "Changed",
  left_out: "Left out",
  remove: "Removed",
};

export const POLICY_PLAN_STATE_TONE: Record<PolicyPlanState, BadgeTone> = {
  create: "accent",
  change: "accent",
  unchanged: "muted",
  refused: "danger",
  skipped: "warning",
  add: "accent",
  unmatched: "warning",
  update: "accent",
  left_out: "muted",
  remove: "danger",
};

export interface PolicyFieldPlan {
  field: string;
  before: string | null;
  after: string | null;
  state: PolicyPlanState;
  reason: string | null;
}

export interface PolicyReachPlan {
  kind: "target" | "exemption";
  project_code: string;
  project_name: string | null;
  include_children: boolean;
  state: PolicyPlanState;
  reason: string | null;
}

export interface PolicyRowPlan {
  policy_key: string;
  policy_name: string;
  row_key: string;
  state: PolicyPlanState;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  reason: string | null;
}

export interface PolicyProfilePlan {
  file_name: string;
  target_name: string;
  owner: "organisation" | "project";
  state: PolicyPlanState;
  reason: string | null;
  fields: PolicyFieldPlan[];
  reach: PolicyReachPlan[];
  rows: PolicyRowPlan[];
  warnings: string[];
}

export interface PolicyOwnPlan {
  state: PolicyPlanState;
  reason: string | null;
  rows: PolicyRowPlan[];
  warnings: string[];
}

/** The preview or result of an import. `digest` is sent back with the apply. */
export interface PolicyPlan {
  profiles: PolicyProfilePlan[];
  own_policies: PolicyOwnPlan | null;
  warnings: string[];
  counts: Record<string, number>;
  digest: string;
  can_apply: boolean;
}

/** Where one profile of the file goes and whether it is imported. */
export interface PolicySelection {
  file_name: string;
  target_name: string | null;
  include: boolean;
}

/** What the person chose besides the file. */
export interface PolicyImportChoices {
  selections: PolicySelection[];
  include_own_policies: boolean;
}

// --- setup files ---------------------------------------------------------------------------------

/** A section a setup file can carry at a level, and whether the person may export and import it. */
export interface SetupSection {
  key: string;
  name: string;
  description: string;
  available: boolean;
  reason: string | null;
}

/** A module setup file as the server exports it; the browser only passes it back, so each section's data stays opaque. */
export interface SetupFile {
  format: string;
  version: number;
  module: string;
  source: { level: "organisation" | "project"; project_code: string | null };
  sections: Record<string, unknown>;
  omitted: Record<string, string>;
}

/** What an import does to a whole section. */
export type SetupSectionState = "update" | "unchanged" | "skipped" | "refused" | "left_out";

export const SETUP_SECTION_STATE_LABEL: Record<SetupSectionState, string> = {
  update: "Changed",
  unchanged: "Unchanged",
  skipped: "Skipped",
  refused: "Refused",
  left_out: "Left out",
};

export const SETUP_SECTION_STATE_TONE: Record<SetupSectionState, BadgeTone> = {
  update: "accent",
  unchanged: "muted",
  skipped: "warning",
  refused: "danger",
  left_out: "muted",
};

/** What an import does to one setting or row of a section. */
export type SetupRowState = "create" | "change" | "unchanged" | "remove" | "keep" | "refused" | "skipped";

export const SETUP_ROW_STATE_LABEL: Record<SetupRowState, string> = {
  create: "New",
  change: "Changed",
  unchanged: "Unchanged",
  remove: "Removed",
  keep: "Kept",
  refused: "Refused",
  skipped: "Skipped",
};

export const SETUP_ROW_STATE_TONE: Record<SetupRowState, BadgeTone> = {
  create: "accent",
  change: "accent",
  unchanged: "muted",
  remove: "danger",
  keep: "muted",
  refused: "danger",
  skipped: "warning",
};

export interface SetupRowPlan {
  key: string;
  label: string;
  state: SetupRowState;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  reason: string | null;
}

export interface SetupSectionPlan {
  key: string;
  name: string;
  description: string;
  state: SetupSectionState;
  reason: string | null;
  rows: SetupRowPlan[];
  warnings: string[];
  /** The section's own account of the change; the policy section's is a `PolicyPlan`. */
  detail: Record<string, unknown> | null;
}

/** The preview or result of a setup import. `digest` is sent back with the apply. */
export interface SetupPlan {
  replace: boolean;
  sections: SetupSectionPlan[];
  warnings: string[];
  counts: Record<string, number>;
  digest: string;
  can_apply: boolean;
}

/** What the person chose besides the file: the sections imported, merge or replace, and a section's own choices. */
export interface SetupImportChoices {
  include: Record<string, boolean>;
  replace: boolean;
  options: Record<string, unknown>;
}

// --- Configuration requirements -----------------------------------------------------------------------------------

export type ConfigurationLevel = "informational" | "warning" | "required";

/** The levels, weakest first. */
export const CONFIGURATION_LEVELS: readonly ConfigurationLevel[] = ["informational", "warning", "required"];

export const CONFIGURATION_LEVEL_LABEL: Record<ConfigurationLevel, string> = RULE_LEVEL_LABEL;

/** What a configuration requirement is about. */
export type RequirementKind = "module" | "type" | "check" | "setting";

/** The title of the dialog that adds each kind, also the rows of the Add requirement menu, in menu order. */
export const ADD_REQUIREMENT_TITLE: Record<RequirementKind, string> = {
  module: "Require a module",
  type: "Require a type name",
  setting: "Require a setting value",
  check: "Require a check to pass",
};

/** What a requirement does beyond reporting a mismatch. */
export type ConfigurationEnforcement = "check" | "apply" | "lock";

/** The enforcements, weakest first. */
export const CONFIGURATION_ENFORCEMENTS: readonly ConfigurationEnforcement[] = ["check", "apply", "lock"];

/** What each enforcement is called for a module: a module is turned on. */
export const MODULE_ENFORCEMENT_LABEL: Record<ConfigurationEnforcement, string> = {
  check: "Report only",
  apply: "Turn on once",
  lock: "Turn on and lock",
};

/** What each enforcement is called for a type name: a name is added to its record type's list. */
export const TYPE_ENFORCEMENT_LABEL: Record<ConfigurationEnforcement, string> = {
  check: "Report only",
  apply: "Add once",
  lock: "Add and lock",
};

/** What each enforcement is called for a setting: a value is set. */
export const SETTING_ENFORCEMENT_LABEL: Record<ConfigurationEnforcement, string> = {
  check: "Report only",
  apply: "Set once",
  lock: "Set and lock",
};

/**
 * @param kind What the requirement is about; a check is only ever reported.
 * @param enforcement What is done beyond reporting a mismatch.
 * @returns The enforcement's name for that kind of requirement.
 */
export function enforcementLabel(kind: RequirementKind, enforcement: ConfigurationEnforcement): string {
  if (kind === "setting") return SETTING_ENFORCEMENT_LABEL[enforcement];
  return (kind === "type" ? TYPE_ENFORCEMENT_LABEL : MODULE_ENFORCEMENT_LABEL)[enforcement];
}

/** The value a setting requirement asks for: text for a choice, a list for a set, a mapping of text for a mapping. */
export type ConfigurationValue = string | string[] | Record<string, string>;

/**
 * One configuration requirement: a module (or a part of one) is on, a record type offers a type name, a registered
 * configuration check passes, or a registered setting holds a value.
 */
export interface ConfigurationRequirement {
  kind: RequirementKind;
  /** The module's key, the record type, or the namespaced check or setting key. */
  key: string;
  /** For a module row, the part that must be on (`null` for the whole module); for a type row, the name; else `null`. */
  sub_component: string | null;
  level: ConfigurationLevel;
  /** `check` reports a mismatch, `apply` writes the value once, `lock` keeps it and refuses the project's own change. */
  enforcement: ConfigurationEnforcement;
  /** For a setting, the value required; absent for a module and a check. */
  value?: ConfigurationValue | null;
}

export interface ConfigurationPart {
  key: string;
  name: string;
}

export interface ConfigurationModule {
  key: string;
  name: string;
  parts: ConfigurationPart[];
}

export interface ConfigurationCheck {
  key: string;
  name: string;
  description: string;
  module_name: string;
}

export interface ConfigurationChoice {
  value: string;
  label: string;
}

export interface ConfigurationEntry {
  key: string;
  label: string;
  /** What the entry accepts; none means free text. */
  choices: ConfigurationChoice[];
}

/** A project setting a requirement may name. */
export interface ConfigurationSetting {
  key: string;
  name: string;
  description: string;
  module_name: string;
  value_type: "choice" | "set" | "mapping";
  /** Whether the stricter choice wins; the choices then run from the weakest. */
  ordered: boolean;
  choices: ConfigurationChoice[];
  entries: ConfigurationEntry[];
  /** Why the setting can only be reported, `null` when it can also be applied and locked. */
  check_only_reason: string | null;
}

/** A record type whose list of types a requirement may name an entry of. */
export interface ConfigurationType {
  key: string;
  name: string;
  /** The names there are now; a requirement may give another. */
  names: string[];
}

/** A module, a part of one or a type name the traceability rules ask for. */
export interface RuleDemand {
  requirement: ConfigurationRequirement;
  name: string;
  /** `required`: a Blocking rule cannot be met without it, so it is in effect and locked. */
  level: "required" | "recommended";
  /** The names of the rules that ask for it. */
  rules: string[];
  /** Whether the organisation has the module it needs. */
  available: boolean;
  /** Whether a stored requirement already names it. */
  covered: boolean;
}

export interface ProfileConfiguration {
  rows: ConfigurationRequirement[];
  rule_demands: RuleDemand[];
  types: ConfigurationType[];
  modules: ConfigurationModule[];
  checks: ConfigurationCheck[];
  settings: ConfigurationSetting[];
}

/** What re-applying a profile's or a project's requirements did to one requirement of one project. */
export interface ConfigurationApplyResult {
  project_id: string;
  key: string;
  outcome: "applied" | "unchanged" | "skipped" | "failed";
  message: string;
}

export interface ConfigurationApply {
  results: ConfigurationApplyResult[];
}

export interface ConfigurationSourcedRow {
  requirement: ConfigurationRequirement;
  /** A profile's name, `project` or `parent_project`. */
  source: string;
}

export type ConfigurationState = "met" | "not_met" | "module_off" | "unavailable";

export const CONFIGURATION_STATE_LABEL: Record<ConfigurationState, string> = {
  met: "Met",
  not_met: "Not met",
  module_off: "Module not enabled",
  unavailable: "Check not available",
};

export interface ConfigurationFinding {
  message: string;
  artefact_type: string | null;
  artefact_id: string | null;
  code: string;
}

export interface ConfigurationResult {
  kind: RequirementKind;
  key: string;
  sub_component: string | null;
  level: ConfigurationLevel;
  enforcement: ConfigurationEnforcement;
  name: string;
  /** For a setting, the value required in words; empty otherwise. */
  required: string;
  /** For a setting, the project's value in words; empty otherwise. */
  current: string;
  sources: string[];
  state: ConfigurationState;
  failures: ConfigurationFinding[];
}

export interface ProjectConfiguration {
  can_manage: boolean;
  own: ConfigurationRequirement[] | null;
  inherited_from: string | null;
  effective: ConfigurationSourcedRow[];
  /** What the traceability rules in effect ask for. */
  rule_demands: RuleDemand[];
  types: ConfigurationType[];
  /** How each requirement stands now; empty for a reader who may not manage the project's governance. */
  results: ConfigurationResult[];
  modules: ConfigurationModule[];
  checks: ConfigurationCheck[];
  settings: ConfigurationSetting[];
}

// --- the governance starting page ------------------------------------------------------------------

/** The group a setting is listed under on the governance starting page. */
export type OverviewArea = "profiles" | "policies" | "traceability" | "lifecycle";

export const OVERVIEW_AREA_LABEL: Record<OverviewArea, string> = {
  profiles: "Profiles", policies: "Policies", traceability: "Traceability", lifecycle: "Lifecycle",
};

/** Where part of a setting comes from. */
export interface OverviewSource {
  kind: "profile" | "project" | "ancestor" | "organisation" | "default";
  /** The profile's or the parent project's name. */
  name: string | null;
  /** The profile, so the screen can open it. */
  profile_id: string | null;
  /** An Enforced profile gives it, so the project cannot remove it. */
  enforced: boolean;
}

/** The people who hold the right that changes a setting. */
export interface OverviewChangers {
  right: string;
  names: string[];
  /** How many further holders were found beyond the names. */
  more: number;
  /** False when not every candidate was examined, so the count is a lower bound. */
  complete: boolean;
  /** True when the holders are withheld because the viewer may not see member roles in the project. */
  names_hidden: boolean;
}

/** One governance setting of the project. */
export interface OverviewRow {
  /** The key the screen maps to the setting's section. */
  key: string;
  name: string;
  area: OverviewArea;
  summary: string;
  sources: OverviewSource[];
  /** Names of the Enforced profiles that give part of it. */
  locked_by: string[];
  changers: OverviewChangers;
  can_change: boolean;
}

/** A project setting a governance profile locks. */
export interface OverviewLockedSetting {
  key: string;
  name: string;
  sources: string[];
  required: string;
}

export interface GovernanceOverview {
  rows: OverviewRow[];
  locked_settings: OverviewLockedSetting[];
  /** The people who may change an Enforced profile; `null` when nothing is locked. */
  organisation_changers: OverviewChangers | null;
}

/** One kind of policy a profile holds. */
export interface ProfileSetting {
  key: string;
  name: string;
  count: number;
  /** The overview row where the project reads what applies. */
  row_key: string;
}

/** A profile that reaches a project, read as it applies there. */
export interface ProjectProfileView {
  id: string;
  organization_id: string;
  name: string;
  description: string;
  mode: ProfileMode;
  outcome: ProfileOutcome;
  owner_project_id: string | null;
  owner_project_name: string | null;
  required_groups: RequiredGroupSummary[];
  settings: ProfileSetting[];
  changers: OverviewChangers;
  /** The caller may manage the profile, so its own page is offered. */
  can_open: boolean;
}
