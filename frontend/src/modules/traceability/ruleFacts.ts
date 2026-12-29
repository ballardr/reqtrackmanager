/**
 * Module: modules/traceability/ruleFacts
 *
 * Whether a rule is in effect, and the wording of its state and of where it is enforced, shared by the rules tables, the
 * diagram and the rule summary.
 *
 * Dependencies: `ruleTypes`.
 */
import { ENFORCEMENT_POINT_LABEL, NOT_ENFORCED_LABEL, type EffectiveRule, type Rule } from "./ruleTypes";

/** A profile's rule, or a project's with what is known of its effect there. */
export type RuleRow = Rule & Partial<EffectiveRule>;

/** Whether a rule asks anything of a record now: it is on, not hidden in the project and in effect there. */
export const asksNow = (rule: RuleRow): boolean => rule.enabled && !rule.hidden && rule.in_effect !== false;

/** Where a Blocking rule refuses something, or why it does not; empty for a lower level. */
export function enforcementText(rule: RuleRow): string {
  if (rule.level !== "required") return "";
  const places = [...(rule.enforced_at ?? []).map((point) => ENFORCEMENT_POINT_LABEL[point]), ...(rule.refuses_moves ? ["Status changes"] : [])];
  if (places.length > 0) return places.join(", ");
  return rule.not_enforced_reason ? `Not enforced: ${NOT_ENFORCED_LABEL[rule.not_enforced_reason]}` : "";
}

/** Whether a rule is evaluated, in one or two words. */
export function stateText(rule: RuleRow): string {
  if (rule.in_effect === false) return "Not in effect";
  if (rule.hidden) return "Hidden";
  if (rule.problems.length > 0) return "Not evaluated";
  return rule.enabled ? "On" : "Off";
}
