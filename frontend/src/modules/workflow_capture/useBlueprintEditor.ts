/**
 * Module: modules/workflow_capture/useBlueprintEditor
 *
 * The state of the service blueprint editor: the diagram and what marks its steps, the grid being edited with its undo
 * history, and saving it.
 *
 * Responsibilities:
 * - Load the diagram with its workflow and what the viewer may change, restoring unsaved changes kept in this browser.
 * - Record each edit as an undo step, and say whether there is anything to save.
 * - Store the whole grid, and carry on with the ids the server gave what was new.
 *
 * Design decisions:
 * - Undo, redo and changes made while a save is under way all keep working across it: every kept value takes the new
 *   ids.
 * - `resolve` and `keyOf` let a selection and a drawn item follow a record from its temporary id to its real one.
 * - A step the save kept off the grid is added to the changes made meanwhile, so the next save does not leave it out.
 *
 * External dependencies: the module's API, `blueprintModel`, `utils/editHistory`, `utils/editorDrafts`.
 */
import { useCallback, useEffect, useState } from "react";

import { useAuth } from "../../context/AuthContext";
import { toErrorMessage } from "../../context/ToastContext";
import { commitStep, isDirtyBy, redoStep, startHistoryOf, undoStep, type History } from "../../utils/editHistory";
import { readEditorDraft, removeEditorDraft } from "../../utils/editorDrafts";
import type { WorkflowApi, WorkflowScope } from "./api";
import { blueprintSignature, modelOfDiagram, remapIds, saveBody, type BlueprintModel } from "./blueprintModel";
import {
  diagramDraftKey, mayEditDiagram, NO_RIGHTS, saveRefusal, type DiagramEditor, type SaveOutcome,
} from "./diagramEditor";
import type { Blueprint, Capabilities, Lane, RevisionView, Step, WorkflowDetail } from "./types";

interface Loaded {
  blueprint: Blueprint;
  workflow: WorkflowDetail;
  capabilities: Capabilities;
  /** The version a restored draft was made against, when the stored diagram has moved past it. */
  staleVersion: number | null;
}

const isModel = (value: unknown): value is BlueprintModel => {
  const model = value as Partial<BlueprintModel> | null;
  return !!model && Array.isArray(model.lanes) && Array.isArray(model.stages) && Array.isArray(model.steps)
    && Array.isArray(model.flows);
};

