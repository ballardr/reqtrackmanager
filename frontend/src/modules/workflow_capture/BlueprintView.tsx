/**
 * Module: modules/workflow_capture/BlueprintView
 *
 * The Service blueprint tab of a workflow: stages across the top, lanes down the side grouped by area, each top-level step
 * in its cell, with the Pain Point and tag markers the viewer may see, and the toolbar that adds steps, lanes and stages.
 * The grid takes the full width; the editor of a step, lane or stage opens in a popover on its button (`SelectionEditor` in
 * `CanvasEditorPopover`).
 *
 * Responsibilities:
 * - Draw the edited content with `blueprintLayout` (the layout the server uses for downloads).
 * - Add a step to a cell, a lane to an area and a stage; move a step with the arrow keys or by dragging it to a cell; delete.
 * - Read the markers of stored steps from the server and write them on the steps.
 * - List the steps that are not on the grid (no lane or no stage in effect) and place them in the first cell.
 * - Open the editor of a clicked or Enter-pressed step, lane or stage, and close it at the first scroll or zoom of the grid.
 * - Offer the picture downloads of the stored workflow, and put the zoom controls on the same toolbar row as Add and Export.
 *
 * Design decisions:
 * - Only top-level steps are drawn, a step with child steps as a card with a child count; the children are shown in the
 *   outline and BPMN views.
 * - Markers belong to stored steps; a step that has not been saved has none.
 * - A step moved to an adjacent row or stage takes that lane or stage explicitly; every change is an undo step of the
 *   editor and the page's Save stores it.
 *
 * External dependencies: `BlueprintGrid`, `blueprintLayout`, `contentModel`, `SelectionEditor`, `CanvasEditorPopover`.
 */
import { useEffect, useMemo, useState } from "react";

import type { ActionMenuItem } from "../../components/ActionMenu";
import { DetailCard } from "../../components/DetailCard";
import { CellText } from "../../components/CellText";
import { ItemRow } from "../../components/ItemRow";
import { MenuButton } from "../../components/MenuButton";
import { useRecordCode } from "../../hooks/useRecordCode";
import type { WorkflowApi, WorkflowScope } from "./api";
import { BlueprintGrid, type BlueprintSelection, type Direction } from "./BlueprintGrid";
import { CanvasEditorPopover } from "./CanvasEditorPopover";
import { blueprintContent, layout } from "./blueprintLayout";
import { exportItems, formatsOf, type ExportFormat } from "./bpmnExport";
import { useBlueprintZoom } from "./useBlueprintZoom";
import {
  addLane, addStage, addStep, freeName, isNew, LIMITS, removeStep, updateStep,
} from "./contentModel";
import { WORKFLOW_HELP } from "./help";
import { laneWordsOf } from "./laneLabels";
import { SelectionEditor } from "./SelectionEditor";
import { selectionExists, type ViewSelection } from "./viewSelection";
import { ConnectionDialog } from "./StepDialogs";
import type { Marker, RevisionView, WorkflowContent, WorkflowDetail } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";

const byPosition = <T extends { position: number }>(items: readonly T[]): T[] => [...items].sort((a, b) => a.position - b.position);

/**
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param editable Whether the viewer may change the content.
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param workflow The workflow as the page loaded it.
 * @param revision The content shown while a revision is pending, for the markers.
 * @param projectId The project the page is in; omit on the organisation's pages.
 * @param codeOf A step's code as the viewer sees it.
 * @param selection What is selected, kept by the page so another tab shows the same selection.
 * @param requestedStepId The step the address asks to open (`?step=`); its editor opens on it and it is selected.
 * @param onRequestClosed Called when that editor is closed or another element is opened, so the address drops the step.
 * @param onSelect Selects something, or clears the selection with `null`.
 * @param dirty Whether there are unsaved changes, which the downloads do not include.
 * @param downloading Whether a file is being made.
 * @param onExport Downloads a file of the stored workflow.
 * @param context Words only a screen reader hears, telling this view's groups from those of another workflow ("of WFL-001").
 */
