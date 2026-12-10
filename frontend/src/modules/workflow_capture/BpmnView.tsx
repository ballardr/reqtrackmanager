/**
 * Module: modules/workflow_capture/BpmnView
 *
 * The BPMN tab of a workflow: the steps drawn in BPMN 2.0 notation on the shared graph canvas, laid out automatically,
 * with the toolbar that adds and arranges them and the panel beside the canvas (`ViewPanel`).
 *
 * Responsibilities:
 * - Draw the edited content with `layoutBpmn` (the layout the server uses for downloads), so a change made in any view is
 *   drawn at once and a download shows what the screen shows.
 * - Add steps from a menu or by dragging a type onto the canvas; move a shape, which keeps its position as an override
 *   and puts it in the pool and lane it is dropped in; draw a connection between two shapes; delete a step or connection.
 * - Open a sub-process in place and return to the level above.
 * - Offer the BPMN and picture downloads of the stored workflow.
 *
 * Design decisions:
 * - A shape's position is kept relative to its pool (`bpmn_y`), so it stays with its pool when pools above change size.
 * - An automatic start or end event, a pool and a lane cannot be moved or connected to; a pool or lane is changed in the
 *   panel's lists.
 * - An implied connection is drawn like an explicit one; deleting it is refused with the reason, and Make explicit
 *   (panel) turns it into one that can be changed.
 * - Every change is an undo step of the editor; the page's Save stores it.
 * - The canvas is as tall as the window allows below the toolbar and at least seven tenths of the window's height; the
 *   canvas's own gestures (pinch, sideways swipe) work as on every graph canvas.
 *
 * External dependencies: `GraphCanvas`, `bpmnCanvas`, `layoutBpmn`, `contentModel`, `ViewPanel`.
 */
import { useMemo, useState, type DragEvent } from "react";

import type { ActionMenuItem } from "../../components/ActionMenu";
import { GraphCanvas, GRAPH_DROP_MIME, type GraphCanvasSelection } from "../../components/GraphCanvas";
import { MenuButton } from "../../components/MenuButton";
import { ToggleButton } from "../../components/ToggleButton";
import { Tooltip } from "../../components/Tooltip";
import { useToast } from "../../context/ToastContext";
import { useFillViewportHeight } from "../../hooks/useFillViewportHeight";
import { useSnapToGrid } from "../../hooks/useSnapToGrid";
import type { WorkflowApi, WorkflowScope } from "./api";
import { boundaryFlowOf, canvasEdges, canvasNodes, isAutomatic } from "./bpmnCanvas";
import { exportItems, formatsOf, type ExportFormat } from "./bpmnExport";
import { BPMN_TYPE_GROUPS, BPMN_TYPES } from "./bpmnNotation";
import {
  addFlow, addStep, connectionProblem, kindBetween, removeFlow, removeStep, updateStep,
} from "./contentModel";
import { WORKFLOW_HELP } from "./help";
import { bpmnContent, layout } from "./layoutBpmn";
import { laneWordsOf } from "./laneLabels";
import { ConnectionDialog } from "./StepDialogs";
import { StepDeleteDialog } from "./StepSettings";
import { STEP_TYPE_LABEL, type StepType, type WorkflowContent, type WorkflowDetail } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";
import { ViewPanel, type ViewSelection } from "./ViewPanel";

/** The smallest canvas height, and the share of the window's height it is at least; the page scrolls to a canvas that starts low. */
const CANVAS_MIN_HEIGHT = 420;
const CANVAS_MIN_SHARE = 0.7;
/** What a menu entry dragged onto the canvas carries, ahead of the type. */
const DRAG_PREFIX = "bpmn:";

/**
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param editable Whether the viewer may change the content.
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param workflow The workflow as the page loaded it.
 * @param projectId The project the page is in; omit on the organisation's pages.
 * @param codeOf A step's code as the viewer sees it.
 * @param selection What is selected, kept by the page so another tab shows the same selection.
 * @param onSelect Selects something, or clears the selection with `null`.
 * @param dirty Whether there are unsaved changes, which the downloads do not include.
 * @param downloading Whether a file is being made.
 * @param onExport Downloads a file of the stored workflow.
 * @param onViewsChanged Called after the visible views were stored.
 * @param onEditWorkflow Opens the workflow's own settings form.
 * @param context Words only a screen reader hears, telling this view's groups from those of another workflow ("of WFL-001").
 */
