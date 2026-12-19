/**
 * Module: modules/architecture/useDiagramEditor
 *
 * The diagram editor's state for one diagram: the record, the view read from the server, the model data its lines are resolved
 * from, the layout being edited with its undo/redo history, and the calls that store it. The pure parts are in
 * `diagramEditorModel` and `diagramLines`; this hook adds loading, saving and conflict handling.
 * - Loads the diagram, view and model and reads them again after a stored change, merging into the unsaved layout. Flipping a
 *   view switch needs no read: the page resolves the lines from the model.
 * - Saves the layout, toggles and connection-detail switch, each quoting the diagram's `version`; a 409 sets `conflict` so
 *   the page offers a reload instead of overwriting a newer save.
 * - Layout edits are local until Save (one undo step each). Toggles and the connection-detail switch are diagram settings,
 *   stored when changed; the hook keeps the version current so a later layout save is not stale by its own doing.
 * - Unsaved layout edits are kept as a browser draft (`utils/editorDrafts`, written by `useDrawingSaving`) and put back when
 *   the diagram is opened again; a draft made against an older version is restored and marks the editor `conflict`, so it is
 *   never stored over a newer save.
 * - A save clears the undo history (the stored layout is the new baseline, notes take their stored ids); an edit made while
 *   the saved layout is read back is kept and stays unsaved.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { ApiError } from "../../api/client";
import { useAuth } from "../../context/AuthContext";
import { toErrorMessage } from "../../context/ToastContext";
import { readEditorDraft } from "../../utils/editorDrafts";
import { projectDiagramApi } from "./api";
import { modelWithConnection } from "./diagramModelEdit";
import {
  EMPTY_LAYOUT, commit, isDirty, layoutFromView, layoutToSave, mergeView, redo, refreshPresent, startHistory, undo,
  type EditorBox, type EditorLayout, type History,
} from "./diagramEditorModel";
import type {
  ArchitectureConnection, ArchitectureDiagram, ConnectionType, DiagramFieldValues, DiagramLabelSettingValues, DiagramModel,
  DiagramSettingValues, DiagramToggleValues, DiagramView,
} from "./types";

export interface DiagramEditor {
  diagram: ArchitectureDiagram | null;
  view: DiagramView | null;
  /** The data lines are resolved from; null until loaded. */
  model: DiagramModel | null;
  layout: EditorLayout;
  loadError: string | null;
  /** The last refusal from a store call that is not a conflict, or null. */
  saveError: string | null;
  /** True once another save advanced the diagram, or a restored draft was made against an older version; the page offers to reload. */
  conflict: boolean;
  /** What a save of the layout would send, as text, for telling whether it changed. */
  signature: string;
  /** The stored version the layout was edited against. */
  baseVersion: number;
  /** Names the diagram's browser draft; null while loading or when the diagram cannot be changed. */
  draftKey: string | null;
  saving: boolean;
  dirty: boolean;
  canUndo: boolean;
  canRedo: boolean;
  /** Applies an edit to the layout as one undo step. */
  edit: (change: (layout: EditorLayout) => EditorLayout) => void;
  /**
   * Applies an edit to the layout and stores it at once, against the diagram as last read, so a change made right after a
   * read (a line's ends after its connection was created) leaves nothing unsaved. A refusal is in `saveError`.
   */
  editAndSave: (change: (layout: EditorLayout) => EditorLayout) => void;
  undo: () => void;
  redo: () => void;
  /** Stores the layout; resolves true when stored. */
  save: () => Promise<boolean>;
  /** Stores the toggles (their rules and members); resolves true when stored. */
  saveToggles: (toggles: DiagramToggleValues[]) => Promise<boolean>;
  /** Edits the diagram's own fields (name, purpose, scope, connection detail); resolves true when stored. */
  updateFields: (values: Partial<DiagramFieldValues & DiagramSettingValues & DiagramLabelSettingValues>) => Promise<boolean>;
  /** Reads the diagram again; `discard` also drops unsaved layout changes. */
  reload: (discard?: boolean) => Promise<void>;
  /** Updates what the boxes show (a name, a type) without an undo step or an unsaved change: it is not an edit of the layout. */
  refreshBoxes: (change: (box: EditorBox) => EditorBox) => void;
  /** Reads only the model data (after an element or connection was created elsewhere on the page). */
  reloadModel: () => Promise<void>;
  /**
   * Adds a connection the server has just created to the model, so its line is drawn before the model is read again.
   *
   * @param connection The created connection.
   * @param type Its type, listed with the model when the model does not hold it yet.
   */
  addConnection: (connection: ArchitectureConnection, type: ConnectionType | undefined) => void;
  /** Replaces the record (after a status change or archive made outside the editor). */
  setDiagram: (diagram: ArchitectureDiagram) => void;
}

