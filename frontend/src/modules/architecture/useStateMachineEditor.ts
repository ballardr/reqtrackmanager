/**
 * Module: modules/architecture/useStateMachineEditor
 *
 * The state machine diagram editor's state for one diagram: the model read from the server, the drawing being edited with its
 * undo/redo history, and the calls that store changes. The pure parts are in `stateMachineModel`; this hook adds loading,
 * saving and conflict handling.
 * - Loads the model and reads it again after a stored change, merging into the unsaved drawing so nothing is lost.
 * - `save` stores the drawing quoting the diagram's `version`; a stale version sets `conflict` so the page offers a reload.
 * - `write` runs the writes stored at once (states, transitions, the diagram's fields), each quoting the version and followed
 *   by a read so issues and counts are current.
 * - Only the drawing (positions, sizes, nesting, attach points) is local until Save. A state's or transition's content is
 *   stored when its form is saved, because the issues depend on it and a state's code comes from the server.
 * - Unsaved drawing edits are kept as a browser draft (`utils/editorDrafts`, written by `useDrawingSaving`) and put back when
 *   the diagram is opened again; a draft made against an older version is restored and marks the editor `conflict`.
 * - The server answers a stale version and a refused move (for example an activation with errors) with the same status;
 *   only the stale version is a conflict, told apart by its message, so a refusal never offers to discard the person's work.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { ApiError } from "../../api/client";
import { useAuth } from "../../context/AuthContext";
import { toErrorMessage } from "../../context/ToastContext";
import { readEditorDraft } from "../../utils/editorDrafts";
import { projectStateMachineApi } from "./api";
import {
  EMPTY_STATE_LAYOUT, commit, isDirty, layoutFromModel, layoutSignature, layoutToSave, mergeModel, redo, refreshPresent, startHistory,
  undo, type History, type StateMachineLayout,
} from "./stateMachineModel";
import type { ArchitectureRecordStatus, DiagramSettingValues, StateMachineFieldValues, StateMachineModel } from "./types";

/** The message the server gives a save based on an older version. */
const STALE_MESSAGE = "This record was changed by someone else";

/** @param error What a call threw. @returns True when it is a stale-version refusal (a newer save exists). */
export function isStaleVersion(error: unknown): boolean {
  return error instanceof ApiError && error.status === 409 && error.message.startsWith(STALE_MESSAGE);
}

export interface StateMachineEditor {
  /** The model as read; null until loaded. */
  model: StateMachineModel | null;
  layout: StateMachineLayout;
  loadError: string | null;
  /** The last refusal from a store call that is not a conflict, or null. */
  saveError: string | null;
  /** True once another save advanced the diagram, or a restored draft was made against an older version; the page offers to reload. */
  conflict: boolean;
  /** What a save of the drawing would send, as text, for telling whether it changed. */
  signature: string;
  /** The stored version the drawing was edited against. */
  baseVersion: number;
  /** Names the diagram's browser draft; null while loading or when the diagram cannot be changed. */
  draftKey: string | null;
  saving: boolean;
  dirty: boolean;
  canUndo: boolean;
  canRedo: boolean;
  /** Applies an edit to the drawing as one undo step. */
  edit: (change: (layout: StateMachineLayout) => StateMachineLayout) => void;
  /**
   * Applies an edit to the drawing and stores it at once, against the model as last read, so a change made right after a
   * write (a transition's ends after it was added) leaves nothing unsaved. A refusal is in `saveError`.
   */
  editAndSave: (change: (layout: StateMachineLayout) => StateMachineLayout) => void;
  undo: () => void;
  redo: () => void;
  /** Stores the drawing; resolves true when stored. */
  save: () => Promise<boolean>;
  /**
   * Runs a write that is stored at once, quoting the diagram's current version, then reads the model again. Resolves the
   * call's result, or null when it was refused (the refusal is in `saveError`, a stale version in `conflict`).
   */
  write: <T>(call: (version: number) => Promise<T>) => Promise<T | null>;
  /** Edits the diagram's own fields; resolves true when stored. */
  updateFields: (values: Partial<StateMachineFieldValues & DiagramSettingValues>) => Promise<boolean>;
  /** Moves the diagram to another status, with its parts when `cascadeParts`; resolves true when stored (a refusal is in `saveError`). */
  setStatus: (status: ArchitectureRecordStatus, cascadeParts?: boolean) => Promise<boolean>;
  /** The text of the last refusal of a store call, or null; readable at once, where `saveError` is read after a render. */
  lastRefusal: () => string | null;
  /** Reads the model again; `discard` also drops unsaved drawing changes. */
  reload: (discard?: boolean) => Promise<void>;
  /** Clears the last refusal. */
  clearError: () => void;
}

const isLayout = (value: unknown): value is StateMachineLayout => {
  const layout = value as Partial<StateMachineLayout> | null;
  return !!layout && Array.isArray(layout.boxes) && Array.isArray(layout.points) && Array.isArray(layout.notes);
};

/** @param diagramId A state machine diagram. @returns The key of its browser draft. */
export const stateMachineDraftKey = (diagramId: string): string => `architecture.state-machine.${diagramId}`;

/**
 * @param projectId The diagram's project.
 * @param diagramId The state machine diagram.
 */
