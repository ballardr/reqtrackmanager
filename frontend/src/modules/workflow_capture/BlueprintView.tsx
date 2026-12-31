/**
 * Module: modules/workflow_capture/BlueprintView
 *
 * The Service blueprint tab of a workflow: stages across the top, lanes down the side grouped by area, each top-level step
 * in its cell, with the Pain Point and tag markers the viewer may see, and the toolbar that adds steps, lanes and stages.
 * The grid takes the full width; the editor of a step, lane or stage opens in a dialog (`ElementEditorDialog`).
 *
 * Responsibilities:
 * - Draw the edited content with `blueprintLayout` (the layout the server uses for downloads).
 * - Add a step to a cell, a lane to an area and a stage; move a step with the arrow keys or by dragging it to a cell; delete.
 * - Read the markers of stored steps from the server and write them on the steps.
 * - Open the editor of a clicked or Enter-pressed step, lane or stage; closing it puts the focus back on the element.
 * - Offer the picture downloads of the stored workflow, and put the zoom controls on the same toolbar row as Add and Export.
 *
 * Design decisions:
 * - Every top-level step is on the grid: one with no lane or stage in effect is in the implicit "No lane" row or "No stage"
 *   column (`blueprintLayout`). A step moved or dropped there has its stored lane or stage cleared; as an unset value
 *   takes the previous step's, a message says where the step is drawn when that is not the implicit cell.
 * - Only top-level steps are drawn, a step with child steps as a card with a child count and a peek control
 *   (`ChildStepPeek`) that shows them; the children are also shown in the outline and BPMN views.
 * - Markers belong to stored steps; a step that has not been saved has none.
 * - A step moved to an adjacent row or stage takes that lane or stage explicitly; every change is an undo step of the
 *   editor and the page's Save stores it.
 *
 * External dependencies: `BlueprintGrid`, `blueprintLayout`, `contentModel`, `ElementEditorDialog`, `ChildStepPeek`.
 */
import { useEffect, useMemo, useState } from "react";

import type { ActionMenuItem } from "../../components/ActionMenu";
import { MenuButton } from "../../components/MenuButton";
import { focusAfterDialogCloses } from "../../components/dialogA11y";
import { useToast } from "../../context/ToastContext";
import { useRecordCode } from "../../hooks/useRecordCode";
import type { WorkflowApi, WorkflowScope } from "./api";
import { BlueprintGrid, type BlueprintSelection, type Direction } from "./BlueprintGrid";
import { ChildStepPeek } from "./ChildStepPeek";
import { ElementEditorDialog } from "./ElementEditorDialog";
import { blueprintContent, IMPLICIT_LANE_ID, IMPLICIT_STAGE_ID, layout } from "./blueprintLayout";
import { exportItems, formatsOf, type ExportFormat } from "./bpmnExport";
import { useBlueprintZoom } from "./useBlueprintZoom";
import {
  addLane, addStage, addStep, freeName, LIMITS, removeStep, updateStep,
} from "./contentModel";
import { WORKFLOW_HELP } from "./help";
import { laneWordsOf } from "./laneLabels";
import { selectionExists, type ViewSelection } from "./viewSelection";
import type { Marker, Step, WorkflowContent, WorkflowDetail } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";

/**
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param editable Whether the viewer may change the content.
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param workflow The workflow as the page loaded it.
 * @param versionId The kept version shown, for the markers; `undefined` for the content the page shows by default.
 * @param projectId The project the page is in; omit on the organisation's pages.
 * @param codeOf A step's code as the viewer sees it.
 * @param selection What is selected, kept by the page so another tab shows the same selection.
 * @param requestedStepId The step the address asks to open (`?step=`); its editor opens on it and it is selected.
 * @param onRequestClosed Called when that editor is closed or another element is opened, so the address drops the step.
 * @param onSelect Selects something, or clears the selection with `null`.
 * @param dirty Whether there are unsaved changes, which the downloads do not include.
 * @param downloading Whether a file is being made.
 * @param onExport Downloads a file of the stored workflow.
 */
