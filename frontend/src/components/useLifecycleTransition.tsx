/**
 * Module: components/useLifecycleTransition
 *
 * The lifecycle of every record kind with the approval-free `draft -> active` states, with Withdrawn and Abandoned as the branch end states, (Persona,
 * Stakeholder, Stakeholder Need), as the pieces `RecordHeader` draws: the lifecycle track (Draft and Active on the
 * main path, Withdrawn or Abandoned as the branch end state) and Activate as its Promote move, which opens a comment confirmation
 * (`CommentConfirmDialog`; the comment is optional). Withdraw, Abandon, Reinstate and Restart are the shared end-state moves
 * (`RecordHeader`'s `endState`).
 *
 * Design decisions: Activate needs the right to edit the record (`rights`): without it the next step is a padlock with the
 * reason. `hidden` removes the move for a record that cannot be changed from the current page (an organisation record opened
 * inside a project).
 *
 * External dependencies: `CommentConfirmDialog`, `lifecycleSteps`.
 */
import { useState, type ReactNode } from "react";

import type { RecordRights } from "../hooks/useRecordRights";
import { CommentConfirmDialog } from "./CommentConfirmDialog";
import type { LifecycleTrackProps } from "./LifecycleTrack";
import { lifecycleSteps } from "./lifecycleSteps";

export type LifecycleAction = "activate";
export type ApprovalFreeStatus = "draft" | "active" | "withdrawn" | "abandoned";

/**
 * @param noun Singular noun for dialog titles, e.g. "Persona".
 * @param status Current lifecycle state.
 * @param labels The type's `*_STATUS_LABEL` map.
 * @param descriptions The type's `*_STATUS_DESCRIPTION` map.
 * @param activateBody Explains what activating does.
 * @param onTransition Performs the transition with the optional comment.
 * @param rights What the reader may do to the record (`useRecordRights`); Activate needs `edit`.
 * @param hidden True when the record cannot be changed from this page: the track shows its state with no move.
 * @returns `lifecycle` for `RecordHeader` and `dialog`, which the page renders anywhere inside its tree.
 */
export function useLifecycleTransition({
  noun, status, labels, descriptions, activateBody, onTransition, rights, hidden = false,
}: {
  noun: string;
  status: ApprovalFreeStatus;
  labels: Record<ApprovalFreeStatus, string>;
  descriptions: Record<ApprovalFreeStatus, string>;
  activateBody: string;
  onTransition: (action: LifecycleAction, comment: string) => Promise<void>;
  rights: RecordRights;
  hidden?: boolean;
}): { lifecycle: LifecycleTrackProps; dialog: ReactNode } {
  const [action, setAction] = useState<LifecycleAction | null>(null);

  const copy: Record<LifecycleAction, { title: string; body: string; confirmLabel: string }> = {
    activate: { title: `Activate this ${noun}?`, body: activateBody, confirmLabel: "Activate" },
  };

  const lifecycle: LifecycleTrackProps = {
    steps: lifecycleSteps(["draft", "active"], labels, { descriptions }),
    current: status,
    offPath: status === "abandoned"
      ? { key: "abandoned", label: labels.abandoned, description: descriptions.abandoned, after: "draft" }
      : { key: "withdrawn", label: labels.withdrawn, description: descriptions.withdrawn, after: "active" },
    promote: !hidden && status === "draft" ? rights.promote("edit", labels.active, { to: "active", onPromote: () => setAction("activate") }) : undefined,
  };

  const dialog = action ? (
    <CommentConfirmDialog
      title={copy[action].title}
      intro={copy[action].body}
      ariaLabel="Transition comment"
      confirmLabel={copy[action].confirmLabel}
      onConfirm={async (comment) => {
        setAction(null);
        await onTransition(action, comment);
      }}
      onCancel={() => setAction(null)}
    />
  ) : null;

  return { lifecycle, dialog };
}
