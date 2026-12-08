/**
 * Module: modules/workflow_capture/BpmnSelectionPanel
 *
 * The panel beside the BPMN editor's canvas: choosing an element or connection from a list, and changing or removing the
 * one chosen. It is the keyboard route to everything the canvas does with a pointer except moving, which the arrow keys
 * do on the canvas.
 *
 * Design decisions:
 * - A name or label is applied when the field loses focus or Enter is pressed, so one edit is one undo step.
 * - "Connect to" offers only the elements the notation allows a connection to.
 *
 * - Escape in a field returns the focus to the selected item on the canvas.
 *
 * External dependencies: `DetailCard`, `TextField`, `LabeledSelect`.
 */
import { useState } from "react";

import type { GraphCanvasSelection } from "../../components/GraphCanvas";
import { DetailCard } from "../../components/DetailCard";
import { TextField } from "../../components/FormFields";
import { LabeledSelect } from "../../components/LabeledSelect";
import { returnFocusToCanvas } from "../../utils/canvasFocus";
import {
  BPMN_TYPES, connect, edgeTitle, nodeTitle, type BpmnEdge, type BpmnModel, type BpmnNode, type BpmnStepType,
} from "./bpmnModel";
import { WORKFLOW_HELP } from "./help";
import { NAME_MAX, STEP_TYPE_LABEL, type Step } from "./types";

/** A one-line field that reports its value once, on leaving it or pressing Enter. Remounted for each subject. */
function CommitField({ label, value, onCommit, help }: { label: string; value: string; onCommit: (value: string) => void; help: string }) {
  const [draft, setDraft] = useState(value);
  const commit = () => {
    const next = draft.trim();
    if (next !== value) onCommit(next);
  };
  return (
    <TextField
      help={help} label={label} value={draft} onChange={setDraft}
      inputProps={{ maxLength: NAME_MAX, onBlur: commit, onKeyDown: (e) => { if (e.key === "Enter") commit(); } }}
    />
  );
}

export interface SelectionActions {
  onSelect: (selection: GraphCanvasSelection | null) => void;
  onRename: (id: string, name: string) => void;
  onRetype: (id: string, type: BpmnStepType) => void;
  onConnect: (source: string, target: string) => void;
  onLabel: (id: string, label: string) => void;
  onRemove: (selection: GraphCanvasSelection) => void;
  /** Opens the step an element stands for; absent while there are unsaved changes. */
  onOpenStep?: (step: Step) => void;
}

/**
 * @param model The drawing being edited.
 * @param selection What is selected, if anything.
 * @param editable Whether the viewer may change the drawing.
 * @param stepOf The stored step an element stands for, if it has been saved.
 * @param codeOf A step's code as the viewer sees it.
 * @param diagramName The diagram's name, which completes the card's accessible name.
 */
export function BpmnSelectionPanel({
  model, selection, editable, stepOf, codeOf, diagramName, onSelect, onRename, onRetype, onConnect, onLabel, onRemove, onOpenStep,
}: {
  model: BpmnModel;
  selection: GraphCanvasSelection | null;
  editable: boolean;
  stepOf: (elementId: string) => Step | undefined;
  codeOf: (uniqueCode: string) => string;
  diagramName: string;
} & SelectionActions) {
  const node: BpmnNode | undefined = selection?.kind === "node" ? model.nodes.find((n) => n.id === selection.id) : undefined;
  const edge: BpmnEdge | undefined = selection?.kind === "edge" ? model.edges.find((e) => e.id === selection.id) : undefined;
  const step = node ? stepOf(node.id) : undefined;
  const choices = [
    ...model.nodes.map((n) => ({ value: `node:${n.id}`, label: `${nodeTitle(n)} (${STEP_TYPE_LABEL[n.type]})` })),
    ...model.edges.map((e) => ({ value: `edge:${e.id}`, label: `Connection ${edgeTitle(model, e)}` })),
  ];
  const targets = node
    ? model.nodes.filter((n) => n.id !== node.id && connect(model, node.id, n.id).problem === null)
      .map((n) => ({ value: n.id, label: `${nodeTitle(n)} (${STEP_TYPE_LABEL[n.type]})` }))
    : [];

  return (
    <DetailCard
      heading="Selection" context={`of ${diagramName}`} help={WORKFLOW_HELP.bpmnSelection}
      onKeyDown={(event) => returnFocusToCanvas(event, selection)}
    >
      <LabeledSelect
        helpNotNeeded label="Selected" placeholder="Nothing selected"
        value={node ? `node:${node.id}` : edge ? `edge:${edge.id}` : ""}
        onChange={(value) => {
          const [kind, id] = value.split(":");
          onSelect(id ? { kind: kind === "edge" ? "edge" : "node", id } : null);
        }}
        options={choices}
      />
      {node && (
        <>
          {step && <p className="text-muted" style={{ margin: 0 }}>Step {codeOf(step.unique_code)}</p>}
          {editable ? (
            <>
              <CommitField key={`name:${node.id}:${node.name}`} label="Name" value={node.name} onCommit={(name) => onRename(node.id, name)} help={WORKFLOW_HELP.bpmnName} />
              <LabeledSelect
                label="Type" help={WORKFLOW_HELP.stepType} placeholder={null} value={node.type}
                onChange={(type) => onRetype(node.id, type as BpmnStepType)}
                options={BPMN_TYPES.map((type) => ({ value: type, label: STEP_TYPE_LABEL[type] }))}
              />
              <LabeledSelect
                label="Connect to" help={WORKFLOW_HELP.bpmnConnect} placeholder="Choose an element" value=""
                disabled={targets.length === 0} options={targets}
                onChange={(target) => { if (target) onConnect(node.id, target); }}
              />
            </>
          ) : (
            <p style={{ margin: 0, overflowWrap: "anywhere" }}>{nodeTitle(node)} · {STEP_TYPE_LABEL[node.type]}</p>
          )}
        </>
      )}
      {edge && (
        <>
          <p style={{ margin: 0, overflowWrap: "anywhere" }}>{edgeTitle(model, edge)}</p>
          {editable && edge.kind === "sequence" && (
            <CommitField key={`label:${edge.id}:${edge.label}`} label="Label" value={edge.label} onCommit={(label) => onLabel(edge.id, label)} help={WORKFLOW_HELP.flowLabel} />
          )}
        </>
      )}
      {(step && onOpenStep) || (editable && (node || edge)) ? (
        <div className="row" style={{ gap: "var(--space-2)", flexWrap: "wrap" }} data-stress-row>
          {step && onOpenStep && (
            <button type="button" className="btn btn-sm" onClick={() => onOpenStep(step)}>Open step</button>
          )}
          {editable && selection && (node || edge) && (
            <button type="button" className="btn btn-sm btn-danger" onClick={() => onRemove(selection)}>
              {node ? "Remove from diagram" : "Remove connection"}
            </button>
          )}
        </div>
      ) : null}
    </DetailCard>
  );
}
