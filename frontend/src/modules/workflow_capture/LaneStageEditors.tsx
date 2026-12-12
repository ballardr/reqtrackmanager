/**
 * Module: modules/workflow_capture/LaneStageEditors
 *
 * The fields that change a pool, a lane or a stage of a workflow, shared by the lists of the Configuration tab and the
 * dialog that opens on a pool, lane or stage of a diagram.
 *
 * Responsibilities:
 * - `LaneDetailsFields`: a lane's pool and area and a pool's or lane's actor.
 * - `LaneEditor`: the body of a selected pool or lane (name and details).
 * - `StageEditor`: the body of a selected stage (name).
 *
 * Design decisions:
 * - The dialog (`ElementEditorDialog`) holds the title, the actions menu and Save; these bodies hold only the fields,
 *   and every field reports each change at once to the dialog's staged copy of the content.
 * - A name that another pool or lane of the same scope already has is reported by the dialog (`elementProblem`) and
 *   blocks Save; the order of lanes and stages is changed on the Configuration tab.
 * - A read-only viewer sees the values as text.
 *
 * External dependencies: `contentModel`, `CreatableSelect`, `ActorParts`.
 */
import { CreatableSelect } from "../../components/CreatableSelect";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { useToast } from "../../context/ToastContext";
import { ActorLink, ActorSelect } from "./ActorParts";
import { actorChoiceOf } from "./actorChoice";
import type { WorkflowApi, WorkflowScope } from "./api";
import { CommitField } from "./CommitFields";
import { addArea, laneNameProblem, setLaneActor, updateLane, updateStage } from "./contentModel";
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
 * The fields of a selected pool or lane: its name, then its details.
 *
 * @param lane The pool or lane.
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param editable Whether the viewer may change it; otherwise the values are shown as text.
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param workflowId The workflow.
 * @param showAreas Whether a lane's area is offered.
 */
export function LaneEditor({
  lane, content, editor, editable, client, scope, workflowId, showAreas = true,
}: {
  lane: Lane;
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  editable: boolean;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  showAreas?: boolean;
}) {
  return (
    <div className="stack">
      {editable ? (
        <CommitField
          label="Name" value={lane.name} required live help={WORKFLOW_HELP.laneName}
          onCommit={(name) => editor.edit((c) => updateLane(c, lane.id, { name }))}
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
  );
}

/**
 * The field of a selected stage: its name.
 *
 * @param stage The stage.
 * @param editor The editor whose content is changed.
 * @param editable Whether the viewer may change it; otherwise the name is shown as text.
 */
export function StageEditor({
  stage, editor, editable,
}: {
  stage: Stage;
  editor: Pick<WorkflowEditor, "edit">;
  editable: boolean;
}) {
  return editable ? (
    <CommitField
      label="Name" value={stage.name} required live help={WORKFLOW_HELP.stageName}
      onCommit={(name) => editor.edit((c) => updateStage(c, stage.id, name))}
    />
  ) : (
    <RecordFieldGroup label="Name" helpNotNeeded>{stage.name}</RecordFieldGroup>
  );
}
