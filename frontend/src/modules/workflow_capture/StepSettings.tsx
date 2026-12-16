/**
 * Module: modules/workflow_capture/StepSettings
 *
 * The fields of one step of a workflow, and the panel that edits a selected step in place: name, type, description, pool,
 * lane, stage and the workflow it calls, its connections, and for a stored step its tags, links and comments.
 *
 * Responsibilities:
 * - `StepFields`: the fields over a `StepDraft`, shared by the panel (each change applies to the content at once) and the
 *   New step dialog (the changes are held until Save), so a field added later reaches both.
 * - `StepSettings`: the panel's body for a step of the edited content.
 * - `StepDeleteDialog`: asks what happens to the child steps of a step being deleted.
 *
 * Design decisions:
 * - Pool, lane and stage are hybrid drop-downs (`CreatableSelect`): a typed name that is not in the workflow's list makes
 *   a new pool, lane or stage, and the one list is the workflow's, so renaming an entry in the list renames it everywhere.
 * - A step stores one place (`lane_id`) that names a pool or a lane. Choosing a lane sets its pool; choosing a pool alone
 *   leaves no lane; an empty choice continues from the step above, and the field says which value that is.
 * - A step that has not been stored yet shows no tags, links or comments: they need the step's record, which a save makes.
 *
 * External dependencies: `CreatableSelect`, `contentModel`, `CallParts`, `StepPanel` (the record extras).
 */
import { useEffect, useRef, useState } from "react";

import { ConfirmDialog } from "../../components/ConfirmDialog";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { CreatableSelect } from "../../components/CreatableSelect";
import { MarkdownImageSourceContext } from "../../components/markdownImageSourceContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import { callAfter, callChoiceOf } from "./callChoice";
import { CallSelect } from "./CallParts";
import { CommitField, CommitMarkdownField } from "./CommitFields";
import { isNotConnected } from "./connectionPlan";
import { isNew, poolOfLane, updateStep } from "./contentModel";
import { draftOf, placeMaker, type PlaceMaker, type StepDraft } from "./stepDraft";
import type { WorkflowEditor } from "./useWorkflowEditor";
import { WORKFLOW_HELP } from "./help";
import { StepConnectionsEditor } from "./StepConnectionFields";
import { StepRecordParts } from "./StepPanel";
import { StepTypeChooser } from "./StepTypeChooser";
import {
  EVENT_TRIGGER_LABEL, EVENT_TRIGGERS, FLOW_ROLE_LABEL, FLOW_ROLES, type EventTrigger, type FlowRole, type Lane, type Step,
  type WorkflowContent,
} from "./types";

const laneById = (content: WorkflowContent, id: string | null): Lane | undefined => content.lanes.find((l) => l.id === id);

/**
 * @param content The content whose pools, lanes and stages are offered.
 * @param draft The values shown.
 * @param onChange Takes the values that changed.
 * @param places Makes a pool, lane or stage for a typed name.
 * @param inherited The place and stage the step takes from the step above, for the fields' empty choice.
 * @param calls Where the workflows that can be called are read from; omit to offer no call.
 * @param canCall Whether the step may call a workflow (false for a step that has children).
 * @param readOnly Shows the fields unavailable.
 * @param live Reports each keystroke of the text fields instead of the value when the field is left (a form holding its own draft).
 */
