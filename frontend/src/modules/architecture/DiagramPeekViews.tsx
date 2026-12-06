/**
 * Module: modules/architecture/DiagramPeekViews
 *
 * The two read-only drawings the peek panel shows: a block diagram of an element's inside and a state machine diagram.
 * Each reads the diagram through the same endpoints as its editor, so what the person is allowed to read is decided by the
 * server (a box they cannot read is drawn locked, as in the editor), and draws it with the editor's own mapping to the shared
 * canvas, with the view switches at their defaults and nothing editable.
 *
 * - A block of the previewed diagram that has something inside carries the preview badge, so a person drills deeper from the
 *   drawing itself (`onPeek`).
 * - The drawing fills the height under the title row (`PeekFrame`), with a minimum.
 * - Nothing here stores anything or navigates; a diagram that cannot be read shows a not-found message, never a spinner.
 *
 * Dependencies: `GraphCanvas`, the editors' pure models (`diagramEditorModel`, `diagramLines`, `stateMachineModel`).
 */
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";

import { GraphCanvas } from "../../components/GraphCanvas";
import { Spinner } from "../../components/Spinner";
import { resolveEffectiveTheme, useTheme } from "../../context/ThemeContext";
import { toErrorMessage } from "../../context/ToastContext";
import { useRecordCode } from "../../hooks/useRecordCode";
import { projectDiagramApi, projectStateMachineApi } from "./api";
import { canvasEdges, canvasLeaders, canvasNodes, layoutFromView, lockedBoxLabel, routedConnections, boundaryNodeId } from "./diagramEditorModel";
import { resolveDiagram } from "./diagramLines";
import { peekChoicesOf, type PeekTarget } from "./diagramPeek";
import { peekBadges } from "./peekBadge";
import {
  canvasEdges as stateEdges, canvasLeaders as stateLeaders, canvasNodes as stateNodes, layoutFromModel,
} from "./stateMachineModel";
import type { DiagramModel, DiagramView, StateMachineModel } from "./types";
import { useStateLabel } from "./useStateLabel";
import { useSymbolSvgs } from "./useSymbolSvgs";

/** The least height of the preview canvas (pixels); the panel body scrolls when the window leaves less room than this. */
export const PEEK_MIN_HEIGHT = 320;

const NOT_READABLE = "This diagram could not be found, or you do not have access to it.";

/** Reads a diagram's data once per `load` (a stable function of the diagram); `failed` holds the message when it cannot be read. */
function useLoaded<T>(load: () => Promise<T>): { data: T | null; failed: string | null } {
  const [state, setState] = useState<{ data: T | null; failed: string | null }>({ data: null, failed: null });
  useEffect(() => {
    let live = true;
    load()
      .then((data) => { if (live) setState({ data, failed: null }); })
      .catch((err) => { if (live) setState({ data: null, failed: toErrorMessage(err, NOT_READABLE) }); });
    return () => { live = false; };
  }, [load]);
  return state;
}

/**
 * The preview canvas's frame: it takes all the height its container has left (at least `PEEK_MIN_HEIGHT`), and the drawing fills it.
 * The container is a column that is as tall as the space under the title row.
 *
 * @param children The drawing; it is given a definite height through an absolutely placed layer.
 */
export function PeekFrame({ children }: { children: ReactNode }) {
  return (
    <div data-testid="peek-frame" style={{ flex: `1 0 ${PEEK_MIN_HEIGHT}px`, position: "relative", minWidth: 0 }}>
      <div style={{ position: "absolute", inset: 0 }}>{children}</div>
    </div>
  );
}

/** The message and spinner states shared by both drawings. */
function Pending({ failed }: { failed: string | null }) {
  return failed ? <p role="alert" className="text-muted">{failed}</p> : <Spinner />;
}

