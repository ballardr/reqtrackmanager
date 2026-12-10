/**
 * Module: modules/workflow_capture/LaneStageEditors
 *
 * The fields that change a pool, a lane or a stage of a workflow, shared by the lists of the Configuration tab and the
 * editors that open on a pool, lane or stage of a diagram.
 *
 * Responsibilities:
 * - `LaneDetailsFields`: a lane's pool and area and a pool's or lane's actor.
 * - `LaneEditor`: a selected pool or lane (name, details, order, add a lane, delete).
 * - `StageEditor`: a selected stage (name, order, delete).
 *
 * Design decisions:
 * - Every change is an undo step of the editor and is stored by the page's save, like a change made to a step.
 * - A name that another pool or lane of the same scope already has is refused with the reason, as in the lists.
 * - Deleting a pool deletes its lanes; steps set in a deleted pool, lane or stage continue from the step above.
 * - A read-only viewer sees the values as text.
 *
 * External dependencies: `contentModel`, `CreatableSelect`, `ActorParts`.
 */
import { ActionMenu } from "../../components/ActionMenu";
import { CreatableSelect } from "../../components/CreatableSelect";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { HeadedSection } from "../../components/HeadedSection";
import { LabeledSelect } from "../../components/LabeledSelect";
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { useToast } from "../../context/ToastContext";
import { ActorLink, ActorSelect } from "./ActorParts";
import { actorChoiceOf } from "./actorChoice";
import type { WorkflowApi, WorkflowScope } from "./api";
import { CommitField } from "./CommitFields";
import {
  addArea, addLane, freeName, laneNameProblem, moveLane, moveStage, removeLane, removeStage, setLaneActor, updateLane, updateStage,
} from "./contentModel";
import { WORKFLOW_HELP } from "./help";
import type { Lane, Stage, WorkflowContent } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";

const byPosition = <T extends { position: number }>(items: readonly T[]): T[] => [...items].sort((a, b) => a.position - b.position);

/**
 * The details of a pool or lane beyond its name.
 *
 * @param lane The pool or lane.
 * @param content The edited content, whose pools and areas are offered.
 * @param editor The editor whose content is changed.
 * @param client The module's API, for the actor choices.
 * @param scope The project or organisation the page is in.
 * @param workflowId The workflow.
 * @param showAreas Whether a lane's area is offered (the Service blueprint view groups lanes by area).
 */
export function LaneDetailsFields({
  lane, content, editor, client, scope, workflowId, showAreas = true,
}: {
  lane: Lane;
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  showAreas?: boolean;
}) {
  const { showToast } = useToast();
  const edit = editor.edit;
  const pools = byPosition(content.lanes.filter((l) => l.kind === "pool"));
  const areas = byPosition(content.areas);
  return (
    <FormGrid minColumn="14rem">
      {lane.kind === "lane" && (
        <>
          <LabeledSelect
            label="Pool" help={WORKFLOW_HELP.lanePool} placeholder={null} value={lane.pool_id ?? ""}
            options={pools.map((p) => ({ value: p.id, label: p.name }))}
            onChange={(value) => {
              const problem = laneNameProblem(content, lane.name, "lane", value, lane.id);
              if (problem) showToast(problem, "error");
              else edit((c) => updateLane(c, lane.id, { pool_id: value }));
            }}
          />
          {showAreas && (
            <CreatableSelect
              label="Area" help={WORKFLOW_HELP.laneArea} value={lane.area_id ?? ""} clearLabel="No area"
              options={areas.map((a) => ({ value: a.id, label: a.name }))}
              onChange={(value) => edit((c) => updateLane(c, lane.id, { area_id: value || null }))}
              onCreate={(name) => edit((c) => {
                const made = addArea(c, { name, line_above: false, line_label: "" });
                return updateLane(made.content, lane.id, { area_id: made.id });
              })}
            />
          )}
        </>
      )}
      <FormGridFull>
        <ActorSelect
          client={client} scope={scope} workflowId={workflowId} current={lane.actor} value={actorChoiceOf(lane.actor)}
          onChange={(chosen, records) => {
            if (chosen === actorChoiceOf(lane.actor) || chosen === "unavailable") return;
            edit((c) => setLaneActor(c, lane.id, records.find((r) => actorChoiceOf(r) === chosen) ?? null));
          }}
        />
      </FormGridFull>
    </FormGrid>
  );
}

/**
 * The editor of a selected pool or lane.
 *
 * @param lane The pool or lane.
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param editable Whether the viewer may change it; otherwise the values are shown as text.
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param workflowId The workflow.
 * @param showAreas Whether a lane's area is offered.
 * @param context Words only a screen reader hears, telling this group from that of another workflow.
 * @param onClose Closes the editor.
 * @param onDeleted Called after the pool or lane is deleted, so the selection can be cleared.
 */
