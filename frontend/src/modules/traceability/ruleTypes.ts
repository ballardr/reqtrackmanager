/**
 * Module: modules/traceability/ruleTypes
 *
 * TypeScript shapes and label maps of traceability rules, record status, matrices and coverage, mirroring
 * `backend/app/modules/traceability/{rule_schemas,matrix_schemas,enums}.py`. Every enum value shown to a person goes
 * through a label map here (docs/ux-style-guide.md, Principle 12).
 *
 * Dependencies: `api/types` (badge tones), `api/projectScope`.
 */
import type { ProjectScopedRow } from "../../api/projectScope";
import type { RefusalBlocker } from "../../api/refusal";
import type { BadgeTone, PrincipalType } from "../../api/types";

export type RuleLevel = "informational" | "warning" | "required";

export const RULE_LEVEL_LABEL: Record<RuleLevel, string> = {
  informational: "Note",
  warning: "Warning",
  required: "Blocking",
};

export const RULE_LEVEL_TONE: Record<RuleLevel, BadgeTone> = { informational: "muted", warning: "warning", required: "danger" };

/** Whether a record meets a rule or one of its requirements. */
export type TraceabilityState = "met" | "inherited" | "excepted" | "unmet";

export const TRACEABILITY_STATE_LABEL: Record<TraceabilityState, string> = {
  met: "Met",
  inherited: "Inherited",
  excepted: "Excepted",
  unmet: "Not met",
};

export const TRACEABILITY_STATE_TONE: Record<TraceabilityState, BadgeTone> = {
  met: "accent", inherited: "warning", excepted: "info", unmet: "danger",
};

/** A record's standing against every rule that applies to it. */
export type RecordStatusValue = "complete" | "excepted" | "inherited" | "incomplete" | "not_applicable";

export const RECORD_STATUS_LABEL: Record<RecordStatusValue, string> = {
  complete: "Complete",
  excepted: "Excepted",
  inherited: "Inherited",
  incomplete: "Incomplete",
  not_applicable: "Not applicable",
};

export const RECORD_STATUS_TONE: Record<RecordStatusValue, BadgeTone> = {
  complete: "accent", excepted: "info", inherited: "warning", incomplete: "danger", not_applicable: "muted",
};

export const RECORD_STATUS_HELP = [
  "How the record stands against the traceability rules that apply to it.",
  "Complete: every rule is met.",
  "Excepted: a rule is not met and an approved exception covers it.",
  "Inherited: a rule is met only through links carried over from another record, which no person has confirmed.",
  "Incomplete: a rule is not met.",
  "Not applicable: no rule applies.",
].join("\n");

/** Whose access counted the links into parent and child projects. */
export type StatusCounting = "viewer" | "everyone";

export type EnforcementPoint = "stage_baseline" | "manual_baseline" | "manual_approval" | "automated_approval";

export const ENFORCEMENT_POINT_LABEL: Record<EnforcementPoint, string> = {
  stage_baseline: "Stage baselines",
  manual_baseline: "Manual baselines",
  manual_approval: "Manual approvals",
  automated_approval: "Automated approvals",
};

/** Every point a Blocking rule can be enforced at, in the order the screens list them. */
export const ENFORCEMENT_POINTS: readonly EnforcementPoint[] = ["stage_baseline", "manual_baseline", "manual_approval", "automated_approval"];

export type NotEnforcedReason =
  | "baseline_policies_off" | "check_not_enabled" | "type_not_covered" | "rule_not_active" | "cross_project_off"
  | "rule_points_not_running";

export const NOT_ENFORCED_LABEL: Record<NotEnforcedReason, string> = {
  baseline_policies_off: "Baseline policies are off",
  check_not_enabled: "The baseline policy does not run the traceability check",
  type_not_covered: "No enabled check covers this record type",
  rule_not_active: "The rule is switched off or hidden",
  cross_project_off: "The rule needs cross-project traceability, which is off",
  rule_points_not_running: "The baseline policy does not run the check at any point the rule is enforced at",
};