export function useBlueprintEditor(
  client: WorkflowApi, scope: WorkflowScope, workflowId: string, diagramId: string, view?: RevisionView,
) {
  const userId = useAuth().user?.id ?? "";
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [history, setHistory] = useState<History<BlueprintModel> | null>(null);
  /** `{temporary id: real id}` of everything saved since the page opened. */
  const [renamed, setRenamed] = useState<Record<string, string>>({});
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let live = true;
    Promise.all([
      client.blueprint(scope, workflowId, diagramId, view),
      client.get(scope, workflowId, view),
      client.capabilities(scope).catch(() => NO_RIGHTS),
    ])
      .then(([blueprint, workflow, capabilities]) => {
        if (!live) return;
        const model = modelOfDiagram(blueprint.diagram);
        const draft = mayEditDiagram(scope, workflow, capabilities)
          ? readEditorDraft(userId, diagramDraftKey(diagramId), isModel) : null;
        const restored = draft && blueprintSignature(draft.value) !== blueprintSignature(model) ? draft : null;
        const started = startHistoryOf(model);
        setLoaded({
          blueprint, workflow, capabilities,
          staleVersion: restored && restored.baseVersion !== blueprint.diagram.row_version ? restored.baseVersion : null,
        });
        setHistory(restored ? commitStep(started, restored.value, blueprintSignature) : started);
        setRenamed({});
        setLoadError(null);
      })
      .catch((err) => {
        if (live) setLoadError(toErrorMessage(err, "This diagram could not be found, or you do not have access to it."));
      });
    return () => { live = false; };
  }, [client, scope, workflowId, diagramId, view, refresh, userId]);

  const edit = useCallback((change: (model: BlueprintModel) => BlueprintModel) => {
    setHistory((h) => (h ? commitStep(h, change(h.present), blueprintSignature) : h));
  }, []);
  const undo = useCallback(() => setHistory((h) => (h ? undoStep(h) : h)), []);
  const redo = useCallback(() => setHistory((h) => (h ? redoStep(h) : h)), []);
  const discard = useCallback(() => setHistory((h) => (h ? commitStep(h, h.saved, blueprintSignature) : h)), []);
  const reload = useCallback(() => {
    removeEditorDraft(userId, diagramDraftKey(diagramId));
    setHistory(null);
    setRefresh((n) => n + 1);
  }, [userId, diagramId]);

  const resolve = useCallback((id: string) => {
    let current = id;
    while (renamed[current] && renamed[current] !== current) current = renamed[current];
    return current;
  }, [renamed]);
  const keyOf = useCallback((id: string) => {
    let current = id;
    for (;;) {
      const earlier = Object.keys(renamed).find((ref) => renamed[ref] === current && ref !== current);
      if (!earlier) return current;
      current = earlier;
    }
  }, [renamed]);

  const dirty = history !== null && isDirtyBy(history, blueprintSignature);

  /** Reads the markers again, after a step's links or tags may have changed. */
  const refreshMarkers = useCallback(() => {
    client.blueprint(scope, workflowId, diagramId, view)
      .then(({ markers }) => setLoaded((l) => (l ? { ...l, blueprint: { ...l.blueprint, markers } } : l)))
      .catch(() => undefined);
  }, [client, scope, workflowId, diagramId, view]);

  /** Takes a step changed outside the grid's own save (its call), keeping the edits not yet saved. */
  const replaceStep = useCallback((step: Step) => {
    setLoaded((l) => l && ({
      ...l,
      blueprint: {
        ...l.blueprint,
        diagram: { ...l.blueprint.diagram, steps: l.blueprint.diagram.steps.map((s) => (s.id === step.id ? step : s)) },
      },
    }));
    // The change may have started a revision.
    client.get(scope, workflowId, "draft")
      .then((workflow) => setLoaded((l) => l && ({ ...l, workflow })))
      .catch(() => undefined);
  }, [client, scope, workflowId]);

  /** Takes a lane changed outside the grid's own save (its actor), keeping the edits not yet saved. */
  const replaceLane = useCallback((lane: Lane) => {
    setLoaded((l) => l && ({
      ...l,
      blueprint: {
        ...l.blueprint,
        diagram: { ...l.blueprint.diagram, lanes: l.blueprint.diagram.lanes.map((x) => (x.id === lane.id ? lane : x)) },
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
      const model = history.present;
      const stored = await client.saveBlueprint(
        scope, workflowId, diagramId, saveBody(model, loaded.blueprint.diagram.row_version, linkedSteps ?? null),
      );
      const workflow = await client.get(scope, workflowId, "draft");
      const server = modelOfDiagram(stored.diagram);
      const sent = remapIds(model, stored.ids);
      const next = (value: BlueprintModel) => remapIds(value, stored.ids);
      setLoaded({ ...loaded, blueprint: stored, workflow, staleVersion: null });
      setRenamed((earlier) => ({ ...earlier, ...stored.ids }));
      setHistory((h) => {
        if (!h) return h;
        let present = server;
        if (blueprintSignature(h.present) !== blueprintSignature(model)) {
          const kept = server.steps.filter((step) => !sent.steps.some((s) => s.id === step.id));
          const newer = next(h.present);
          present = { ...newer, steps: [...newer.steps, ...kept] };
        }
        return { past: h.past.map(next), present, future: h.future.map(next), saved: server };
      });
      return { kind: "saved" };
    } catch (err) {
      return saveRefusal(err);
    } finally {
      setSaving(false);
    }
  }

  const present = history?.present ?? null;
  const editable = loaded !== null && mayEditDiagram(scope, loaded.workflow, loaded.capabilities);
  return {
    diagram: loaded?.blueprint.diagram ?? null,
    markers: loaded?.blueprint.markers ?? [],
    workflow: loaded?.workflow ?? null,
    editable,
    model: present,
    signature: present ? blueprintSignature(present) : "",
    stale: loaded?.staleVersion != null,
    baseVersion: loaded?.staleVersion ?? loaded?.blueprint.diagram.row_version ?? 0,
    draftKey: present && editable ? diagramDraftKey(diagramId) : null,
    canUndo: (history?.past.length ?? 0) > 0,
    canRedo: (history?.future.length ?? 0) > 0,
    dirty, loadError, saving, edit, undo, redo, discard, save, reload, resolve, keyOf, refreshMarkers, replaceStep, replaceLane,
  } satisfies DiagramEditor<BlueprintModel> & Record<string, unknown>;
}
