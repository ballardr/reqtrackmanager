/**
 * Module: modules/workflow_capture/StepConnectionFields
 *
 * The connections of a step as fields: where it comes from and where it goes to, each connection with a reason, the step at
 * the other end and, where it applies, the words on it. One field group serves the form that adds a step and the editor of
 * a step, so a connection is chosen the same way in both.
 *
 * Responsibilities:
 * - `ConnectionFields`: the two lists over rows the caller holds, with the plan the form will carry out, if it has one.
 * - `StepConnectionsEditor`: the editor's version, over the stored connections of one step of the edited content; each
 *   change is one undo step. A connection the order implies is listed read-only, with Make explicit.
 *
 * Design decisions:
 * - A row is a connection and nothing else; whether the order makes it or a stored connection does is the plan's to say
 *   (`connectionPlan`), shown above Save in the form and as the Implied badge in the editor.
 * - Reasons are the words of each connection kind (`FLOW_REASON_LABEL`); the words on a connection are its condition.
 * - The step lists leave out what cannot take the connection (an end event has no exit, a start event no entrance), except
 *   a step a row already names, so an existing connection always shows.
 * - A row with no step chosen is a draft that stores nothing, so a connection exists only once it has both ends.
 *
 * External dependencies: `HeadedSection`, `LabeledSelect`, `TextField`, `IconAction`, `contentModel`, `connectionsOf`.
 */
