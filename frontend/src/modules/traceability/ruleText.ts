/**
 * Module: modules/traceability/ruleText
 *
 * A traceability rule as one sentence: which records it judges, what each must have and what happens to one that does not.
 * The rule form states the rule being written through it, and the rule summary the stored one, so both read the same.
 *
 * Dependencies: `ruleTree.describeNode`.
 */
import { describeNode } from "./ruleTree";
import type { EditorOptions, Rule, RuleLevel } from "./ruleTypes";

const LEVEL_SENTENCE: Record<RuleLevel, string> = {
  informational: "One that does not is reported.",
  warning: "One that does not is highlighted.",
  required: "One that does not can be refused a baseline or an approval.",
};

/** The parts of a rule the sentence states. */
export type SentenceRule = Pick<Rule, "source_type" | "source_subtype" | "applies_when" | "requires" | "level" | "refuse_move" | "refuse_move_states">;

/** The records a rule judges: "Requirement (Product Requirement)". */
export function ruleRecords(rule: Pick<Rule, "source_type" | "source_subtype">, options: EditorOptions): string {
  const label = options.types.find((t) => t.artefact_type === rule.source_type)?.label ?? rule.source_type;
  return rule.source_subtype ? `${label} (${rule.source_subtype})` : label;
}

/**
 * @param rule A complete rule.
 * @param options What its parts are named from.
 * @returns The rule in words.
 */
export function ruleSentence(rule: SentenceRule, options: EditorOptions): string {
  const where = rule.applies_when ? ` where ${describeNode(rule.applies_when, options, rule.source_type)}` : "";
  const first = `Every ${ruleRecords(rule, options)}${where} must have ${describeNode(rule.requires, options, rule.source_type)}.`;
  const moves = rule.level === "required" && rule.refuse_move ? ` ${moveSentence(rule, options)}` : "";
  return `${first} ${LEVEL_SENTENCE[rule.level]}${moves}`;
}

/** What the rule refuses when a status changes; no status named is every forward change. */
function moveSentence(rule: SentenceRule, options: EditorOptions): string {
  const known = options.types.find((t) => t.artefact_type === rule.source_type)?.move_states ?? [];
  const statuses = (rule.refuse_move_states ?? []).map((value) => known.find((s) => s.value === value)?.label ?? value);
  return statuses.length > 0 ? `It is refused a change to ${statuses.join(" or ")}.` : "It is refused every forward change of status.";
}
