/**
 * Module: modules/workflow_capture/BlueprintSelectionPanel
 *
 * The panel beside the service blueprint grid: choosing a stage, lane or step from a list, and changing, moving,
 * connecting or removing the one chosen. With the arrow keys on the grid, it is the route that needs no pointer.
 *
 * Design decisions:
 * - A step is placed by choosing its lane and stage, and has either both or neither.
 * - A step's connections are listed in words, each way, with their kind and label.
 * - Removing a lane or stage leaves its steps in the diagram, off the grid.
 *
 * External dependencies: `DetailCard`, `CommitFields`, `LabeledSelect`, `blueprintModel`.
 */
import type { ReactNode } from "react";

import { Trash2 } from "lucide-react";

import { CellText } from "../../components/CellText";
import { DetailCard } from "../../components/DetailCard";
import { IconAction } from "../../components/IconAction";
import { ItemRow } from "../../components/ItemRow";
import { LabeledSelect } from "../../components/LabeledSelect";
import { MarkdownView } from "../../components/MarkdownView";
import type { BlueprintSelection } from "./BlueprintGrid";
import {
  addFlow, BLUEPRINT_AREAS, BLUEPRINT_FLOW_KINDS, connectProblem, moveLane, moveStage, placeStep, removeFlow, removeLane,
  removeStage, renameStage, updateFlow, updateLane, updateStep, type BlueprintModel,
} from "./blueprintModel";
import { CommitField, CommitMarkdownField } from "./CommitFields";
import { WORKFLOW_HELP } from "./help";
import { BLUEPRINT_AREA_LABEL, FLOW_KIND_LABEL, type BlueprintArea, type FlowKind } from "./types";

type Edit = (change: (model: BlueprintModel) => BlueprintModel) => void;

/**
 * @param codes Each stored step's code as the viewer sees it.
 * @param markers The words that mark each step.
 * @param keyOf A key for an item that stays the same when a save gives it its real id.
 * @param onOpenStep Opens a stored step; absent while there are unsaved changes.
 * @param onRemoveStep Removes a step from the diagram.
 * @param renderCall What the chosen step calls.
 * @param renderActor The actor of the chosen lane.
 */
