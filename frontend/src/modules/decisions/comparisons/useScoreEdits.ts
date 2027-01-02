/**
 * Module: modules/decisions/comparisons/useScoreEdits
 *
 * The unsaved scores of a matrix, or weights of a list: what was changed, the browser draft that keeps it, and the save.
 *
 * Responsibilities:
 * - Hold each changed cell with the value it replaces, and put a kept draft back once the stored values are known.
 * - Save every change at once, leaving out a cell somebody else has changed since it was read, and say how many those are.
 *
 * Design decisions: nothing is stored until the person saves, because a set of scores is judged together. There is no version to
 * quote for scores, so the stored values are read again just before the save and compared with the ones the changes replace.
 *
 * External dependencies: `useEditorDraft`, `useSaveShortcut`.
 */
import { useEffect, useState } from "react";

import { useAuth } from "../../../context/AuthContext";
import { toErrorMessage, useToast } from "../../../context/ToastContext";
import { useEditorDraft } from "../../../hooks/useEditorDraft";
import { useLatest } from "../../../hooks/useLatest";
import { useSaveShortcut } from "../../../hooks/useSaveShortcut";
import { readEditorDraft } from "../../../utils/editorDrafts";
import type { CellEdits } from "./matrixModel";
import type { PartsChanged } from "./partTypes";

export interface ScoreEdits {
  edits: CellEdits;
  count: number;
  saving: boolean;
  /** Changes one cell; giving it its stored value again removes the change. */
  change: (key: string, value: string) => void;
  /** Removes the change of one cell, after it was stored another way. */
  forget: (key: string) => void;
  discard: () => void;
  save: () => Promise<void>;
}

/** @returns Whether `value` has the shape of kept scores. */
function isCellEdits(value: unknown): value is CellEdits {
  return typeof value === "object" && value !== null && Object.values(value as Record<string, unknown>).every((edit) => (
    typeof (edit as Partial<CellEdits[string]> | null)?.value === "string" && typeof (edit as CellEdits[string]).base === "string"
  ));
}

const counted = (count: number, [one, many]: readonly [string, string]) => `${count} ${count === 1 ? one : many}`;
const VALUES = ["value", "values"] as const;

/**
 * @param draftKey Names the matrix; null where nothing can be edited.
 * @param stored The stored value of every cell, or null while it loads.
 * @param blocked Whether the changes cannot be saved as they are.
 * @param read Reads the stored values again.
 * @param write Stores the changes.
 * @param onSaved Called after a save.
 * @param noun What one value and several are called in messages.
 */
export function useScoreEdits({ draftKey, stored, blocked, read, write, onSaved, noun = VALUES }: {
  draftKey: string | null;
  stored: Map<string, string> | null;
  blocked: (edits: CellEdits) => boolean;
  read: () => Promise<Map<string, string>>;
  write: (edits: CellEdits) => Promise<PartsChanged>;
  onSaved: () => void;
  noun?: readonly [string, string];
}): ScoreEdits {
  const { showToast } = useToast();
  const userId = useAuth().user?.id ?? "";
  const [held, setEdits] = useState<CellEdits>({});
  const [saving, setSaving] = useState(false);
  /** The draft put back, and how many of its changes were left out because the stored value is another one. */
  const [restored, setRestored] = useState<{ key: string; dropped: number } | null>(null);
  const toast = useLatest({ showToast, noun });
  // A change of a cell whose option or criterion no longer exists is left out.
  const edits: CellEdits = stored === null ? held : Object.fromEntries(Object.entries(held).filter(([key]) => stored.has(key)));
  const count = Object.keys(edits).length;

  if (draftKey && stored !== null && restored?.key !== draftKey) {
    const draft = Object.entries(readEditorDraft(userId, draftKey, isCellEdits)?.value ?? {});
    const kept = draft.filter(([key, edit]) => stored.get(key) === edit.base);
    setRestored({ key: draftKey, dropped: draft.length - kept.length });
    setEdits(Object.fromEntries(kept));
  }
  useEffect(() => {
    const dropped = restored?.dropped ?? 0;
    if (dropped > 0) toast.current.showToast(`${counted(dropped, toast.current.noun)} not saved earlier ${dropped === 1 ? "was" : "were"} not restored because the stored value changed.`, "error");
  }, [restored, toast]);

  useEditorDraft({
    draftKey: restored?.key === draftKey ? draftKey : null, value: edits, baseVersion: 0, signature: JSON.stringify(edits), dirty: count > 0,
  });

  const remove = (keys: string[]) => setEdits((now) => Object.fromEntries(Object.entries(now).filter(([key]) => !keys.includes(key))));

  async function save() {
    if (count === 0 || saving || blocked(edits)) return;
    setSaving(true);
    try {
      const now = await read();
      const stale = Object.entries(edits).filter(([key, edit]) => (now.get(key) ?? "") !== edit.base);
      const safe = Object.entries(edits).filter(([key, edit]) => (now.get(key) ?? "") === edit.base);
      const { notices } = safe.length > 0 ? await write(Object.fromEntries(safe)) : { notices: [] };
      remove(safe.map(([key]) => key));
      // What is left replaces the value the other person stored, which the matrix shows once it is read again.
      setEdits((left) => ({ ...left, ...Object.fromEntries(stale.map(([key, edit]) => [key, { ...edit, base: now.get(key) ?? "" }])) }));
      if (stale.length > 0) {
        showToast(`${counted(safe.length, noun)} saved. ${counted(stale.length, noun)} changed by someone else since; review and save again.`, "error");
      } else showToast(`${counted(safe.length, noun)} saved.`, "success", { details: notices });
      onSaved();
    } catch (err) {
      showToast(toErrorMessage(err, `Could not save the ${noun[1]}.`), "error");
    } finally {
      setSaving(false);
    }
  }
  useSaveShortcut(() => void save(), count > 0 && !saving && draftKey !== null && !blocked(edits));

  return {
    edits, count, saving, save,
    change: (key, value) => setEdits((now) => {
      const base = now[key]?.base ?? stored?.get(key) ?? "";
      const rest = Object.fromEntries(Object.entries(now).filter(([other]) => other !== key));
      return value === base ? rest : { ...rest, [key]: { value, base } };
    }),
    forget: (key) => remove([key]),
    discard: () => setEdits({}),
  };
}
