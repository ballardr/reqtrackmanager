/**
 * Module: modules/workflow_capture/BpmnView
 *
 * The BPMN tab of a workflow: the steps drawn in BPMN 2.0 notation on the shared graph canvas, laid out automatically,
 * with the toolbar that adds and arranges them. The canvas takes the full width; the editor of a step, connection, pool or
 * lane opens in a dialog (`ElementEditorDialog`).
 *
 * Responsibilities:
 * - Draw the edited content with `layoutBpmn` (the layout the server uses for downloads), so a change made in any view is
 *   drawn at once and a download shows what the screen shows.
 * - Add steps from a menu or by dragging a type onto the canvas, each through the New step form, which says where the step
 *   comes from and goes to; move a shape, which keeps its position as an override
 *   and puts it in the pool and lane it is dropped in; draw a connection between two shapes; delete a step or connection.
 * - Open the editor of an element on a click or Enter; a click that ends a drag does not open it. Closing the editor puts the
 *   focus back on the element.
 * - Open a sub-process in place and return to the level above; a step with child steps carries a peek control
 *   (`ChildStepPeek`) that shows them without leaving the level.
 * - Offer the BPMN and picture downloads of the stored workflow.
 *
 * Design decisions:
 * - A shape's position is kept relative to its pool (`bpmn_y`), so it stays with its pool when pools above change size; a
 *   shape dropped beside or past a pool's edge belongs to the pool whose band it is in, and the pool grows to hold it.
 * - An automatic start or end event, a pool and a lane cannot be moved or connected to; a pool or lane is changed in its
 *   editor or the Configuration tab's lists.
 * - An implied connection is drawn like an explicit one; deleting it is refused with the reason, and Make explicit
 *   (in its editor) turns it into one that can be changed.
 * - Every change is an undo step of the editor; the page's Save stores it.
 * - The canvas is as tall as the window allows below the toolbar and at least seven tenths of the window's height; the
 *   canvas's own gestures (pinch, sideways swipe) work as on every graph canvas.
 *
 * External dependencies: `GraphCanvas`, `bpmnCanvas`, `layoutBpmn`, `contentModel`, `ElementEditorDialog`, `ChildStepPeek`.
 */
import { useMemo, useState, type DragEvent, type KeyboardEvent, type MouseEvent } from "react";

import type { ActionMenuItem } from "../../components/ActionMenu";
import { GraphCanvas, GRAPH_DROP_MIME, type GraphCanvasPin, type GraphCanvasSelection } from "../../components/GraphCanvas";
import { MenuButton } from "../../components/MenuButton";
import { ToggleButton } from "../../components/ToggleButton";
import { Tooltip } from "../../components/Tooltip";
import { focusAfterDialogCloses } from "../../components/dialogA11y";
import { useToast } from "../../context/ToastContext";
import { useFillViewportHeight } from "../../hooks/useFillViewportHeight";
import { useSnapToGrid } from "../../hooks/useSnapToGrid";
import type { WorkflowApi, WorkflowScope } from "./api";
import { boundaryFlowOf, canvasEdges, canvasNodes, isAutomatic } from "./bpmnCanvas";
import { ChildStepPeek } from "./ChildStepPeek";
import { CHILD_PEEK_SCALING } from "./childPeekScale";
import { isNotConnected } from "./connectionPlan";
import { ElementEditorDialog } from "./ElementEditorDialog";
import { exportItems, formatsOf, type ExportFormat } from "./bpmnExport";
import { BPMN_TYPES } from "./bpmnNotation";
import {
  addFlow, arrangeLevel, connectionProblem, kindBetween, removeFlow, removeStep, updateStep,
} from "./contentModel";
import { boundaryKey, hasPlaces, setPlace, type BoundaryPlace } from "./drawingPlaces";
import { WORKFLOW_HELP } from "./help";
import { bpmnContent, layout } from "./layoutBpmn";
import { laneWordsOf } from "./laneLabels";
import { selectionExists, type ViewSelection } from "./viewSelection";
import { NewStepDialog } from "./StepDialogs";
import { StepDeleteDialog } from "./StepSettings";
import { useCommonStepTypes } from "./commonStepTypes";
import { stepTypeTiers, STEP_TYPE_MEANING } from "./stepTypes";
import { StepTypeGlyph } from "./StepTypeGlyph";
import { STEP_TYPE_LABEL, type StepType, type WorkflowContent, type WorkflowDetail } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";

