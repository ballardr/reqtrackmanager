/**
 * Module: modules/workflow_capture/FlowCheckButton
 *
 * The flow check of a workflow in its page toolbar: the shared `IssuesButton` fed with what the check found, each problem
 * with a way to the step it is about, and the Check workflow action inside its list. `useFlowCheck` holds the result.
 *
 * External dependencies: `IssuesButton` (shared by the state machine editor's Validation button).
 */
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
 */
export function FlowCheckButton({
  result, codeOf, open, onOpenChange, onCheck, onOpenStep,
}: {
  result: FlowCheck | null;
  codeOf: (uniqueCode: string) => string;
  open: boolean;
  onOpenChange: (next: boolean) => void;
  onCheck: () => void;
  onOpenStep: (stepId: string) => void;
}) {
  const rows: IssueRow[] | null = result === null ? null : result.problems.map((problem, at) => ({
    key: `${problem.code}:${problem.step_id}:${at}`, severity: problem.severity, message: problem.message,
    subject: problem.step_id ?? undefined, subjectLabel: problem.step_id && problem.step_code ? codeOf(problem.step_code) : undefined,
  }));
  return (
    <IssuesButton
      label="Flow check" help={WORKFLOW_HELP.flowCheck} groupLabel="Problems found" issues={rows}
      open={open} onOpenChange={onOpenChange} onSelect={onOpenStep} onCheck={onCheck} checkLabel="Check workflow"
      blockingNote="Errors stop the workflow being activated." emptyText="No problems found."
    />
  );
}
