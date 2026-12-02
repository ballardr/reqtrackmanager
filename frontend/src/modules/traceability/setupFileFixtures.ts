/**
 * Module: modules/traceability/setupFileFixtures
 *
 * Fixtures of the setup file stories: the sections a level can carry (one unavailable), a setup file with a switches, a
 * governance policy and a project control section, and the plan the server returns for it with a changed, a removed, a refused
 * and a kept row, a skipped section and the policy section's own plan.
 */
import { POLICY_FILE, POLICY_PLAN } from "./policyFileFixtures";
import { SETUP_FILE_FORMAT, SETUP_FILE_MODULE, SETUP_FILE_VERSION } from "./setupFile";
import type { SetupFile, SetupPlan, SetupSection } from "./types";

export const SETUP_SECTIONS: SetupSection[] = [
  { key: "traceability:switches", name: "Module and part switches", description: "Whether the module and each of its parts are switched on.", available: true, reason: null },
  { key: "traceability:policy", name: "Governance policy", description: "Governance profiles with their reach, exemptions and every kind of policy row.", available: true, reason: null },
  {
    key: "traceability:project_control", name: "Control of what projects define", description: "Which kinds of policy projects may define, with the exempt projects.",
    available: false, reason: "Changing this needs the right to manage the organisation's traceability.",
  },
];

/** A setup file carrying the three sections of `SETUP_SECTIONS`; the policy section is `POLICY_FILE`. */
export const SETUP_FILE: SetupFile = {
  format: SETUP_FILE_FORMAT,
  version: SETUP_FILE_VERSION,
  module: SETUP_FILE_MODULE,
  source: { level: "organisation", project_code: null },
  sections: {
    "traceability:switches": [{ key: "traceability_rules", on: true }],
    "traceability:policy": POLICY_FILE,
    "traceability:project_control": [],
  },
  omitted: {},
};

/** The plan for `SETUP_FILE`: a changed section with every row state, the policy section's plan and a skipped section. */
export const SETUP_PLAN: SetupPlan = {
  replace: false,
  sections: [
    {
      key: "traceability:switches", name: "Module and part switches", description: "", state: "update", reason: null, warnings: [], detail: null,
      rows: [
        { key: "traceability_rules", label: "Traceability rules", state: "change", before: { kind: "part", on: false }, after: { kind: "part", on: true }, reason: null },
        { key: "approval_policies", label: "Approval policies", state: "create", before: null, after: { kind: "part", on: true }, reason: null },
        { key: "baseline_policies", label: "Baseline policies", state: "refused", before: null, after: { kind: "part", on: true }, reason: "The module's baseline part is not available here." },
        { key: "review_policies", label: "Review policies", state: "keep", before: { kind: "part", on: true }, after: null, reason: null },
        { key: "governance_health", label: "Governance health", state: "unchanged", before: { kind: "part", on: true }, after: { kind: "part", on: true }, reason: null },
      ],
    },
    {
      key: "traceability:policy", name: "Governance policy", description: "", state: "update", reason: null, rows: [], warnings: [],
      detail: POLICY_PLAN as unknown as Record<string, unknown>,
    },
    {
      key: "traceability:project_control", name: "Control of what projects define", description: "", state: "skipped",
      reason: "Changing this needs the right to manage the organisation's traceability.", rows: [], warnings: [], detail: null,
    },
  ],
  warnings: ["The section 'nothing:here' is not available at this level here and was not imported."],
  counts: { section_update: 2, section_skipped: 1, row_change: 1, row_create: 1, row_refused: 1, row_keep: 1, row_unchanged: 1 },
  digest: "b".repeat(64),
  can_apply: true,
};

/** `SETUP_PLAN` as a Replace import would show it: the kept row is removed. */
export const SETUP_REPLACE_PLAN: SetupPlan = {
  ...SETUP_PLAN,
  replace: true,
  sections: SETUP_PLAN.sections.map((section) => section.key !== "traceability:switches" ? section : {
    ...section,
    rows: section.rows.map((row) => row.state === "keep" ? { ...row, state: "remove" as const } : row),
  }),
  counts: { ...SETUP_PLAN.counts, row_keep: 0, row_remove: 1 },
};
