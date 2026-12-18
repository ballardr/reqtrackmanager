/**
 * Module: modules/workflow_capture/useWorkflowLifecycle
 *
 * A workflow's states as the pieces `RecordHeader` draws: the lifecycle track, its Promote move, the other moves as rows
 * of the actions menu, and the dialog each move opens.
 *
 * Responsibilities:
 * - Show Under review only where the project uses that step or the workflow is under review.
 * - Offer only the moves the server allows the viewer (`allowed_next_statuses`); the server checks each again.
 * - Offer keeping a version, starting a revision of an Approved workflow and discarding a pending revision.
 * - Hand what the flow check found to the page when it refuses a move, which leaves the workflow as it was.
 *
 * External dependencies: `CommentConfirmDialog`, `ConfirmDialog`, `lifecycleSteps`, `useApprovalStatus`'s result.
 */
import { useState, type ReactNode } from "react";

import type { ActionMenuItem } from "../../components/ActionMenu";
import { CommentConfirmDialog } from "../../components/CommentConfirmDialog";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import type { LifecyclePromote, LifecycleTrackProps } from "../../components/LifecycleTrack";
import { lifecycleSteps } from "../../components/lifecycleSteps";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import type { RecordApprovalStatus } from "../../hooks/useApprovalStatus";
import { useWorkflowCode } from "./useWorkflowCode";
import type { WorkflowApi, WorkflowScope } from "./api";
import { flowProblems } from "./flowProblems";
import { stepsInUse } from "./stepsInUse";
import {
  WORKFLOW_STATUS_DESCRIPTION, WORKFLOW_STATUS_LABEL, type FlowProblem, type WorkflowDetail, type WorkflowStatus,
} from "./types";

type Move = "submit" | "approve" | "return" | "withdraw" | "revise" | "reinstate" | "archive" | "save";

interface MoveCopy {
  title: string;
  intro: string;
  confirmLabel: string;
  done: string;
  /** The state the move leads to; keeping a version leads to none. */
  to?: WorkflowStatus;
}

const MOVES: Record<Move, MoveCopy> = {
  submit: {
    title: "Submit this workflow for review?", confirmLabel: "Submit", done: "Workflow submitted for review.", to: "in_review",
    intro: "An approver is asked to approve it. It stays under review if it is changed meanwhile.",
  },
  approve: {
    title: "Approve this workflow?", confirmLabel: "Approve", done: "Workflow approved.", to: "approved",
    intro: "The workflow becomes read-only and this content is the one in use.",
  },
  return: {
    title: "Return this workflow to draft?", confirmLabel: "Return to draft", done: "Workflow returned to draft.", to: "draft",
    intro: "Say what has to change before it is submitted again.",
  },
  withdraw: {
    title: "Withdraw this workflow from review?", confirmLabel: "Withdraw", done: "Workflow withdrawn.", to: "draft",
    intro: "It returns to draft.",
  },
  revise: {
    title: "Start a revision?", confirmLabel: "Start revision", done: "Revision started.", to: "draft",
    intro: "The workflow returns to draft so it can be changed. The approved version stays in use until the revision is approved.",
  },
  reinstate: {
    title: "Reinstate this workflow?", confirmLabel: "Reinstate", done: "Workflow reinstated.", to: "draft",
    intro: "It returns to draft.",
  },
  archive: {
    title: "Archive this workflow?", confirmLabel: "Archive", done: "Workflow archived.", to: "archived",
    intro: "It is kept for the record and no longer in use. A pending revision ends.",
  },
  save: {
    title: "Save a version?", confirmLabel: "Save version", done: "Version saved.",
    intro: "A copy of the workflow as it stands is kept and can be restored later.",
  },
};

/**
 * @param workflow The workflow as the viewer sees it.
 * @param client The module's API.
 * @param scope The project or organisation the page belongs to.
 * @param own Whether the workflow belongs to that scope: another owner's has no moves.
 * @param canManage Whether the viewer may change it.
 * @param approval The record's approval status (`useApprovalStatus`).
 * @param onChanged Reloads the page after a move.
 * @param onInvalid Shows what the flow check found when it refuses a move.
 * @returns `lifecycle` and `menuRows` for `RecordHeader`, `dialog`, which the page renders inside its tree,
 *   `startRevision`, which opens the confirmation for an Approved workflow (absent unless the viewer may start one), and
 *   `discardRevision`, which opens the same confirmation as the menu's row (absent unless the viewer may discard one).
 */