export function LaneEditor({
  lane, content, editor, editable, client, scope, workflowId, showAreas = true, context, onClose, onDeleted,
}: {
  lane: Lane;
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  editable: boolean;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  showAreas?: boolean;
  context?: string;
  onClose: () => void;
  onDeleted: () => void;
}) {
  const { showToast } = useToast();
  const word = lane.kind === "pool" ? "Pool" : "Lane";
  return (
    <HeadedSection
      title={`${word} ${lane.name}`} context={context}
      actions={(
        <span className="row" style={{ gap: "var(--space-1)" }}>
          {editable && (
            <ActionMenu
              size="sm" triggerLabel={`Actions for ${word.toLowerCase()} ${lane.name}`}
              items={[
                ...(lane.kind === "pool" ? [{
                  label: "Add lane",
                  onSelect: () => editor.edit((c) => addLane(c, {
                    name: freeName(c.lanes.filter((l) => l.pool_id === lane.id).map((l) => l.name), "Lane"), kind: "lane", pool_id: lane.id,
                  }).content),
                }] : []),
                { label: "Move up", onSelect: () => editor.edit((c) => moveLane(c, lane.id, -1)) },
                { label: "Move down", onSelect: () => editor.edit((c) => moveLane(c, lane.id, 1)) },
                { label: `Delete ${word.toLowerCase()}`, danger: true, onSelect: () => { onDeleted(); editor.edit((c) => removeLane(c, lane.id)); } },
              ]}
            />
          )}
          <button type="button" className="btn btn-sm" onClick={onClose}>Close</button>
        </span>
      )}
    >
      <div className="stack">
        {editable ? (
          <CommitField
            label="Name" value={lane.name} required help={WORKFLOW_HELP.laneName}
            onCommit={(name) => {
              const problem = laneNameProblem(content, name, lane.kind, lane.pool_id, lane.id);
              if (problem) showToast(problem, "error");
              else editor.edit((c) => updateLane(c, lane.id, { name }));
            }}
          />
        ) : (
          <RecordFieldGroup label="Name" helpNotNeeded>{lane.name}</RecordFieldGroup>
        )}
        {editable ? (
          <LaneDetailsFields
            lane={lane} content={content} editor={editor} client={client} scope={scope} workflowId={workflowId} showAreas={showAreas}
          />
        ) : lane.actor && (
          <RecordFieldGroup label="Actor" help={WORKFLOW_HELP.laneActor}><ActorLink actor={lane.actor} scope={scope} /></RecordFieldGroup>
        )}
      </div>
    </HeadedSection>
  );
}

/**
 * The editor of a selected stage.
 *
 * @param stage The stage.
 * @param editor The editor whose content is changed.
 * @param editable Whether the viewer may change it; otherwise the name is shown as text.
 * @param context Words only a screen reader hears, telling this group from that of another workflow.
 * @param onClose Closes the editor.
 * @param onDeleted Called after the stage is deleted, so the selection can be cleared.
 */
export function StageEditor({
  stage, editor, editable, context, onClose, onDeleted,
}: {
  stage: Stage;
  editor: Pick<WorkflowEditor, "edit">;
  editable: boolean;
  context?: string;
  onClose: () => void;
  onDeleted: () => void;
}) {
  return (
    <HeadedSection
      title={`Stage ${stage.name}`} context={context}
      actions={(
        <span className="row" style={{ gap: "var(--space-1)" }}>
          {editable && (
            <ActionMenu
              size="sm" triggerLabel={`Actions for stage ${stage.name}`}
              items={[
                { label: "Move earlier", onSelect: () => editor.edit((c) => moveStage(c, stage.id, -1)) },
                { label: "Move later", onSelect: () => editor.edit((c) => moveStage(c, stage.id, 1)) },
                { label: "Delete stage", danger: true, onSelect: () => { onDeleted(); editor.edit((c) => removeStage(c, stage.id)); } },
              ]}
            />
          )}
          <button type="button" className="btn btn-sm" onClick={onClose}>Close</button>
        </span>
      )}
    >
      {editable ? (
        <CommitField label="Name" value={stage.name} required help={WORKFLOW_HELP.stageName} onCommit={(name) => editor.edit((c) => updateStage(c, stage.id, name))} />
      ) : (
        <RecordFieldGroup label="Name" helpNotNeeded>{stage.name}</RecordFieldGroup>
      )}
    </HeadedSection>
  );
}
