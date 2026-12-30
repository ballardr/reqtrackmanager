/**
 * Module: modules/traceability/approvalFixtures
 *
 * Fixture data of the approval and lifecycle screens' stories: the roles an organisation offers, and a profile's and a
 * project's approval and lifecycle policy built from them.
 *
 * A builder returns its own copy of every nested object, so a story that changes a value leaves the other stories alone.
 */
import type {
  ApprovalPolicyOut,
  ApproverGroupOut,
  ApproverRoleOption,
  ProfileApproval,
  ProfileLifecycle,
  ProfileStageWorkflow,
  ProjectApproval,
} from "./types";

export const ROLE_OPTIONS: ApproverRoleOption[] = [
  { kind: "project", key: "project_manager", label: "Project Manager", scope: "project" },
  { kind: "project", key: "project_administrator", label: "Project Administrator", scope: "project" },
  { kind: "module", key: "traceability:governance_manager", label: "Governance Manager", scope: "project" },
  { kind: "custom", key: "role-qa", label: "Quality Lead", scope: "org" },
];

export const REQUIREMENT_TYPES = ["Business Requirement", "Project Requirement"];

export const GROUP_OPTIONS: ApproverGroupOut[] = [
  { kind: "org_group", id: "group-safety", name: "Safety team", member_count: 3 },
  { kind: "org_group", id: "group-empty", name: "Review board", member_count: 0 },
];

/** One owner's approval policy, naming nobody unless overridden. */
export function approvalPolicy(overrides: Partial<ApprovalPolicyOut> = {}): ApprovalPolicyOut {
  return { roles: [], groups: [], only_these_may_approve: false, covers_change_requests: true, ...overrides };
}

/** A profile's approval policy: the Decision has one added approver, the Requirement none. */
export function profileApproval(overrides: Partial<ProfileApproval> = {}): ProfileApproval {
  return structuredClone({
    role_options: ROLE_OPTIONS,
    group_options: GROUP_OPTIONS,
    types: [
      { artefact_type: "requirement", label: "Requirement", module_key: "", policy: null, subtypes: [], subtype_options: REQUIREMENT_TYPES },
      {
        artefact_type: "decision", label: "Decision", module_key: "decisions",
        policy: approvalPolicy({ roles: [{ kind: "custom", key: "role-qa", label: "Quality Lead" }] }),
        subtypes: [], subtype_options: [],
      },
    ],
    ...overrides,
  });
}

/** A profile whose Requirement policy has one row limited to the Business Requirement type. */
export function profileApprovalWithSubtype(): ProfileApproval {
  const base = profileApproval();
  return structuredClone({
    ...base,
    types: base.types.map((type) => type.artefact_type === "requirement" ? {
      ...type,
      policy: approvalPolicy({ roles: [{ kind: "project", key: "project_manager", label: "Project Manager" }] }),
      subtypes: [{
        subtype: "Business Requirement",
        policy: approvalPolicy({ groups: [GROUP_OPTIONS[0]], only_these_may_approve: true }),
      }],
    } : type),
  });
}

/** A project's approval policy: its own row for the Decision, the parent's for the Requirement. */
export function projectApproval(overrides: Partial<ProjectApproval> = {}): ProjectApproval {
  const open = { only_these_may_approve: false, restricted_by: [], covers_change_requests: false, no_approver: false };
  return structuredClone({
    can_manage: true,
    role_options: ROLE_OPTIONS,
    group_options: GROUP_OPTIONS,
    types: [
      {
        artefact_type: "requirement", label: "Requirement", module_key: "", specific: true, own: null, inherited_from: "Programme Alpha", ...open,
        subtypes: [], subtype_options: REQUIREMENT_TYPES,
        effective: [
          {
            role: { kind: "project", key: "project_manager", label: "Project Manager" }, group: null,
            sources: ["parent_project", "Regulated work"], applies: true,
          },
        ],
      },
      {
        artefact_type: "decision", label: "Decision", module_key: "decisions", specific: true, ...open,
        own: approvalPolicy({ roles: [{ kind: "custom", key: "role-qa", label: "Quality Lead" }] }), inherited_from: null,
        effective: [{ role: { kind: "custom", key: "role-qa", label: "Quality Lead" }, group: null, sources: ["project"], applies: true }],
        subtypes: [], subtype_options: [],
      },
      {
        artefact_type: "strategy", label: "Strategy", module_key: "context_strategy", specific: true, own: null, inherited_from: null, effective: [],
        subtypes: [], subtype_options: [], ...open,
      },
    ],
    ...overrides,
  });
}

/** A project whose Requirement has a policy of its own limited to the Business Requirement type, and one that is no longer listed. */
export function projectApprovalWithSubtypes(): ProjectApproval {
  const base = projectApproval();
  const qa = { kind: "custom" as const, key: "role-qa", label: "Quality Lead" };
  const limited = {
    inherited_from: null, only_these_may_approve: true, restricted_by: ["project"], covers_change_requests: false, no_approver: false,
  };
  return structuredClone({
    ...base,
    types: base.types.map((type) => type.artefact_type === "requirement" ? {
      ...type,
      subtypes: [
        {
          subtype: "Business Requirement", own: approvalPolicy({ roles: [qa], only_these_may_approve: true }), available: true,
          effective: [{ role: qa, group: null, sources: ["project"], applies: true }], ...limited,
        },
        { subtype: "Retired Requirement", own: null, available: false, effective: [], ...limited, inherited_from: "Programme Alpha" },
      ],
    } : type),
  });
}

/** A project whose Risk may be approved only by an empty group a profile names, so nobody can. */
export function restrictedProjectApproval(): ProjectApproval {
  return structuredClone(projectApproval({
    types: [
      {
        artefact_type: "risk", label: "Risk", module_key: "risk_management", specific: true, own: null, inherited_from: null,
        subtypes: [], subtype_options: [], only_these_may_approve: true, restricted_by: ["Regulated work"], covers_change_requests: false, no_approver: true,
        effective: [
          { role: null, group: GROUP_OPTIONS[1], sources: ["Regulated work"], applies: true },
          { role: { kind: "custom", key: "role-qa", label: "Quality Lead" }, group: null, sources: ["project"], applies: false },
        ],
      },
    ],
  }));
}

/** A profile's lifecycle policy: the Requirement requires Reviewed, the Risk requires nothing. */
export function profileLifecycle(overrides: Partial<ProfileLifecycle> = {}): ProfileLifecycle {
  return {
    skip_forbidden: false,
    types: [
      {
        artefact_type: "requirement", label: "Requirement", module_key: "",
        states: [{ key: "reviewed", label: "Reviewed" }], required: ["reviewed"],
      },
      {
        artefact_type: "risk", label: "Risk", module_key: "risk_management",
        states: [{ key: "assessed", label: "Assessed" }, { key: "treated", label: "Treated" }], required: [],
      },
    ],
    stale: [],
    stale_types: [
      { artefact_type: "*", label: "Every record type", can_abandon: true },
      { artefact_type: "requirement", label: "Requirement", can_abandon: true },
      { artefact_type: "risk", label: "Risk", can_abandon: true },
    ],
    stale_reasons: [{ id: "reason-1", name: "Lapsed" }],
    ...overrides,
  };
}

/** A profile's stage workflow policy with two organisation workflows to choose from. */
export function profileStageWorkflow(overrides: Partial<ProfileStageWorkflow> = {}): ProfileStageWorkflow {
  return {
    workflow_id: null, workflow_name: null, mode: "default",
    options: [{ id: "wf-1", name: "Standard delivery" }, { id: "wf-2", name: "Regulated delivery" }],
    ...overrides,
  };
}
