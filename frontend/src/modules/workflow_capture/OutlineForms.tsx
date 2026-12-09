/**
 * Module: modules/workflow_capture/OutlineForms
 *
 * The short dialogs of a diagram's outline: a diagram (name, kind when it is created, and whether it is primary), a lane
 * (name, its kind or, on a service blueprint, its area, and its actor), a stage of a service blueprint (name) and a connection (its
 * two steps, kind and label). Each creates, or edits when `initial` is passed, with the same fields.
 */
import { useState } from "react";

import { FormActions } from "../../components/FormActions";
import { CheckboxField, TextField } from "../../components/FormFields";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { labelOptions } from "../../utils/labelOptions";
import { actorChange, actorChoiceOf } from "./actorChoice";
import { ActorSelect } from "./ActorParts";
import type { WorkflowApi, WorkflowScope } from "./api";
import { BLUEPRINT_FLOW_KINDS } from "./blueprintModel";
import { useWorkflowCode } from "./useWorkflowCode";
import { WORKFLOW_HELP } from "./help";
import {
  BLUEPRINT_AREA_LABEL, DIAGRAM_KIND_LABEL, FLOW_KIND_LABEL, LANE_KIND_LABEL, NAME_MAX, type ActorType, type BlueprintArea, type Diagram,
  type DiagramKind, type Flow, type FlowKind, type FlowValues, type Lane, type LaneKind, type LaneValues, type Stage,
} from "./types";

/**
 * @param initial The diagram being edited; omit to create.
 * @param suggestedName The name a new diagram starts with.
 * @param onSave Called with the name, whether the diagram is to be the primary one, and its kind.
 */
export function DiagramFormModal({
  initial, suggestedName = "", error, onCancel, onSave,
}: {
  initial?: Diagram;
  suggestedName?: string;
  error?: string | null;
  onCancel: () => void;
  onSave: (name: string, isPrimary: boolean, kind: DiagramKind) => void;
}) {
  const [name, setName] = useState(initial?.name ?? suggestedName);
  const [kind, setKind] = useState<DiagramKind>(initial?.kind ?? "written");
  const [primary, setPrimary] = useState(initial?.is_primary ?? false);
  return (
    <Modal title={initial ? "Edit diagram" : "New diagram"} onClose={onCancel}>
      <div className="stack">
        <TextField helpNotNeeded required label="Name" ariaLabel="Diagram name" value={name} onChange={setName} inputProps={{ maxLength: NAME_MAX }} />
        {!initial && (
          <LabeledSelect
            label="Kind" help={WORKFLOW_HELP.diagramKind} placeholder={null} value={kind}
            onChange={(value) => setKind(value as DiagramKind)}
            options={labelOptions(DIAGRAM_KIND_LABEL)}
          />
        )}
        <CheckboxField
          label="Primary diagram" help={WORKFLOW_HELP.diagramPrimary} checked={primary} onChange={setPrimary}
          disabled={initial?.is_primary}
        />
        <FormActions error={error} onCancel={onCancel} saveDisabled={name.trim() === ""} onSave={() => onSave(name, primary, kind)} />
      </div>
    </Modal>
  );
}

/**
 * @param initial The lane being edited; omit to create.
 * @param blueprint The lane belongs to a service blueprint, so it has an area and is never a pool.
 * @param actors Where the actor's choices are read; omit where no actor can be chosen.
 * @param onSave Called with the lane's values and, where the choice changed, its actor.
 */
