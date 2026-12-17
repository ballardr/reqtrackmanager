/**
 * Module: modules/workflow_capture/useWorkflowEditor
 *
 * The state of the BPMN and Blueprint views: the content being edited with its undo history, and storing it.
 *
 * Responsibilities:
 * - Hold the workflow's content as the views show it, record each edit as an undo step and say whether there is anything
 *   to store.
 * - Store the edits (`contentSync`) and report a refusal as one of: steps that need a choice, content changed on the server,
 *   or a message.
 * - Restore unsaved edits kept in this browser, and follow the server's content when it changes under no edits.
 *
 * Design decisions:
 * - Every view and the structure lists read `model` and change it through `edit`, so a step changed in one view is the same
 *   step in the others and one Save stores them all.
 * - Content from the server replaces the edits only when there are none. With edits, content that changed on the server
 *   marks the editor stale, and saving is refused until the person reloads (a newer version is never overwritten).
 * - The visible views are stored when they are chosen, so `model` takes their list from the stored workflow, never from the
 *   edits.
 * - After a save the content is read again and the history starts afresh: a record made here has the server's id from then
 *   on. An edit made while the save ran is kept under those ids, and a reference to a record's earlier id (a form left open
 *   across the save) is carried to the server's id when the edit is made (`settleReferences`).
 *
 * External dependencies: the module's API, `contentModel`, `contentSync`, `utils/editHistory`, `utils/editorDrafts`.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useAuth } from "../../context/AuthContext";
import { commitStep, isDirtyBy, redoStep, startHistoryOf, undoStep, type History } from "../../utils/editHistory";
import { readEditorDraft, removeEditorDraft } from "../../utils/editorDrafts";
import type { WorkflowApi, WorkflowScope } from "./api";
import { saveRefusal, workflowDraftKey, type ContentEditor, type SaveOutcome } from "./contentEditor";
import { renameIds, settleReferences } from "./contentIds";
import { contentSignature } from "./contentModel";
import { syncContent, type Created } from "./contentSync";
import { resolveContent } from "./outline";
import type { WorkflowContent, WorkflowDetail } from "./types";

const isContent = (value: unknown): value is WorkflowContent => {
  const content = value as Partial<WorkflowContent> | null;
  return !!content && Array.isArray(content.steps) && Array.isArray(content.lanes) && Array.isArray(content.areas)
    && Array.isArray(content.stages) && Array.isArray(content.flows);
};

/**
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param workflow The workflow as the page last loaded it (the draft while a revision is pending), or `null` while loading.
 * @param editable Whether the viewer may change the content.
 * @param refresh Reads the draft workflow again into the page and returns it.
 */
