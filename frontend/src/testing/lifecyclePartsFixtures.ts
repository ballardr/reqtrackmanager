/**
 * Module: testing/lifecyclePartsFixtures
 *
 * Builders for the parts a record moves with (`api/lifecycleParts`), shared by the stories of the approval and withdrawal
 * dialogs.
 */
import type { LifecyclePart } from "../api/lifecycleParts";

/** One part, a Draft element moving to Active unless `overrides` say otherwise. */
export function buildPart(overrides: Partial<LifecyclePart> = {}): LifecyclePart {
  return {
    artefact_type: "architecture_element", id: "part-1", code: "ELM-001", title: "Gateway", state: "draft", state_label: "Draft",
    target: "active", target_label: "Active", used_by: [], blocked: null, offered: true, ...overrides,
  };
}

/** Two elements and a connection, all Draft, the middle one also used by another diagram. */
export function buildParts(): LifecyclePart[] {
  return [
    buildPart({ id: "e1", code: "ELM-001", title: "Gateway" }),
    buildPart({ id: "e2", code: "ELM-002", title: "Broker", used_by: ["DGM-002"] }),
    buildPart({ id: "c1", artefact_type: "architecture_connection", code: "CON-001", title: "Gateway to Broker" }),
  ];
}