export function BpmnView({
  content, editor, editable, client, scope, workflow, projectId, codeOf, selection, onSelect, dirty, downloading, onExport,
  onViewsChanged, onEditWorkflow, context,
}: {
  content: WorkflowContent;
  editor: WorkflowEditor;
  editable: boolean;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflow: WorkflowDetail;
  projectId?: string;
  codeOf: (uniqueCode: string) => string;
  selection: ViewSelection | null;
  onSelect: (selection: ViewSelection | null) => void;
  dirty: boolean;
  downloading: boolean;
  onExport: (format: ExportFormat) => void;
  onViewsChanged: () => void;
  onEditWorkflow?: () => void;
  context?: string;
}) {
  const { showToast } = useToast();
  const snap = useSnapToGrid();
  const [canvasBox, setCanvasBox] = useState<HTMLDivElement | null>(null);
  const canvasHeight = useFillViewportHeight(canvasBox, CANVAS_MIN_HEIGHT, 16, CANVAS_MIN_SHARE);
  const [drill, setDrill] = useState<string | null>(null);
  const [dialog, setDialog] = useState<{ from: string } | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const level = drill !== null && content.steps.some((s) => s.id === drill) ? drill : null;

  const words = useMemo(() => laneWordsOf(workflow.lane_label, content.lanes), [workflow.lane_label, content.lanes]);
  const input = useMemo(() => bpmnContent(content, words, level), [content, words, level]);
  const laid = useMemo(() => layout(input), [input]);
  const nodes = useMemo(() => canvasNodes(laid, input), [laid, input]);
  const edges = useMemo(() => canvasEdges(laid, input), [laid, input]);

  /** The pool and lane the point lies in, and the top of the pool its position is kept relative to. */
  const whereIs = (x: number, y: number) => {
    const pool = laid.pools.find((p) => x >= p.x && x < p.x + p.width && y >= p.y && y < p.y + p.height);
    const lane = laid.lanes.find((l) => y >= l.y && y < l.y + l.height && (pool ? l.y >= pool.y && l.y < pool.y + pool.height : true));
    return { pool, lane, top: pool?.y ?? 0 };
  };

  function add(type: StepType, at?: { x: number; y: number }) {
    if (!editable) return;
    if (content.steps.length >= 500) {
      showToast("A workflow holds at most 500 steps.", "error");
      return;
    }
    const where = at && level === null ? whereIs(at.x, at.y) : null;
    const after = selection?.kind === "step" ? content.steps.find((s) => s.id === selection.id) : undefined;
    let id = "";
    editor.edit((c) => {
      const made = addStep(c, {
        name: STEP_TYPE_LABEL[type], step_type: type, parent_step_id: level, after_step_id: after && after.parent_step_id === level ? after.id : null,
        lane_id: where ? where.lane?.id ?? where.pool?.id ?? null : null,
        x: at ? Math.round(at.x) : null, y: at ? Math.round(at.y - (where?.top ?? 0)) : null,
      });
      id = made.id;
      return made.content;
    });
    onSelect({ kind: "step", id });
  }

  function move(moves: { id: string; x: number; y: number }[]) {
    if (!editable) return;
    editor.edit((start) => moves.reduce((current, m) => {
      const step = current.steps.find((s) => s.id === m.id);
      const node = laid.steps.find((s) => s.id === m.id);
      if (!step || !node || isAutomatic(m.id)) return current;
      let next = current;
      let poolTop = whereIs(node.x + node.width / 2, node.y + node.height / 2).top;
      if (level === null) {
        const target = whereIs(m.x + node.width / 2, m.y + node.height / 2);
        poolTop = target.top;
        if (target.lane && target.lane.id !== step.effective_lane_id) next = updateStep(next, step.id, { lane_id: target.lane.id });
        else if (!target.lane && target.pool && target.pool.id !== step.effective_pool_id) next = updateStep(next, step.id, { lane_id: target.pool.id });
      }
      return updateStep(next, step.id, { bpmn_x: Math.round(m.x), bpmn_y: Math.round(m.y - poolTop) });
    }, start));
  }

  function join(source: string, target: string) {
    if (!editable || isAutomatic(source) || isAutomatic(target) || source.startsWith("boundary:")) return;
    const kind = kindBetween(content, source, target);
    const problem = connectionProblem(content, kind, source, target);
    if (problem) {
      showToast(problem, "error");
      return;
    }
    let id = "";
    editor.edit((c) => { const made = addFlow(c, { source, target, kind }); id = made.id; return made.content; });
    onSelect({ kind: "flow", id });
  }

  function select(next: GraphCanvasSelection | null) {
    if (!next) return onSelect(null);
    if (next.kind === "edge") {
      if (next.id.startsWith("implied-")) onSelect({ kind: "implied", id: next.id });
      else if (content.flows.some((f) => f.id === next.id)) onSelect({ kind: "flow", id: next.id });
      else onSelect(null);
      return;
    }
    const boundary = boundaryFlowOf(next.id);
    if (boundary) onSelect({ kind: "flow", id: boundary });
    else if (isAutomatic(next.id)) onSelect(null);
    else if (content.lanes.some((l) => l.id === next.id)) onSelect({ kind: "lane", id: next.id });
    else onSelect({ kind: "step", id: next.id });
  }

  function remove(target: GraphCanvasSelection) {
    if (target.kind === "edge" || boundaryFlowOf(target.id)) {
      const id = boundaryFlowOf(target.id) ?? target.id;
      if (id.startsWith("implied-")) {
        showToast("This connection follows from the order of the steps. Make it explicit in the panel to change or delete it.", "error");
      } else {
        onSelect(null);
        editor.edit((c) => removeFlow(c, id));
      }
    } else if (content.steps.some((s) => s.id === target.id)) {
      setDeleting(target.id);
    }
  }

  const selectedStep = selection?.kind === "step" ? content.steps.find((s) => s.id === selection.id) : undefined;
  const addItems: ActionMenuItem[] = BPMN_TYPE_GROUPS.flatMap(({ group, types }) => types.map((type) => ({
    label: STEP_TYPE_LABEL[type],
    key: type,
    group,
    onSelect: () => add(type),
    onDragStart: (event: DragEvent<HTMLButtonElement>) => {
      event.dataTransfer.setData(GRAPH_DROP_MIME, DRAG_PREFIX + type);
      event.dataTransfer.effectAllowed = "copy";
    },
  })));
  const levelStep = level ? content.steps.find((s) => s.id === level) : undefined;
  const removing = deleting ? content.steps.find((s) => s.id === deleting) : undefined;

  return (
    <div className="stack">
      <div className="row" role="toolbar" aria-label="BPMN tools" style={{ gap: "var(--space-2)", flexWrap: "wrap" }}>
        {editable && (
          <>
            <MenuButton label="Add step" size="sm" help={WORKFLOW_HELP.bpmnAdd} items={addItems} openGroupsOnHover />
            <Tooltip label={WORKFLOW_HELP.bpmnArrange} wrap>
              <button
                type="button" className="btn btn-sm"
                disabled={!content.steps.some((s) => s.parent_step_id === level && (s.bpmn_x !== null || s.bpmn_y !== null))}
                onClick={() => editor.edit((c) => ({ ...c, steps: c.steps.map((s) => (s.parent_step_id === level ? { ...s, bpmn_x: null, bpmn_y: null } : s)) }))}
              >
                Arrange
              </button>
            </Tooltip>
            <ToggleButton label="Snap to grid" iconOnly={false} pressed={snap.on} onClick={() => snap.setOn(!snap.on)} help={WORKFLOW_HELP.bpmnSnap}>
              Snap to grid
            </ToggleButton>
          </>
        )}
        {selectedStep?.has_children && (
          <button type="button" className="btn btn-sm" onClick={() => setDrill(selectedStep.id)}>Open sub-process</button>
        )}
        {levelStep && (
          <button type="button" className="btn btn-sm" onClick={() => { setDrill(levelStep.parent_step_id); onSelect({ kind: "step", id: levelStep.id }); }}>
            {`Up from ${levelStep.name}`}
          </button>
        )}
        <MenuButton
          label="Export" size="sm" disabled={downloading}
          items={exportItems(onExport, dirty ? "Save first" : undefined, undefined, formatsOf("bpmn"))}
        />
      </div>
      <div className="row" style={{ gap: "var(--space-4)", alignItems: "flex-start", flexWrap: "wrap" }}>
        <div ref={setCanvasBox} style={{ flex: "1 1 32rem", minWidth: 0 }}>
          <GraphCanvas
            ariaLabel={levelStep ? `BPMN view of ${levelStep.name}` : "BPMN view"}
            nodes={nodes}
            edges={edges}
            readOnly={!editable}
            selected={selection ? { kind: selection.kind === "flow" || selection.kind === "implied" ? "edge" : "node", id: selection.id } : null}
            onSelect={select}
            onNodesMove={move}
            onConnect={(source, target) => join(source, target)}
            onDelete={editable ? remove : undefined}
            onNodeOpen={(id) => { if (content.steps.find((s) => s.id === id)?.has_children) setDrill(id); }}
            onDropItem={(payload, at) => {
              const type = payload.slice(DRAG_PREFIX.length) as StepType;
              if (payload.startsWith(DRAG_PREFIX) && BPMN_TYPES.includes(type)) add(type, at);
            }}
            {...snap.canvasProps}
            height={canvasHeight}
            fitMaxZoom={1}
            showViewToggle={false}
          />
        </div>
        <div className="stack" style={{ flex: "1 1 16rem", maxWidth: "24rem", minWidth: 0 }}>
          <ViewPanel
            content={content} editor={editor} editable={editable} client={client} scope={scope} workflow={workflow}
            projectId={projectId} codeOf={codeOf} selection={selection} onSelect={onSelect} show={{ areas: false, stages: false }}
            onConnectFrom={(from) => setDialog({ from })} onViewsChanged={onViewsChanged} onEditWorkflow={onEditWorkflow} context={context}
          />
        </div>
      </div>
      {dialog && (
        <ConnectionDialog
          content={content} editor={editor} from={dialog.from}
          onDone={(id) => { setDialog(null); onSelect({ kind: "flow", id }); }} onCancel={() => setDialog(null)}
        />
      )}
      {removing && (
        <StepDeleteDialog
          step={removing} codeOf={codeOf} onCancel={() => setDeleting(null)}
          onConfirm={(children) => {
            setDeleting(null);
            onSelect(null);
            editor.edit((c) => removeStep(c, removing.id, children));
          }}
        />
      )}
    </div>
  );
}