/** Where a rule or a matrix in effect comes from. */
export type DefinitionSource = "built_in" | "profile" | "project" | "parent_project";

export const DEFINITION_SOURCE_LABEL: Record<DefinitionSource, string> = {
  built_in: "Built in",
  profile: "Profile",
  project: "This project",
  parent_project: "Parent project",
};

/** The source of a definition with its owner's name: "Profile: Safety". */
export function sourceText(source: DefinitionSource, name: string | null): string {
  return name ? `${DEFINITION_SOURCE_LABEL[source]}: ${name}` : DEFINITION_SOURCE_LABEL[source];
}

export type LinkProject = "this_project" | "parent_project" | "child_project";

export const LINK_PROJECT_LABEL: Record<LinkProject, string> = {
  this_project: "This project",
  parent_project: "Parent project",
  child_project: "Child project",
};

export const LINK_PROJECTS: readonly LinkProject[] = ["this_project", "parent_project", "child_project"];

export type LinkTypeMode = "any" | "untyped" | "types";

export const LINK_TYPE_MODE_LABEL: Record<LinkTypeMode, string> = {
  any: "Any link",
  untyped: "Untyped links only",
  types: "Chosen link types",
};

export type LinkDirection = "outgoing" | "incoming" | "either";

export const LINK_DIRECTION_LABEL: Record<LinkDirection, string> = {
  outgoing: "From the record",
  incoming: "To the record",
  either: "Either direction",
};

export type ConditionOperator =
  | "equals" | "not_equals" | "in" | "is_set" | "is_not_set"
  | "less_than" | "less_or_equal" | "greater_than" | "greater_or_equal";

export const OPERATOR_LABEL: Record<ConditionOperator, string> = {
  equals: "is",
  not_equals: "is not",
  in: "is one of",
  is_set: "has a value",
  is_not_set: "has no value",
  less_than: "is less than",
  less_or_equal: "is at most",
  greater_than: "is greater than",
  greater_or_equal: "is at least",
};

export const VALUELESS_OPERATORS: readonly ConditionOperator[] = ["is_set", "is_not_set"];

/** Who owns the record at the other end of a link. */
export type OwnerScope = "any" | "organisation" | "project";

export const OWNER_SCOPE_LABEL: Record<OwnerScope, string> = {
  any: "Any owner",
  organisation: "Organisation",
  project: "Project",
};

/** Whether the record at the other end of a link has passed its approval. */
export type ApprovalCondition = "any" | "approved" | "not_approved";

export const APPROVAL_CONDITION_LABEL: Record<ApprovalCondition, string> = {
  any: "Any state",
  approved: "Approved",
  not_approved: "Not approved",
};

/** A record, person or group a target condition names; `label` and `exists` are filled in for display and ignored by the server. */
export interface ConditionReference {
  type: string;
  id: string;
  label?: string;
  exists?: boolean;
}

/** The kinds of reference that are a person or a group rather than a record. */
export const PRINCIPAL_REFERENCE_TYPES: readonly string[] = ["user", "org_group", "project_group"] satisfies PrincipalType[];

/** A registered condition on the record at the other end of a link; any one of its references is enough. */
export interface TargetCondition {
  key: string;
  references?: ConditionReference[] | null;
}

/** A condition a rule may put on a linked record of the listed types, as its module registers it. */
export interface TargetConditionOption {
  key: string;
  label: string;
  help: string;
  /** Completes "a record that ...". */
  phrase: string;
  artefact_types: string[];
  /** What it may name; empty for a condition that names nothing. */
  reference_types: string[];
  /** The records it may name; `null` for a condition that names nothing or names people and groups. */
  choices: ConditionReference[] | null;
}

/**
 * A record type, optionally narrowed to a sub-type, to who owns it, to whether it has passed its approval and to the
 * conditions its module registers, every one of which must hold.
 */
