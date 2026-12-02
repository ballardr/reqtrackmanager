/**
 * Module: hooks/usePhaseMove
 *
 * Moving a stage, or a component's track, to another phase of its workflow, with the one confirmation a closed phase
 * needs ("also mark the approved requirements as completed?"). Shared by the stage and track pickers on the delivery
 * plan page and the track and stage lists in project administration.
 *
 * Responsibilities:
 * - `requestMove` posts `{ phase_id, cascade_to_requirements }` to a transition endpoint through `useMutation` (success
 *   and failure Toasts), calls `onChanged` after a success, and for a closed phase first opens the confirmation, unless
 *   the caller may not complete requirements (`offerCompletion: false`).
 * - `dialog` is the confirmation element the host renders once.
 * - `moving` is true while a move is being posted, and `progress` is the indicator to show then: entering a locked phase
 *   runs the project's baseline checks, which takes seconds on a large project. A second request is ignored meanwhile,
 *   and the host disables its pickers.
 *
 * Design decisions: which phases a person may enter is decided by the server; this hook never gates a move.
 */
import { useState, type ReactNode } from "react";

import { api } from "../api/client";
import type { StagePhaseKind } from "../api/types";
import { CheckboxField } from "../components/FormFields";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { Spinner } from "../components/Spinner";
import { useStrings } from "../context/TerminologyContext";
import type { MutationVerb } from "./useMutation";
import { useMutation } from "./useMutation";

/** One move being requested. */
export interface PhaseMoveRequest {
  /** The transition endpoint of the stage or track. */
  path: string;
  /** The phase being moved to. */
  phase: { id: string; name: string; kind: StagePhaseKind };
  /** The noun in the feedback Toast. */
  noun: string;
  /** False when the caller may not complete requirements, so a closed phase is entered without asking (default true). */
  offerCompletion?: boolean;
}

/**
 * @param labels The closed-phase confirmation: its title, the cascade checkbox label and its help text.
 * @param verb The feedback verb (a track is "saved", a stage "moved").
 * @param onChanged Called after a successful move, so the host reloads.
 * @returns `requestMove` to call from a picker, `dialog`, the confirmation element to render once, `moving` while a move
 *   is in progress and `progress`, the indicator to render near the pickers.
 */
export function usePhaseMove(
  labels: { title: string; cascade: string; cascadeHelp: string }, verb: MutationVerb, onChanged: () => void,
): { requestMove: (request: PhaseMoveRequest) => void; dialog: ReactNode; moving: boolean; progress: ReactNode } {
  const run = useMutation();
  const strings = useStrings();
  const [moving, setMoving] = useState(false);
  const [closing, setClosing] = useState<PhaseMoveRequest | null>(null);
  const [cascade, setCascade] = useState(false);

  async function post(request: PhaseMoveRequest, cascadeToRequirements: boolean) {
    setMoving(true);
    try {
      if (await run(() => api.post(request.path, { phase_id: request.phase.id, cascade_to_requirements: cascadeToRequirements }), verb, request.noun)) {
        onChanged();
      }
    } finally {
      setMoving(false);
    }
  }

  function requestMove(request: PhaseMoveRequest) {
    if (moving) return;
    if (request.phase.kind === "closed" && request.offerCompletion !== false) {
      setCascade(false);
      setClosing(request);
    } else {
      void post(request, false);
    }
  }

  const dialog = closing && (
    <ConfirmDialog
      title={labels.title}
      message={<CheckboxField help={labels.cascadeHelp} label={labels.cascade} checked={cascade} onChange={setCascade} />}
      confirmLabel={closing.phase.name}
      onConfirm={() => {
        const request = closing;
        setClosing(null);
        void post(request, cascade);
      }}
      onCancel={() => setClosing(null)}
    />
  );
  return { requestMove, dialog, moving, progress: moving ? <Spinner label={strings.stageWorkflows.moving} /> : null };
}
