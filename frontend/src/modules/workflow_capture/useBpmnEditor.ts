/**
 * Module: modules/workflow_capture/useBpmnEditor
 *
 * The state of the BPMN editor: the diagram and its document, the drawing being edited with its undo history, and
 * saving it.
 *
 * Responsibilities:
 * - Load the diagram with its workflow and what the viewer may change.
 * - Record each edit as an undo step, and say whether there is anything to save.
 * - Write the drawing into the document and store it, reporting a refusal as one of: steps that need a choice, a newer
 *   version on the server, or a message.
 *
 * Design decisions:
 * - Edits are held here and stored together, so a run of changes is one version of the diagram and can be undone first.
 * - The history is kept across a save: undoing and saving again restores a removed element and, with it, its step.
 * - The step each placed element stands for is sent only while that step is still off the stored drawing.
 *
 * External dependencies: the module's API, `bpmnXml`, `utils/editHistory`.
 */
import { useCallback, useEffect, useState } from "react";

import { ApiError } from "../../api/client";
import { toErrorMessage } from "../../context/ToastContext";
import {
  commitStep, isDirtyBy, redoStep, startHistoryOf, undoStep, type History,
} from "../../utils/editHistory";
import type { WorkflowApi, WorkflowScope } from "./api";
import { modelSignature, type BpmnModel } from "./bpmnModel";
import { readDrawing, writeDrawing } from "./bpmnXml";
import { stepsInUse } from "./stepsInUse";
import type { Capabilities, Drawing, RevisionView, WorkflowDetail } from "./types";

const NO_RIGHTS: Capabilities = {
  manage_workflows: false, manage_steps: false, approve_workflows: false, approval_required: false,
};

export type SaveOutcome =
  | { kind: "saved" }
  /** Steps with links or comments are no longer drawn; save again saying what happens to them. */
  | { kind: "choose"; steps: string[] }
  | { kind: "conflict" }
  | { kind: "failed"; message: string };

interface Loaded {
  drawing: Drawing;
  workflow: WorkflowDetail;
  capabilities: Capabilities;
}

/**
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param view Which content to show while a revision is pending.
 */
export function useBpmnEditor(
  client: WorkflowApi, scope: WorkflowScope, workflowId: string, diagramId: string, view?: RevisionView,
) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [history, setHistory] = useState<History<BpmnModel> | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let live = true;
    Promise.all([
      client.drawing(scope, workflowId, diagramId, view),
      client.get(scope, workflowId, view),
      client.capabilities(scope).catch(() => NO_RIGHTS),
    ])
      .then(async ([drawing, workflow, capabilities]) => {
        const model = await readDrawing(drawing.xml);
        if (!live) return;
        setLoaded({ drawing, workflow, capabilities });
        setHistory(startHistoryOf(model));
        setLoadError(null);
      })
      .catch((err) => {
        if (live) setLoadError(toErrorMessage(err, "This diagram could not be found, or you do not have access to it."));
      });
    return () => { live = false; };
  }, [client, scope, workflowId, diagramId, view, refresh]);

  /** Applies a change to the drawing as one undo step; a change that alters nothing adds none. */
  const edit = useCallback((change: (model: BpmnModel) => BpmnModel) => {
    setHistory((h) => (h ? commitStep(h, change(h.present), modelSignature) : h));
  }, []);
  const undo = useCallback(() => setHistory((h) => (h ? undoStep(h) : h)), []);
  const redo = useCallback(() => setHistory((h) => (h ? redoStep(h) : h)), []);
  /** Discards unsaved edits and reads the diagram again. */
  const reload = useCallback(() => setRefresh((n) => n + 1), []);

  const dirty = history !== null && isDirtyBy(history, modelSignature);

  async function save(linkedSteps?: "keep" | "delete"): Promise<SaveOutcome> {
    if (!loaded || !history) return { kind: "failed", message: "The diagram is still loading." };
    setSaving(true);
    try {
      const { drawing } = loaded;
      const model = history.present;
      const offDrawing = new Set(drawing.diagram.steps.filter((s) => !s.diagram_element_id).map((s) => s.id));
      const drawn = new Set(model.nodes.map((n) => n.id));
      const placed = Object.fromEntries(
        Object.entries(model.placed).filter(([element, step]) => drawn.has(element) && offDrawing.has(step)),
      );
      const stored = await client.saveDrawing(scope, workflowId, diagramId, {
        row_version: drawing.diagram.row_version, xml: await writeDrawing(drawing.xml, model),
        linked_steps: linkedSteps ?? null, placed,
      });
      const next = await readDrawing(stored.xml);
      const workflow = await client.get(scope, workflowId, "draft");
      setLoaded({ ...loaded, drawing: stored, workflow });
      setHistory((h) => (h ? { ...h, present: next, saved: next } : h));
      return { kind: "saved" };
    } catch (err) {
      const steps = stepsInUse(err);
      if (steps) return { kind: "choose", steps };
      if (err instanceof ApiError && err.status === 409) return { kind: "conflict" };
      return { kind: "failed", message: toErrorMessage(err, "The diagram could not be saved.") };
    } finally {
      setSaving(false);
    }
  }

  return {
    drawing: loaded?.drawing ?? null,
    workflow: loaded?.workflow ?? null,
    capabilities: loaded?.capabilities ?? NO_RIGHTS,
    model: history?.present ?? null,
    canUndo: (history?.past.length ?? 0) > 0,
    canRedo: (history?.future.length ?? 0) > 0,
    dirty, loadError, saving, edit, undo, redo, save, reload,
  };
}
