/**
 * Module: modules/traceability/policyFixtures
 *
 * Shared Storybook fixtures for the review and baseline policy screens: record types, principals, organisation users,
 * review and baseline responses of a profile and of a project, and a network mock that answers `api.get` by path.
 * Imported by stories only.
 *
 * A builder returns its own copy of every nested object, so a story that changes a value leaves the other stories alone.
 */
import { spyOn } from "storybook/test";

import { api } from "../../api/client";
import type { OrgUser, Principal } from "../../api/types";
import type {
  BaselineCheckOption, BaselineFieldOption, BaselinePreview, BaselineSettings, BaselineType, ConfigurationCheck, ConfigurationModule,
  ConfigurationRequirement, ConfigurationResult, ConfigurationSetting, ConfigurationType, LinkReviewRule, ProfileBaseline, ProfileConfiguration, ProfileLinkReview, ProfileReview,
  ProjectBaseline, ProjectConfiguration, ProjectLinkReview, ProjectReview, RuleDemand,
} from "./types";

export const ORG_ID = "org-1";
export const PROFILE_ID = "profile-1";
export const PROJECT_ID = "project-1";

export const DANA: Principal = { type: "user", id: "user-1", label: "Dana Whitfield", member_count: null, exists: true };
export const PMO: Principal = { type: "org_group", id: "group-1", label: "Programme Office", member_count: 4, exists: true };

export const ORG_USERS = [
  { user_id: "user-1", email: "dana@example.com", display_name: "Dana Whitfield", is_active: true, is_archived: false, roles: [] },
] as unknown as OrgUser[];

/** `GET /orgs/{id}/users`, as the owner pickers read it. */
export const ORG_USERS_URL = `/api/v1/orgs/${ORG_ID}/users`;

export const profileReviewUrl = `/api/v1/orgs/${ORG_ID}/modules/traceability/profiles/${PROFILE_ID}/review`;
export const profileBaselineUrl = `/api/v1/orgs/${ORG_ID}/modules/traceability/profiles/${PROFILE_ID}/baseline`;
export const projectReviewUrl = `/api/v1/projects/${PROJECT_ID}/modules/traceability/review-policies`;
export const projectBaselineUrl = `/api/v1/projects/${PROJECT_ID}/modules/traceability/baseline-policy`;

export const profileLinkReviewUrl = `/api/v1/orgs/${ORG_ID}/modules/traceability/profiles/${PROFILE_ID}/link-review`;
export const projectLinkReviewUrl = `/api/v1/projects/${PROJECT_ID}/modules/traceability/link-review-policies`;

export const profileConfigurationUrl = `/api/v1/orgs/${ORG_ID}/modules/traceability/profiles/${PROFILE_ID}/configuration`;
export const projectConfigurationUrl = `/api/v1/projects/${PROJECT_ID}/modules/traceability/configuration-requirements`;

