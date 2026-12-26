/** Module: modules/traceability/definitionFixtures. Story data for the control of project policy. */
import type { DefinitionControl, DefinitionPreview } from "./definitionApi";

const KINDS = [
  ["lifecycle", "lifecycle settings"], ["stage_workflow", "stage workflows"], ["approval", "approval policy"],
  ["review", "review policy"], ["baseline", "baseline policy"], ["traceability_rule", "traceability rules"],
  ["traceability_matrix", "traceability matrices"], ["governance_profile", "governance profiles"],
] as const;

/** Every kind allowed by the general setting, with no exemption, for a person who manages every kind. */
export function buildDefinitionControl(overrides: Partial<DefinitionControl> = {}): DefinitionControl {
  return {
    general: { allowed: true, inherit: false, can_change: true },
    settings: KINDS.map(([kind, label]) => ({ kind, label, own: false, allowed: true, inherit: false, can_change: true, inheritable: kind !== "governance_profile" })),
    exemptions: [],
    ...overrides,
  };
}

export const DEFINITION_EXEMPTION: DefinitionControl["exemptions"][number] = {
  project_id: "proj-2", project_name: "Signalling upgrade", project_code: "SIG", allows: true, include_children: true, inherit: false,
  kinds: ["approval", "traceability_rule"], reason: "Safety case needs its own approvers.",
};

export const NOTHING_CHANGES: DefinitionPreview = { changes: [], switched_on: [], access: [] };

export const APPROVAL_STOPS: DefinitionPreview = {
  changes: [
    {
      project_id: "proj-1", project_name: "Harbour crossing", kind: "approval", label: "approval policy",
      items: ["Requirement"], was_from: "Harbour crossing", now_from: null,
    },
    {
      project_id: "proj-3", project_name: "Depot refit", kind: "review", label: "review policy", items: ["Requirement"],
      was_from: "Harbour programme", now_from: null,
    },
  ],
  switched_on: [{ project_id: "proj-3", project_name: "Depot refit", part: "Review policies" }],
  access: [],
};
