/**
 * Module: modules/workflow_capture/BpmnSelectionPanel
 *
 * The panel beside the BPMN editor's canvas: choosing a pool, lane, element or connection from a list, and changing or
 * removing the one chosen. It is the keyboard route to what the canvas does with a pointer; moving and resizing are done
 * with the arrow keys on the canvas.
 *
 * Design decisions:
 * - A name or label is applied when the field loses focus or Enter is pressed, so one edit is one undo step.
 * - "Connect to" offers only what the notation allows a connection to; an activity also has "Failure path to", which draws
 *   an error boundary event on it.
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
  ACTIVITY_TYPES, BPMN_TYPES, addFailurePath, connect, edgeTitle, endTitle, nodeTitle, otherTitle, type BpmnModel, type BpmnStepType,
} from "./bpmnModel";
import { lanesIn } from "./bpmnPools";
import { containerTitle } from "./bpmnShapes";
import { WORKFLOW_HELP } from "./help";
import { LANE_KIND_LABEL, NAME_MAX, STEP_TYPE_LABEL, type Step } from "./types";

/** A one-line field that reports its value once, on leaving it or pressing Enter. Remounted for each subject. */
function CommitField({
  label, value, onCommit, help, required = false,
}: { label: string; value: string; onCommit: (value: string) => void; help: string; required?: boolean }) {
  const [draft, setDraft] = useState(value);
  const commit = () => {
    const next = draft.trim();
    // A required name that has been emptied returns to what it was.
    if (required && !next) setDraft(value);
    else if (next !== value) onCommit(next);
  };
  return (
    <TextField
      help={help} label={label} value={draft} onChange={setDraft} required={required}
      inputProps={{ maxLength: NAME_MAX, onBlur: commit, onKeyDown: (e) => { if (e.key === "Enter") commit(); } }}
    />
  );
}

