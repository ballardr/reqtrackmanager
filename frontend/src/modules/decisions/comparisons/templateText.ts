/**
 * Module: modules/decisions/comparisons/templateText
 *
 * A comparison type's template in words, its starting values, and a comparison's criteria as a template.
 *
 * Design decisions: a template carries an importance only in the form its weighting method uses, as the server requires, so a
 * weight or a place the method calculates or ignores is left out, and so is the equal weight of a criterion nobody has weighted.
 *
 * External dependencies: none.
 */
import { settingsOf, usedSettings } from "./criterionSettings";
import { amount, SCORING_MODE_LABEL, WEIGHTING_METHOD_LABEL } from "./types";
import type { Comparison, Criteria, TemplateCriterion, TypeTemplate } from "./types";

/** How many criteria a summary names before it counts the rest. */
const NAMED = 5;

/** The template a new one starts from: the scoring settings of a new comparison and no criteria. */
export const EMPTY_TEMPLATE: TypeTemplate = {
  scale_min: 1, scale_max: 5, weighting_method: "direct", scoring_mode: "agreed", spread_threshold: "2", criteria: [],
};

/** Whether a template gives a new comparison anything: one without criteria is how a project chooses none. */
export function hasContent(template: TypeTemplate | null): template is TypeTemplate {
  return template !== null && template.criteria.length > 0;
}

/**
 * What a template brings, in one line.
 *
 * @param template A template with criteria.
 * @returns For example `2 evaluation criteria (Fit, Total cost), scores from 1 to 5, entered weights, agreed scores.`
 */
export function templateSummary(template: TypeTemplate): string {
  const names = template.criteria.slice(0, NAMED).map((c) => c.label);
  const more = template.criteria.length - names.length;
  const count = template.criteria.length === 1 ? "1 evaluation criterion" : `${template.criteria.length} evaluation criteria`;
  return `${count} (${names.join(", ")}${more > 0 ? ` and ${more} more` : ""}), scores from ${template.scale_min} to ${template.scale_max}, `
    + `${WEIGHTING_METHOD_LABEL[template.weighting_method].toLowerCase()}, ${SCORING_MODE_LABEL[template.scoring_mode].toLowerCase()}.`;
}

/**
 * A comparison's scoring settings and criteria as the template of its type.
 *
 * @param comparison The comparison, for its settings.
 * @param criteria Its criteria in order.
 * @returns The template; it names no source record, option or score.
 */
export function templateOf(comparison: Comparison, criteria: Criteria): TypeTemplate {
  const method = comparison.weighting_method;
  return {
    scale_min: comparison.scale_min, scale_max: comparison.scale_max, weighting_method: method,
    scoring_mode: comparison.scoring_mode, spread_threshold: comparison.spread_threshold,
    criteria: criteria.items.map((c): TemplateCriterion => ({
      label: c.label, description: c.description, ...usedSettings(settingsOf(c)),
      weight: c.is_weighted && method === "direct" && c.basis !== null ? amount(c.weight, 6) : null,
      importance_rank: c.is_weighted && method === "ranked" ? c.importance_rank : null,
      lowest_meaning: c.lowest_meaning, highest_meaning: c.highest_meaning, is_enforced: c.enforced_by_type !== null, enforced_by_organization: false,
    })),
  };
}