/** The smallest canvas height, and the share of the window's height it is at least; the page scrolls to a canvas that starts low. */
const CANVAS_MIN_HEIGHT = 420;
const CANVAS_MIN_SHARE = 0.7;
/** What a menu entry dragged onto the canvas carries, ahead of the type. */
const DRAG_PREFIX = "bpmn:";
/** The selectors of a shape and of a connection on the canvas, by the id the canvas draws them with. */
const nodeSelector = (id: string) => `.react-flow__node[data-id="${CSS.escape(id)}"]`;
const edgeSelector = (id: string) => `.react-flow__edge[data-id="${CSS.escape(id)}"]`;
/** The selector of the canvas element a selection is drawn as. */
const selectorOf = (selection: ViewSelection) => (selection.kind === "flow" || selection.kind === "implied" ? edgeSelector(selection.id) : nodeSelector(selection.id));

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
 * @param requestedStepId The step the address asks to open (`?step=`); its editor opens on it and it is selected.
 * @param onRequestClosed Called when that editor is closed or another element is opened, so the address drops the step.
 * @param onSelect Selects something, or clears the selection with `null`.
 * @param dirty Whether there are unsaved changes, which the downloads do not include.
 * @param downloading Whether a file is being made.
 * @param onExport Downloads a file of the stored workflow.
 */
