/**
 * Module: testing/stalePolicyFixtures
 *
 * Fake calls and data for the stale record policy stories: a tier's rows and the thresholds in force, with spies for each
 * call so a story asserts what the dialog sent. The fake keeps what a story saves or removes, so give each story its own
 * (`freshArgs`).
 */
import { fn } from "storybook/test";

import type { StaleEffective, StalePolicy, StalePolicyApi, StaleRow, StaleRowInput } from "../api/stalePolicy";

/** The record types a row may be set for. */
export const STALE_TYPES = [
  { artefact_type: "*", label: "Every record type", can_abandon: true },
  { artefact_type: "decision", label: "Decision", can_abandon: true },
  { artefact_type: "requirement", label: "Requirement", can_abandon: true },
  { artefact_type: "compliance_assessment", label: "Compliance assessment", can_abandon: false },
];

/** A stored row. */
export function buildStaleRow(overrides: Partial<StaleRow> = {}): StaleRow {
  return {
    artefact_type: "requirement", remind_after_days: 14, abandon_after_days: 60, post_comment: false, abandon_reason_id: null, ...overrides,
  };
}

/** A threshold in force. */
export function buildStaleEffective(overrides: Partial<StaleEffective> = {}): StaleEffective {
  return {
    artefact_type: "requirement", label: "Requirement", remind_after_days: 14, abandon_after_days: 60, post_comment: false,
    remind_source: "organization", abandon_source: "organization", profile_names: [], specific: true, ...overrides,
  };
}

/** A tier's policy. */
export function buildStalePolicy(overrides: Partial<StalePolicy> = {}): StalePolicy {
  return {
    rows: [], effective: [], types: STALE_TYPES, reasons: [{ id: "reason-1", name: "Lapsed" }], ...overrides,
  };
}

/** @param initial The tier's policy before the story. @returns Calls whose spies answer with the policy after each change. */
export function buildStalePolicyApi(initial: StalePolicy = buildStalePolicy()): StalePolicyApi {
  let policy = initial;
  return {
    get: fn(async () => policy),
    set: fn(async (row: StaleRowInput) => {
      policy = { ...policy, rows: [...policy.rows.filter((r) => r.artefact_type !== row.artefact_type), row] };
      return policy;
    }),
    remove: fn(async (artefactType: string) => {
      policy = { ...policy, rows: policy.rows.filter((r) => r.artefact_type !== artefactType) };
      return policy;
    }),
  };
}
