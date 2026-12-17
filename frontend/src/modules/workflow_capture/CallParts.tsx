/**
 * Module: modules/workflow_capture/CallParts
 *
 * How a call from one workflow to another is shown and changed: the link to the called workflow, the field that chooses
 * it, the list of steps that call a workflow, and the way back to the caller.
 *
 * Design decisions:
 * - A workflow the viewer cannot open is named only as unavailable; nothing about it is known here.
 * - The way back is built from the called workflow's own list of callers, so an address cannot make it name a workflow
 *   that does not call, or one the viewer cannot open.
 * - The choices offered come from the server, which refuses any other and any call that would form a loop.
 *
 * External dependencies: the module's API, `LabeledSelect`, `HeadedSection`, `ReturnLink`.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { CellText } from "../../components/CellText";
import { HeadedSection } from "../../components/HeadedSection";
import { InlineMessage } from "../../components/InlineMessage";
import { ItemRow } from "../../components/ItemRow";
import { LabeledSelect } from "../../components/LabeledSelect";
import { ReturnLink } from "../../components/ReturnLink";
import { toErrorMessage } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import { CALL_UNAVAILABLE_TEXT, KEEP_UNAVAILABLE, callChoiceOf } from "./callChoice";
import { ownedWorkflowPath } from "./contentEditor";
import { WORKFLOW_HELP } from "./help";
import type { CallRef, CallTarget, Caller, UsedBy } from "./types";
import { useOwnedCodes } from "./useWorkflowCode";

/**
 * The called workflow as a link to it.
 *
 * @param call The reference the step carries.
 * @param scope The project or organisation the page is in.
 * @param from The calling workflow, so the page opened can lead back to it.
 */
export function CallLink({ call, scope, from }: { call: CallRef; scope: WorkflowScope; from: string }) {
  const codeOf = useOwnedCodes([call]);
  if (call.locked || !call.workflow_id) return <span className="text-muted">{CALL_UNAVAILABLE_TEXT}</span>;
  const query = call.workflow_id !== from ? `?from=${from}` : "";
  return (
    <Link to={`${ownedWorkflowPath(scope, call.project_id, call.workflow_id)}${query}`}>
      <CellText lines={2}>{`${codeOf(call)} ${call.title}`}</CellText>
    </Link>
  );
}

/**
 * The field that chooses the workflow a step calls.
 *
 * @param current The call the step has now.
 * @param value The choice (`callChoiceOf`).
 * @param onChange Takes the new choice and the workflows that can be called.
 * @param disabled Whether the field is unavailable.
 */
export function CallSelect({
  client, scope, workflowId, current, value, onChange, disabled,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  current: CallRef | null | undefined;
  value: string;
  onChange: (value: string, targets: readonly CallTarget[]) => void;
  disabled?: boolean;
}) {
  const [targets, setTargets] = useState<CallTarget[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    client.callTargets(scope, workflowId)
      .then((found) => {
        if (!live) return;
        setTargets(found);
        setError(null);
      })
      .catch((err) => {
        if (live) setError(toErrorMessage(err, "The workflows that can be called could not be loaded."));
      });
    return () => { live = false; };
  }, [client, scope, workflowId]);

  const named = [...(targets ?? []), ...(current && !current.locked ? [current] : [])];
  const codeOf = useOwnedCodes(named);
  const options = (targets ?? []).map((target) => ({ value: target.workflow_id, label: `${codeOf(target)} ${target.title}` }));
  // The call in place stays in the list although it is no longer one that could be chosen.
  if (current?.locked) options.unshift({ value: KEEP_UNAVAILABLE, label: CALL_UNAVAILABLE_TEXT });
  else if (current?.workflow_id && !options.some((o) => o.value === current.workflow_id)) {
    options.unshift({ value: current.workflow_id, label: `${codeOf(current)} ${current.title}` });
  }

  return (
    <>
      <LabeledSelect
        label="Calls" help={WORKFLOW_HELP.call} placeholder="No workflow" value={value || callChoiceOf(current)}
        onChange={(chosen) => onChange(chosen, targets ?? [])} options={options} disabled={disabled || targets === null}
      />
      {error && <InlineMessage>{error}</InlineMessage>}
    </>
  );
}

/**
 * The steps that call a workflow; nothing where none does.
 *
 * @param usedBy The callers the viewer may be told about and the number of others.
 * @param scope The project or organisation the page is in.
 * @param context Words only a screen reader hears, telling this section from the same one of another workflow ("of WFL-001").
 */
export function UsedBySection({ usedBy, scope, context }: { usedBy: UsedBy; scope: WorkflowScope; context?: string }) {
  const codeOf = useOwnedCodes(usedBy.callers);
  const { callers, hidden } = usedBy;
  if (callers.length === 0 && hidden === 0) return null;
  const stepCode = (caller: Caller) => codeOf({ ...caller, unique_code: caller.step_code });
  return (
    <HeadedSection title="Used by" context={context} help={WORKFLOW_HELP.usedBy}>
      {callers.length > 0 && (
        <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label="Callers of this workflow">
          {callers.map((caller) => (
            <ItemRow as="li" key={`${caller.step_id}:${caller.target_workflow_id}`} data-stress-row>
              <Link to={`${ownedWorkflowPath(scope, caller.project_id, caller.workflow_id)}?step=${caller.step_id}`}>
                <CellText lines={2}>{`${codeOf(caller)} ${caller.title} · ${stepCode(caller)} ${caller.step_name}`}</CellText>
              </Link>
            </ItemRow>
          ))}
        </ul>
      )}
      {hidden > 0 && (
        <p className="text-muted" style={{ margin: 0 }}>
          {`${hidden} ${hidden === 1 ? "step" : "steps"} in workflows you cannot open ${hidden === 1 ? "calls" : "call"} this workflow.`}
        </p>
      )}
    </HeadedSection>
  );
}

/** The way back to a workflow that calls the one being read. */
export function ReturnToCaller({ caller, scope }: { caller: Caller; scope: WorkflowScope }) {
  const codeOf = useOwnedCodes([caller]);
  return (
    <ReturnLink to={ownedWorkflowPath(scope, caller.project_id, caller.workflow_id)} label={`${codeOf(caller)} ${caller.title}`} />
  );
}
