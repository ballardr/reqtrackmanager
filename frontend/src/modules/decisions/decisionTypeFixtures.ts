/**
 * Module: modules/decisions/decisionTypeFixtures
 *
 * The Decision type list the stories of this module share: two organisation types, one of them with a project
 * override (its entry id is then the project's row).
 */
import type { DecisionTypeEntry } from "./types";

export const DECISION_TYPES: DecisionTypeEntry[] = [
  { id: "dt-1", name: "Architecture", display_order: 0, is_enabled: true, source: "project_override" },
  { id: "dt-2", name: "Strategy", display_order: 1, is_enabled: true, source: "org" },
];
