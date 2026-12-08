/**
 * Module: modules/workflow_capture/BpmnEditorPage
 *
 * One BPMN diagram of a workflow as a routed page, for a project
 * (`/projects/:projectId/modules/workflow_capture/:workflowId/diagrams/:diagramId`) or the organisation
 * (`/orgs/:organizationId/modules/workflow_capture/workflows/:workflowId/diagrams/:diagramId`): the canvas, the menu of
 * BPMN elements, pools and lanes, the selection panel, undo and redo, automatic layout, export and Save.
 * `?view=draft|active` chooses the content shown while a revision is pending.
 *
 * Design decisions:
 * - Changes are held in the browser and stored by Save, which quotes the diagram's version: a newer save on the server
 *   offers a reload instead of being overwritten.
 * - Removing an element changes nothing stored until Save; where its step has links or comments, Save asks whether to
 *   keep the step off the drawing or delete it with its links.
 * - Keyboard operation: an element is added from the menu, chosen on the canvas or in the selection panel, moved with the
 *   arrow keys (a pool or lane resized with Alt and an arrow key), connected and renamed in the panel, and removed with
 *   Delete.
 * - An export is of the saved diagram, so it is unavailable while there are unsaved changes.
 * - The drawing of an organisation's workflow is read-only inside a project, and so is a version still being served.
 *
 * External dependencies: the shared `GraphCanvas`, `useBpmnEditor`, `bpmnArrange`, `bpmnExport`, `StepPanel`.
 */
import { useEffect, useMemo, useState, type DragEvent } from "react";
import { useParams, useSearchParams } from "react-router-dom";

import type { ActionMenuItem } from "../../components/ActionMenu";
import { BackLink } from "../../components/BackLink";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { EditHistoryButtons } from "../../components/EditHistoryButtons";
import { GRAPH_DROP_MIME, GraphCanvas, type GraphCanvasSelection } from "../../components/GraphCanvas";
import { DetailCard } from "../../components/DetailCard";
import { InlineMessage } from "../../components/InlineMessage";
import { ItemRow } from "../../components/ItemRow";
import { LabeledSelect } from "../../components/LabeledSelect";
import { MenuButton } from "../../components/MenuButton";
import { PageTitle } from "../../components/PageTitle";
import { Spinner } from "../../components/Spinner";
import { ToggleButton } from "../../components/ToggleButton";
import { Tooltip } from "../../components/Tooltip";
import { useToast } from "../../context/ToastContext";
import { useFillViewportHeight } from "../../hooks/useFillViewportHeight";
import { useSnapToGrid } from "../../hooks/useSnapToGrid";
import { workflowApi, type WorkflowApi, type WorkflowScope } from "./api";
import { arrange } from "./bpmnArrange";
import { exportItems, useDiagramDownload, type ExportFormat } from "./bpmnExport";
import {
  BPMN_TYPE_GROUPS, BPMN_TYPES, MAX_NODES, addFailurePath, addNode, connect, labelEdge, moveNodes, placeStep, poolOf, removeEdge,
  removeNode, renameNode, resetRoute, retypeNode, routeEdge, type BpmnModel, type BpmnStepType, type Connected,
  type Point,
} from "./bpmnModel";
import { addLane, addPool, moveLane, moveToContainer, removeContainer, renameContainer, resizeContainer } from "./bpmnPools";
import { BpmnSelectionPanel } from "./BpmnSelectionPanel";
import { canvasEdges, canvasNodes } from "./bpmnShapes";
import { WORKFLOW_HELP } from "./help";
import { StepPanel } from "./StepPanel";
import { DIAGRAM_KIND_LABEL, STEP_TYPE_LABEL, type RevisionView, type Step } from "./types";
import { useBpmnEditor } from "./useBpmnEditor";
import { useWorkflowCode } from "./useWorkflowCode";

/** The smallest canvas height; a shorter window scrolls instead. */
const CANVAS_MIN_HEIGHT = 360;

/** What a menu entry dragged onto the canvas carries, ahead of the type. */
const DRAG_PREFIX = "bpmn:";

