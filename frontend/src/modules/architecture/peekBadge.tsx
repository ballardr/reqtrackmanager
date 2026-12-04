/**
 * Module: modules/architecture/peekBadge
 *
 * The badge a block carries when something is inside it: one press opens the read-only preview panel on that diagram, and a
 * block with several offers a short list first. Built here so the editor page and the panel's own canvas (for drilling
 * deeper) draw it the same way. The canvas opens nothing itself; `onSelect` belongs to the caller.
 */
import { Eye } from "lucide-react";

import type { GraphNodeBadge } from "../../components/GraphCanvas";
import type { PeekTarget } from "./diagramPeek";

/**
 * @param choices What the block offers a preview of (`peekChoicesOf`).
 * @param code Writes a record code the way the person's settings ask.
 * @param onSelect Called with the diagram chosen.
 * @returns No badge for none, otherwise one badge whose list names each diagram by its code and name.
 */
export function peekBadges(choices: readonly PeekTarget[], code: (code: string) => string, onSelect: (target: PeekTarget) => void): GraphNodeBadge[] {
  if (choices.length === 0) return [];
  return [{
    id: "peek",
    label: choices.length === 1 ? "Preview what is inside" : `Preview what is inside (${choices.length} available)`,
    icon: <Eye />, count: choices.length > 1 ? choices.length : undefined,
    items: choices.map((target) => ({ id: target.id, label: `${code(target.code)} ${target.name}`, onSelect: () => onSelect(target) })),
  }];
}