export const CONFIGURATION_MODULES: ConfigurationModule[] = [
  { key: "compliance", name: "Compliance", parts: [{ key: "assessments", name: "Assessments" }] },
  { key: "workflow_capture", name: "Workflow Capture", parts: [] },
];
export const CONFIGURATION_CHECKS: ConfigurationCheck[] = [
  { key: "compliance:standard_assigned", name: "A compliance standard is assigned", description: "At least one active compliance standard is assigned to the project.", module_name: "Compliance" },
  { key: "workflow_capture:diagram_present", name: "Every workflow has a diagram", description: "Each workflow has a step and shows a BPMN diagram or a service blueprint.", module_name: "Workflow Capture" },
];
export const CONFIGURATION_SETTINGS: ConfigurationSetting[] = [
  {
    key: "workflow_capture:content_rule", name: "Workflow flow check", description: "What steps a workflow needs before it may be submitted or approved.",
    module_name: "Workflow Capture", value_type: "choice", ordered: true, entries: [], check_only_reason: null,
    choices: [{ value: "optional", label: "Steps optional" }, { value: "steps_required", label: "Steps required" }],
  },
  {
    key: "workflow_capture:common_step_types", name: "Workflow common step types", description: "The step types the type chooser lists first.",
    module_name: "Workflow Capture", value_type: "set", ordered: false, entries: [], check_only_reason: null,
    choices: [{ value: "task", label: "Task" }, { value: "event", label: "Event" }, { value: "user_task", label: "User task" }],
  },
  {
    key: "core:terminology", name: "Terminology", description: "The project's own words for its nouns.", module_name: "Core",
    value_type: "mapping", ordered: false, choices: [], check_only_reason: null,
    entries: [{ key: "stage", label: "Stage", choices: [] }, { key: "project", label: "Project", choices: [] }],
  },
  {
    key: "core:allow_ai_approvals", name: "AI approvals", description: "Whether an AI client may approve records in the project.", module_name: "Core",
    value_type: "choice", ordered: true, entries: [], check_only_reason: "It decides who may approve a record, so a profile reports it and never changes it for a project.",
    choices: [{ value: "allowed", label: "Allowed" }, { value: "not_allowed", label: "Not allowed" }],
  },
];
export const CONFIGURATION_TYPES: ConfigurationType[] = [
  { key: "requirement", name: "Requirement", names: ["Stakeholder Requirement", "Product Requirement"] },
  { key: "requirement_action", name: "Action", names: ["Verification"] },
];
export const RULE_DEMANDS: RuleDemand[] = [
  {
    requirement: { kind: "module", key: "workflow_capture", sub_component: null, level: "required", enforcement: "lock" }, name: "Workflow Capture",
    level: "required", rules: ["Requirement is shown in a Workflow"], available: true, covered: false,
  },
  {
    requirement: { kind: "type", key: "requirement", sub_component: "Safety Requirement", level: "required", enforcement: "lock" },
    name: "Requirement: Safety Requirement", level: "required", rules: ["Safety Requirement has an Action", "Requirement is shown in a Workflow"],
    available: true, covered: false,
  },
  {
    requirement: { kind: "type", key: "requirement_action", sub_component: "Inspection", level: "warning", enforcement: "check" },
    name: "Action: Inspection", level: "recommended", rules: ["Product Requirement has an Inspection"], available: true, covered: false,
  },
];
export const CONFIGURATION_ROWS: ConfigurationRequirement[] = [
  { kind: "module", key: "compliance", sub_component: null, level: "required", enforcement: "check" },
  { kind: "check", key: "compliance:standard_assigned", sub_component: null, level: "warning", enforcement: "check" },
];
export const CONFIGURATION_SETTING_ROWS: ConfigurationRequirement[] = [
  { kind: "setting", key: "workflow_capture:content_rule", sub_component: null, level: "required", enforcement: "lock", value: "steps_required" },
  { kind: "setting", key: "core:terminology", sub_component: null, level: "warning", enforcement: "apply", value: { stage: "Horizon" } },
];
export const CONFIGURATION_RESULTS: ConfigurationResult[] = [
  {
    kind: "module", key: "compliance", sub_component: null, level: "required", enforcement: "check", name: "Compliance", required: "", current: "",
    sources: ["Assurance profile"], state: "met", failures: [],
  },
  {
    kind: "check", key: "compliance:standard_assigned", sub_component: null, level: "warning", enforcement: "check",
    name: "A compliance standard is assigned", required: "", current: "",
    sources: ["project"], state: "not_met", failures: [{ message: "No compliance standard is assigned to the project.", artefact_type: "project", artefact_id: PROJECT_ID, code: "" }],
  },
  {
    kind: "check", key: "workflow_capture:diagram_present", sub_component: null, level: "required", enforcement: "check",
    name: "Every workflow has a diagram", required: "", current: "",
    sources: ["Assurance profile"], state: "module_off", failures: [{ message: "Workflow Capture is not enabled in this project.", artefact_type: null, artefact_id: null, code: "" }],
  },
];
export const CONFIGURATION_SETTING_RESULTS: ConfigurationResult[] = [
  {
    kind: "setting", key: "workflow_capture:content_rule", sub_component: null, level: "required", enforcement: "lock", name: "Workflow flow check",
    required: "Steps required", current: "Steps optional", sources: ["Assurance profile"], state: "not_met",
    failures: [{ message: "Workflow flow check is Steps optional; Steps required is required.", artefact_type: null, artefact_id: null, code: "" }],
  },
];

