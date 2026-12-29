/**
 * Module: modules/traceability/ruleFixtures
 *
 * Story data for the traceability rule, status, matrix and coverage screens.
 */
import type {
  ChainView,
  Coverage,
  EffectiveMatrix,
  EffectiveRule,
  GridView,
  Hierarchy,
  MatrixOptions,
  RecordStatus,
  RuleEvaluation,
  RuleOptions,
  TypeStatus,
} from "./ruleTypes";

export const RULE_PROJECT_ID = "p-1";

export function buildRuleOptions(overrides: Partial<RuleOptions> = {}): RuleOptions {
  return {
    types: [
      { artefact_type: "requirement", label: "Requirement", subtypes: ["Stakeholder Requirement", "Project Requirement"], can_be_source: true, available: true,
        move_states: [{ value: "under_review", label: "Under review" }, { value: "approved", label: "Approved" }] },
      { artefact_type: "requirement_action", label: "Action", subtypes: [], can_be_source: true, available: true },
    ],
    fields: [
      { key: "subtype", label: "Sub-type", value_kind: "text", operators: ["equals", "not_equals", "in", "is_set", "is_not_set"], artefact_types: [], options: null, options_by_type: {} },
      { key: "component", label: "Component", value_kind: "text", operators: ["equals", "in"], artefact_types: [], options: [{ value: "Software", label: "Software" }, { value: "Hardware", label: "Hardware" }], options_by_type: {} },
      {
        key: "status", label: "Status", value_kind: "text", operators: ["equals", "not_equals", "in", "is_set", "is_not_set"], artefact_types: [], options: null,
        options_by_type: {
          requirement: [
            { value: "draft", label: "Draft" }, { value: "under_review", label: "Under review" }, { value: "approved", label: "Approved" },
            { value: "withdrawn", label: "Withdrawn" },
          ],
        },
      },
      { key: "requirement_type_rank", label: "Requirement type rank", value_kind: "number", operators: ["equals", "less_than"], artefact_types: ["requirement"], options: null, options_by_type: {} },
    ],
    link_types: [{ id: "lt-1", forward_name: "Derives from", reverse_name: "Is source of" }],
    organization_id: "org-1", project_id: RULE_PROJECT_ID, target_conditions: [],
    levels: ["informational", "warning", "required"],
    max_depth: 4,
    max_nodes: 25,
    ...overrides,
  };
}

/** Rule options that also offer Engagements and the conditions their module registers. */
export function buildEngagementRuleOptions(overrides: Partial<RuleOptions> = {}): RuleOptions {
  const engagement = { artefact_types: ["engagement"] };
  return buildRuleOptions({
    types: [
      ...buildRuleOptions().types,
      { artefact_type: "engagement", label: "Engagement", subtypes: [], can_be_source: true, available: true },
    ],
    target_conditions: [
      {
        ...engagement, key: "engagement_covers_persona", label: "Covers persona", phrase: "covers persona", reference_types: ["persona"],
        help: "Counts only an engagement that covers one of the personas chosen.",
        choices: [{ type: "persona", id: "pe-1", label: "Clinician" }, { type: "persona", id: "pe-2", label: "Nurse" }],
      },
      {
        ...engagement, key: "engagement_facilitated_by", label: "Facilitated by", phrase: "is facilitated by", choices: null,
        help: "Counts only an engagement facilitated by one of the people or groups chosen.",
        reference_types: ["user", "org_group", "project_group"],
      },
      {
        ...engagement, key: "engagement_has_taken_place", label: "Has taken place", phrase: "has taken place", reference_types: [], choices: null,
        help: "Counts only an engagement dated today or earlier.",
      },
    ],
    ...overrides,
  });
}

export function buildMatrixOptions(): MatrixOptions {
  const options = buildRuleOptions();
  return { types: options.types, fields: options.fields, link_types: options.link_types, directions: ["outgoing", "incoming", "either"], max_levels: 5 };
}

