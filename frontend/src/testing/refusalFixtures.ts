/**
 * Module: testing/refusalFixtures
 *
 * Builders for the refusals the notice stories and specs draw (`api/refusal.ts`), so each story states only what it
 * changes.
 */
import type { Refusal, RefusalBlocker, RefusalFailure, RefusalRecord } from "../api/refusal";

/** A readable requirement of a project. */
export function buildRefusalRecord(overrides: Partial<RefusalRecord> = {}): RefusalRecord {
  return {
    artefact_type: "requirement", artefact_id: "r-1", type_label: "Requirement", label: "REQ-001 Bus timing", status: "draft",
    project_id: "p-1", organization_id: null, project_code: "SW", organization_code: null, ...overrides,
  };
}

/** A record that stands in the way, with why. */
export function buildBlocker(overrides: Partial<RefusalBlocker> = {}): RefusalBlocker {
  return { ...buildRefusalRecord({ artefact_id: "r-2", label: "REQ-002 System timing" }), reason: "is not approved", ...overrides };
}

/** One reason, naming a rule the requirement does not meet. */
export function buildFailure(overrides: Partial<RefusalFailure> = {}): RefusalFailure {
  return {
    check_key: "traceability:traceability_rules", check_name: "Traceability rules", artefact_type: "requirement", artefact_id: "r-1",
    code: "REQ-001",
    message: 'Traceability rule "Approved records link only to approved records" is not met: Links to records that are not approved (found 2, at most 0 allowed).',
    record: buildRefusalRecord(), blockers: [buildBlocker(), buildBlocker({ artefact_id: "r-3", label: "REQ-003 System latency" })],
    hidden_blockers: 0, ...overrides,
  };
}

/** An approval refusal with one reason and two blocking records. */
export function buildRefusal(overrides: Partial<Refusal> = {}): Refusal {
  return {
    kind: "approval", headline: "The approval was refused.", message: "The approval was refused. Traceability rule is not met.",
    failures: [buildFailure()], ...overrides,
  };
}