export function buildProfileConfiguration(rows: ConfigurationRequirement[] = CONFIGURATION_ROWS, demands: RuleDemand[] = []): ProfileConfiguration {
  return structuredClone({
    rows, rule_demands: demands, types: CONFIGURATION_TYPES.map((t) => ({ ...t })), modules: CONFIGURATION_MODULES.map((m) => ({ ...m })), checks: CONFIGURATION_CHECKS.map((c) => ({ ...c })),
    settings: CONFIGURATION_SETTINGS.map((setting) => ({ ...setting })),
  });
}

export function buildProjectConfiguration(
  canManage = true, own: ConfigurationRequirement[] | null = CONFIGURATION_ROWS, demands: RuleDemand[] = [],
): ProjectConfiguration {
  return structuredClone({
    rule_demands: demands, types: CONFIGURATION_TYPES.map((t) => ({ ...t })),
    can_manage: canManage, own, inherited_from: own ? null : "Programme Atlas",
    effective: (own ?? CONFIGURATION_ROWS).map((requirement, index) => ({
      requirement: { ...requirement }, source: own ? "project" : index === 0 ? "Assurance profile" : "parent_project",
    })),
    results: canManage ? CONFIGURATION_RESULTS.map((r) => ({ ...r })) : [],
    modules: CONFIGURATION_MODULES.map((m) => ({ ...m })), checks: CONFIGURATION_CHECKS.map((c) => ({ ...c })),
    settings: CONFIGURATION_SETTINGS.map((setting) => ({ ...setting })),
  });
}

export const LINK_REVIEW_RECORD_TYPES = [
  { artefact_type: "requirement", label: "Requirement" },
  { artefact_type: "decision", label: "Decision" },
];
export const LINK_REVIEW_LINK_TYPES = [
  { id: "lt-derives", forward_name: "Derives from", reverse_name: "Is source of" },
  { id: "lt-depends", forward_name: "Depends on", reverse_name: "Is needed by" },
];
export const LINK_REVIEW_RULES: LinkReviewRule[] = [
  { artefact_type: "requirement", link_type_id: "lt-derives", review_required: true, not_valid: true, notify: true },
  { artefact_type: null, link_type_id: null, review_required: false, not_valid: false, notify: false },
];

export function buildProfileLinkReview(rules: LinkReviewRule[] = LINK_REVIEW_RULES): ProfileLinkReview {
  return structuredClone({ rules, record_types: LINK_REVIEW_RECORD_TYPES.map((t) => ({ ...t })), link_types: LINK_REVIEW_LINK_TYPES.map((t) => ({ ...t })) });
}

export function buildProjectLinkReview(canManage = true, own: LinkReviewRule[] | null = LINK_REVIEW_RULES): ProjectLinkReview {
  return structuredClone({
    can_manage: canManage, own, inherited_from: own ? null : "Programme Atlas",
    effective: (own ?? LINK_REVIEW_RULES).map((rule, index) => ({ rule: { ...rule }, source: own ? "project" : index === 0 ? "Assurance profile" : "parent_project" })),
    record_types: LINK_REVIEW_RECORD_TYPES.map((t) => ({ ...t })), link_types: LINK_REVIEW_LINK_TYPES.map((t) => ({ ...t })),
  });
}

export function buildProfileReview(): ProfileReview {
  return structuredClone({
    types: [
      { artefact_type: "requirement", label: "Requirement", module_key: "", settings: { interval_days: 90, lead_days: 14, default_owner: DANA } },
      { artefact_type: "risk", label: "Risk", module_key: "risk_management", settings: { interval_days: null, lead_days: null, default_owner: null } },
    ],
  });
}

export function buildProjectReview(canManage = true): ProjectReview {
  return structuredClone({
    can_manage: canManage,
    types: [
      {
        artefact_type: "requirement", label: "Requirement", module_key: "",
        specific: true,
        own: { interval_days: 60, lead_days: 7, default_owner: PMO }, inherited_from: null,
        effective: {
          interval_days: 60, interval_source: "project", lead_days: 14, lead_source: "Assurance profile",
          default_owner: PMO, owner_source: "project",
        },
      },
      {
        artefact_type: "risk", label: "Risk", module_key: "risk_management", own: null, inherited_from: "Programme Atlas", specific: true,
        effective: {
          interval_days: 30, interval_source: "parent_project", lead_days: null, lead_source: null, default_owner: null, owner_source: null,
        },
      },
    ],
  });
}