export function BlueprintView({
  content, editor, editable, client, scope, workflow, revision, projectId, codeOf, selection: chosen, onSelect, requestedStepId = null, onRequestClosed, dirty, downloading, onExport,
  context,
}: {
  content: WorkflowContent;
  editor: WorkflowEditor;
  editable: boolean;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflow: WorkflowDetail;
  revision?: RevisionView;
  projectId?: string;
  codeOf: (uniqueCode: string) => string;
  selection: ViewSelection | null;
  onSelect: (selection: ViewSelection | null) => void;
  requestedStepId?: string | null;
  onRequestClosed?: () => void;
  dirty: boolean;
  downloading: boolean;
  onExport: (format: ExportFormat) => void;
  context?: string;
}) {
  const { code: recordCode } = useRecordCode();
  const requested = requestedStepId !== null && content.steps.some((s) => s.id === requestedStepId) ? requestedStepId : null;
  const selection: ViewSelection | null = requested ? { kind: "step", id: requested } : chosen;
  const [markerList, setMarkerList] = useState<Marker[]>([]);
  const [dialog, setDialog] = useState<{ from: string } | null>(null);
  const [editing, setEditing] = useState(false);
  const [gridBox, setGridBox] = useState<HTMLDivElement | null>(null);
  const closeEditor = () => { setEditing(false); onRequestClosed?.(); };
  const zoom = useBlueprintZoom();

  useEffect(() => {
    let live = true;
    client.markers(scope, workflow.id, revision)
      .then((found) => { if (live) setMarkerList(found); })
      .catch(() => { if (live) setMarkerList([]); });
    return () => { live = false; };
  }, [client, scope, workflow.id, revision, workflow.row_version, workflow.updated_at]);

  const markers = useMemo(
    () => Object.fromEntries(markerList.map((marker) => [
      marker.step_id, [...marker.pain_points.map((p) => recordCode(p.unique_code, p.from_project_code)), ...marker.tags],
    ])),
    [markerList, recordCode],
  );
  const codes = useMemo(
    () => Object.fromEntries(content.steps.filter((s) => s.unique_code).map((s) => [s.id, codeOf(s.unique_code)])),
    [content.steps, codeOf],
  );
  const words = useMemo(() => laneWordsOf(workflow.lane_label, content.lanes), [workflow.lane_label, content.lanes]);
  const drawn = useMemo(() => layout(blueprintContent(content, words), markers), [content, words, markers]);
  const stages = byPosition(content.stages);
  const rows = drawn.lanes.map((l) => l.id);

  const gridSelection: BlueprintSelection | null = selection && (selection.kind === "step" || selection.kind === "lane" || selection.kind === "stage")
    ? { kind: selection.kind, id: selection.id } : null;
  const selectedStep = selection?.kind === "step" ? content.steps.find((s) => s.id === selection.id) : undefined;
  const off = content.steps.filter((s) => s.parent_step_id === null && (!s.effective_lane_id || !s.effective_stage_id));

  /** The cell a new step goes in: that of the selection, else the first. */
  function targetCell(): { lane: string | null; stage: string | null } {
    if (selectedStep?.effective_lane_id && selectedStep.effective_stage_id) {
      return { lane: selectedStep.effective_lane_id, stage: selectedStep.effective_stage_id };
    }
    return {
      lane: selection?.kind === "lane" ? selection.id : rows[0] ?? null,
      stage: selection?.kind === "stage" ? selection.id : stages[0]?.id ?? null,
    };
  }

  function make(kind: "step" | "lane" | "stage") {
    let id = "";
    const cell = targetCell();
    editor.edit((c) => {
      if (kind === "step") {
        const made = addStep(c, { name: "New step", step_type: "task", lane_id: cell.lane, stage_id: cell.stage, after_step_id: selectedStep?.parent_step_id === null ? selectedStep.id : null });
        id = made.id;
        return made.content;
      }
      if (kind === "stage") {
        const made = addStage(c, freeName(c.stages.map((s) => s.name), "Stage"));
        id = made.id;
        return made.content;
      }
      const near = c.lanes.find((l) => l.id === (selection?.kind === "lane" ? selection.id : rows[rows.length - 1]));
      const made = addLane(c, { name: freeName(c.lanes.filter((l) => l.kind === "lane").map((l) => l.name), "Lane"), kind: "lane", pool_id: near?.pool_id ?? null, area_id: near?.area_id ?? null });
      id = made.id;
      return made.content;
    });
    onSelect({ kind, id });
    setEditing(true);
  }

  function place(stepId: string, laneId: string, stageId: string) {
    editor.edit((c) => updateStep(c, stepId, { lane_id: laneId, stage_id: stageId }));
  }

  function move(stepId: string, direction: Direction) {
    const step = content.steps.find((s) => s.id === stepId);
    if (!step || !step.effective_lane_id || !step.effective_stage_id) return;
    const lane = rows.indexOf(step.effective_lane_id);
    const stage = stages.findIndex((s) => s.id === step.effective_stage_id);
    const to = {
      up: [lane - 1, stage], down: [lane + 1, stage], left: [lane, stage - 1], right: [lane, stage + 1],
    }[direction];
    if (to[0] < 0 || to[0] >= rows.length || to[1] < 0 || to[1] >= stages.length) return;
    place(stepId, rows[to[0]], stages[to[1]].id);
  }

  const addItems: ActionMenuItem[] = [
    { key: "step", label: "Step", disabled: content.steps.length >= LIMITS.steps, onSelect: () => make("step") },
    { key: "lane", label: "Lane", disabled: content.lanes.length >= LIMITS.lanes, onSelect: () => make("lane") },
    { key: "stage", label: "Stage", disabled: content.stages.length >= LIMITS.stages, onSelect: () => make("stage") },
  ];

  return (
    <div className="stack">
      <div className="row" role="toolbar" aria-label="Service blueprint tools" style={{ gap: "var(--space-2)", flexWrap: "wrap" }}>
        {editable && <MenuButton label="Add" size="sm" help={WORKFLOW_HELP.blueprintAdd} items={addItems} />}
        {selectedStep && editable && (
          <button type="button" className="btn btn-sm" onClick={() => setDialog({ from: selectedStep.id })}>Connect from this step</button>
        )}
        <MenuButton
          label="Export" size="sm" disabled={downloading}
          items={exportItems(onExport, dirty ? "Save first" : undefined, undefined, formatsOf("blueprint"))}
        />
        <div style={{ marginInlineStart: "auto" }}>{zoom.row}</div>
      </div>
      <div ref={setGridBox}>
        <BlueprintGrid
          content={content} markers={markers} codes={codes} selection={gridSelection} editable={editable}
          label="Service blueprint" words={words} lineNames={workflow.line_names}
          controls={zoom.controls} onZoomChange={zoom.onZoomChange}
          onSelect={(next) => { onRequestClosed?.(); onSelect(next); setEditing(next !== null); }}
          onMove={move}
          onPlace={place}
          onRemove={(stepId) => { onSelect(null); editor.edit((c) => removeStep(c, stepId, "move_up")); }}
          onViewChange={closeEditor}
        />
      </div>
      {(editing || requested !== null) && selection && selectionExists(content, selection) && (selection.kind === "step" || selection.kind === "lane" || selection.kind === "stage") && (
        <CanvasEditorPopover
          root={gridBox} selectors={[`[data-element="${selection.kind}:${CSS.escape(selection.id)}"]`]}
          title={`Edit ${selection.kind}`} onClose={closeEditor}
        >
          <SelectionEditor
            content={content} editor={editor} editable={editable} client={client} scope={scope} workflow={workflow}
            projectId={projectId} codeOf={codeOf} selection={selection} onSelect={onSelect} showAreas
            onConnectFrom={(from) => { closeEditor(); setDialog({ from }); }} onClose={closeEditor} context={context}
          />
        </CanvasEditorPopover>
      )}
      {off.length > 0 && (
        <DetailCard heading="Not on the grid" context={context} help={WORKFLOW_HELP.blueprintUnplaced}>
          <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label="Steps not on the grid">
            {off.map((step) => (
              <ItemRow
                as="li" key={step.id} data-stress-row
                actions={editable ? (
                  <button
                    type="button" className="btn btn-sm" aria-label={`Place ${step.name}`}
                    disabled={rows.length === 0 || stages.length === 0}
                    onClick={() => {
                      place(step.id, step.effective_lane_id ?? rows[0], step.effective_stage_id ?? stages[0].id);
                      onSelect({ kind: "step", id: step.id });
                    }}
                  >
                    Place
                  </button>
                ) : undefined}
              >
                <CellText lines={2}>{`${isNew(step.id) ? "" : `${codeOf(step.unique_code)} `}${step.name}`}</CellText>
              </ItemRow>
            ))}
          </ul>
        </DetailCard>
      )}
      {dialog && (
        <ConnectionDialog
          content={content} editor={editor} from={dialog.from}
          onDone={(id) => { setDialog(null); onSelect({ kind: "flow", id }); }} onCancel={() => setDialog(null)}
        />
      )}
    </div>
  );
}