export function LaneFormModal({
  initial, blueprint = false, actors, error, onCancel, onSave,
}: {
  initial?: Lane;
  blueprint?: boolean;
  actors?: { client: WorkflowApi; scope: WorkflowScope; workflowId: string };
  error?: string | null;
  onCancel: () => void;
  onSave: (values: LaneValues, actor?: { type: ActorType; id: string } | null) => void;
}) {
  const [actor, setActor] = useState(actorChoiceOf(initial?.actor));
  const [values, setValues] = useState<LaneValues>({
    name: initial?.name ?? "", kind: initial?.kind ?? "lane",
    ...(blueprint ? { area: initial?.area ?? "customer_actions" } : {}),
  });
  return (
    <Modal title={initial ? "Edit lane" : "New lane"} onClose={onCancel}>
      <div className="stack">
        <TextField
          helpNotNeeded required label="Name" ariaLabel="Lane name" value={values.name}
          onChange={(name) => setValues({ ...values, name })} inputProps={{ maxLength: NAME_MAX }}
        />
        {blueprint ? (
          <LabeledSelect
            label="Area" help={WORKFLOW_HELP.blueprintArea} placeholder={null} value={values.area ?? "customer_actions"}
            onChange={(area) => setValues({ ...values, area: area as BlueprintArea })} options={labelOptions(BLUEPRINT_AREA_LABEL)}
          />
        ) : (
          <LabeledSelect
            label="Kind" help={WORKFLOW_HELP.laneKind} placeholder={null} value={values.kind}
            onChange={(kind) => setValues({ ...values, kind: kind as LaneKind })} options={labelOptions(LANE_KIND_LABEL)}
          />
        )}
        {actors && <ActorSelect {...actors} current={initial?.actor} value={actor} onChange={setActor} />}
        <FormActions
          error={error} onCancel={onCancel} saveDisabled={values.name.trim() === ""}
          onSave={() => onSave(values, actorChange(actorChoiceOf(initial?.actor), actor))}
        />
      </div>
    </Modal>
  );
}

/** @param initial The stage being renamed; omit to create. */
export function StageFormModal({
  initial, error, onCancel, onSave,
}: {
  initial?: Stage;
  error?: string | null;
  onCancel: () => void;
  onSave: (name: string) => void;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  return (
    <Modal title={initial ? "Edit stage" : "New stage"} onClose={onCancel}>
      <div className="stack">
        <TextField helpNotNeeded required label="Name" ariaLabel="Stage name" value={name} onChange={setName} inputProps={{ maxLength: NAME_MAX }} />
        <FormActions error={error} onCancel={onCancel} saveDisabled={name.trim() === ""} onSave={() => onSave(name)} />
      </div>
    </Modal>
  );
}

/**
 * @param diagram The diagram whose steps the connection joins.
 * @param initial The connection being edited; omit to create.
 * @param fromStepId The step a new connection starts at, when it is opened from that step.
 */
export function FlowFormModal({
  diagram, initial, fromStepId, error, onCancel, onSave,
}: {
  diagram: Diagram;
  initial?: Flow;
  fromStepId?: string;
  error?: string | null;
  onCancel: () => void;
  onSave: (values: FlowValues) => void;
}) {
  const code = useWorkflowCode(diagram.steps[0]?.organization_id);
  const [values, setValues] = useState<FlowValues>({
    source_step_id: initial?.source_step_id ?? fromStepId ?? "", target_step_id: initial?.target_step_id ?? "",
    flow_kind: initial?.flow_kind ?? "sequence", label: initial?.label ?? "",
  });
  const drawn = diagram.kind === "bpmn";
  // A BPMN connection joins what is on the drawing, with the kinds the notation has here.
  const steps = diagram.steps.filter((s) => !drawn || s.diagram_element_id)
    .map((s) => ({ value: s.id, label: `${code(s.unique_code)} ${s.name}` }));
  const kinds = labelOptions(FLOW_KIND_LABEL).filter((o) => (
    diagram.kind === "service_blueprint" ? BLUEPRINT_FLOW_KINDS.includes(o.value as FlowKind) : !drawn || o.value !== "message"
  ));
  return (
    <Modal title={initial ? "Edit connection" : "New connection"} onClose={onCancel}>
      <div className="stack">
        <FormGrid minColumn="14rem">
          <FormGridFull>
            <LabeledSelect
              helpNotNeeded required label="From step" value={values.source_step_id} options={steps}
              onChange={(source_step_id) => setValues({ ...values, source_step_id })}
            />
          </FormGridFull>
          <FormGridFull>
            <LabeledSelect
              helpNotNeeded required label="To step" value={values.target_step_id} options={steps}
              onChange={(target_step_id) => setValues({ ...values, target_step_id })}
            />
          </FormGridFull>
          <LabeledSelect
            label="Kind" help={WORKFLOW_HELP.flowKind} placeholder={null} value={values.flow_kind}
            onChange={(kind) => setValues({ ...values, flow_kind: kind as FlowKind })} options={kinds}
          />
          <TextField
            label="Label" help={WORKFLOW_HELP.flowLabel} value={values.label}
            onChange={(label) => setValues({ ...values, label })} inputProps={{ maxLength: NAME_MAX }}
          />
        </FormGrid>
        <FormActions
          error={error} onCancel={onCancel} saveDisabled={!values.source_step_id || !values.target_step_id}
          onSave={() => onSave(values)}
        />
      </div>
    </Modal>
  );
}