/** @param layout A layout. @returns What a save of it would send, as text, for telling whether it changed. */
const signatureOf = (layout: EditorLayout): string => JSON.stringify(layoutToSave(layout));

const isLayout = (value: unknown): value is EditorLayout => {
  const layout = value as Partial<EditorLayout> | null;
  return !!layout && Array.isArray(layout.boxes) && Array.isArray(layout.notes) && Array.isArray(layout.anchors)
    && Array.isArray(layout.boundaries);
};

/** @param diagramId A diagram. @returns The key of its browser draft. */
export const diagramDraftKey = (diagramId: string): string => `architecture.diagram.${diagramId}`;

/**
 * @param projectId The diagram's project.
 * @param diagramId The diagram.
 */
export function useDiagramEditor(projectId: string, diagramId: string): DiagramEditor {
  const api = useMemo(() => projectDiagramApi(projectId), [projectId]);
  const userId = useAuth().user?.id ?? "";
  const [stale, setStale] = useState(false);
  const [diagram, setDiagramState] = useState<ArchitectureDiagram | null>(null);
  // The diagram and the history as last set, which a call made before the next render (`editAndSave` just after a read) relies on.
  const diagramRef = useRef<ArchitectureDiagram | null>(null);
  const [view, setView] = useState<DiagramView | null>(null);
  const [model, setModel] = useState<DiagramModel | null>(null);
  const [history, setHistoryState] = useState<History>(() => startHistory(EMPTY_LAYOUT));
  const historyRef = useRef(history);
  const setDiagram = useCallback((next: ArchitectureDiagram) => { diagramRef.current = next; setDiagramState(next); }, []);
  const setHistory = useCallback((next: History | ((h: History) => History)) => {
    historyRef.current = typeof next === "function" ? next(historyRef.current) : next;
    setHistoryState(historyRef.current);
  }, []);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [saving, setSaving] = useState(false);
  const request = useRef(0);
  const loaded = useRef(false);

  // The layout as last rendered, so a read that resolves later can tell whether an edit was made while it was in flight.
  const latest = useRef(history.present);
  useEffect(() => { latest.current = history.present; });

  /**
   * Reads the diagram again. `discard` true replaces the layout with the stored one; false merges the stored view into it;
   * a layout is the one just saved: it replaces the editor's layout only when no edit has been made since, and otherwise
   * becomes the saved baseline, so work done while the read was in flight is kept and only that work stays unsaved.
   */
  const read = useCallback((discard: boolean | EditorLayout): Promise<void> => {
    const mine = ++request.current;
    return Promise.all([api.get(diagramId), api.view(diagramId), api.model(diagramId)])
      .then(([record, resolved, data]) => {
        if (mine !== request.current) return;
        setDiagram(record);
        setView(resolved);
        setModel(data);
        setLoadError(null);
        const justSaved = typeof discard === "object" ? discard : null;
        const replace = discard === true || !loaded.current || (justSaved !== null && signatureOf(latest.current) === signatureOf(justSaved));
        if (replace) {
          const stored = startHistory(layoutFromView(resolved));
          const draft = discard !== true && !loaded.current && !record.is_archived
            ? readEditorDraft(userId, diagramDraftKey(diagramId), isLayout) : null;
          if (draft && signatureOf(draft.value) !== signatureOf(stored.present)) {
            setHistory(commit(stored, mergeView(draft.value, resolved)));
            setStale(draft.baseVersion !== record.version);
          } else {
            setHistory(stored);
            setStale(false);
          }
          setConflict(false);
        } else {
          setHistory((h) => {
            const merged = refreshPresent(h, mergeView(h.present, resolved));
            return justSaved ? { ...merged, saved: justSaved } : merged;
          });
        }
        loaded.current = true;
      })
      .catch((err) => {
        if (mine === request.current) setLoadError(toErrorMessage(err, "This diagram could not be found, or you do not have access to it."));
      });
  }, [api, diagramId, userId, setDiagram, setHistory]);

  // A different diagram (opening an element's inside from a diagram reuses this page) starts from its own stored layout,
  // never merged into the previous diagram's boxes.
  useEffect(() => {
    loaded.current = false;
    void read(false);
  }, [read]);

  const reloadModel = useCallback(
    () => api.model(diagramId).then(setModel).catch((err) => setSaveError(toErrorMessage(err, "Could not read the diagram's connections."))),
    [api, diagramId],
  );

  /** Runs a store call, and sorts a refusal into a conflict (a newer save exists) or a message. */
  const store = useCallback(async (call: (version: number) => Promise<ArchitectureDiagram>): Promise<boolean> => {
    const current = diagramRef.current;
    if (!current) return false;
    setSaving(true);
    setSaveError(null);
    try {
      setDiagram(await call(current.version));
      return true;
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) setConflict(true);
      else setSaveError(toErrorMessage(err, "Could not save the diagram."));
      return false;
    } finally {
      setSaving(false);
    }
  }, [setDiagram]);

  /** Stores `sent` as the layout; resolves true when stored. */
  const storeLayout = useCallback(async (sent: EditorLayout) => {
    const { placements, notes, anchors, boundaries } = layoutToSave(sent);
    if (!(await store((version) => api.saveLayout(diagramId, version, placements, notes, anchors, boundaries)))) return false;
    // The stored layout is the baseline at once: the read-back below may be overtaken by a later read, which must not
    // leave the saved layout looking unsaved.
    setHistory((h) => ({ ...h, saved: sent }));
    await read(sent);
    return true;
  }, [store, read, api, diagramId, setHistory]);

  const save = useCallback(() => storeLayout(history.present), [storeLayout, history.present]);

  const saveToggles = useCallback(async (values: DiagramToggleValues[]) => {
    if (!(await store((version) => api.saveToggles(diagramId, version, values)))) return false;
    await read(false);
    return true;
  }, [store, read, api, diagramId]);

  const updateFields = useCallback(async (values: Partial<DiagramFieldValues & DiagramSettingValues & DiagramLabelSettingValues>) => {
    if (!(await store((version) => api.update(diagramId, version, values)))) return false;
    await read(false);
    return true;
  }, [store, read, api, diagramId]);

  const signature = useMemo(() => signatureOf(history.present), [history.present]);
  return {
    diagram, view, model, layout: history.present, loadError, saveError, conflict: conflict || stale, saving,
    signature, baseVersion: diagram?.version ?? 0,
    // Only while the diagram held is the one asked for: after a change of address the old layout is never kept or saved under the new one.
    draftKey: diagram && diagram.id === diagramId && !diagram.is_archived ? diagramDraftKey(diagramId) : null,
    dirty: isDirty(history), canUndo: history.past.length > 0, canRedo: history.future.length > 0,
    edit: (change) => setHistory((h) => commit(h, change(h.present))),
    editAndSave: (change) => {
      setHistory((h) => commit(h, change(h.present)));
      if (isDirty(historyRef.current)) void storeLayout(historyRef.current.present);
    },
    undo: () => setHistory(undo),
    redo: () => setHistory(redo),
    save, saveToggles, updateFields,
    refreshBoxes: (change) => setHistory((h) => refreshPresent(h, { ...h.present, boxes: h.present.boxes.map(change) })),
    reload: (discard = false) => read(discard),
    reloadModel,
    addConnection: (connection, type) => setModel((m) => (m ? modelWithConnection(m, connection, type) : m)),
    setDiagram,
  };
}
