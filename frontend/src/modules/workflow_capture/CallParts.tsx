/**
 * Module: modules/workflow_capture/CallParts
 *
 * How a call from one diagram to another is shown and changed: the link to the called diagram, the field that chooses
 * it, the same field saving at once beside a diagram editor, the list of steps that call a diagram, and the way back to
 * the caller.
 *
 * Design decisions:
 * - A diagram the viewer cannot open is named only as unavailable; nothing about it is known here.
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
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { ReturnLink } from "../../components/ReturnLink";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import { CALL_UNAVAILABLE_TEXT, KEEP_UNAVAILABLE, calledDiagramChange, callChoiceOf } from "./callChoice";
import { ownedWorkflowPath } from "./diagramEditor";
import { WORKFLOW_HELP } from "./help";
import type { CallRef, CallTarget, Caller, Step, UsedBy } from "./types";
import { useOwnedCodes } from "./useWorkflowCode";

/**
 * The called diagram as a link to its workflow.
 *
 * @param call The reference the step carries.
 * @param scope The project or organisation the page is in.
 * @param from The calling workflow, so the page opened can lead back to it.
 */
export function CallLink({ call, scope, from }: { call: CallRef; scope: WorkflowScope; from: string }) {
  const codeOf = useOwnedCodes([call]);
  if (call.locked || !call.workflow_id) return <span className="text-muted">{CALL_UNAVAILABLE_TEXT}</span>;
  const query = new URLSearchParams({ diagram: call.diagram_id ?? "" });
  if (call.workflow_id !== from) query.set("from", from);
  const text = `${codeOf(call)} ${call.title} · ${call.diagram_name}`;
  return (
    <Link to={`${ownedWorkflowPath(scope, call.project_id, call.workflow_id)}?${query.toString()}`}>
      <CellText lines={2}>{text}</CellText>
    </Link>
  );
}

/**
 * The field that chooses the diagram a step calls.
 *
 * @param diagramId The diagram the step is in, which decides what may be called.
 * @param current The call the step has now.
 * @param value The choice (`callChoiceOf`).
 * @param onChange Takes the new choice.
 */
export function CallSelect({
  client, scope, workflowId, diagramId, current, value, onChange, disabled,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  diagramId: string;
  current: CallRef | null | undefined;
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
}) {
  const [targets, setTargets] = useState<CallTarget[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    client.callTargets(scope, workflowId, diagramId)
      .then((found) => {
        if (!live) return;
        setTargets(found);
        setError(null);
      })
      .catch((err) => {
        if (live) setError(toErrorMessage(err, "The diagrams that can be called could not be loaded."));
      });
    return () => { live = false; };
  }, [client, scope, workflowId, diagramId]);

  const named = [...(targets ?? []), ...(current && !current.locked ? [current] : [])];
  const codeOf = useOwnedCodes(named);
  const options = (targets ?? []).flatMap((target) => target.diagrams.map((diagram) => ({
    value: diagram.id, label: `${codeOf(target)} ${target.title} · ${diagram.name}`,
  })));
  // The call in place stays in the list although it is no longer one that could be chosen.
  if (current?.locked) options.unshift({ value: KEEP_UNAVAILABLE, label: CALL_UNAVAILABLE_TEXT });
  else if (current?.diagram_id && !options.some((o) => o.value === current.diagram_id)) {
    options.unshift({ value: current.diagram_id, label: `${codeOf(current)} ${current.title} · ${current.diagram_name}` });
  }

  return (
    <>
      <LabeledSelect
        label="Calls" help={WORKFLOW_HELP.call} placeholder="No diagram" value={value} onChange={onChange}
        options={options} disabled={disabled || targets === null}
      />
      {error && <InlineMessage>{error}</InlineMessage>}
    </>
  );
}

/**
 * A step's call beside a diagram editor, where it is saved as soon as it is chosen.
 *
 * @param step The stored step.
 * @param editable Whether the viewer may change it.
 * @param pending The editor holds unsaved changes, so the call cannot be changed yet.
 * @param onSaved Takes the step as it was stored.
 */
export function StepCallField({
  client, scope, workflowId, step, editable, pending, onSaved,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  step: Step;
  editable: boolean;
  pending: boolean;
  onSaved: (step: Step) => void;
}) {
  const { showToast } = useToast();
  const [saving, setSaving] = useState(false);
  const initial = callChoiceOf(step.call);

  async function choose(chosen: string) {
    const called = calledDiagramChange(initial, chosen);
    if (called === undefined) return;
    setSaving(true);
    try {
      onSaved(await client.updateStep(scope, step.id, step.row_version, { called_diagram_id: called }));
      showToast(called ? "Call saved." : "Call removed.");
    } catch (err) {
      showToast(toErrorMessage(err, "The call could not be saved."), "error");
    } finally {
      setSaving(false);
    }
  }

  const link = step.call && <CallLink call={step.call} scope={scope} from={workflowId} />;
  if (editable && !pending) {
    return (
      <div className="stack" style={{ gap: "var(--space-1)" }}>
        <CallSelect
          client={client} scope={scope} workflowId={workflowId} diagramId={step.diagram_id} current={step.call}
          value={initial} onChange={(chosen) => void choose(chosen)} disabled={saving}
        />
        {link}
      </div>
    );
  }
  return (
    <RecordFieldGroup label="Calls" help={WORKFLOW_HELP.call}>
      {link || <span className="text-muted">No diagram</span>}
      {editable && <p className="text-muted" style={{ margin: 0 }}>Save the diagram to change what this step calls.</p>}
    </RecordFieldGroup>
  );
}

/**
 * The steps that call a diagram; nothing where none does.
 *
 * @param usedBy The callers the viewer may be told about and the number of others.
 * @param diagramName Tells apart the sections of a page with several diagrams.
 */
export function UsedBySection({ usedBy, scope, diagramName }: { usedBy: UsedBy; scope: WorkflowScope; diagramName: string }) {
  const codeOf = useOwnedCodes(usedBy.callers);
  const { callers, hidden } = usedBy;
  if (callers.length === 0 && hidden === 0) return null;
  const stepCode = (caller: Caller) => codeOf({ ...caller, unique_code: caller.step_code });
  return (
    <HeadedSection title="Used by" context={`of ${diagramName}`} help={WORKFLOW_HELP.usedBy}>
      {callers.length > 0 && (
        <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label={`Callers of ${diagramName}`}>
          {callers.map((caller) => (
            <ItemRow as="li" key={`${caller.step_id}:${caller.target_diagram_id}`} data-stress-row>
              <Link to={`${ownedWorkflowPath(scope, caller.project_id, caller.workflow_id)}?step=${caller.step_id}`}>
                <CellText lines={2}>{`${codeOf(caller)} ${caller.title} · ${stepCode(caller)} ${caller.step_name}`}</CellText>
              </Link>
            </ItemRow>
          ))}
        </ul>
      )}
      {hidden > 0 && (
        <p className="text-muted" style={{ margin: 0 }}>
          {`${hidden} ${hidden === 1 ? "step" : "steps"} in workflows you cannot open ${hidden === 1 ? "calls" : "call"} this diagram.`}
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