export function useWorkflowEditor(
  client: WorkflowApi, scope: WorkflowScope, workflow: WorkflowDetail | null, editable: boolean,
  refresh: () => Promise<WorkflowDetail>,
) {
  const userId = useAuth().user?.id ?? "";
  const [history, setHistory] = useState<History<WorkflowContent> | null>(null);
  const [saving, setSaving] = useState(false);
  const [staleVersion, setStaleVersion] = useState<number | null>(null);
  const [serverChanged, setServerChanged] = useState(false);
  const base = useRef<WorkflowContent | null>(null);
  const created = useRef<Created>(new Map());
  /** The server's id for each browser id of the saves so far, for a form that still holds the id of a record made before one. */
  const settled = useRef<Created>(new Map());
  const loadedId = useRef<string | null>(null);
  const historyRef = useRef<History<WorkflowContent> | null>(null);
  /** Holds the history in state and in `historyRef`, which a change reads straight after another without a render between. */
  const put = useCallback((next: History<WorkflowContent> | null) => {
    historyRef.current = next;
    setHistory(next);
  }, []);

  const workflowId = workflow?.id ?? null;
  const content = workflow?.content ?? null;
  const version = workflow?.row_version ?? 0;
  const draftKey = workflowId && editable ? workflowDraftKey(workflowId) : null;

  useEffect(() => {
    if (!workflowId || !content) return;
    const stored = resolveContent(content);
    const current = historyRef.current;
    const first = loadedId.current !== workflowId;
    const changed = base.current === null || contentSignature(stored) !== contentSignature(base.current);
    if (!first && !changed) return;
    const dirty = current !== null && !first && isDirtyBy(current, contentSignature);
    if (dirty) {
      setServerChanged(true);
      return;
    }
    base.current = stored;
    loadedId.current = workflowId;
    created.current = new Map();
    settled.current = new Map();
    setServerChanged(false);
    const draft = editable && draftKey && first ? readEditorDraft(userId, draftKey, isContent) : null;
    const started = startHistoryOf(stored);
    if (draft && contentSignature(draft.value) !== contentSignature(stored)) {
      setStaleVersion(draft.baseVersion !== version ? draft.baseVersion : null);
      put(commitStep(started, resolveContent(draft.value), contentSignature));
    } else {
      setStaleVersion(null);
      put(started);
    }
  }, [workflowId, content, editable, draftKey, userId, version, put]);

  /**
   * Applies a change to the content as one undo step; a change that alters nothing adds none. `change` runs exactly once,
   * so it may note the id of a record it makes. Returns the content afterwards, or `null` while loading.
   */
  const edit = useCallback((change: (content: WorkflowContent) => WorkflowContent): WorkflowContent | null => {
    const held = historyRef.current;
    if (!held) return null;
    const next = commitStep(held, settleReferences(change(held.present), settled.current), contentSignature);
    put(next);
    return next.present;
  }, [put]);
  const move = useCallback((step: (h: History<WorkflowContent>) => History<WorkflowContent>) => {
    const held = historyRef.current;
    if (!held) return;
    put(step(held));
  }, [put]);
  const undo = useCallback(() => move(undoStep), [move]);
  const redo = useCallback(() => move(redoStep), [move]);
  const discard = useCallback(() => move((h) => commitStep(h, h.saved, contentSignature)), [move]);
  const reload = useCallback(() => {
    if (workflowId) removeEditorDraft(userId, workflowDraftKey(workflowId));
    base.current = null;
    loadedId.current = null;
    setServerChanged(false);
    setStaleVersion(null);
    put(null);
    void refresh();
  }, [refresh, userId, workflowId, put]);

  /** The id a record made here has now: the server's once a save has stored it, else the one given. */
  const settledId = useCallback((id: string): string => settled.current.get(id) ?? id, []);

  const dirty = history !== null && isDirtyBy(history, contentSignature);

  async function save(linkedSteps?: "keep" | "delete"): Promise<SaveOutcome> {
    const held = historyRef.current;
    if (!workflow || !held || !base.current) return { kind: "failed", message: "The workflow is still loading." };
    setSaving(true);
    try {
      await syncContent(
        { client, scope, workflowId: workflow.id, load: async () => resolveContent((await client.get(scope, workflow.id)).content) },
        base.current, held.present, created.current, linkedSteps,
      );
      const fresh = await refresh();
      const stored = resolveContent(fresh.content);
      base.current = stored;
      for (const [made, kept] of created.current) settled.current.set(made, kept);
      // What was changed while the save ran is kept, under the server's ids, as the edits still to store.
      const latest = historyRef.current?.present ?? held.present;
      const started = startHistoryOf(stored);
      put(contentSignature(latest) === contentSignature(held.present)
        ? started : commitStep(started, renameIds(latest, created.current), contentSignature));
      created.current = new Map();
      setServerChanged(false);
      setStaleVersion(null);
      return { kind: "saved" };
    } catch (err) {
      return saveRefusal(err);
    } finally {
      setSaving(false);
    }
  }

  const present = history?.present ?? null;
  const hidden = workflow?.content.hidden_views ?? null;
  // The hidden views are stored at once, not saved with the edits, so the model always carries the stored list.
  const model = useMemo(
    () => (present && hidden && present.hidden_views !== hidden ? { ...present, hidden_views: hidden } : present),
    [present, hidden],
  );
  return {
    model,
    signature: present ? contentSignature(present) : "",
    stale: staleVersion !== null || serverChanged,
    baseVersion: staleVersion ?? version,
    draftKey: present ? draftKey : null,
    canUndo: (history?.past.length ?? 0) > 0,
    canRedo: (history?.future.length ?? 0) > 0,
    dirty, saving, edit, undo, redo, discard, save, reload,
    settledId,
  } satisfies ContentEditor<WorkflowContent> & Record<string, unknown>;
}

export type WorkflowEditor = ReturnType<typeof useWorkflowEditor>;