export interface TypeTarget {
  artefact_type: string;
  subtype?: string | null;
  owner_scope?: OwnerScope | null;
  approval?: ApprovalCondition | null;
  conditions?: TargetCondition[] | null;
}

export interface LinkTypesChoice {
  mode: LinkTypeMode;
  ids?: string[] | null;
}

/** One part of a rule tree, as the API carries it. */
export interface RuleNode {
  op: "all" | "any" | "not" | "condition" | "link";
  children?: RuleNode[];
  child?: RuleNode;
  field?: string;
  operator?: ConditionOperator;
  value?: string | number | Array<string | number> | null;
  link_types?: LinkTypesChoice;
  direction?: "outgoing" | "incoming";
  targets?: TypeTarget[];
  min?: number;
  max?: number | null;
  label?: string;
  projects?: LinkProject[];
}

export interface Rule {
  id: string;
  name: string;
  description: string;
  source_type: string;
  source_type_label: string;
  source_subtype: string | null;
  level: RuleLevel;
  enabled: boolean;
  sort_order: number;
  applies_when: RuleNode | null;
  requires: RuleNode;
  /** The points a Blocking rule is enforced at; `null` for every point the baseline policy enables. */
  enforce_at: EnforcementPoint[] | null;
  /** A link that would take a requirement past its maximum is refused when it is made (a Blocking rule only). */
  refuse_link: boolean;
  /** A forward change of status is refused while the record does not meet the rule (a Blocking rule only). */
  refuse_move: boolean;
  /** The statuses whose entry is checked; `null` for every forward change. */
  refuse_move_states: string[] | null;
  problems: string[];
  created_at: string;
  updated_at: string;
}

export interface EffectiveRule extends Rule {
  source: DefinitionSource;
  source_name: string | null;
  enforced: boolean;
  hidden: boolean;
  can_edit: boolean;
  can_hide: boolean;
  enforced_at: EnforcementPoint[];
  not_enforced_reason: NotEnforcedReason | null;
  /** Whether a forward change of status is refused in this project for a record that does not meet the rule. */
  refuses_moves: boolean;
  /** `false` for the project's own rule kept without effect while it may not define rules. */
  in_effect?: boolean;
}

export interface ProjectRules {
  can_manage: boolean;
  rules: EffectiveRule[];
}

export interface RuleValues {
  name: string;
  description: string;
  source_type: string;
  source_subtype: string | null;
  level: RuleLevel;
  enabled: boolean;
  applies_when: RuleNode | null;
  requires: RuleNode;
  enforce_at?: EnforcementPoint[] | null;
  /** Defaults to `true` for a new rule. */
  refuse_link?: boolean;
  /** Defaults to `false` for a new rule. */
  refuse_move?: boolean;
  refuse_move_states?: string[] | null;
}

/** One value a condition may name: the stored value and its label. */
export interface RuleChoice {
  value: string;
  label: string;
}

export interface FieldOption {
  key: string;
  label: string;
  value_kind: "text" | "number";
  operators: ConditionOperator[];
  artefact_types: string[];
  /** The closed set of values, or null when any value may be typed (or the choices depend on the record type). */
  options: RuleChoice[] | null;
  /** For a property whose values depend on the record type (a status): the choices of each type that has any. */
  options_by_type: Record<string, RuleChoice[]>;
}

export interface TypeOption {
  artefact_type: string;
  label: string;
  subtypes: string[];
  can_be_source: boolean;
  /** The module serving the type is in effect for the owner. */
  available: boolean;
  /** The statuses a record of the type moves forward into; none for a type with no forward change of status. */
  move_states?: RuleChoice[];
}

export interface LinkTypeOption {
  id: string;
  forward_name: string;
  reverse_name: string;
}

/** What a rule or matrix editor may name. */
export interface EditorOptions {
  types: TypeOption[];
  fields: FieldOption[];
  link_types: LinkTypeOption[];
  /** The conditions a rule may put on a linked record; a matrix has none. */
  target_conditions?: TargetConditionOption[];
  organization_id?: string;
  project_id?: string | null;
}

