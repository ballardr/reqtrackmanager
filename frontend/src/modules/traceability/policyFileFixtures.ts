/**
 * Module: modules/traceability/policyFileFixtures
 *
 * Fixtures of the policy file stories: a policy file, and the plan the server returns for it with one profile of each
 * state, a changed row with its before and after, a refused row, a skipped row and an unmatched project.
 */
import { POLICY_FILE_FORMAT, POLICY_FILE_VERSION } from "./policyFile";
import type { PolicyFile, PolicyPlan } from "./types";

export const POLICY_FILE: PolicyFile = {
  format: POLICY_FILE_FORMAT,
  version: POLICY_FILE_VERSION,
  source: { level: "organisation", project_code: null },
  profiles: [{ name: "Safety critical" }, { name: "Standard review" }],
  own_policies: null,
};

/** The plan for `POLICY_FILE`: a changed profile (a row changes, one is refused), a new profile with a skipped row. */
export const POLICY_PLAN: PolicyPlan = {
  profiles: [
    {
      file_name: "Safety critical", target_name: "Safety critical", owner: "organisation", state: "update", reason: null,
      fields: [{ field: "description", before: "Customer projects", after: "Every project that ships", state: "change", reason: null }],
      reach: [
        { kind: "target", project_code: "HBR", project_name: "Harbour crossing", include_children: true, state: "add", reason: null },
        { kind: "target", project_code: "GONE", project_name: null, include_children: false, state: "unmatched", reason: "No project with this code in the organisation." },
      ],
      rows: [
        {
          policy_key: "traceability:review", policy_name: "Review policy", row_key: "requirement", state: "change",
          before: { kind: "review", artefact_type: "requirement", interval_days: 30 },
          after: { kind: "review", artefact_type: "requirement", interval_days: 14 }, reason: null,
        },
        {
          policy_key: "traceability:baseline", policy_name: "Baseline policy", row_key: "baseline", state: "refused",
          before: null, after: { kind: "baseline", applies_to_manual: true },
          reason: "The profile is Enforced; an existing row is changed on screen, not by a file.",
        },
      ],
      warnings: [],
    },
    {
      file_name: "Standard review", target_name: "Standard review", owner: "organisation", state: "create", reason: null,
      fields: [], reach: [],
      rows: [{
        policy_key: "traceability:required_groups", policy_name: "Required groups", row_key: "org:safety", state: "skipped",
        before: null, after: { kind: "required_group", org_group: "Safety" },
        reason: "Required groups grant access, so they are set on screen by someone who can grant the roles in every project reached.",
      }],
      warnings: ["The profile is Enforced and binds every project it reaches."],
    },
  ],
  own_policies: null,
  warnings: [],
  counts: { profile_create: 1, profile_update: 1, row_change: 1, row_refused: 1, row_skipped: 1 },
  digest: "a".repeat(64),
  can_apply: true,
};
