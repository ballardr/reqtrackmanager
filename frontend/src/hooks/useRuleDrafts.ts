/**
 * Module: hooks/useRuleDrafts
 *
 * The unsaved changes of a table of rules that one Save stores: a value per record type (or other key) that differs from
 * the stored one. Used by the Lifecycles and Approval panels of an organisation and a project and by the personal data
 * policy.
 *
 * Responsibilities: give the value to show for a key, hold a change, forget it, and store every change in turn.
 *
 * Design decisions: only differences are held, compared by value, so an edit undone back to the stored value leaves
 * nothing to save and a response that replaces the stored values never overwrites an edit still waiting. The server
 * stores one key at a time, so `saveAll` forgets each change as it is stored: when one is refused, those before it are
 * saved, and it and those after it stay in the form for the next attempt.
 */
import { useState } from "react";

import { toErrorMessage } from "../context/ToastContext";
import { t } from "../i18n/strings";

/** The drafts of one table and the actions on them. */
export interface RuleDrafts<T> {
  /** The value to show for a key: its draft, else the stored value. */
  valueOf: (key: string) => T | undefined;
  /** Holds a value for a key; a value equal to the stored one forgets the draft. */
  set: (key: string, value: T) => void;
  /** Forgets a key's draft. */
  drop: (key: string) => void;
  /** The keys whose value differs from the stored one, in the stored order. */
  changed: string[];
  /** Stores every change through `store`, one at a time; rejects at the first refusal. */
  saveAll: (store: (key: string, value: T) => Promise<void>) => Promise<void>;
}

/**
 * @param stored The stored value of every key.
 * @param same Whether two values are equal (by identity when omitted).
 * @returns The drafts and the actions on them.
 */
export function useRuleDrafts<T>(stored: ReadonlyMap<string, T>, same: (a: T, b: T) => boolean = Object.is): RuleDrafts<T> {
  const [drafts, setDrafts] = useState<ReadonlyMap<string, T>>(new Map());
  const drop = (key: string) => setDrafts((current) => new Map([...current].filter(([other]) => other !== key)));
  const changed = [...stored.keys()].filter((key) => drafts.has(key) && !same(drafts.get(key) as T, stored.get(key) as T));
  return {
    valueOf: (key) => (drafts.has(key) ? drafts.get(key) : stored.get(key)),
    set: (key, value) => {
      if (stored.has(key) && same(value, stored.get(key) as T)) drop(key);
      else setDrafts((current) => new Map(current).set(key, value));
    },
    drop,
    changed,
    saveAll: async (store) => {
      for (const key of changed) {
        await store(key, drafts.get(key) as T);
        drop(key);
      }
    },
  };
}

/**
 * Runs one store of a table's Save, naming the row in a failure: the Save covers several rows, so the server's message
 * alone would not say which was refused.
 *
 * @param label The row's name.
 * @param store The call.
 * @throws Error with the row's name and the server's message when the call is refused.
 */
export async function storeNamed(label: string, store: () => Promise<void>): Promise<void> {
  try {
    await store();
  } catch (err) {
    const named = new Error(t().policyTable.saveFailed(label, toErrorMessage(err, t().common.error))) as Error & { cause?: unknown };
    named.cause = err;
    throw named;
  }
}

/**
 * @param a One set of state keys.
 * @param b Another.
 * @returns Whether they hold the same keys, in any order.
 */
export function sameKeys(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((key) => b.includes(key));
}