export interface RuleOptions extends EditorOptions {
  organization_id: string;
  /** The project whose rule it is; `null` for a rule of an organisation's profile. */
  project_id: string | null;
  target_conditions: TargetConditionOption[];
  levels: RuleLevel[];
  max_depth: number;
  max_nodes: number;
}

export interface RuleLeafCount {
  path: string;
  label: string;
  met: number;
  inherited: number;
  unmet: number;
}

export interface RuleCounts {
  source_total: number;
  in_scope: number;
  satisfied: number;
  inherited: number;
  excepted: number;
  unsatisfied: number;
  leaves: RuleLeafCount[];
  problems: string[];
}

export interface RuleProjectCounts extends RuleCounts, ProjectScopedRow {
  project_id: string;
}

export interface RuleEvaluation extends RuleCounts {
  cross_project_counting: StatusCounting | null;
  /** A link into a parent or child project was not counted because the viewer may not open the record it leads to. */
  links_left_out: boolean;
  projects: RuleProjectCounts[];
}

export interface LeafStatus {
  path: string;
  label: string;
  count: number;
  confirmed: number;
  minimum: number;
  maximum: number | null;
  state: TraceabilityState;
  /** For a requirement that is not met, the linked records in the way that the caller may open. */
  blocking: RefusalBlocker[];
  /** How many records in the way are not named because the caller may not open them. */
  hidden_blocking: number;
}

export interface CoveringException {
  id: string;
  unique_code: string;
  title: string;
  expires_on: string | null;
  rule_changed: boolean;
}

export interface RuleStatus {
  rule_id: string;
  name: string;
  level: RuleLevel;
  source: DefinitionSource;
  source_name: string | null;
  state: TraceabilityState;
  enforced_at: EnforcementPoint[];
  not_enforced_reason: NotEnforcedReason | null;
  /** Whether a link that would break the rule is refused when it is made. */
  refuses_links?: boolean;
  /** Whether a forward change of status is refused while the record does not meet the rule. */
  refuses_moves?: boolean;
  /** The labels of the statuses whose entry is checked; `null` for every forward change. */
  refuse_move_states?: string[] | null;
  leaves: LeafStatus[];
  excepted_by: CoveringException | null;
}

export interface RecordStatus {
  record_id: string;
  status: RecordStatusValue;
  highest_level: RuleLevel | null;
  rules: RuleStatus[];
  unevaluated_rules: string[];
  cross_project_counting: StatusCounting | null;
  /** A link into a parent or child project was not counted because the viewer may not open the record it leads to. */
  links_left_out: boolean;
}

export interface RecordStatusSummary extends ProjectScopedRow {
  record_id: string;
  code: string;
  title: string;
  status: RecordStatusValue;
  highest_level: RuleLevel | null;
  applicable: number;
  unmet: number;
  inherited: number;
  excepted: number;
}

export interface TypeStatus {
  artefact_type: string;
  records: RecordStatusSummary[];
  /** The records matching the request, across every page. */
  total: number;
  unevaluated_rules: string[];
  cross_project_counting: StatusCounting | null;
  /** A link into a parent or child project was not counted because the viewer may not open the record it leads to. */
  links_left_out: boolean;
}

/** How the server orders a page of record statuses. */
export type StatusSort = "code" | "title" | "status" | "level" | "unmet" | "inherited" | "excepted";

/** A page of record statuses: its filter, order and rows. */
export interface StatusPageQuery {
  status?: RecordStatusValue | null;
  sort?: StatusSort;
  order?: "asc" | "desc";
  limit: number;
  offset: number;
}

export interface HierarchyNode {
  artefact_type: string;
  label: string;
  subtype: string | null;
  rank: number | null;
}

