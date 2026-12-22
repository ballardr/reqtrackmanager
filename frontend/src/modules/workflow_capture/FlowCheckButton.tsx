/**
 * Module: modules/workflow_capture/FlowCheckButton
 *
 * The flow check of a workflow: the shared `IssuesButton` fed with what the check found, each problem with a way to the step
 * it is about. `useFlowCheck` holds the result.
 *
 * Design decisions:
 * - For content that can still change (a draft, a workflow under review, a withdrawn or abandoned one) it is a toolbar button with the Check
 *   workflow action in its list.
 * - For content that cannot (an Approved workflow) there is no button and no action to check again: approval needed a clean
 *   check, so the check is offered only as the reasons behind the "No longer valid" badge, opened from that badge (`anchorRef`).
 *
 * External dependencies: `IssuesButton` (shared by the state machine editor's Validation button).
 */
import type { RefObject } from "react";

import { type IssueRow, IssuesButton } from "../../components/IssuesButton";
import { WORKFLOW_HELP } from "./help";
import type { FlowCheck } from "./types";

/**
 * @param result What the last check found, or `null` before one.
 * @param codeOf A step's code as the viewer sees it.
 * @param open Whether the list is open.
 * @param onOpenChange Called with the new open state when the button is pressed or the list closes itself.
 * @param onCheck Runs the check.
 * @param onOpenStep Opens a step the check names.
 * @param anchorRef The "No longer valid" badge, for an Approved workflow: no button is drawn and the list opens from it.
 */
export function FlowCheckButton({
  result, codeOf, open, onOpenChange, onCheck, onOpenStep, anchorRef,
}: {
  result: FlowCheck | null;
  codeOf: (uniqueCode: string) => string;
  open: boolean;
  onOpenChange: (next: boolean) => void;
  onCheck: () => void;
  onOpenStep: (stepId: string) => void;
  anchorRef?: RefObject<HTMLElement | null>;
}) {
  const rows: IssueRow[] | null = result === null ? null : result.problems.map((problem, at) => ({
    key: `${problem.code}:${problem.step_id}:${at}`, severity: problem.severity, message: problem.message,
    subject: problem.step_id ?? undefined, subjectLabel: problem.step_id && problem.step_code ? codeOf(problem.step_code) : undefined,
  }));
  return (
    <IssuesButton
      label="Flow check" help={WORKFLOW_HELP.flowCheck} groupLabel="Problems found" issues={rows}
      open={open} onOpenChange={onOpenChange} onSelect={onOpenStep} anchorRef={anchorRef}
      onCheck={anchorRef ? undefined : onCheck} checkLabel="Check workflow"
      blockingNote={anchorRef
        ? "This workflow no longer passes the flow check. It stays Approved; start a revision to correct it."
        : "Errors stop the workflow being approved."}
      emptyText="No problems found."
    />
  );
}