export function StepFields({
  content, draft, onChange, places, inherited, calls, canCall = true, readOnly = false, live = false,
}: {
  content: WorkflowContent;
  draft: StepDraft;
  onChange: (patch: Partial<StepDraft>) => void;
  places: PlaceMaker;
  inherited?: { pool: string | null; lane: string | null; stage: string | null };
  calls?: { client: WorkflowApi; scope: WorkflowScope; workflowId: string };
  canCall?: boolean;
  readOnly?: boolean;
  live?: boolean;
}) {
  const place = laneById(content, draft.lane_id);
  const poolId = place ? poolOfLane(place) : null;
  const effectivePool = poolId ?? content.lanes.find((l) => l.name === inherited?.pool && l.kind === "pool")?.id ?? null;
  const pools = content.lanes.filter((l) => l.kind === "pool").sort((a, b) => a.position - b.position);
  const lanesOfPool = content.lanes
    .filter((l) => l.kind === "lane" && (effectivePool === null || l.pool_id === effectivePool))
    .sort((a, b) => a.position - b.position);
  const same = (name: string | null | undefined) => (name ? `Same as the step above (${name})` : "Same as the step above");
  const mayCall = canCall && calls !== undefined;
  return (
    <FormGrid minColumn="14rem">
      <FormGridFull>
        <CommitField label="Name" value={draft.name} required live={live} help={WORKFLOW_HELP.stepName} onCommit={(name) => onChange({ name })} />
      </FormGridFull>
      <StepTypeChooser
        value={draft.step_type} disabled={readOnly}
        onChange={(type) => onChange(type === "event" ? { step_type: "event" } : { step_type: type, flow_role: "automatic", trigger: "none", trigger_detail: "" })}
      />
      {draft.step_type === "event" && (
        <LabeledSelect
          label="Flow role" help={WORKFLOW_HELP.stepFlowRole} placeholder={null} value={draft.flow_role} disabled={readOnly}
          onChange={(value) => onChange({ flow_role: value as FlowRole })}
          options={FLOW_ROLES.map((value) => ({ value, label: FLOW_ROLE_LABEL[value] }))}
        />
      )}
      {draft.step_type === "event" && (
        <LabeledSelect
          label="Trigger" help={WORKFLOW_HELP.stepTrigger} placeholder={null} value={draft.trigger} disabled={readOnly}
          onChange={(value) => onChange(value === "none" ? { trigger: "none", trigger_detail: "" } : { trigger: value as EventTrigger })}
          options={EVENT_TRIGGERS.map((value) => ({ value, label: EVENT_TRIGGER_LABEL[value] }))}
        />
      )}
      {draft.step_type === "event" && draft.trigger !== "none" && (
        <FormGridFull>
          <CommitField
            label="Waits for" value={draft.trigger_detail} live={live} help={WORKFLOW_HELP.stepTriggerDetail}
            onCommit={(trigger_detail) => onChange({ trigger_detail })}
          />
        </FormGridFull>
      )}
      <CreatableSelect
        label="Pool" help={WORKFLOW_HELP.stepPool} disabled={readOnly} value={poolId ?? ""} clearLabel={same(inherited?.pool)}
        options={pools.map((p) => ({ value: p.id, label: p.name }))}
        onChange={(value) => onChange({ lane_id: value || null })}
        onCreate={(name) => onChange({ lane_id: places.pool(name) })}
      />
      <CreatableSelect
        label="Lane" help={WORKFLOW_HELP.stepLane} disabled={readOnly} value={place?.kind === "lane" ? place.id : ""}
        clearLabel={poolId ? "No lane (pool only)" : same(inherited?.lane)}
        options={lanesOfPool.map((l) => ({ value: l.id, label: l.name }))}
        onChange={(value) => onChange({ lane_id: value || poolId })}
        onCreate={(name) => onChange({ lane_id: places.lane(name, effectivePool) })}
      />
      <CreatableSelect
        label="Stage" help={WORKFLOW_HELP.stepStage} disabled={readOnly} value={draft.stage_id ?? ""} clearLabel={same(inherited?.stage)}
        options={[...content.stages].sort((a, b) => a.position - b.position).map((s) => ({ value: s.id, label: s.name }))}
        onChange={(value) => onChange({ stage_id: value || null })}
        onCreate={(name) => onChange({ stage_id: places.stage(name) })}
      />
      {mayCall && calls && (
        <FormGridFull>
          <CallSelect
            {...calls} current={draft.call} value={callChoiceOf(draft.call)} disabled={readOnly}
            onChange={(chosen, targets) => {
              const next = callAfter(draft.call, chosen, targets);
              if (next !== undefined) onChange({ call: next });
            }}
          />
        </FormGridFull>
      )}
      <FormGridFull>
        <MarkdownImageSourceContext.Provider value={null}>
          <CommitMarkdownField live={live} label="Description" value={draft.description} help={WORKFLOW_HELP.stepDescription} onCommit={(description) => onChange({ description })} />
        </MarkdownImageSourceContext.Provider>
      </FormGridFull>
    </FormGrid>
  );
}