export interface SelectionActions {
  onSelect: (selection: GraphCanvasSelection | null) => void;
  onRename: (id: string, name: string) => void;
  onRetype: (id: string, type: BpmnStepType) => void;
  onConnect: (source: string, target: string) => void;
  onFailurePath: (activity: string, target: string) => void;
  onLabel: (id: string, label: string) => void;
  onRemove: (selection: GraphCanvasSelection) => void;
  /** Moves an element into a pool or lane. */
  onPlaceIn: (id: string, containerId: string) => void;
  onAddLane: (poolId: string) => void;
  onMoveLane: (laneId: string, direction: -1 | 1) => void;
  onResetRoute: (edgeId: string) => void;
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
  model, selection, editable, stepOf, codeOf, diagramName, onSelect, onRename, onRetype, onConnect, onFailurePath, onLabel,
  onRemove,
  onPlaceIn, onAddLane, onMoveLane, onResetRoute, onOpenStep,
}: {
  model: BpmnModel;
  selection: GraphCanvasSelection | null;
  editable: boolean;
  stepOf: (elementId: string) => Step | undefined;
  codeOf: (uniqueCode: string) => string;
  diagramName: string;
} & SelectionActions) {
  const id = selection?.kind === "node" ? selection.id : undefined;
  const node = model.nodes.find((item) => item.id === id);
  const container = model.containers.find((item) => item.id === id);
  const other = model.others.find((item) => item.id === id);
  const edge = selection?.kind === "edge" ? model.edges.find((item) => item.id === selection.id) : undefined;
  const subject = node ?? container ?? other;
  const step = node ? stepOf(node.id) : undefined;

  const nodeChoice = (item: BpmnModel["nodes"][number]) => `${nodeTitle(item)} (${STEP_TYPE_LABEL[item.type]})`;
  const otherChoice = (item: BpmnModel["others"][number]) => (
    item.error ? `${endTitle(model, item.id)}, error boundary event` : `${otherTitle(item.tag, item.name)} (not a step)`
  );
  const choices = [
    ...model.containers.map((c) => ({ value: `node:${c.id}`, label: containerTitle(model, c) })),
    ...model.nodes.map((item) => ({ value: `node:${item.id}`, label: nodeChoice(item) })),
    ...model.others.map((item) => ({ value: `node:${item.id}`, label: otherChoice(item) })),
    ...model.edges.map((e) => ({ value: `edge:${e.id}`, label: `Connection ${edgeTitle(model, e)}` })),
  ];
  const canStart = node !== undefined || other !== undefined || container?.kind === "pool";
  const targets = subject && canStart
    ? [
      ...model.nodes.map((item) => ({ value: item.id, label: nodeChoice(item) })),
      ...model.containers.filter((c) => c.kind === "pool").map((c) => ({ value: c.id, label: containerTitle(model, c) })),
      ...model.others.map((item) => ({ value: item.id, label: otherChoice(item) })),
    ].filter((target) => target.value !== subject.id && connect(model, subject.id, target.value).problem === null)
    : [];

  const failureTargets = node && ACTIVITY_TYPES.includes(node.type)
    ? model.nodes.filter((item) => addFailurePath(model, node.id, item.id).problem === null)
      .map((item) => ({ value: item.id, label: nodeChoice(item) }))
    : [];

  const siblings = container?.kind === "lane"
    ? lanesIn(model, container.parent ?? "").filter((c) => c.pool === container.pool)
    : [];
  const at = siblings.findIndex((c) => c.id === container?.id);
  const removeLabel = node || other ? "Remove from diagram"
    : container ? `Remove ${LANE_KIND_LABEL[container.kind].toLowerCase()}` : "Remove connection";

  const connectTo = editable && subject && canStart && (
    <LabeledSelect
      label="Connect to" help={WORKFLOW_HELP.bpmnConnect} placeholder="Choose an end" value=""
      disabled={targets.length === 0} options={targets}
      onChange={(target) => { if (target) onConnect(subject.id, target); }}
    />
  );

  return (
    <DetailCard
      heading="Selection" context={`of ${diagramName}`} help={WORKFLOW_HELP.bpmnSelection}
      onKeyDown={(event) => returnFocusToCanvas(event, selection)}
    >
      <LabeledSelect
        helpNotNeeded label="Selected" placeholder="Nothing selected"
        value={subject ? `node:${subject.id}` : edge ? `edge:${edge.id}` : ""}
        onChange={(value) => {
          const [kind, chosen] = value.split(":");
          onSelect(chosen ? { kind: kind === "edge" ? "edge" : "node", id: chosen } : null);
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
              {model.containers.length > 0 && (
                <LabeledSelect
                  label="Pool or lane" help={WORKFLOW_HELP.bpmnContainer} placeholder={node.container ? null : "None"}
                  value={node.container ?? ""}
                  onChange={(chosen) => { if (chosen) onPlaceIn(node.id, chosen); }}
                  options={model.containers.map((c) => ({ value: c.id, label: containerTitle(model, c) }))}
                />
              )}
            </>
          ) : (
            <p style={{ margin: 0, overflowWrap: "anywhere" }}>{nodeTitle(node)} · {STEP_TYPE_LABEL[node.type]}</p>
          )}
        </>
      )}
      {container && (editable ? (
        <CommitField
          key={`container:${container.id}:${container.name}`} label="Name" required value={container.name}
          onCommit={(name) => onRename(container.id, name)} help={WORKFLOW_HELP.bpmnContainerName}
        />
      ) : (
        <p style={{ margin: 0, overflowWrap: "anywhere" }}>{containerTitle(model, container)}</p>
      ))}
      {other && (
        <p style={{ margin: 0, overflowWrap: "anywhere" }}>
          {endTitle(model, other.id)} · {other.error ? "Error boundary event" : `${otherTitle(other.tag, "")}, not a step`}
        </p>
      )}
      {connectTo}
      {editable && node && ACTIVITY_TYPES.includes(node.type) && (
        <LabeledSelect
          label="Failure path to" help={WORKFLOW_HELP.bpmnFailurePath} placeholder="Choose a step" value=""
          disabled={failureTargets.length === 0} options={failureTargets}
          onChange={(target) => { if (target) onFailurePath(node.id, target); }}
        />
      )}
      {edge && (
        <>
          <p style={{ margin: 0, overflowWrap: "anywhere" }}>{edgeTitle(model, edge)}</p>
          {editable && edge.kind !== "association" && (
            <CommitField key={`label:${edge.id}:${edge.label}`} label="Label" value={edge.label} onCommit={(label) => onLabel(edge.id, label)} help={WORKFLOW_HELP.flowLabel} />
          )}
        </>
      )}
      {(step && onOpenStep) || (editable && (subject || edge)) ? (
        <div className="row" style={{ gap: "var(--space-2)", flexWrap: "wrap" }} data-stress-row>
          {step && onOpenStep && (
            <button type="button" className="btn btn-sm" onClick={() => onOpenStep(step)}>Open step</button>
          )}
          {editable && container?.kind === "pool" && container.horizontal && (
            <button type="button" className="btn btn-sm" onClick={() => onAddLane(container.id)}>Add lane</button>
          )}
          {editable && container?.kind === "lane" && container.horizontal && (
            <>
              <button type="button" className="btn btn-sm" disabled={at <= 0} onClick={() => onMoveLane(container.id, -1)}>Move up</button>
              <button type="button" className="btn btn-sm" disabled={at < 0 || at >= siblings.length - 1} onClick={() => onMoveLane(container.id, 1)}>
                Move down
              </button>
            </>
          )}
          {editable && edge && (
            <button type="button" className="btn btn-sm" onClick={() => onResetRoute(edge.id)}>Reset route</button>
          )}
          {editable && selection && (subject || edge) && (
            <button type="button" className="btn btn-sm btn-danger" onClick={() => onRemove(selection)}>{removeLabel}</button>
          )}
        </div>
      ) : null}
    </DetailCard>
  );
}
