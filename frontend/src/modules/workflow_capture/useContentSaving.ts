/**
 * Module: modules/workflow_capture/useContentSaving
 *
 * How the changes made in a workflow's BPMN and Blueprint views are stored: by Save, or automatically once editing pauses.
 *
 * Responsibilities:
 * - Run a save and act on what comes back: say it was saved, ask what happens to steps with links or comments, offer a
 *   reload after a newer save by someone else, or report why it failed.
 * - Say, in one sentence, where the work is (`status`).
 *
 * Design decisions:
 * - An automatic save reports through the status line, not a message each time.
 * - Content the server refused is not sent again until it changes, and nothing is sent automatically while a question
 *   is waiting for an answer or the stored content is newer.
 *
 * Dependencies: `hooks/useEditorAutoSave`.
 */
import { useEffect, useState } from "react";

import { useToast } from "../../context/ToastContext";
import { useEditorAutoSave } from "../../hooks/useEditorAutoSave";
import type { ContentEditor } from "./contentEditor";

export interface ContentSaving {
  autosave: boolean;
  setAutosave: (next: boolean) => void;
  status: string;
  problem: boolean;
  /** The stored content is newer than the one being edited. */
  conflict: boolean;
  /** The codes of the steps the person is asked about; `null` when there is no question. */
  choosing: string[] | null;
  closeChoice: () => void;
  save: (linkedSteps?: "keep" | "delete") => Promise<boolean>;
  discard: () => void;
  reload: () => void;
}

const time = (at: Date) => at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

export function useContentSaving<M>(editor: ContentEditor<M>, delayMs?: number): ContentSaving {
  const { showToast } = useToast();
  const { signature, dirty, saving, draftKey } = editor;
  const [newer, setNewer] = useState(false);
  const [choosing, setChoosing] = useState<string[] | null>(null);
  /** The question was put and not answered: automatic saving waits for Save. */
  const [unanswered, setUnanswered] = useState(false);
  const [refused, setRefused] = useState<{ signature: string; message: string } | null>(null);
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  const conflict = newer || editor.stale;
  const failure = refused && refused.signature === signature ? refused.message : null;

  async function run(linkedSteps: "keep" | "delete" | undefined, automatic: boolean): Promise<boolean> {
    setChoosing(null);
    setRefused(null);
    const sent = signature;
    const outcome = await editor.save(linkedSteps);
    if (outcome.kind === "saved") {
      setUnanswered(false);
      setSavedAt(new Date());
      if (!automatic) showToast("Changes saved.");
      return true;
    }
    if (outcome.kind === "choose") {
      setUnanswered(true);
      setChoosing(outcome.steps);
    } else if (outcome.kind === "conflict") {
      setNewer(true);
    } else {
      setRefused({ signature: sent, message: outcome.message });
      if (!automatic) showToast(outcome.message, "error");
    }
    return false;
  }

  const { autosave, setAutosave, draftKept } = useEditorAutoSave({
    draftKey, value: editor.model, baseVersion: editor.baseVersion, signature, dirty, saving, delayMs,
    paused: conflict || unanswered || failure !== null,
    onSave: () => run(undefined, true),
  });

  // A reload or closed tab loses nothing that the browser draft holds, so the browser asks only when it could not.
  const atRisk = dirty && !draftKept;
  useEffect(() => {
    if (!atRisk) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [atRisk]);

  let status = savedAt ? `Saved ${time(savedAt)}` : "No unsaved changes";
  let problem = false;
  if (conflict) {
    status = "Not saved: the workflow was changed by someone else";
    problem = true;
  } else if (dirty && unanswered) {
    status = "Not saved: removed steps have links or comments";
    problem = true;
  } else if (failure !== null) {
    status = `Not saved: ${failure}`;
    problem = true;
  } else if (saving || (autosave && dirty)) {
    status = "Saving…";
  } else if (dirty) {
    status = draftKept ? "Unsaved changes kept in this browser" : "Unsaved changes could not be kept in this browser";
    problem = !draftKept;
  }

  return {
    autosave, setAutosave, status, problem, conflict, choosing,
    closeChoice: () => setChoosing(null),
    save: (linkedSteps) => run(linkedSteps, false),
    discard: () => {
      setUnanswered(false);
      setRefused(null);
      editor.discard();
    },
    reload: () => {
      setNewer(false);
      setUnanswered(false);
      setRefused(null);
      setSavedAt(null);
      editor.reload();
    },
  };
}