export function useWorkflowLifecycle({
  workflow, client, scope, own, canManage, approval, onChanged, onInvalid,
}: {
  workflow: WorkflowDetail | null;
  client: WorkflowApi;
  scope: WorkflowScope;
  own: boolean;
  canManage: boolean;
  approval: RecordApprovalStatus;
  onChanged: () => void;
  onInvalid: (problems: FlowProblem[]) => void;
}): {
  lifecycle: LifecycleTrackProps | undefined; menuRows: ActionMenuItem[]; dialog: ReactNode;
  startRevision: (() => void) | undefined; discardRevision: (() => void) | undefined;
} {
  const { showToast } = useToast();
  const [move, setMove] = useState<Move | null>(null);
  const [discarding, setDiscarding] = useState<{ steps: string[] | null } | null>(null);
  const code = useWorkflowCode(scope.kind === "org" ? scope.organizationId : null);
  if (!workflow) return { lifecycle: undefined, menuRows: [], dialog: null, startRevision: undefined, discardRevision: undefined };

  const { status } = workflow;
  const allowed = new Set(workflow.allowed_next_statuses);
  const next: WorkflowStatus | null = status === "draft"
    ? (workflow.review_step ? "in_review" : "approved")
    : status === "in_review" ? "approved" : null;

  let promote: LifecyclePromote | undefined;
  if (next && allowed.has(next)) {
    const chosen: Move = next === "in_review" ? "submit" : "approve";
    const open = () => setMove(chosen);
    promote = chosen === "approve" ? approval.approve(next, open) : { to: next, onPromote: open };
  } else if (own && status === "in_review") {
    promote = { to: "approved", blockedReason: "Only a Workflow Approver may approve this workflow." };
  }

  const review = workflow.review_step || status === "in_review";
  const lifecycle: LifecycleTrackProps = {
    steps: lifecycleSteps<WorkflowStatus>(
      review ? ["draft", "in_review", "approved"] : ["draft", "approved"], WORKFLOW_STATUS_LABEL,
      { descriptions: WORKFLOW_STATUS_DESCRIPTION },
    ),
    current: status,
    offPath: { key: "archived", label: WORKFLOW_STATUS_LABEL.archived, description: WORKFLOW_STATUS_DESCRIPTION.archived },
    promote,
  };

  const menuRows: ActionMenuItem[] = [];
  const offer = (label: string, chosen: Move, danger = false) => menuRows.push({ label, danger, onSelect: () => setMove(chosen) });
  if (allowed.has("draft")) {
    if (status === "in_review") {
      if (workflow.return_needs_comment) offer("Return to draft", "return");
      else offer("Withdraw", "withdraw");
    }
    if (status === "archived") offer("Reinstate", "reinstate");
  }
  if (own && canManage) offer("Save version", "save");
  const startRevision = own && canManage && status === "approved" ? () => setMove("revise") : undefined;
  const discardRevision = own && canManage && workflow.revision ? () => setDiscarding({ steps: null }) : undefined;
  if (discardRevision) menuRows.push({ label: "Discard revision", danger: true, onSelect: discardRevision });
  if (allowed.has("archived")) offer("Archive", "archive", true);

  async function run(chosen: Move, comment: string, current: WorkflowDetail) {
    const copy = MOVES[chosen];
    try {
      if (chosen === "revise") {
        await client.startRevision(scope, current.id, current.row_version);
        showToast(copy.done);
      } else if (copy.to) {
        const moved = await client.transition(scope, current.id, copy.to, current.row_version, comment);
        showToast(copy.done);
        for (const outcome of moved.archive_outcomes ?? []) {
          if (!outcome.archived) {
            showToast(`${code(outcome.workflow.unique_code ?? "")} was not archived: ${outcome.reason}`, "error");
          }
        }
      } else {
        await client.saveVersion(scope, current.id, comment);
        showToast(copy.done);
      }
    } catch (err) {
      showToast(toErrorMessage(err, "The workflow could not be changed."), "error");
      const problems = flowProblems(err);
      if (problems) {
        onInvalid(problems);
        return;
      }
    }
    onChanged();
  }

  async function discard(deleteLinks: boolean, current: WorkflowDetail) {
    setDiscarding(null);
    try {
      await client.discardRevision(scope, current.id, current.row_version, deleteLinks);
      showToast("Revision discarded.");
    } catch (err) {
      const steps = stepsInUse(err);
      if (steps && !deleteLinks) {
        setDiscarding({ steps });
        return;
      }
      showToast(toErrorMessage(err, "The revision could not be discarded."), "error");
    }
    onChanged();
  }

  let dialog: ReactNode = null;
  if (move === "revise") {
    const copy = MOVES.revise;
    dialog = (
      <ConfirmDialog
        title={copy.title} message={copy.intro} confirmLabel={copy.confirmLabel}
        onConfirm={() => { setMove(null); void run("revise", "", workflow); }}
        onCancel={() => setMove(null)}
      />
    );
  } else if (move) {
    const copy = MOVES[move];
    const replaced = move === "approve" ? workflow.replaces.filter((ref) => ref.unique_code !== null) : [];
    const archives = replaced.length > 0
      ? ` Approving also archives ${replaced.map((ref) => code(ref.unique_code ?? "")).join(", ")}, which this workflow replaces, unless another workflow calls ${replaced.length === 1 ? "it" : "one"}.`
      : "";
    dialog = (
      <CommentConfirmDialog
        title={copy.title}
        intro={`${copy.intro}${archives}`}
        confirmLabel={copy.confirmLabel}
        commentLabel={move === "save" ? "Note" : "Comment"}
        commentRequired={move === "return"}
        onConfirm={async (comment) => {
          setMove(null);
          await run(move, comment, workflow);
        }}
        onCancel={() => setMove(null)}
      />
    );
  } else if (discarding) {
    const version = workflow.revision?.approved_version_no;
    dialog = (
      <ConfirmDialog
        title="Discard this revision?"
        message={discarding.steps
          ? `These steps are only in the revision and have links or comments: ${discarding.steps.map(code).join(", ")}. Discarding removes their links.`
          : `The workflow returns to version ${version}, which is approved. The content of the revision is kept in the version list.`}
        confirmLabel={discarding.steps ? "Discard and remove links" : "Discard revision"}
        onConfirm={() => void discard(discarding.steps !== null, workflow)}
        onCancel={() => setDiscarding(null)}
      />
    );
  }

  return { lifecycle, menuRows, dialog, startRevision, discardRevision };
}