export const BASELINE_CHECKS: BaselineCheckOption[] = [
  { key: "traceability:required_fields", name: "Required fields", module_key: "traceability", artefact_types: [] },
  { key: "traceability:required_approvals", name: "Required approvals", module_key: "traceability", artefact_types: ["requirement"] },
];
export const BASELINE_TYPES: BaselineType[] = [
  { artefact_type: "requirement", label: "Requirement", module_key: "" },
  { artefact_type: "risk", label: "Risk", module_key: "risk_management" },
];
export const FIELD_OPTIONS: Record<string, BaselineFieldOption[]> = {
  requirement: [{ key: "reasoning", label: "Reasoning" }, { key: "owner", label: "Owner" }],
  risk: [{ key: "statement", label: "Risk statement" }],
};

export const SUBTYPE_OPTIONS: Record<string, string[]> = { requirement: ["Safety", "Operational"] };

export const EMPTY_BASELINE: BaselineSettings = {
  applies_to_stage: true, applies_to_manual: false, applies_to_moves: false, approval_checks: "off", notify_managers: true, checks: [],
  required_fields: [],
};
export const FILLED_BASELINE: BaselineSettings = {
  applies_to_stage: true, applies_to_manual: true, applies_to_moves: false, approval_checks: "off", notify_managers: true,
  checks: ["traceability:required_fields"], required_fields: [{ artefact_type: "requirement", field_key: "reasoning", subtype: null }],
};

export function buildProfileBaseline(settings: BaselineSettings = FILLED_BASELINE): ProfileBaseline {
  return structuredClone({ settings, check_options: BASELINE_CHECKS, types: BASELINE_TYPES, subtype_options: SUBTYPE_OPTIONS });
}

export function buildProjectBaseline(canManage = true, own: BaselineSettings | null = FILLED_BASELINE): ProjectBaseline {
  return structuredClone({
    can_manage: canManage, own, inherited_from: own ? null : "Programme Atlas",
    checks: [
      { key: "traceability:required_fields", name: "Required fields", available: true, stage: true, manual: true, manual_approval: false, automated_approval: false, move: true, sources: ["Assurance profile", "project"] },
      { key: "compliance:evidence", name: null, available: false, stage: true, manual: false, manual_approval: false, automated_approval: false, move: false, sources: ["parent_project"] },
    ],
    required_fields: [
      { artefact_type: "requirement", field_key: "reasoning", field_label: "Reasoning", subtype: "Safety", subtype_available: true, stage: true, manual: true, manual_approval: false, automated_approval: false, move: true, sources: ["project"] },
      { artefact_type: "risk", field_key: "custom_gone", field_label: null, subtype: null, subtype_available: true, stage: true, manual: false, manual_approval: false, automated_approval: false, move: false, sources: ["Assurance profile"] },
    ],
    notify_managers: true, check_options: BASELINE_CHECKS, types: BASELINE_TYPES, field_options: FIELD_OPTIONS, subtype_options: SUBTYPE_OPTIONS,
  });
}

export const PREVIEW_WITH_FAILURES: BaselinePreview = {
  kind: "stage", checks: [{ key: "traceability:required_fields", name: "Required fields" }],
  failures: [
    { check_key: "traceability:required_fields", check_name: "Required fields", artefact_type: "requirement", artefact_id: "r1", code: "REQ-004", message: "Reasoning is empty." },
    { check_key: "traceability:required_fields", check_name: "Required fields", artefact_type: "requirement", artefact_id: "r2", code: "REQ-009", message: "Reasoning is empty." },
  ],
};
export const PREVIEW_CLEAR: BaselinePreview = { kind: "stage", checks: [{ key: "traceability:required_fields", name: "Required fields" }], failures: [] };

/**
 * Answers `api.get` by path prefix (the longest matching prefix wins), so a story names only the reads it needs; any other
 * read rejects, which the components treat as a failed load.
 *
 * @param answers `{path prefix: response}`; a function is called with the path.
 */
export function mockGets(answers: Record<string, unknown | ((path: string) => unknown)>): void {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    const match = Object.keys(answers).filter((prefix) => path.startsWith(prefix)).sort((a, b) => b.length - a.length)[0];
    if (match === undefined) throw new Error(`unmocked GET: ${path}`);
    const answer = answers[match];
    return typeof answer === "function" ? (answer as (p: string) => unknown)(path) : answer;
  });
}
