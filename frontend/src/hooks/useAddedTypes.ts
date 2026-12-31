/**
 * Module: hooks/useAddedTypes
 *
 * The record types listed on a per-type policy screen beyond those with a rule: the ones a person added ("Add record
 * type") and the ones whose rule was just emptied, shared by every such screen so they behave alike.
 *
 * Responsibilities:
 * - Keep an added type listed until its rule is set and then removed on purpose (a type with no rule is not stored, so
 *   an added row survives only until the page reloads).
 * - Keep a type listed, marked `UnsavedBadge`, when an edit empties its rule, so a mistaken click leaves the row in view
 *   and a person sees what changed; the row goes when the person removes it (`removing`) or discards it (`discard`).
 * - Report which listed types have no rule (`pending`).
 *
 * Design decisions: the set is derived from the caller's own record of which types have a rule (`ruled`), so the hook
 * holds no copy of server state. A rule that disappears is told apart from an emptied one by `removing`, which the
 * caller sets when the person chooses the remove action.
 */
import { useState } from "react";

/** What a screen needs to list, mark and discard its added types. */
export interface AddedTypes {
  /** Every type added on this screen and not yet removed. */
  added: ReadonlySet<string>;
  /** Lists a type; call it with the chosen type. */
  add: (type: string) => void;
  /** Stops listing a type that was added and has no rule. */
  discard: (type: string) => void;
  /** Records that the person is removing a type's rule, so its row leaves the table once the rule is gone. */
  removing: (type: string) => void;
  /** True for a type added here that has no rule yet. */
  pending: (type: string) => boolean;
}

/**
 * @param ruled The types that currently have a rule of their own.
 * @returns The added types and the actions on them.
 */
export function useAddedTypes(ruled: ReadonlySet<string>): AddedTypes {
  const [added, setAdded] = useState<ReadonlySet<string>>(new Set());
  const [leaving, setLeaving] = useState<ReadonlySet<string>>(new Set());
  const [seen, setSeen] = useState<ReadonlySet<string>>(ruled);
  if (seen.size !== ruled.size || [...seen].some((type) => !ruled.has(type))) {
    setSeen(ruled);
    const lost = [...seen].filter((type) => !ruled.has(type));
    if (lost.length > 0) {
      setAdded((current) => {
        const next = new Set(current);
        for (const type of lost) {
          if (leaving.has(type)) next.delete(type);
          else next.add(type);
        }
        return next;
      });
      setLeaving((current) => new Set([...current].filter((type) => !lost.includes(type))));
    }
  }
  return {
    added,
    add: (type) => setAdded((current) => new Set(current).add(type)),
    discard: (type) => setAdded((current) => new Set([...current].filter((other) => other !== type))),
    removing: (type) => setLeaving((current) => new Set(current).add(type)),
    pending: (type) => added.has(type) && !ruled.has(type),
  };
}