export function BlueprintSelectionPanel({
  model, selection, editable, codes, markers, diagramName, keyOf = (id) => id, onSelect, onEdit, onOpenStep, onRemoveStep,
  renderCall, renderActor,
}: {
  model: BlueprintModel;
  selection: BlueprintSelection | null;
  editable: boolean;
  codes: Readonly<Record<string, string>>;
  markers: Readonly<Record<string, readonly string[]>>;
  diagramName: string;
  keyOf?: (id: string) => string;
  onSelect: (selection: BlueprintSelection | null) => void;
  onEdit: Edit;
  onOpenStep?: (stepId: string) => void;
  onRemoveStep: (stepId: string) => void;
  renderCall?: (stepId: string) => ReactNode;
  renderActor?: (laneId: string) => ReactNode;
}) {
  const step = selection?.kind === "step" ? model.steps.find((s) => s.id === selection.id) : undefined;
  const lane = selection?.kind === "lane" ? model.lanes.find((l) => l.id === selection.id) : undefined;
  const stage = selection?.kind === "stage" ? model.stages.find((s) => s.id === selection.id) : undefined;

  const stepTitle = (id: string) => {
    const found = model.steps.find((s) => s.id === id);
    return `${codes[id] ? `${codes[id]} ` : ""}${found?.name ?? ""}`;
  };
  const choices = [
    ...model.stages.map((s) => ({ value: `stage:${s.id}`, label: `Stage: ${s.name}` })),
    ...model.lanes.map((l) => ({ value: `lane:${l.id}`, label: `Lane: ${l.name}` })),
    ...model.steps.map((s) => ({ value: `step:${s.id}`, label: `Step: ${stepTitle(s.id)}` })),
  ];
  const chosen = step ? `step:${step.id}` : lane ? `lane:${lane.id}` : stage ? `stage:${stage.id}` : "";

  const outgoing = step ? model.flows.filter((f) => f.sourceId === step.id) : [];
  const incoming = step ? model.flows.filter((f) => f.targetId === step.id) : [];
  const targets = step
    ? model.steps.filter((s) => connectProblem(model, step.id, s.id) === null).map((s) => ({ value: s.id, label: stepTitle(s.id) }))
    : [];

  /** Places the step in a lane and stage, filling in whichever it lacks with the first. */
  function place(laneId: string, stageId: string) {
    if (!step) return;
    const to = laneId || stageId;
    onEdit((m) => placeStep(
      m, step.id, to ? laneId || m.lanes[0]?.id || null : null, to ? stageId || m.stages[0]?.id || null : null,
    ));
  }

  const areaLanes = lane ? model.lanes.filter((l) => l.area === lane.area) : [];
  const laneAt = areaLanes.findIndex((l) => l.id === lane?.id);
  const stageAt = model.stages.findIndex((s) => s.id === stage?.id);

  return (
    <DetailCard heading="Selection" context={`of ${diagramName}`} help={WORKFLOW_HELP.blueprintSelection}>
      <LabeledSelect
        helpNotNeeded label="Selected" placeholder="Nothing selected" value={chosen} options={choices}
        onChange={(value) => {
          const at = value.indexOf(":");
          onSelect(at < 0 ? null : { kind: value.slice(0, at) as BlueprintSelection["kind"], id: value.slice(at + 1) });
        }}
      />

      {step && (
        <>
          {codes[step.id] && <p className="text-muted" style={{ margin: 0 }}>Step {codes[step.id]}</p>}
          {(markers[step.id]?.length ?? 0) > 0 && (
            <p style={{ margin: 0, overflowWrap: "anywhere" }}>Marked: {markers[step.id].join(", ")}</p>
          )}
          {editable ? (
            <>
              <CommitField
                key={`name:${keyOf(step.id)}`} label="Name" required value={step.name}
                help={WORKFLOW_HELP.blueprintStepName} onCommit={(name) => onEdit((m) => updateStep(m, step.id, { name }))}
              />
              <CommitMarkdownField
                key={`description:${keyOf(step.id)}`} label="Description" value={step.description}
                help={WORKFLOW_HELP.stepDescription}
                onCommit={(description) => onEdit((m) => updateStep(m, step.id, { description }))}
              />
              <LabeledSelect
                label="Lane" help={WORKFLOW_HELP.blueprintStepLane} placeholder="Not on the grid" value={step.laneId ?? ""}
                onChange={(laneId) => place(laneId, laneId ? step.stageId ?? "" : "")}
                options={model.lanes.map((l) => ({ value: l.id, label: l.name }))}
              />
              <LabeledSelect
                label="Stage" help={WORKFLOW_HELP.blueprintStepStage} placeholder="Not on the grid" value={step.stageId ?? ""}
                onChange={(stageId) => place(stageId ? step.laneId ?? "" : "", stageId)}
                options={model.stages.map((s) => ({ value: s.id, label: s.name }))}
              />
            </>
          ) : (
            <>
              <p style={{ margin: 0, overflowWrap: "anywhere" }}>
                {step.name} · {model.lanes.find((l) => l.id === step.laneId)?.name ?? "No lane"} · {model.stages.find((s) => s.id === step.stageId)?.name ?? "No stage"}
              </p>
              {step.description && <MarkdownView text={step.description} />}
            </>
          )}
          {(outgoing.length > 0 || incoming.length > 0) && (
            <ul className="stack" style={{ gap: "var(--space-2)", margin: 0, padding: 0, listStyle: "none" }} aria-label="Connections">
              {[...outgoing, ...incoming].map((flow) => {
                const words = flow.sourceId === step.id ? `To ${stepTitle(flow.targetId)}` : `From ${stepTitle(flow.sourceId)}`;
                return (
                  <li key={keyOf(flow.id)} className="stack" style={{ gap: "var(--space-1)" }}>
                    <ItemRow
                      data-stress-row
                      actions={editable && (
                        <IconAction label={`Remove the connection ${words}`} danger onClick={() => onEdit((m) => removeFlow(m, flow.id))}>
                          <Trash2 aria-hidden="true" />
                        </IconAction>
                      )}
                    >
                      <CellText lines={2}>{words}</CellText>
                    </ItemRow>
                    {editable ? (
                      <>
                        <LabeledSelect
                          label="Kind" ariaLabel={`Kind of the connection ${words}`} help={WORKFLOW_HELP.flowKind}
                          placeholder={null} value={flow.kind}
                          onChange={(kind) => onEdit((m) => updateFlow(m, flow.id, { kind: kind as FlowKind }))}
                          options={BLUEPRINT_FLOW_KINDS.map((kind) => ({ value: kind, label: FLOW_KIND_LABEL[kind] }))}
                        />
                        <CommitField
                          key={`label:${keyOf(flow.id)}`} label="Label" value={flow.label}
                          help={WORKFLOW_HELP.flowLabel} onCommit={(label) => onEdit((m) => updateFlow(m, flow.id, { label }))}
                        />
                      </>
                    ) : (
                      <span className="text-muted" style={{ overflowWrap: "anywhere" }}>
                        {FLOW_KIND_LABEL[flow.kind]}{flow.label ? `: ${flow.label}` : ""}
                      </span>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          {editable && (
            <LabeledSelect
              label="Connect to" help={WORKFLOW_HELP.blueprintConnect} placeholder="Choose a step" value=""
              disabled={targets.length === 0} options={targets}
              onChange={(target) => { if (target) onEdit((m) => addFlow(m, step.id, target).model); }}
            />
          )}
          {renderCall?.(step.id)}
          {((codes[step.id] && onOpenStep) || editable) && (
            <div className="row" style={{ gap: "var(--space-2)", flexWrap: "wrap" }} data-stress-row>
              {codes[step.id] && onOpenStep && (
                <button type="button" className="btn btn-sm" onClick={() => onOpenStep(step.id)}>Open step</button>
              )}
              {editable && (
                <button type="button" className="btn btn-sm btn-danger" onClick={() => onRemoveStep(step.id)}>Remove step</button>
              )}
            </div>
          )}
        </>
      )}

      {lane && (editable ? (
        <>
          <CommitField
            key={`lane:${keyOf(lane.id)}`} label="Name" required value={lane.name}
            help={WORKFLOW_HELP.blueprintLaneName} onCommit={(name) => onEdit((m) => updateLane(m, lane.id, { name }))}
          />
          <LabeledSelect
            label="Area" help={WORKFLOW_HELP.blueprintArea} placeholder={null} value={lane.area}
            onChange={(area) => onEdit((m) => updateLane(m, lane.id, { area: area as BlueprintArea }))}
            options={BLUEPRINT_AREAS.map((area) => ({ value: area, label: BLUEPRINT_AREA_LABEL[area] }))}
          />
          {renderActor?.(lane.id)}
          <div className="row" style={{ gap: "var(--space-2)", flexWrap: "wrap" }} data-stress-row>
            <button type="button" className="btn btn-sm" disabled={laneAt <= 0} onClick={() => onEdit((m) => moveLane(m, lane.id, -1))}>
              Move up
            </button>
            <button type="button" className="btn btn-sm" disabled={laneAt >= areaLanes.length - 1} onClick={() => onEdit((m) => moveLane(m, lane.id, 1))}>
              Move down
            </button>
            <button type="button" className="btn btn-sm btn-danger" onClick={() => { onEdit((m) => removeLane(m, lane.id)); onSelect(null); }}>
              Remove lane
            </button>
          </div>
        </>
      ) : (
        <>
          <p style={{ margin: 0, overflowWrap: "anywhere" }}>{lane.name} · {BLUEPRINT_AREA_LABEL[lane.area]}</p>
          {renderActor?.(lane.id)}
        </>
      ))}

      {stage && (editable ? (
        <>
          <CommitField
            key={`stage:${keyOf(stage.id)}`} label="Name" required value={stage.name}
            help={WORKFLOW_HELP.blueprintStageName} onCommit={(name) => onEdit((m) => renameStage(m, stage.id, name))}
          />
          <div className="row" style={{ gap: "var(--space-2)", flexWrap: "wrap" }} data-stress-row>
            <button type="button" className="btn btn-sm" disabled={stageAt <= 0} onClick={() => onEdit((m) => moveStage(m, stage.id, -1))}>
              Move left
            </button>
            <button type="button" className="btn btn-sm" disabled={stageAt >= model.stages.length - 1} onClick={() => onEdit((m) => moveStage(m, stage.id, 1))}>
              Move right
            </button>
            <button type="button" className="btn btn-sm btn-danger" onClick={() => { onEdit((m) => removeStage(m, stage.id)); onSelect(null); }}>
              Remove stage
            </button>
          </div>
        </>
      ) : (
        <p style={{ margin: 0, overflowWrap: "anywhere" }}>{stage.name}</p>
      ))}
    </DetailCard>
  );
}
