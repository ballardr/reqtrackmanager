/**
 * Module: modules/traceability/drawnPolicyFixture
 *
 * A product policy of ten rules as story data: record types narrowed by sub-type, alternatives, recommended links beside
 * required ones and a rule that applies only to a completed record. It holds every element the rules diagram draws.
 *
 * Dependencies: `ruleFixtures`.
 */
import { buildRule, buildRuleOptions } from "./ruleFixtures";
import type { EffectiveRule, RuleNode, RuleOptions, TypeTarget } from "./ruleTypes";

const TYPES: [string, string, string[]][] = [
  ["open_question", "Open Question", []], ["decision", "Decision", ["Product", "Architecture"]], ["stakeholder", "Stakeholder", []],
  ["strategy", "Strategy", ["Product"]], ["requirement", "Requirement", ["Business", "Product"]], ["pain_point", "Pain Point", []],
  ["persona", "Persona", []], ["engagement", "Engagement", []], ["enhancement_request", "Enhancement Request", []],
  ["architecture_diagram", "Architecture Diagram", []], ["architecture_state_machine_diagram", "State Machine Diagram", []],
];

/** What the policy's rules are named from. */
export function buildPolicyOptions(): RuleOptions {
  const options = buildRuleOptions();
  return {
    ...options,
    types: TYPES.map(([artefact_type, label, subtypes]) => ({ artefact_type, label, subtypes, can_be_source: true, available: true })),
    fields: options.fields.map((field) => (
      field.key === "status" ? { ...field, options_by_type: { open_question: [{ value: "completed", label: "Completed" }] } } : field
    )),
    link_types: [{ id: "lt-resolves", forward_name: "Supersedes", reverse_name: "Superseded by" }],
  };
}

const link = (...targets: TypeTarget[]): RuleNode => ({ op: "link", link_types: { mode: "any" }, direction: "outgoing", targets, min: 1 });
const to = (artefact_type: string, subtype?: string): TypeTarget => ({ artefact_type, ...(subtype ? { subtype } : {}) });

/** The policy's rules, all of them switched on. */
export function buildPolicyRules(): EffectiveRule[] {
  const rows: [string, string, string | null, RuleNode, Partial<EffectiveRule>?][] = [
    [
      "Completed questions are superseded by a decision", "open_question", null,
      { ...link(to("decision", "Product")), direction: "incoming", link_types: { mode: "types", ids: ["lt-resolves"] } },
      { applies_when: { op: "condition", field: "status", operator: "equals", value: "completed" } },
    ],
    ["Product decisions name a stakeholder", "decision", "Product", link(to("stakeholder"))],
    ["Product strategies link to a decision", "strategy", "Product", link(to("decision", "Product")), { level: "informational" }],
    [
      "Product requirements have a source", "requirement", "Product",
      link(to("requirement", "Business"), to("strategy", "Product"), to("decision", "Product"), to("pain_point")),
    ],
    ["Pain points come from people", "pain_point", null, link(to("engagement"), to("enhancement_request")), { level: "warning" }],
    ["Pain points name a persona", "pain_point", null, link(to("persona"))],
    ["Enhancement requests name a stakeholder", "enhancement_request", null, link(to("stakeholder"))],
    ["Architecture diagrams have a reason", "architecture_diagram", null, link(to("requirement", "Product"), to("decision", "Architecture"))],
    ["State machine diagrams belong to a diagram", "architecture_state_machine_diagram", null, link(to("architecture_diagram"))],
    ["Architecture decisions serve a requirement", "decision", "Architecture", link(to("requirement", "Product"))],
  ];
  return rows.map(([name, source_type, source_subtype, requires, more], index) => buildRule({
    id: `policy-${index + 1}`, name, source_type, source_type_label: TYPES.find(([key]) => key === source_type)?.[1] ?? source_type,
    source_subtype, requires, sort_order: index, source: "profile", source_name: "Product policy", can_edit: false, ...more,
  }));
}