import { Plus, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";

import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { FormGrid } from "../../components/FormGrid";
import { IconAction } from "../../components/IconAction";
import { ItemRow } from "../../components/ItemRow";
import { LabeledSelect } from "../../components/LabeledSelect";
import { CommitField } from "./CommitFields";
import { addFlow, connectionProblem, removeFlow, updateFlow } from "./contentModel";
import { connectionsOf } from "./connectionsOf";
import { blankConnection, type ConnectionPlan, type WantedConnection } from "./connectionPlan";
import { WORKFLOW_HELP } from "./help";
import { FLOW_REASON_LABEL, type FlowKind, type Step, type WorkflowContent } from "./types";
import { useWorkflowCode } from "./useWorkflowCode";
import type { WorkflowEditor } from "./useWorkflowEditor";

const REASONS = (Object.keys(FLOW_REASON_LABEL) as FlowKind[]).map((value) => ({ value, label: FLOW_REASON_LABEL[value] }));

const GROUPS = [
  { direction: "from" as const, title: "Comes from", add: "Add a step this one comes from" },
  { direction: "to" as const, title: "Goes to", add: "Add a step this one goes to" },
];

/**
 * @param content The content whose steps are offered.
 * @param selfId The step the connections belong to, left out of the lists; omit for a step not made yet.
 * @param rows The connections, in either direction.
 * @param onChange Called with a row's key and the values that changed.
 * @param onRemove Called with a row's key.
 * @param onAdd Called to add a row in a direction.
 * @param plan What the form will create, shown under the lists.
 * @param readOnly Shows the fields unavailable and offers no Add or remove.
 * @param problemOf Why a row's connection is not allowed, or `null`.
 * @param implied Read-only rows the order makes, listed with the rows of their direction.
 * @param context Words only a screen reader hears, telling these groups from those of another form.
 */
export function ConnectionFields({
  content, selfId, rows, onChange, onRemove, onAdd, plan, readOnly = false, problemOf, implied, context,
}: {
  content: WorkflowContent;
  selfId?: string;
  rows: readonly WantedConnection[];
  onChange: (key: string, patch: Partial<WantedConnection>) => void;
  onRemove: (key: string) => void;
  onAdd: (direction: WantedConnection["direction"]) => void;
  plan?: ConnectionPlan;
  readOnly?: boolean;
  problemOf?: (row: WantedConnection) => string | null;
  implied?: (direction: WantedConnection["direction"]) => ReactNode;
  context?: string;
}) {
  const code = useWorkflowCode(content.steps.find((s) => s.organization_id)?.organization_id);
  const optionsFor = (direction: WantedConnection["direction"], chosen: string) => content.steps
    .filter((s) => s.id !== selfId)
    .filter((s) => s.id === chosen || (direction === "from" ? s.step_type !== "end_event" : s.step_type !== "start_event"))
    .map((s: Step) => ({ value: s.id, label: `${s.number} ${s.name}${s.unique_code ? ` (${code(s.unique_code)})` : ""}` }));
  return (
    <div className="stack">
      {GROUPS.map((group) => {
        const own = rows.filter((r) => r.direction === group.direction);
        return (
          <div key={group.direction} className="stack" role="group" aria-label={`${group.title}${context ? ` ${context}` : ""}`} style={{ gap: "var(--space-1)", minWidth: 0 }}>
            <div className="row" style={{ justifyContent: "space-between", flexWrap: "nowrap" }}>
              <strong>{group.title}</strong>
              {!readOnly && <IconAction label={group.add} onClick={() => onAdd(group.direction)}><Plus aria-hidden="true" /></IconAction>}
            </div>
            <ul className="stack" style={{ gap: "var(--space-2)", margin: 0, padding: 0, listStyle: "none" }} aria-label={`${group.title}${context ? ` ${context}` : ""}`}>
              {own.map((row) => {
                const problem = problemOf?.(row) ?? null;
                return (
                  <ItemRow
                    as="li" key={row.key}
                    actions={readOnly ? undefined : (
                      <IconAction label={`Remove the connection ${group.direction === "from" ? "from" : "to"} ${content.steps.find((s) => s.id === row.stepId)?.name ?? "no step"}`} danger onClick={() => onRemove(row.key)}>
                        <Trash2 aria-hidden="true" />
                      </IconAction>
                    )}
                  >
                    <div className="stack" style={{ gap: "var(--space-1)", minWidth: 0 }}>
                      {/* The fields of a row are form fields: they flow onto further lines at a narrow width, as every form grid does. */}
                      <div data-wrap-ok><FormGrid minColumn="9rem" legend={false}>
                        <LabeledSelect
                          label="Reason" help={WORKFLOW_HELP.connectionReason} placeholder={null} value={row.kind} disabled={readOnly}
                          options={REASONS} onChange={(value) => onChange(row.key, { kind: value as FlowKind })}
                        />
                        <LabeledSelect
                          label="Step" helpNotNeeded required disabled={readOnly} value={row.stepId}
                          options={optionsFor(group.direction, row.stepId)} onChange={(value) => onChange(row.key, { stepId: value })}
                        />
                        <CommitField
                          label="Condition" help={WORKFLOW_HELP.flowLabel} value={row.label} disabled={readOnly || row.kind === "association"}
                          onCommit={(label) => onChange(row.key, { label })}
                        />
                      </FormGrid></div>
                      {problem && <span style={{ color: "var(--color-danger)" }} role="alert">{problem}</span>}
                    </div>
                  </ItemRow>
                );
              })}
              {implied?.(group.direction)}
              {own.length === 0 && !implied?.(group.direction) && <li className="text-muted">None</li>}
            </ul>
          </div>
        );
      })}
      {plan && (plan.lines.length > 0 || plan.warnings.length > 0) && (
        <div className="stack" style={{ gap: "var(--space-1)", minWidth: 0 }}>
          <strong>What will be created</strong>
          {plan.lines.length > 0 && (
            <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label="What will be created">
              {plan.lines.map((line) => (
                <li key={line.key} className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", minWidth: 0 }}>
                  <Badge tone={line.how === "refused" ? "danger" : "muted"}>
                    {line.how === "explicit" ? "Connection" : line.how === "refused" ? "Not allowed" : "From the order"}
                  </Badge>
                  <CellText lines={2}>{line.text}</CellText>
                </li>
              ))}
            </ul>
          )}
          <div role="status">
            {plan.warnings.map((warning) => <div key={warning} style={{ color: "var(--color-warning)" }}>{warning}</div>)}
          </div>
        </div>
      )}
    </div>
  );
}

/**
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param step The step whose connections are edited.
 * @param editable Whether the viewer may change the content.
 */
export function StepConnectionsEditor({
  content, editor, step, editable,
}: { content: WorkflowContent; editor: Pick<WorkflowEditor, "edit">; step: Step; editable: boolean }) {
  const [drafts, setDrafts] = useState<WantedConnection[]>([]);
  const stored: WantedConnection[] = content.flows
    .filter((f) => f.source_step_id === step.id || f.target_step_id === step.id)
    .map((f) => ({
      key: f.id, direction: f.target_step_id === step.id ? "from" as const : "to" as const,
      stepId: f.target_step_id === step.id ? f.source_step_id : f.target_step_id, kind: f.flow_kind, label: f.label,
    }));
  const rows = [...stored, ...drafts];
  const ends = (row: WantedConnection): [string, string] => (row.direction === "from" ? [row.stepId, step.id] : [step.id, row.stepId]);
  const flowOf = (key: string) => content.flows.find((f) => f.id === key);

  /** Why the row's connection is not allowed, as the content would stand without the row's own stored connection. */
  const problemOf = (row: WantedConnection): string | null => {
    if (row.stepId === "") return null;
    const others = { ...content, flows: content.flows.filter((f) => f.id !== row.key) };
    return connectionProblem(others, row.kind, ...ends(row), row.label);
  };
  const change = (key: string, patch: Partial<WantedConnection>) => {
    const row = rows.find((r) => r.key === key);
    if (!row) return;
    const next = { ...row, ...patch };
    const existing = flowOf(key);
    if (existing) {
      if (problemOf(next) === null) {
        const [source, target] = ends(next);
        editor.edit((c) => updateFlow(c, key, { source_step_id: source, target_step_id: target, flow_kind: next.kind, label: next.label }));
      }
      return;
    }
    if (next.stepId !== "" && problemOf(next) === null) {
      const [source, target] = ends(next);
      setDrafts((prev) => prev.filter((d) => d.key !== key));
      editor.edit((c) => addFlow(c, { source, target, kind: next.kind, label: next.label }).content);
      return;
    }
    setDrafts((prev) => prev.map((d) => (d.key === key ? next : d)));
  };
  const remove = (key: string) => {
    if (flowOf(key)) editor.edit((c) => removeFlow(c, key));
    else setDrafts((prev) => prev.filter((d) => d.key !== key));
  };
  const impliedRows = (direction: WantedConnection["direction"]) => connectionsOf(content, step.id)
    .filter((c) => c.flow === null && c.direction === (direction === "from" ? "incoming" : "outgoing"))
    .map((c) => (
      <ItemRow
        as="li" key={c.key} data-stress-row
        actions={editable ? (
          <button
            type="button" className="btn btn-sm"
            onClick={() => editor.edit((x) => addFlow(x, { source: c.sourceId, target: c.targetId, kind: c.kind }).content)}
          >
            Make explicit
          </button>
        ) : undefined}
      >
        <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", minWidth: 0 }}>
          <CellText lines={2}>{`${c.reason} – ${direction} – ${c.other ? `${c.other.number} ${c.other.name}` : ""}`}</CellText>
          <Badge tone="muted">Implied</Badge>
        </span>
      </ItemRow>
    ));
  const hasImplied = (direction: WantedConnection["direction"]) => impliedRows(direction);
  return (
    <ConnectionFields
      content={content} selfId={step.id} rows={rows} readOnly={!editable} problemOf={problemOf}
      onChange={change} onRemove={remove}
      onAdd={(direction) => setDrafts((prev) => [...prev, blankConnection(direction)])}
      implied={(direction) => { const found = hasImplied(direction); return found.length > 0 ? found : null; }}
      context={step.unique_code ? `of ${step.unique_code}` : undefined}
    />
  );
}