export function BpmnView({
  content, editor, editable, client, scope, workflow, projectId, codeOf, selection: chosen, onSelect, requestedStepId = null, onRequestClosed, dirty, downloading, onExport,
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
  requestedStepId?: string | null;
  onRequestClosed?: () => void;
  dirty: boolean;
  downloading: boolean;
  onExport: (format: ExportFormat) => void;
}) {
  const { showToast } = useToast();
  const snap = useSnapToGrid();
  const [canvasBox, setCanvasBox] = useState<HTMLDivElement | null>(null);
  const canvasHeight = useFillViewportHeight(canvasBox, CANVAS_MIN_HEIGHT, 16, CANVAS_MIN_SHARE);
  const [drill, setDrill] = useState<string | null>(null);
  const commonTypes = useCommonStepTypes();
  const [adding, setAdding] = useState<{ type: StepType; lane: string | null; at: { x: number; y: number } | null } | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const requested = requestedStepId !== null && content.steps.some((s) => s.id === requestedStepId) ? requestedStepId : null;
  const selection: ViewSelection | null = requested ? { kind: "step", id: requested } : chosen;
  const closeEditor = () => {
    const element = selection ? selectorOf(selection) : null;
    setEditing(false);
    onRequestClosed?.();
    // The element takes the focus back once the dialog has returned it, so the arrow keys, Delete and Enter work again.
    if (element) focusAfterDialogCloses(() => canvasBox?.querySelector<HTMLElement>(element));
  };
  const level = drill !== null && content.steps.some((s) => s.id === drill) ? drill : null;

  const words = useMemo(() => laneWordsOf(workflow.lane_label, content.lanes), [workflow.lane_label, content.lanes]);
  const input = useMemo(() => bpmnContent(content, words, level), [content, words, level]);
  const laid = useMemo(() => layout(input), [input]);
  const unconnected = useMemo(() => new Set(content.steps.filter((s) => isNotConnected(content, s)).map((s) => s.id)), [content]);
  const nodes = useMemo(() => canvasNodes(laid, input, unconnected), [laid, input, unconnected]);
  const edges = useMemo(() => canvasEdges(laid, input), [laid, input]);

  /**
   * The pool and lane the point lies in, and the top of the pool its position is kept relative to. A pool is a band across
   * the whole canvas, so a point beside it (a step dropped past its edge, which grows) is in it.
   */
  const whereIs = (y: number) => {
    const pool = laid.pools.find((p) => y >= p.y && y < p.y + p.height);
    const lane = laid.lanes.find((l) => y >= l.y && y < l.y + l.height && (pool ? l.y >= pool.y && l.y < pool.y + pool.height : true));
    return { pool, lane, top: pool?.y ?? 0 };
  };

  /** Opens the form for a new step of `type`; a drop on the canvas also gives the lane it landed in and its place there. */
  function add(type: StepType, at?: { x: number; y: number }) {
    if (!editable) return;
    if (content.steps.length >= 500) {
      showToast("A workflow holds at most 500 steps.", "error");
      return;
    }
    const where = at && level === null ? whereIs(at.y) : null;
    setAdding({
      type, lane: where ? where.lane?.id ?? where.pool?.id ?? null : null,
      at: at ? { x: Math.round(at.x), y: Math.round(at.y - (where?.top ?? 0)) } : null,
    });
  }

  /** The edge of its activity a dropped boundary event is nearest to, and its centre's distance along that edge. */
  function nearestEdge(host: { x: number; y: number; width: number; height: number }, centre: { x: number; y: number }): BoundaryPlace {
    const { x, y, width, height } = host;
    const reach = (low: number, high: number, at: number) => Math.max(0, low - at, at - high);
    const edges: [BoundaryPlace["side"], number][] = [
      ["bottom", Math.hypot(reach(x, x + width, centre.x), centre.y - (y + height))],
      ["top", Math.hypot(reach(x, x + width, centre.x), centre.y - y)],
      ["left", Math.hypot(centre.x - x, reach(y, y + height, centre.y))],
      ["right", Math.hypot(centre.x - (x + width), reach(y, y + height, centre.y))],
    ];
    const side = edges.reduce((best, edge) => (edge[1] < best[1] ? edge : best))[0];
    const along = side === "top" || side === "bottom" ? centre.x - x : centre.y - y;
    const length = side === "top" || side === "bottom" ? width : height;
    return { side, offset: Math.round(Math.min(Math.max(0, along), length)) };
  }

  function move(moves: { id: string; x: number; y: number }[]) {
    if (!editable) return;
    editor.edit((start) => moves.reduce((current, m) => {
      const flowId = boundaryFlowOf(m.id);
      if (flowId) {
        const flow = current.flows.find((f) => f.id === flowId);
        const node = laid.boundaries.find((b) => b.flow_id === flowId);
        const host = node && laid.steps.find((s) => s.id === node.step_id);
        if (!flow || !node || !host) return current;
        const centre = { x: m.x + node.width / 2, y: m.y + node.height / 2 };
        return setPlace(current, boundaryKey(flow.source_step_id, flow.target_step_id), nearestEdge(host, centre));
      }
      const node = laid.steps.find((s) => s.id === m.id);
      if (isAutomatic(m.id)) {
        // An automatic event stays in the pool of its process; its place is kept relative to that pool.
        const own = input.steps.find((s) => s.id === m.id);
        const pool = laid.pools.find((p) => p.id === own?.pool_id);
        if (!node || !own) return current;
        const top = pool?.y ?? 0;
        const y = pool ? Math.min(Math.max(0, m.y - top), pool.height - node.height) : m.y;
        return setPlace(current, m.id, { x: Math.round(m.x), y: Math.round(y) });
      }
      const step = current.steps.find((s) => s.id === m.id);
      if (!step || !node) return current;
      let next = current;
      let poolTop = whereIs(node.y + node.height / 2).top;
      if (level === null) {
        // Dropped outside every pool, a step stays in its own pool, which draws it clear of its top edge and grows to hold
        // it below. The lane is the one at that drawn place, so the lane stored is always the lane shown.
        const centre = m.y + node.height / 2;
        const own = whereIs(centre).pool ? undefined : laid.pools.find((p) => p.id === step.effective_pool_id);
        const target = whereIs(own ? Math.min(Math.max(centre, own.y + node.height / 2), own.y + own.height - 1) : centre);
        if (target.pool || !step.effective_pool_id) poolTop = target.top;
        if (target.lane && target.lane.id !== step.effective_lane_id) next = updateStep(next, step.id, { lane_id: target.lane.id });
        else if (!target.lane && target.pool && (target.pool.id !== step.effective_pool_id || step.effective_lane_id)) next = updateStep(next, step.id, { lane_id: target.pool.id });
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

  /** What a canvas element stands for: a connection, a pool or lane, or a step; `null` for an automatic start or end event. */
  function selectionOf(next: GraphCanvasSelection): ViewSelection | null {
    if (next.kind === "edge") {
      if (next.id.startsWith("implied-")) return { kind: "implied", id: next.id };
      return content.flows.some((f) => f.id === next.id) ? { kind: "flow", id: next.id } : null;
    }
    const boundary = boundaryFlowOf(next.id);
    if (boundary) return { kind: "flow", id: boundary };
    if (isAutomatic(next.id)) return null;
    if (content.lanes.some((l) => l.id === next.id)) return { kind: "lane", id: next.id };
    return { kind: "step", id: next.id };
  }

  function select(next: GraphCanvasSelection | null) {
    onSelect(next ? selectionOf(next) : null);
  }

  /** Opens the editor of the element a click or Enter landed on. */
  function openEditor(element: Element) {
    const id = element.getAttribute("data-id");
    if (!id) return;
    const kind = element.classList.contains("react-flow__edge") ? "edge" : "node";
    const target = selectionOf({ kind, id });
    if (!target) return;
    if (selection?.kind !== target.kind || selection.id !== target.id) onSelect(target);
    onRequestClosed?.();
    setEditing(true);
  }

  function clicked(event: MouseEvent<HTMLDivElement>) {
    const target = event.target as Element;
    const element = target.closest(".react-flow__node, .react-flow__edge");
    if (!element || target.closest(".react-flow__handle, .react-flow__resize-control")) return;
    openEditor(element);
  }

  function pressed(event: KeyboardEvent<HTMLDivElement>) {
    if ((event.key !== "Enter" && event.key !== " ") || event.defaultPrevented) return;
    const target = event.target as Element;
    if (!target.matches(".react-flow__node, .react-flow__edge")) return;
    openEditor(target);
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

  /** One pin on each drawn step that has child steps, which holds its peek control. */
  const pins = useMemo<GraphCanvasPin[]>(() => {
    const parents = new Set(content.steps.map((s) => s.parent_step_id));
    return content.steps.filter((s) => s.parent_step_id === level && parents.has(s.id))
      .map((s) => ({ id: s.id, x: 0, y: 0, anchor: { kind: "node" as const, id: s.id }, scaling: CHILD_PEEK_SCALING }));
  }, [content.steps, level]);
  const selectedStep = selection?.kind === "step" ? content.steps.find((s) => s.id === selection.id) : undefined;
  const typeItem = (type: StepType): ActionMenuItem => ({
    label: STEP_TYPE_LABEL[type],
    key: type,
    icon: <StepTypeGlyph type={type} />,
    title: STEP_TYPE_MEANING[type],
    onSelect: () => add(type),
    onDragStart: (event: DragEvent<HTMLButtonElement>) => {
      event.dataTransfer.setData(GRAPH_DROP_MIME, DRAG_PREFIX + type);
      event.dataTransfer.effectAllowed = "copy";
    },
  });
  const tiers = stepTypeTiers(commonTypes);
  const addItems: ActionMenuItem[] = [
    ...tiers.common.map(typeItem),
    ...(tiers.more.length === 0 ? [] : [{
      label: "More types", key: "more-types", onSelect: () => undefined,
      children: tiers.more.map(({ group, types }) => ({
        label: group, key: `more-${group}`, onSelect: () => undefined, children: types.map(typeItem),
      })),
    }]),
  ];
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
                disabled={!hasPlaces(content, level) && !content.steps.some((s) => s.parent_step_id === level && (s.bpmn_x !== null || s.bpmn_y !== null))}
                onClick={() => editor.edit((c) => arrangeLevel(c, level))}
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
      <div ref={setCanvasBox} onClick={clicked} onKeyDown={pressed}>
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
          pins={pins}
          renderPin={(pin) => {
            const step = content.steps.find((s) => s.id === pin.id);
            return step && (
              <ChildStepPeek
                content={content} step={step} codeOf={codeOf} onOpenSubProcess={setDrill}
                onOpenStep={(id) => { onSelect({ kind: "step", id }); onRequestClosed?.(); setEditing(true); }}
              />
            );
          }}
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
      {(editing || requested !== null) && selection && selectionExists(content, selection) && (
        <ElementEditorDialog
          content={content} editor={editor} editable={editable} client={client} scope={scope} workflow={workflow}
          projectId={projectId} codeOf={codeOf} selection={selection} onSelect={onSelect} showAreas={false}
          onClose={closeEditor}
        />
      )}
      {adding && (
        <NewStepDialog
          content={content} editor={editor} under={level} after={selection?.kind === "step" ? selection.id : null}
          initial={{ step_type: adding.type, lane_id: adding.lane }} position={adding.at}
          calls={{ client, scope, workflowId: workflow.id }}
          onCreated={(id) => { setAdding(null); onSelect({ kind: "step", id }); }} onCancel={() => setAdding(null)}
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
