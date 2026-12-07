/**
 * Module: modules/architecture/useDiagramTextTab
 *
 * What both diagram editors share about their Text tab: the text draft the page keeps across tabs, the gate that settles
 * unsaved drawing changes before the tab opens, and the warning before the browser closes on an unapplied text.
 *
 * Design decisions:
 * - The draft is keyed by diagram, so opening another diagram in the same page never shows the previous diagram's text.
 * - Only a switch to the Text tab is gated: every other tab keeps the unsaved drawing, as before.
 */
import { useCallback, useEffect, useState, type ReactNode } from "react";

import { DrawingChangesDialog } from "./DrawingChangesDialog";
import { isDraftChanged, type DiagramTextDraft } from "./diagramTextModel";

/** What the hook gives a page. */
export interface DiagramTextTab {
  /** The text being edited for this diagram, or null before it is read. */
  draft: DiagramTextDraft | null;
  setDraft: (draft: DiagramTextDraft | null) => void;
  /** Changes tab: `go` runs at once, except that opening Text with unsaved drawing changes asks first and runs it afterwards. */
  choose: (next: string, go: () => void) => void;
  /** The prompt to draw while it is open, otherwise null. */
  dialog: ReactNode;
}

/**
 * @param diagramId The diagram the page shows.
 * @param dirty Whether the drawing has unsaved changes.
 * @param save Stores the drawing; resolves true when stored.
 * @param discard Drops the unsaved drawing changes.
 */
export function useDiagramTextTab(
  diagramId: string, dirty: boolean, save: () => Promise<boolean>, discard: () => Promise<void>,
): DiagramTextTab {
  const [held, setHeld] = useState<{ diagramId: string; draft: DiagramTextDraft | null } | null>(null);
  const draft = held?.diagramId === diagramId ? held.draft : null;
  const setDraft = useCallback((next: DiagramTextDraft | null) => setHeld({ diagramId, draft: next }), [diagramId]);
  const [gate, setGate] = useState<{ go: () => void } | null>(null);
  const [saving, setSaving] = useState(false);

  const unapplied = isDraftChanged(draft);
  useEffect(() => {
    if (!unapplied) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [unapplied]);

  const choose = useCallback((next: string, go: () => void) => {
    if (next === "text" && dirty) setGate({ go });
    else go();
  }, [dirty]);

  async function settle(keep: boolean) {
    if (!gate) return;
    setSaving(true);
    try {
      if (keep) {
        if (!(await save())) return;
      } else {
        await discard();
      }
      const { go } = gate;
      setGate(null);
      go();
    } finally {
      setSaving(false);
    }
  }

  const dialog = gate ? <DrawingChangesDialog saving={saving} onSave={() => void settle(true)} onDiscard={() => void settle(false)} onCancel={() => setGate(null)} /> : null;
  return { draft, setDraft, choose, dialog };
}