export function BlueprintView({
  content, editor, editable, client, scope, workflow, versionId, projectId, codeOf, selection: chosen, onSelect, requestedStepId = null, onRequestClosed, dirty, downloading, onExport,
}: {
  content: WorkflowContent;
  editor: WorkflowEditor;
  editable: boolean;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflow: WorkflowDetail;
  versionId?: string;
  projectId?: string;
  codeOf: (uniqueCode: string) => string;
  selection: ViewSelection | null;
  onSelect: (selection: ViewSelection | null) => void;
  requestedStepId?: string | null;
  onRequestClosed?: () => void;
  dirty: boolean;
  downloading: boolean;
  onExport: (format: ExportFormat) => void;
}) {
  const { code: recordCode } = useRecordCode();
  const { showToast } = useToast();
  const requested = requestedStepId !== null && content.steps.some((s) => s.id === requestedStepId) ? requestedStepId : null;
  const selection: ViewSelection | null = requested ? { kind: "step", id: requested } : chosen;
  const [markerList, setMarkerList] = useState<Marker[]>([]);
  const [editing, setEditing] = useState(false);
  const [gridBox, setGridBox] = useState<HTMLDivElement | null>(null);
  const closeEditor = () => {
    const element = selection && (selection.kind === "step" || selection.kind === "lane" || selection.kind === "stage")
      ? `[data-element="${selection.kind}:${CSS.escape(selection.id)}"]` : null;
    setEditing(false);
    onRequestClosed?.();
    // The element takes the focus back once the dialog has returned it, so the arrow keys, Delete and Enter work again.
    if (element) focusAfterDialogCloses(() => gridBox?.querySelector<HTMLElement>(element));
  };
  const zoom = useBlueprintZoom();

  useEffect(() => {
    let live = true;
    client.markers(scope, workflow.id, versionId)
      .then((found) => { if (live) setMarkerList(found); })
      .catch(() => { if (live) setMarkerList([]); });
    return () => { live = false; };
  }, [client, scope, workflow.id, versionId, workflow.row_version, workflow.updated_at]);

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
  const stages = drawn.stages.map((stage) => stage.id);
  const rows = drawn.lanes.map((l) => l.id);
  /** The stored lane or stage a cell stands for: none for the implicit one. */
  const stored = (id: string | null | undefined) => (id === IMPLICIT_LANE_ID || id === IMPLICIT_STAGE_ID || !id ? null : id);
  /** The row and column a step is drawn in, the implicit ones when it has no lane or stage in effect. */
  const cellOf = (step: Step) => ({
    lane: rows.includes(step.effective_lane_id ?? "") ? (step.effective_lane_id as string) : IMPLICIT_LANE_ID,
    stage: stages.includes(step.effective_stage_id ?? "") ? (step.effective_stage_id as string) : IMPLICIT_STAGE_ID,
  });

  const gridSelection: BlueprintSelection | null = selection && (selection.kind === "step" || selection.kind === "lane" || selection.kind === "stage")
    ? { kind: selection.kind, id: selection.id } : null;
  const selectedStep = selection?.kind === "step" ? content.steps.find((s) => s.id === selection.id) : undefined;

  /** The cell a new step goes in: that of the selection, else the first stored row and column (none when there is none). */
  function targetCell(): { lane: string | null; stage: string | null } {
    if (selectedStep?.parent_step_id === null) {
      const cell = cellOf(selectedStep);
      return { lane: stored(cell.lane), stage: stored(cell.stage) };
    }
    return {
      lane: selection?.kind === "lane" ? stored(selection.id) : (rows.find((id) => stored(id) !== null) ?? null),
      stage: selection?.kind === "stage" ? stored(selection.id) : (stages.find((id) => stored(id) !== null) ?? null),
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

  /**
   * Puts a step in a cell; the implicit row or column clears the stored lane or stage. A cleared value takes the one of
   * the step before it, so when that gives the step a real lane or stage the message says where it is drawn.
   */
  function place(stepId: string, laneId: string, stageId: string) {
    const next = editor.edit((c) => updateStep(c, stepId, { lane_id: stored(laneId), stage_id: stored(stageId) }));
    const step = next?.steps.find((s) => s.id === stepId);
    if (!next || !step) return;
    const inherited = [
      laneId === IMPLICIT_LANE_ID && step.effective_lane_id ? `the ${next.lanes.find((l) => l.id === step.effective_lane_id)?.name ?? ""} lane` : null,
      stageId === IMPLICIT_STAGE_ID && step.effective_stage_id ? `the ${next.stages.find((st) => st.id === step.effective_stage_id)?.name ?? ""} stage` : null,
    ].filter((part): part is string => part !== null);
    if (inherited.length > 0) {
      showToast(`${step.name} is drawn in ${inherited.join(" and ")}, which it takes from the step before it.`);
    }
  }

  function move(stepId: string, direction: Direction) {
    const step = content.steps.find((s) => s.id === stepId);
    if (!step || step.parent_step_id !== null) return;
    // The implicit row and column are always the first place on their axis, drawn or not, so an arrow key reaches them.
    const lanes = [IMPLICIT_LANE_ID, ...rows.filter((id) => id !== IMPLICIT_LANE_ID)];
    const columns = [IMPLICIT_STAGE_ID, ...stages.filter((id) => id !== IMPLICIT_STAGE_ID)];
    const cell = cellOf(step);
    const lane = lanes.indexOf(cell.lane);
    const stage = columns.indexOf(cell.stage);
    const to = {
      up: [lane - 1, stage], down: [lane + 1, stage], left: [lane, stage - 1], right: [lane, stage + 1],
    }[direction];
    if (to[0] < 0 || to[0] >= lanes.length || to[1] < 0 || to[1] >= columns.length) return;
    place(stepId, lanes[to[0]], columns[to[1]]);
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
          peek={(stepId, place) => {
            const step = content.steps.find((s) => s.id === stepId);
            return step && (
              <ChildStepPeek
                content={content} step={step} codeOf={codeOf} className={place.className} style={place.style}
                onOpenStep={(id) => { onRequestClosed?.(); onSelect({ kind: "step", id }); setEditing(true); }}
              />
            );
          }}
        />
      </div>
      {(editing || requested !== null) && selection && selectionExists(content, selection) && (selection.kind === "step" || selection.kind === "lane" || selection.kind === "stage") && (
        <ElementEditorDialog
          content={content} editor={editor} editable={editable} client={client} scope={scope} workflow={workflow}
          projectId={projectId} codeOf={codeOf} selection={selection} onSelect={onSelect} showAreas onClose={closeEditor}
        />
      )}
    </div>
  );
}
