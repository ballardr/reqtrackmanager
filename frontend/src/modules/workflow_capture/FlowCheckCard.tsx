/**
 * Module: modules/workflow_capture/FlowCheckCard
 *
 * The flow check of a workflow on its page: the Check workflow action and what it found, each problem with a way to the
 * step it is about. `useFlowCheck` holds the result.
 *
 * External dependencies: `DetailCard`, `Badge`, `CellText`.
 */
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { DetailCard } from "../../components/DetailCard";
import { WORKFLOW_HELP } from "./help";
import { FLOW_SEVERITY_LABEL, type FlowCheck } from "./types";

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

/**
 * @param result What the last check found, or `null` before one.
 * @param codeOf A step's code as the viewer sees it.
 * @param onCheck Runs the check.
 * @param onOpenStep Opens a step the check names.
 */
export function FlowCheckCard({
  result, codeOf, onCheck, onOpenStep,
}: {
  result: FlowCheck | null;
  codeOf: (uniqueCode: string) => string;
  onCheck: () => void;
  onOpenStep: (stepId: string) => void;
}) {
  const summary = !result ? "Not checked."
    : result.problems.length === 0 ? "No problems found."
      : `${plural(result.error_count, "error")}, ${plural(result.warning_count, "warning")}.${
        result.error_count > 0 ? " Errors stop the workflow being activated." : ""}`;
  return (
    <DetailCard
      heading="Flow check" help={WORKFLOW_HELP.flowCheck}
      action={<button type="button" className="btn btn-sm" onClick={onCheck}>Check workflow</button>}
    >
      <p style={{ margin: 0 }} role="status">{summary}</p>
      {result && result.problems.length > 0 && (
        <ul className="stack" style={{ gap: "var(--space-2)", margin: 0, padding: 0, listStyle: "none" }} aria-label="Problems found">
          {result.problems.map((problem, at) => (
            <li
              key={`${problem.code}:${problem.diagram_id}:${problem.step_id}:${at}`} className="row" data-stress-row
              style={{ gap: "var(--space-2)", flexWrap: "nowrap", alignItems: "center" }}
            >
              <span style={{ flex: "none", width: "5.5rem" }}>
                <Badge tone={problem.severity === "error" ? "danger" : "warning"}>{FLOW_SEVERITY_LABEL[problem.severity]}</Badge>
              </span>
              <span style={{ flex: "1 1 0", minWidth: 0 }}><CellText lines={3}>{problem.message}</CellText></span>
              {problem.step_id && problem.step_code && (
                <button
                  type="button" className="btn btn-sm" style={{ flex: "none" }}
                  onClick={() => onOpenStep(problem.step_id!)}
                >
                  Open {codeOf(problem.step_code)}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </DetailCard>
  );
}