/** @param client The API to use; defaults to the live one (a story injects its own). */
export function BpmnEditorPage({ client = workflowApi }: { client?: WorkflowApi }) {
  const { projectId, organizationId, workflowId = "", diagramId = "" } = useParams<{
    projectId: string; organizationId: string; workflowId: string; diagramId: string;
  }>();
  const [params] = useSearchParams();
  const requested = params.get("view");
  const view: RevisionView | undefined = requested === "draft" || requested === "active" ? requested : undefined;
  const scope = useMemo<WorkflowScope>(
    () => (projectId ? { kind: "project", projectId } : { kind: "org", organizationId: organizationId ?? "" }),
    [projectId, organizationId],
  );
  const editor = useBpmnEditor(client, scope, workflowId, diagramId, view);
  const { drawing, workflow, capabilities, model, dirty } = editor;
  const { showToast } = useToast();
  const code = useWorkflowCode(workflow?.organization_id);
  const snap = useSnapToGrid();
  const [selection, setSelection] = useState<GraphCanvasSelection | null>(null);
  const [canvasBox, setCanvasBox] = useState<HTMLDivElement | null>(null);
  const canvasHeight = useFillViewportHeight(canvasBox, CANVAS_MIN_HEIGHT);
  const [openStep, setOpenStep] = useState<Step | null>(null);
  const [choosing, setChoosing] = useState<string[] | null>(null);
  const [linkedSteps, setLinkedSteps] = useState<"keep" | "delete">("keep");
  const [conflict, setConflict] = useState(false);
  const { download, downloading } = useDiagramDownload(client, scope, workflowId, view);
  const nodes = useMemo(() => (model ? canvasNodes(model) : []), [model]);
  const edges = useMemo(() => (model ? canvasEdges(model) : []), [model]);

  // Unsaved changes are lost on leaving the page, so the browser asks before it closes or reloads.
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  if (editor.loadError) return <p className="text-muted">{editor.loadError}</p>;
  if (!drawing || !workflow || !model) return <Spinner />;

  const { diagram } = drawing;
  // A change is possible only through the workflow's own owner, and never to a version still being served.
  const own = scope.kind === "org" || workflow.project_id !== null;
  const editable = own && capabilities.manage_workflows && capabilities.manage_steps && workflow.revision?.showing !== "active";
  const workflowPath = scope.kind === "project"
    ? `/projects/${scope.projectId}/modules/workflow_capture/${workflow.id}`
    : `/orgs/${scope.organizationId}/modules/workflow_capture/workflows/${workflow.id}`;

  const stepOf = (elementId: string) => diagram.steps.find(
    (s) => (s.diagram_element_id === elementId) || s.id === model.placed[elementId],
  );
  const drawn = new Set(model.nodes.map((n) => n.id));
  const placedSteps = new Set(Object.entries(model.placed).filter(([element]) => drawn.has(element)).map(([, step]) => step));
  const unplaced = diagram.steps.filter((s) => !s.diagram_element_id && !placedSteps.has(s.id));

  function add(type: BpmnStepType, at?: Point) {
    if (!model) return;
    if (model.nodes.length >= MAX_NODES) {
      showToast(`A diagram holds at most ${MAX_NODES} elements.`, "error");
      return;
    }
    const added = addNode(model, type, at);
    editor.edit(() => added.model);
    setSelection({ kind: "node", id: added.id });
  }

  function join(source: string, target: string, draw: (m: BpmnModel, from: string, to: string) => Connected = connect) {
    if (!model) return;
    const joined = draw(model, source, target);
    if (joined.problem || !joined.id) {
      showToast(joined.problem ?? "The connection could not be added.", "error");
      return;
    }
    editor.edit(() => joined.model);
    setSelection({ kind: "edge", id: joined.id });
  }

  /** Applies a change that the drawing may refuse, and selects what it made. */
  function apply(changed: { model: BpmnModel; problem: string | null }, select?: string | null) {
    if (changed.problem) {
      showToast(changed.problem, "error");
      return;
    }
    editor.edit(() => changed.model);
    if (select !== undefined) setSelection(select ? { kind: "node", id: select } : null);
  }

  function remove(target: GraphCanvasSelection) {
    if (!model) return;
    if (target.kind !== "node") {
      editor.edit((m) => removeEdge(m, target.id));
      setSelection(null);
    } else if (model.containers.some((c) => c.id === target.id)) {
      apply(removeContainer(model, target.id), null);
    } else {
      editor.edit((m) => removeNode(m, target.id));
      setSelection(null);
    }
  }

  function newPool() {
    if (!model || !drawing) return;
    const count = model.containers.filter((c) => c.kind === "pool").length;
    const added = addPool(model, count === 0 ? drawing.diagram.name : `Pool ${count + 1}`);
    apply(added, added.id);
  }

  /** Adds a lane to `poolId`, else to the selected pool, else to the last one, adding a pool where there is none. */
  function newLane(poolId?: string) {
    if (!model || !drawing) return;
    let base = model;
    let pool = poolId ?? (selection ? poolOf(model, selection.id) : null)
      ?? [...model.containers].reverse().find((c) => c.kind === "pool")?.id;
    if (!pool) {
      const added = addPool(model, drawing.diagram.name);
      if (!added.id) {
        apply(added);
        return;
      }
      base = added.model;
      pool = added.id;
    }
    const count = base.containers.filter((c) => c.kind === "lane").length;
    const added = addLane(base, pool, `Lane ${count + 1}`);
    apply(added, added.id);
  }

  const exportDiagram = (format: ExportFormat) => void download(diagram, code(workflow.unique_code), format);

  async function save(choice?: "keep" | "delete") {
    setChoosing(null);
    const outcome = await editor.save(choice);
    if (outcome.kind === "saved") {
      setConflict(false);
      showToast("Diagram saved.");
    } else if (outcome.kind === "choose") {
      setLinkedSteps("keep");
      setChoosing(outcome.steps);
    } else if (outcome.kind === "conflict") {
      setConflict(true);
    } else {
      showToast(outcome.message, "error");
    }
  }

  const addItems: ActionMenuItem[] = [
    ...BPMN_TYPE_GROUPS.flatMap(({ group, types }) => types.map((type) => ({
      label: STEP_TYPE_LABEL[type],
      key: type,
      group,
      onSelect: () => add(type),
      onDragStart: (event: DragEvent<HTMLButtonElement>) => {
        event.dataTransfer.setData(GRAPH_DROP_MIME, DRAG_PREFIX + type);
        event.dataTransfer.effectAllowed = "copy";
      },
    }))),
    { label: "Pool", key: "pool", group: "Pools and lanes", onSelect: newPool },
    { label: "Lane", key: "lane", group: "Pools and lanes", onSelect: () => newLane() },
  ];

  return (
    <div className="stack">
      <BackLink to={workflowPath} label={code(workflow.unique_code)} />
      <PageTitle
        title={<span style={{ overflowWrap: "anywhere" }}>{diagram.name}</span>}
        badge={
          <>
            <Badge tone="muted">{DIAGRAM_KIND_LABEL[diagram.kind]}</Badge>
            {!editable && <Badge tone="muted">Read-only</Badge>}
            {dirty && <Badge tone="warning">Unsaved changes</Badge>}
          </>
        }
        subtitle={<CellText lines={2}>{workflow.title}</CellText>}
      />
      {conflict && (
        <div className="row" style={{ gap: "var(--space-2)", alignItems: "center", flexWrap: "wrap" }}>
          <InlineMessage tone="warning">
            This diagram was changed by someone else. Reloading shows the latest version and discards your unsaved changes.
          </InlineMessage>
          <button type="button" className="btn btn-sm" onClick={() => { setConflict(false); setSelection(null); editor.reload(); }}>
            Reload diagram
          </button>
        </div>
      )}
      <div className="row" role="toolbar" aria-label="Diagram tools" style={{ gap: "var(--space-2)", flexWrap: "wrap" }}>
        {editable && (
          <>
            <button type="button" className="btn btn-sm btn-primary" disabled={!dirty || editor.saving} onClick={() => void save()}>
              {editor.saving ? "Saving…" : "Save"}
            </button>
            <MenuButton label="Add element" size="sm" help={WORKFLOW_HELP.bpmnAdd} items={addItems} openGroupsOnHover />
            <Tooltip label={WORKFLOW_HELP.bpmnArrange} wrap>
              <button
                type="button" className="btn btn-sm" disabled={model.nodes.length === 0}
                onClick={() => editor.edit(arrange)}
              >
                Arrange
              </button>
            </Tooltip>
            <EditHistoryButtons editable canUndo={editor.canUndo} canRedo={editor.canRedo} undo={editor.undo} redo={editor.redo} />
            <ToggleButton label="Snap to grid" iconOnly={false} pressed={snap.on} onClick={() => snap.setOn(!snap.on)} help={WORKFLOW_HELP.bpmnSnap}>
              Snap to grid
            </ToggleButton>
          </>
        )}
        <MenuButton
          label="Export" size="sm" disabled={downloading}
          items={exportItems(exportDiagram, dirty ? "Save first" : undefined)}
        />
      </div>
      <div className="row" style={{ gap: "var(--space-4)", alignItems: "flex-start", flexWrap: "wrap" }}>
        <div ref={setCanvasBox} style={{ flex: "1 1 32rem", minWidth: 0 }}>
          <GraphCanvas
            ariaLabel={`Drawing of ${diagram.name}`}
            nodes={nodes}
            edges={edges}
            readOnly={!editable}
            selected={selection}
            onSelect={setSelection}
            onNodesMove={(moves) => editor.edit((m) => moveNodes(m, moves))}
            onNodesResize={editable ? (changes) => editor.edit(
              (m) => changes.reduce((next, change) => resizeContainer(next, change.id, change), m),
            ) : undefined}
            onConnect={(source, target) => join(source, target)}
            onDelete={editable ? remove : undefined}
            onEdgePointsChange={(id, points) => editor.edit((m) => routeEdge(m, id, points))}
            onDropItem={(payload, at) => {
              const type = payload.slice(DRAG_PREFIX.length) as BpmnStepType;
              if (editable && payload.startsWith(DRAG_PREFIX) && BPMN_TYPES.includes(type)) add(type, at);
            }}
            {...snap.canvasProps}
            height={canvasHeight}
            fitMaxZoom={1}
            showViewToggle={false}
          />
        </div>
        <div className="stack" style={{ flex: "1 1 16rem", maxWidth: "24rem", minWidth: 0 }}>
          <BpmnSelectionPanel
            model={model}
            selection={selection}
            editable={editable}
            stepOf={stepOf}
            codeOf={code}
            diagramName={diagram.name}
            onSelect={setSelection}
            onRename={(id, name) => editor.edit((m) => (
              m.containers.some((c) => c.id === id) ? renameContainer(m, id, name) : renameNode(m, id, name)
            ))}
            onPlaceIn={(id, containerId) => apply(moveToContainer(model, id, containerId))}
            onAddLane={newLane}
            onMoveLane={(id, direction) => editor.edit((m) => moveLane(m, id, direction))}
            onResetRoute={(id) => editor.edit((m) => resetRoute(m, id))}
            onRetype={(id, type) => {
              const changed = retypeNode(model, id, type);
              if (changed.problem) showToast(changed.problem, "error");
              else editor.edit(() => changed.model);
            }}
            onConnect={(source, target) => join(source, target)}
            onFailurePath={(source, target) => join(source, target, addFailurePath)}
            onLabel={(id, label) => editor.edit((m) => labelEdge(m, id, label))}
            onRemove={remove}
            onOpenStep={dirty ? undefined : setOpenStep}
          />
          {unplaced.length > 0 && (
            <DetailCard heading="Not on the diagram" context={`of ${diagram.name}`} help={WORKFLOW_HELP.bpmnUnplaced}>
              <ul className="stack" style={{ gap: "var(--space-1)", margin: 0, padding: 0, listStyle: "none" }} aria-label="Steps not on the diagram">
                {unplaced.map((step) => (
                  <ItemRow
                    as="li" key={step.id} data-stress-row
                    actions={editable ? (
                      <button
                        type="button" className="btn btn-sm" aria-label={`Place ${code(step.unique_code)}`}
                        onClick={() => {
                          const placed = placeStep(model, step);
                          editor.edit(() => placed.model);
                          setSelection({ kind: "node", id: placed.id });
                        }}
                      >
                        Place
                      </button>
                    ) : (
                      <button type="button" className="btn btn-sm" aria-label={`Open ${code(step.unique_code)}`} onClick={() => setOpenStep(step)}>Open</button>
                    )}
                  >
                    <CellText lines={2}>{`${code(step.unique_code)} ${step.name}`}</CellText>
                  </ItemRow>
                ))}
              </ul>
            </DetailCard>
          )}
        </div>
      </div>
      {openStep && <StepPanel step={openStep} projectId={projectId} onClose={() => setOpenStep(null)} />}
      {choosing && (
        <ConfirmDialog
          title="Steps with links or comments"
          confirmLabel="Save diagram"
          confirmTone={linkedSteps === "delete" ? "danger" : "primary"}
          message={
            <div className="stack">
              <span>
                {`These steps are no longer on the diagram and have links or comments: ${choosing.map(code).join(", ")}.`}
              </span>
              <LabeledSelect
                label="Those steps" help={WORKFLOW_HELP.bpmnLinkedSteps} placeholder={null} value={linkedSteps}
                onChange={(value) => setLinkedSteps(value === "delete" ? "delete" : "keep")}
                options={[{ value: "keep", label: "Keep them" }, { value: "delete", label: "Delete them and their links" }]}
              />
            </div>
          }
          onConfirm={() => void save(linkedSteps)}
          onCancel={() => setChoosing(null)}
        />
      )}
    </div>
  );
}
