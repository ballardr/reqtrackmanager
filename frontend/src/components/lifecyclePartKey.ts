/**
 * Module: components/lifecyclePartKey
 *
 * The key that identifies a part (`api/lifecycleParts`) inside the set of parts a Withdraw dialog has ticked or unticked.
 */
import type { LifecyclePart } from "../api/lifecycleParts";

/**
 * @param part A part of a record.
 * @returns Its registered type and id, joined.
 */
export function partKey(part: LifecyclePart): string {
  return `${part.artefact_type}:${part.id}`;
}
