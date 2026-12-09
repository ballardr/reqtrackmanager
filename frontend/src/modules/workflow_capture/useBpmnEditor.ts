/**
 * Module: modules/workflow_capture/useBpmnEditor
 *
 * The state of the BPMN editor: the diagram and its document, the drawing being edited with its undo history, and
 * saving it.
 *
 * Responsibilities:
 * - Load the diagram with its workflow and what the viewer may change, restoring unsaved changes kept in this browser.
 * - Record each edit as an undo step, and say whether there is anything to save.
 * - Write the drawing into the document and store it, reporting a refusal as one of: steps that need a choice, a newer
 *   version on the server, or a message.
 *
 * Design decisions:
 * - Edits are held here and stored together, so a run of changes is one version of the diagram and can be undone first.
 * - Changes made while a save is under way are kept and stored by the next one.
 * - The history is kept across a save: undoing and saving again restores a removed element and, with it, its step.
 * - The step each placed element stands for is sent only while that step is still off the stored drawing.
 *
 * External dependencies: the module's API, `bpmnXml`, `utils/editHistory`, `utils/editorDrafts`.
 */
import { useCallback, useEffect, useState } from "react";

import { useAuth } from "../../context/AuthContext";
import { toErrorMessage } from "../../context/ToastContext";
import {
  commitStep, isDirtyBy, redoStep, startHistoryOf, undoStep, type History,
} from "../../utils/editHistory";
import { readEditorDraft, removeEditorDraft } from "../../utils/editorDrafts";
import type { WorkflowApi, WorkflowScope } from "./api";
import { modelSignature, type BpmnModel } from "./bpmnModel";
import { readDrawing, writeDrawing } from "./bpmnXml";
import {
  diagramDraftKey, mayEditDiagram, NO_RIGHTS, saveRefusal, type DiagramEditor, type SaveOutcome,
} from "./diagramEditor";
import type { Capabilities, Drawing, Lane, RevisionView, Step, WorkflowDetail } from "./types";

interface Loaded {
  drawing: Drawing;
  workflow: WorkflowDetail;
  capabilities: Capabilities;
  /** The version a restored draft was made against, when the stored diagram has moved past it. */
  staleVersion: number | null;
}

const isModel = (value: unknown): value is BpmnModel => {
  const model = value as Partial<BpmnModel> | null;
  return !!model && Array.isArray(model.nodes) && Array.isArray(model.edges) && Array.isArray(model.containers)
    && Array.isArray(model.others) && typeof model.placed === "object";
};

/**
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param view Which content to show while a revision is pending.
 */
export function useBpmnEditor(
  client: WorkflowApi, scope: WorkflowScope, workflowId: string, diagramId: string, view?: RevisionView,
) {
  const userId = useAuth().user?.id ?? "";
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
        const draft = mayEditDiagram(scope, workflow, capabilities)
          ? readEditorDraft(userId, diagramDraftKey(diagramId), isModel) : null;
        const restored = draft && modelSignature(draft.value) !== modelSignature(model) ? draft : null;
        const started = startHistoryOf(model);
        setLoaded({
          drawing, workflow, capabilities,
          staleVersion: restored && restored.baseVersion !== drawing.diagram.row_version ? restored.baseVersion : null,
        });
        setHistory(restored ? commitStep(started, restored.value, modelSignature) : started);
        setLoadError(null);
      })
      .catch((err) => {
        if (live) setLoadError(toErrorMessage(err, "This diagram could not be found, or you do not have access to it."));
      });
    return () => { live = false; };
  }, [client, scope, workflowId, diagramId, view, refresh, userId]);

  /** Applies a change to the drawing as one undo step; a change that alters nothing adds none. */
  const edit = useCallback((change: (model: BpmnModel) => BpmnModel) => {
    setHistory((h) => (h ? commitStep(h, change(h.present), modelSignature) : h));
  }, []);
  const undo = useCallback(() => setHistory((h) => (h ? undoStep(h) : h)), []);
  const redo = useCallback(() => setHistory((h) => (h ? redoStep(h) : h)), []);
  const discard = useCallback(() => setHistory((h) => (h ? commitStep(h, h.saved, modelSignature) : h)), []);
  const draftKey = loaded && mayEditDiagram(scope, loaded.workflow, loaded.capabilities) ? diagramDraftKey(diagramId) : null;
  const reload = useCallback(() => {
    removeEditorDraft(userId, diagramDraftKey(diagramId));
    setHistory(null);
    setRefresh((n) => n + 1);
  }, [userId, diagramId]);

  const dirty = history !== null && isDirtyBy(history, modelSignature);

  /** Takes a step changed outside the drawing (its call), keeping the edits not yet saved. */
  const replaceStep = useCallback((step: Step) => {
    setLoaded((l) => l && ({
      ...l,
      drawing: {
        ...l.drawing,
        diagram: { ...l.drawing.diagram, steps: l.drawing.diagram.steps.map((s) => (s.id === step.id ? step : s)) },
      },
    }));
    // The change may have started a revision.
    client.get(scope, workflowId, "draft")
      .then((workflow) => setLoaded((l) => l && ({ ...l, workflow })))
      .catch(() => undefined);
  }, [client, scope, workflowId]);

  /** Takes a lane changed outside the drawing (its actor), keeping the edits not yet saved. */
  const replaceLane = useCallback((lane: Lane) => {
    setLoaded((l) => l && ({
      ...l,
      drawing: {
        ...l.drawing,
        diagram: { ...l.drawing.diagram, lanes: l.drawing.diagram.lanes.map((x) => (x.id === lane.id ? lane : x)) },
      },
    }));
    // The change may have started a revision.
    client.get(scope, workflowId, "draft")
      .then((workflow) => setLoaded((l) => l && ({ ...l, workflow })))
      .catch(() => undefined);
  }, [client, scope, workflowId]);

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
      setLoaded({ ...loaded, drawing: stored, workflow, staleVersion: null });
      setHistory((h) => {
        if (!h) return h;
        const unchanged = modelSignature(h.present) === modelSignature(model);
        return { ...h, present: unchanged ? next : h.present, saved: next };
      });
      return { kind: "saved" };
    } catch (err) {
      return saveRefusal(err);
    } finally {
      setSaving(false);
    }
  }

  const present = history?.present ?? null;
  return {
    drawing: loaded?.drawing ?? null,
    workflow: loaded?.workflow ?? null,
    capabilities: loaded?.capabilities ?? NO_RIGHTS,
    model: present,
    signature: present ? modelSignature(present) : "",
    stale: loaded?.staleVersion != null,
    baseVersion: loaded?.staleVersion ?? loaded?.drawing.diagram.row_version ?? 0,
    draftKey: present ? draftKey : null,
    canUndo: (history?.past.length ?? 0) > 0,
    canRedo: (history?.future.length ?? 0) > 0,
    dirty, loadError, saving, edit, undo, redo, discard, save, reload, replaceStep, replaceLane,
  } satisfies DiagramEditor<BpmnModel> & Record<string, unknown>;
}