function LoadedBlockPeek({ projectId, view, model, onPeek }: {
  projectId: string; view: DiagramView; model: DiagramModel; onPeek: (target: PeekTarget) => void;
}) {
  const { theme } = useTheme();
  const formatCode = useRecordCode();
  const diagram = view.diagram;
  const layout = useMemo(() => layoutFromView(view), [view]);
  const routed = useMemo(() => routedConnections(layout.anchors), [layout.anchors]);
  const resolved = useMemo(
    () => resolveDiagram(model, {
      placed: layout.boxes.map((b) => b.elementId), togglesOff: new Set(view.toggles.filter((t) => !t.default_on).map((t) => t.id)),
      connectionDetail: diagram.connection_detail, showConnectionNames: diagram.show_connection_names, scopeId: diagram.scope_element_id,
      boundaries: layout.boundaries.map((b) => ({ id: boundaryNodeId(b.connectionId), connectionId: b.connectionId })), routed,
    }),
    [model, view, layout, diagram, routed],
  );
  const covered = useMemo(() => new Set(model.realisations.map((r) => r.outer_connection_id)), [model]);
  const elements = useMemo(() => new Map(model.elements.map((e) => [e.id, e])), [model]);
  const symbolSvg = useSymbolSvgs(projectId, layout.boxes.map((b) => b.symbol_id));
  const effectiveTheme = resolveEffectiveTheme(theme);
  const nodes = useMemo(
    () => canvasNodes(layout, {
      theme: effectiveTheme, symbolSvg, lockedLabel: lockedBoxLabel, emptyNote: "Empty note", noteCaption: "Note", hidden: resolved.hidden, covered,
      coverageLabel: (isCovered) => (isCovered ? "Covered" : "Not covered"), showNotes: true,
      badges: (elementId) => {
        const element = elements.get(elementId);
        return element ? peekBadges(peekChoicesOf(element), formatCode.code, onPeek) : [];
      },
    }),
    [layout, effectiveTheme, symbolSvg, resolved.hidden, covered, elements, formatCode.code, onPeek],
  );
  const edges = useMemo(
    () => canvasEdges(resolved.edges, layout, resolved.hidden, effectiveTheme, diagram.line_shape),
    [resolved, layout, effectiveTheme, diagram.line_shape],
  );
  const drawn = useMemo(() => new Set(edges.map((e) => e.id)), [edges]);
  const leaders = useMemo(() => canvasLeaders(layout, resolved.edges, drawn, diagram.line_shape), [layout, resolved, drawn, diagram.line_shape]);

  if (nodes.length === 0) return <p className="text-muted" role="status">Nothing is drawn on this diagram yet.</p>;
  return (
    <PeekFrame>
      <GraphCanvas
        nodes={nodes} edges={edges} leaders={leaders} ariaLabel={`Preview of diagram ${diagram.name}`} height="100%"
        readOnly fitMaxZoom={1} showViewToggle={false} lineHops={diagram.line_hops}
      />
    </PeekFrame>
  );
}

/**
 * A block diagram, read-only.
 *
 * @param projectId The project the diagram belongs to.
 * @param diagramId The diagram to show; the caller keys this component by it so a different diagram starts from nothing.
 * @param onPeek Called when a block of this diagram with something inside is chosen to be previewed next.
 */
export function BlockDiagramPeek({ projectId, diagramId, onPeek }: { projectId: string; diagramId: string; onPeek: (target: PeekTarget) => void }) {
  const load = useCallback(() => {
    const api = projectDiagramApi(projectId);
    return Promise.all([api.view(diagramId), api.model(diagramId)]);
  }, [projectId, diagramId]);
  const loaded = useLoaded(load);
  if (!loaded.data) return <Pending failed={loaded.failed} />;
  const [view, model] = loaded.data;
  return <LoadedBlockPeek projectId={projectId} view={view} model={model} onPeek={onPeek} />;
}

function LoadedMachinePeek({ model }: { model: StateMachineModel }) {
  const labels = useStateLabel();
  const layout = useMemo(() => layoutFromModel(model), [model]);
  const nodes = useMemo(() => stateNodes(model, layout, { issues: [], codeOf: labels.code }), [model, layout, labels]);
  const edges = useMemo(() => stateEdges(model, layout), [model, layout]);
  const leaders = useMemo(() => stateLeaders(layout, model), [model, layout]);
  if (nodes.length === 0) return <p className="text-muted" role="status">Nothing is drawn on this diagram yet.</p>;
  return (
    <PeekFrame>
      <GraphCanvas
        nodes={nodes} edges={edges} leaders={leaders} ariaLabel={`Preview of state machine diagram ${model.diagram.name}`} height="100%"
        readOnly fitMaxZoom={1} showViewToggle={false} lineHops={model.diagram.line_hops}
      />
    </PeekFrame>
  );
}

/**
 * A state machine diagram, read-only.
 *
 * @param projectId The project the diagram belongs to.
 * @param machineId The diagram to show; the caller keys this component by it so a different diagram starts from nothing.
 */
export function StateMachinePeek({ projectId, machineId }: { projectId: string; machineId: string }) {
  const load = useCallback(() => projectStateMachineApi(projectId).model(machineId), [projectId, machineId]);
  const loaded = useLoaded(load);
  if (!loaded.data) return <Pending failed={loaded.failed} />;
  return <LoadedMachinePeek model={loaded.data} />;
}