/** The choices the templates are made from: every record type they speak of, with the default vocabularies. */
export function buildTemplateOptions({
  requirementTypes = ["Business Requirement", "Stakeholder Requirement", "Project Requirement"],
  linkNames = ["Derives from", "Addresses"],
  unavailable = [] as string[],
  requirementLabel = "Requirement",
}: { requirementTypes?: string[]; linkNames?: string[]; unavailable?: string[]; requirementLabel?: string } = {}): RuleOptions {
  const type = (artefact_type: string, label: string, subtypes: string[] = []) =>
    ({ artefact_type, label, subtypes, can_be_source: true, available: !unavailable.includes(artefact_type) });
  return buildRuleOptions({
    types: [
      type("requirement_action", "Action"), type("decision", "Decision"), type("pain_point", "Pain Point"), type("strategy", "Strategy"),
      type("requirement", requirementLabel, requirementTypes),
    ],
    link_types: linkNames.map((forward_name, index) => ({ id: `lt-${index + 1}`, forward_name, reverse_name: `Reverse of ${forward_name}` })),
  });
}

export function buildMatrixTemplateOptions(): MatrixOptions {
  const { types, fields, link_types } = buildTemplateOptions();
  return { types, fields, link_types, directions: ["outgoing", "incoming", "either"], max_levels: 5 };
}

export function buildRule(overrides: Partial<EffectiveRule> = {}): EffectiveRule {
  return {
    id: "rule-1", name: "Project requirements derive from stakeholders", description: "", source_type: "requirement",
    source_type_label: "Requirement", source_subtype: "Project Requirement", level: "required", enabled: true, sort_order: 0,
    applies_when: null,
    requires: { op: "link", link_types: { mode: "any" }, direction: "outgoing", targets: [{ artefact_type: "requirement", subtype: "Stakeholder Requirement" }], min: 1 },
    enforce_at: null, refuse_link: true, refuse_move: false, refuse_move_states: null,
    problems: [], created_at: "2026-11-01T00:00:00Z", updated_at: "2026-11-01T00:00:00Z", source: "project", source_name: null,
    enforced: false, hidden: false, can_edit: true, can_hide: false, enforced_at: ["stage_baseline"], not_enforced_reason: null, refuses_moves: false,
    ...overrides,
  };
}

export function buildMatrix(overrides: Partial<EffectiveMatrix> = {}): EffectiveMatrix {
  return {
    id: "matrix-1", name: "Requirements to actions", description: "Each requirement with the actions linked to it.",
    definition: {
      rows: { artefact_type: "requirement" },
      levels: [{ label: "", targets: [{ artefact_type: "requirement_action" }], link_types: { mode: "any" }, direction: "either" }],
    },
    sort_order: 0, problems: [], source: "built_in", source_name: null, enforced: false, hidden: false, can_edit: false,
    can_hide: true, grid_available: true, ...overrides,
  };
}

const record = (id: string, code: string, title: string, type = "requirement") =>
  ({ artefact_type: type, record_id: id, code, title, status: null, project_id: RULE_PROJECT_ID });

export function buildChain(title = "Respond within one second"): ChainView {
  return {
    layout: "chain",
    columns: [{ label: "Requirement", artefact_types: ["requirement"] }, { label: "Action", artefact_types: ["requirement_action"] }],
    rows: [
      [
        { record: record("req-1", "REQ-001", title), inherited: false, phrases: [], not_shown: 0 },
        { record: record("act-1", "ACT-001", "Load test", "requirement_action"), inherited: true, phrases: ["Is verified by"], not_shown: 0 },
      ],
      [
        { record: record("req-2", "REQ-002", "Encrypt at rest"), inherited: false, phrases: [], not_shown: 0 },
        { record: null, inherited: false, phrases: [], not_shown: 0 },
      ],
      [
        { record: record("req-3", "REQ-003", "Audit every change"), inherited: false, phrases: [], not_shown: 0 },
        { record: null, inherited: false, phrases: [], not_shown: 2 },
      ],
    ],
    total_rows: 3, gap_rows: 1, first_column_records: 3, offset: 0,
  };
}

export function buildGrid(): GridView {
  return {
    layout: "grid", columns_label: "Action",
    rows: [record("req-1", "REQ-001", "Respond within one second")],
    columns: [record("act-1", "ACT-001", "Load test", "requirement_action")],
    cells: [{ row: 0, column: 0, inherited: true, phrases: ["Is verified by"] }],
    not_shown: {}, unreadable_types: [], total_rows: 1, total_columns: 1, offset: 0, truncated: false,
  };
}

