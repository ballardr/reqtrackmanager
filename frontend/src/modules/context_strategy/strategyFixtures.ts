/**
 * Module: modules/context_strategy/strategyFixtures
 *
 * Story fixtures for Strategy records and the Strategy type list, shared by the stories of the Strategy form, pages and
 * type panels so a field added to the wire shape is added once.
 */
import type { Strategy, StrategyTypeChoice, StrategyTypeDefinition } from "./types";

/** The two types every organisation starts with, as a form offers them. */
export const STRATEGY_TYPE_CHOICES: StrategyTypeChoice[] = [
  { id: "type-strategy", name: "Strategy" },
  { id: "type-future-state", name: "Future state" },
];

/** The organisation's default type list. */
export function strategyTypeDefinitions(organizationId: string): StrategyTypeDefinition[] {
  return [
    { id: "type-strategy", organization_id: organizationId, name: "Strategy", sort_order: 0, is_active: true, code_prefix: null },
    { id: "type-future-state", organization_id: organizationId, name: "Future state", sort_order: 1, is_active: true, code_prefix: "FUT" },
  ];
}

/** A project's effective type list over the defaults. */
export function effectiveStrategyTypes() {
  return [
    { id: "type-strategy", name: "Strategy", display_order: 0, is_enabled: true, source: "org" as const, code_prefix: null },
    { id: "type-future-state", name: "Future state", display_order: 1, is_enabled: true, source: "org" as const, code_prefix: "FUT" },
  ];
}

/** A project Strategy of the type "Strategy"; `overrides` change any field. */
export function buildStrategy(overrides: Partial<Strategy> = {}): Strategy {
  return {
    id: "strategy-1", scope: "project", organization_id: null, project_id: "project-1", unique_code: "STR-001", creator_id: "user-1",
    is_archived: false, archived_at: null, archived_by: null, title: "Lead the regional market",
    objective: "Become the top provider in our region.", current_state: "", desired_future_state: "",
    rationale: "", expected_outcomes: "", constraints: "", measures_of_success: "", target_date: null, assumptions: "",
    strategy_type_id: "type-strategy", strategy_type_name: "Strategy", priority: "high",
    time_horizon: "long_term", status: "active", version_number: 3, is_locked: true,
    created_at: "2026-01-10T09:00:00Z", updated_at: "2026-01-10T09:00:00Z",
    ...overrides,
  };
}

/** A Strategy of the type "Future state" with the fields that type is read for. */
export function buildFutureState(overrides: Partial<Strategy> = {}): Strategy {
  return buildStrategy({
    id: "strategy-fs-1", unique_code: "FUT-001", title: "Certified platform", objective: "",
    desired_future_state: "A certified, dual-redundant platform.", expected_outcomes: "Signed certificates.",
    measures_of_success: "Audit passed.", target_date: "2027-06-30", strategy_type_id: "type-future-state",
    strategy_type_name: "Future state", priority: "medium", time_horizon: "medium_term", status: "draft",
    version_number: 1, is_locked: false, ...overrides,
  });
}