export interface HierarchyEdge {
  child: HierarchyNode;
  parent: HierarchyNode;
  rule_id: string;
  rule_name: string;
  level: RuleLevel;
  minimum: number;
  optional: boolean;
  rank_conflict: boolean;
  projects: LinkProject[];
}

export interface Hierarchy {
  nodes: HierarchyNode[];
  edges: HierarchyEdge[];
  roots: HierarchyNode[];
}

// --- Matrices and coverage --------------------------------------------------------------------------------------

export type MatrixLayout = "chain" | "grid";

export const MATRIX_LAYOUT_LABEL: Record<MatrixLayout, string> = { chain: "Chain table", grid: "Grid" };

export interface MatrixRows {
  artefact_type: string;
  subtype?: string | null;
  applies_when?: RuleNode | null;
}

export interface MatrixLevel {
  targets: TypeTarget[];
  link_types: LinkTypesChoice;
  direction: LinkDirection;
  label: string;
  projects?: LinkProject[] | null;
}

export interface MatrixDefinition {
  rows: MatrixRows;
  levels: MatrixLevel[];
}

export interface Matrix {
  id: string;
  name: string;
  description: string;
  definition: MatrixDefinition;
  sort_order: number;
  problems: string[];
  created_at: string;
  updated_at: string;
}

export interface EffectiveMatrix extends Omit<Matrix, "created_at" | "updated_at"> {
  source: DefinitionSource;
  source_name: string | null;
  enforced: boolean;
  hidden: boolean;
  can_edit: boolean;
  can_hide: boolean;
  grid_available: boolean;
  /** `false` for the project's own matrix kept without effect while it may not define matrices. */
  in_effect?: boolean;
}

export interface ProjectMatrices {
  can_manage: boolean;
  matrices: EffectiveMatrix[];
}

export interface MatrixValues {
  name: string;
  description: string;
  definition: MatrixDefinition;
}

export interface MatrixOptions extends EditorOptions {
  directions: LinkDirection[];
  max_levels: number;
}

export interface MatrixRecord {
  artefact_type: string;
  record_id: string;
  code: string;
  title: string;
  status: string | null;
  project_id: string | null;
}

export interface ChainCell {
  record: MatrixRecord | null;
  inherited: boolean;
  phrases: string[];
  not_shown: number;
}

export interface ChainView {
  layout: "chain";
  columns: { label: string; artefact_types: string[] }[];
  rows: ChainCell[][];
  total_rows: number;
  gap_rows: number;
  first_column_records: number;
  offset: number;
}

export interface GridView {
  layout: "grid";
  columns_label: string;
  rows: MatrixRecord[];
  columns: MatrixRecord[];
  cells: { row: number; column: number; inherited: boolean; phrases: string[] }[];
  not_shown: Record<string, number>;
  unreadable_types: string[];
  total_rows: number;
  total_columns: number;
  offset: number;
  truncated: boolean;
}

export type MatrixView = ChainView | GridView;

export interface RuleCoverage {
  rule_id: string;
  name: string;
  level: RuleLevel;
  in_scope: number;
  met: number;
  inherited: number;
  excepted: number;
  unmet: number;
}

export interface TypeCoverage {
  artefact_type: string;
  label: string;
  total: number;
  orphans: number;
  percent_linked: number | null;
  rules: {
    applicable: number;
    complete: number;
    inherited: number;
    excepted: number;
    incomplete: number;
    percent_complete: number | null;
    percent_excepted: number | null;
    rules: RuleCoverage[];
    unevaluated: string[];
  } | null;
}

export interface MatrixCoverage {
  matrix_id: string;
  name: string;
  first_column_label: string;
  total: number;
  columns: { label: string; reached: number; inherited: number; missing: number; percent_reached: number | null }[];
  problems: string[];
}

export interface Coverage {
  cross_project_counting: StatusCounting | null;
  /** A link into a parent or child project was not counted because the viewer may not open the record it leads to. */
  links_left_out: boolean;
  rules_available: boolean;
  types: TypeCoverage[];
  matrices: MatrixCoverage[];
}