export function buildCoverage(overrides: Partial<Coverage> = {}): Coverage {
  return {
    cross_project_counting: null, links_left_out: false, rules_available: true,
    types: [{
      artefact_type: "requirement", label: "Requirement", total: 4, orphans: 1, percent_linked: 75,
      rules: { applicable: 4, complete: 2, inherited: 0, excepted: 1, incomplete: 1, percent_complete: 50, percent_excepted: 25, rules: [], unevaluated: [] },
    }],
    matrices: [{
      matrix_id: "matrix-1", name: "Requirements to actions", first_column_label: "Requirement", total: 4,
      columns: [{ label: "Action", reached: 3, inherited: 0, missing: 1, percent_reached: 75 }], problems: [],
    }],
    ...overrides,
  };
}

export function buildHierarchy(): Hierarchy {
  const child = { artefact_type: "requirement", label: "Requirement", subtype: "Project Requirement", rank: 2 };
  const parent = { artefact_type: "requirement", label: "Requirement", subtype: "Stakeholder Requirement", rank: 1 };
  return {
    nodes: [child, parent], roots: [parent],
    edges: [{
      child, parent, rule_id: "rule-1", rule_name: "Project requirements derive from stakeholders", level: "required", minimum: 1,
      optional: false, rank_conflict: false, projects: [],
    }],
  };
}

export function buildRecordStatus(overrides: Partial<RecordStatus> = {}): RecordStatus {
  return {
    record_id: "req-1", status: "excepted", highest_level: null, unevaluated_rules: [], cross_project_counting: "viewer", links_left_out: false,
    rules: [
      {
        rule_id: "rule-1", name: "Requirements are verified", level: "required", source: "project", source_name: null, state: "excepted",
        enforced_at: [], not_enforced_reason: "check_not_enabled",
        leaves: [{ path: "", label: "Links to Action", count: 0, confirmed: 0, minimum: 1, maximum: null, state: "unmet", blocking: [], hidden_blocking: 0 }],
        excepted_by: { id: "tex-1", unique_code: "TEX-001", title: "Exception", expires_on: "2027-06-30", rule_changed: false },
      },
      {
        rule_id: "rule-2", name: "Requirements derive from a need", level: "warning", source: "profile", source_name: "Safety", state: "met",
        enforced_at: [], not_enforced_reason: null, excepted_by: null,
        leaves: [{ path: "", label: "Links to Requirement", count: 1, confirmed: 1, minimum: 1, maximum: null, state: "met", blocking: [], hidden_blocking: 0 }],
      },
    ],
    ...overrides,
  };
}

export function buildTypeStatus(overrides: Partial<TypeStatus> = {}): TypeStatus {
  return {
    artefact_type: "requirement", unevaluated_rules: [], cross_project_counting: "viewer", links_left_out: false, total: 2,
    records: [
      { record_id: "req-1", code: "REQ-001", title: "Respond within one second", status: "incomplete", highest_level: "required", applicable: 1, unmet: 1, inherited: 0, excepted: 0 },
      {
        record_id: "req-9", code: "CHILD-REQ-002", title: "Child project requirement", status: "excepted", highest_level: null,
        applicable: 1, unmet: 0, inherited: 0, excepted: 1, from_project_id: "p-2", from_project_name: "Child", from_project_code: "CHILD",
      },
    ],
    ...overrides,
  };
}

export function buildEvaluation(overrides: Partial<RuleEvaluation> = {}): RuleEvaluation {
  const counts = {
    source_total: 5, in_scope: 4, satisfied: 2, inherited: 0, excepted: 1, unsatisfied: 1,
    leaves: [{ path: "", label: "Links to Requirement", met: 2, inherited: 0, unmet: 2 }], problems: [],
  };
  return {
    ...counts, cross_project_counting: "viewer", links_left_out: false,
    projects: [
      { ...counts, project_id: RULE_PROJECT_ID },
      { ...counts, project_id: "p-2", from_project_id: "p-2", from_project_name: "Child" },
    ],
    ...overrides,
  };
}