/**
 * Asks what happens to the child steps of a step that is deleted.
 *
 * @param step The step to delete.
 * @param codeOf The step's code as the viewer sees it.
 * @param onConfirm Called with the choice for the child steps.
 * @param onCancel Closes the dialog.
 */
export function StepDeleteDialog({
  step, codeOf, onConfirm, onCancel,
}: { step: Step; codeOf: (uniqueCode: string) => string; onConfirm: (children: "move_up" | "delete") => void; onCancel: () => void }) {
  const [children, setChildren] = useState<"move_up" | "delete">("move_up");
  return (
    <ConfirmDialog
      title="Delete this step?"
      confirmLabel="Delete step"
      confirmTone="danger"
      message={(
        <div className="stack">
          <span>{`${codeOf(step.unique_code)} ${step.name} and its connections are removed. Its code is not used again.`}</span>
          {step.has_children && (
            <LabeledSelect
              label="Child steps" help={WORKFLOW_HELP.stepChildren} placeholder={null} value={children}
              onChange={(value) => setChildren(value as "move_up" | "delete")}
              options={[{ value: "move_up", label: "Move up one level" }, { value: "delete", label: "Delete with this step" }]}
            />
          )}
        </div>
      )}
      onConfirm={() => onConfirm(children)}
      onCancel={onCancel}
    />
  );
}

/**
 * The panel body of a selected step: its fields over the edited content, then the record parts of a stored step.
 *
 * @param step The step, as the edited content holds it.
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param editable Whether the viewer may change the content.
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param projectId The project the page is in; omit on the organisation's pages.
 * @param live Reports each keystroke of the text fields instead of the value when the field is left (a dialog holding a staged copy).
 */
export function StepSettings({
  step, content, editor, editable, client, scope, workflowId, projectId, live = false,
}: {
  step: Step;
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  editable: boolean;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  projectId?: string;
  live?: boolean;
}) {
  const places = placeMaker(editor);
  const previous = content.steps.find((s) => s.parent_step_id === step.parent_step_id && s.position === step.position - 1);
  const parent = content.steps.find((s) => s.id === step.parent_step_id);
  const source = previous ?? parent;
  const inherited = source ? { pool: source.pool_name, lane: source.lane_name, stage: source.stage_name } : undefined;
  const unconnected = isNotConnected(content, step);
  const connections = useRef<HTMLDivElement>(null);
  // A step nothing connects opens on its connections, the part that is missing.
  useEffect(() => {
    if (unconnected) connections.current?.scrollIntoView({ block: "nearest" });
  }, [step.id, unconnected]);
  return (
    <div className="stack">
      <StepFields
        key={step.id}
        content={content}
        draft={draftOf(step)}
        readOnly={!editable}
        canCall={!step.has_children}
        inherited={inherited}
        places={places}
        calls={{ client, scope, workflowId }}
        live={live}
        onChange={(patch) => editor.edit((c) => updateStep(c, step.id, patch))}
      />
      <div ref={connections}>
        <StepConnectionsEditor content={content} editor={editor} step={step} editable={editable} />
      </div>
      {projectId && !isNew(step.id) && <StepRecordParts step={step} projectId={projectId} />}
      {projectId && isNew(step.id) && (
        <p className="text-muted" style={{ margin: 0 }}>Tags, links and comments can be added once the step is saved.</p>
      )}
    </div>
  );
}