export function useStateMachineEditor(projectId: string, diagramId: string): StateMachineEditor {
  const api = useMemo(() => projectStateMachineApi(projectId), [projectId]);
  const userId = useAuth().user?.id ?? "";
  const [stale, setStale] = useState(false);
  const [model, setModel] = useState<StateMachineModel | null>(null);
  const [history, setHistoryState] = useState<History>(() => startHistory(EMPTY_STATE_LAYOUT));
  // The history as last set, which `editAndSave` just after a read relies on before the next render.
  const historyRef = useRef(history);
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
  // The model last read and the read in flight: a stored change quotes the version the last read gave, so a second one made
  // while the read after the first is still running waits for it instead of quoting the version before the first.
  const modelRef = useRef<StateMachineModel | null>(null);
  const inflight = useRef<Promise<void> | null>(null);
  const refusal = useRef<string | null>(null);

  // The drawing as last rendered, so a read that resolves later can tell whether an edit was made while it was in flight.
  const latest = useRef(history.present);
  useEffect(() => { latest.current = history.present; });

  /**
   * Reads the model. `discard` true replaces the drawing with the stored one; false merges the stored model into it; a layout
   * is the one just saved: it replaces the drawing only when no edit has been made since, and otherwise becomes the saved
   * baseline, so work done while the read was in flight is kept and only that work stays unsaved.
   */
  const read = useCallback((discard: boolean | StateMachineLayout): Promise<void> => {
    const mine = ++request.current;
    const reading: Promise<void> = api.model(diagramId)
      .then((data) => {
        if (mine !== request.current) return;
        modelRef.current = data;
        setModel(data);
        setLoadError(null);
        const justSaved = typeof discard === "object" ? discard : null;
        const replace = discard === true || !loaded.current
          || (justSaved !== null && layoutSignature(latest.current) === layoutSignature(justSaved));
        if (replace) {
          const stored = startHistory(layoutFromModel(data));
          const draft = discard !== true && !loaded.current && !data.diagram.is_ended
            ? readEditorDraft(userId, stateMachineDraftKey(diagramId), isLayout) : null;
          if (draft && layoutSignature(draft.value) !== layoutSignature(stored.present)) {
            setHistory(commit(stored, mergeModel(draft.value, data)));
            setStale(draft.baseVersion !== data.diagram.version);
          } else {
            setHistory(stored);
            setStale(false);
          }
          setConflict(false);
        } else {
          setHistory((h) => {
            const merged = refreshPresent(h, mergeModel(h.present, data));
            return justSaved ? { ...merged, saved: justSaved } : { ...merged, saved: mergeModel(h.saved, data) };
          });
        }
        loaded.current = true;
      })
      .catch((err) => {
        if (mine === request.current) setLoadError(toErrorMessage(err, "This state machine diagram could not be found, or you do not have access to it."));
      })
      .finally(() => { if (inflight.current === reading) inflight.current = null; });
    inflight.current = reading;
    return reading;
  }, [api, diagramId, userId, setHistory]);

  useEffect(() => {
    loaded.current = false;
    void read(false);
  }, [read]);

  /** Runs a store call, sorting a refusal into a conflict (a newer save exists) or a message. */
  const store = useCallback(async <T,>(call: (version: number) => Promise<T>): Promise<T | null> => {
    if (!model) return null;
    setSaving(true);
    setSaveError(null);
    refusal.current = null;
    try {
      while (inflight.current) await inflight.current;
      return await call((modelRef.current ?? model).diagram.version);
    } catch (err) {
      if (isStaleVersion(err)) setConflict(true);
      else {
        refusal.current = toErrorMessage(err, "Could not save the state machine diagram.");
        setSaveError(refusal.current);
      }
      return null;
    } finally {
      setSaving(false);
    }
  }, [model]);

  /** Stores `sent` as the drawing; resolves true when stored. */
  const storeLayout = useCallback(async (sent: StateMachineLayout) => {
    const { states, transitions, notes } = layoutToSave(sent);
    if ((await store((version) => api.saveLayout(diagramId, version, states, transitions, notes))) === null) return false;
    // The stored drawing is the baseline at once: the read-back may be overtaken by a later read, which must not leave the
    // saved drawing looking unsaved.
    setHistory((h) => ({ ...h, saved: sent }));
    await read(sent);
    return true;
  }, [store, read, api, diagramId, setHistory]);

  const save = useCallback(() => storeLayout(history.present), [storeLayout, history.present]);

  const write = useCallback(async <T,>(call: (version: number) => Promise<T>): Promise<T | null> => {
    const result = await store(call);
    if (result !== null) await read(false);
    return result;
  }, [store, read]);

  const updateFields = useCallback(
    async (values: Partial<StateMachineFieldValues & DiagramSettingValues>) => (await write((version) => api.update(diagramId, version, values))) !== null,
    [write, api, diagramId],
  );

  const setStatus = useCallback(
    async (status: ArchitectureRecordStatus, cascadeParts = false) =>
      (await write((version) => api.setStatus(diagramId, version, status, cascadeParts))) !== null,
    [write, api, diagramId],
  );

  const signature = useMemo(() => layoutSignature(history.present), [history.present]);
  return {
    model, layout: history.present, loadError, saveError, conflict: conflict || stale, saving,
    signature, baseVersion: model?.diagram.version ?? 0,
    // Only while the diagram held is the one asked for: after a change of address the old drawing is never kept or saved under the new one.
    draftKey: model && model.diagram.id === diagramId && !model.diagram.is_ended ? stateMachineDraftKey(diagramId) : null,
    dirty: isDirty(history), canUndo: history.past.length > 0, canRedo: history.future.length > 0,
    edit: (change) => setHistory((h) => commit(h, change(h.present))),
    editAndSave: (change) => {
      setHistory((h) => commit(h, change(h.present)));
      if (isDirty(historyRef.current)) void storeLayout(historyRef.current.present);
    },
    undo: () => setHistory(undo),
    redo: () => setHistory(redo),
    save, write, updateFields, setStatus, lastRefusal: () => refusal.current,
    reload: (discard = false) => read(discard),
    clearError: () => setSaveError(null),
  };
}
