/**
 * Module: modules/workflow_capture/bpmnConvert
 *
 * The BPMN drawing of a written diagram: its steps as elements, its lanes as lanes and its connections drawn.
 *
 * Responsibilities: `drawingFromOutline`.
 *
 * Design decisions:
 * - A lane of the outline belongs to the pool listed before it; lanes before any pool go into a pool named after the
 *   diagram.
 * - On a drawing with pools every element is in one, so a step in no lane, or directly in a pool that has lanes, is drawn
 *   in the first lane there.
 * - A failure connection is drawn as an error boundary event on its activity.
 * - A connection the notation cannot draw is reported, never altered into another kind: the person decides whether to
 *   change the outline first.
 * - Steps are laid out in outline order where no connection says what follows what.
 *
 * Dependencies: `bpmnArrange`, `bpmnModel`.
 */
import { arrange } from "./bpmnArrange";
import {
  BPMN_SIZES, addFailurePath, labelEdge, linkProblem, newElementId, samePool, type BpmnContainer, type BpmnEdge,
  type BpmnModel, type BpmnNode, type BpmnStepType,
} from "./bpmnModel";
import { LANE_HEIGHT, POOL_SIZE, orderContainers } from "./bpmnPools";
import type { Diagram } from "./types";

export interface OutlineDrawing {
  model: BpmnModel;
  /** `{element id: step id}` */
  placed: Record<string, string>;
  /** `{element id: lane id}` */
  placedLanes: Record<string, string>;
  /** The connections the drawing cannot hold, each with why. */
  left: { id: string; title: string; problem: string }[];
  /** Whether any step is drawn in a lane or pool other than the one the outline gives it. */
  moved: boolean;
}

const single = (text: string) => text.split(/\s+/).filter(Boolean).join(" ");

const EDGE_PREFIX = { sequence: "Flow", message: "MessageFlow", association: "Association" } as const;

function containersFor(diagram: Diagram): { containers: BpmnContainer[]; placedLanes: Record<string, string>; ofRow: Map<string, string> } {
  const containers: BpmnContainer[] = [];
  const placedLanes: Record<string, string> = {};
  const ofRow = new Map<string, string>();
  const box = { x: 0, y: 0, width: POOL_SIZE.width, height: LANE_HEIGHT, horizontal: true };
  let pool: string | null = null;
  const addPool = (name: string) => {
    const id = newElementId("Participant");
    containers.push({ ...box, id, kind: "pool", name, parent: null, pool: id });
    pool = id;
    return id;
  };
  for (const row of [...diagram.lanes].sort((a, b) => a.position - b.position)) {
    let id: string;
    if (row.kind === "pool") {
      id = addPool(single(row.name));
    } else {
      const holder = pool ?? addPool(single(diagram.name));
      id = newElementId("Lane");
      containers.push({ ...box, id, kind: "lane", name: single(row.name), parent: holder, pool: holder });
    }
    placedLanes[id] = row.id;
    ofRow.set(row.id, id);
  }
  return { containers: orderContainers(containers), placedLanes, ofRow };
}

/** @returns The drawing of a written diagram, with what pairs it to the diagram's steps and lanes. */
export function drawingFromOutline(diagram: Diagram): OutlineDrawing {
  const { containers, placedLanes, ofRow } = containersFor(diagram);
  const firstLaneOf = (id: string) => containers.find((c) => c.parent === id)?.id ?? id;
  const first = containers.find((c) => c.kind === "pool");

  const placed: Record<string, string> = {};
  const ofStep = new Map<string, string>();
  let moved = false;
  const nodes: BpmnNode[] = [...diagram.steps].sort((a, b) => a.position - b.position).map((step) => {
    const type: BpmnStepType = step.step_type === "blueprint_step" ? "task" : step.step_type;
    const id = newElementId("Element");
    placed[id] = step.id;
    ofStep.set(step.id, id);
    const given = step.lane_id ? ofRow.get(step.lane_id) ?? null : null;
    const container = given ? firstLaneOf(given) : first ? firstLaneOf(first.id) : null;
    if (container !== given) moved = true;
    return { id, type, name: single(step.name), x: 0, y: 0, ...BPMN_SIZES[type], container };
  });

  let model: BpmnModel = { nodes, edges: [], containers, others: [], placed: {} };
  const left: OutlineDrawing["left"] = [];
  const names = new Map(diagram.steps.map((s) => [s.id, s.name]));
  for (const flow of diagram.flows) {
    const source = nodes.find((n) => n.id === ofStep.get(flow.source_step_id));
    const target = nodes.find((n) => n.id === ofStep.get(flow.target_step_id));
    if (!source || !target) continue;
    const label = single(flow.label);
    const leave = (problem: string) => left.push({
      id: flow.id, title: `${names.get(flow.source_step_id)} → ${names.get(flow.target_step_id)}`, problem,
    });
    if (flow.flow_kind === "failure") {
      const added = addFailurePath(model, source.id, target.id);
      if (added.id) model = labelEdge(added.model, added.id, label);
      else leave(added.problem ?? "");
      continue;
    }
    const problem = linkProblem(flow.flow_kind, source.type, target.type, label, samePool(model, source.id, target.id));
    if (problem) {
      leave(problem);
      continue;
    }
    model.edges.push({
      id: newElementId(EDGE_PREFIX[flow.flow_kind]), kind: flow.flow_kind, source: source.id, target: target.id, label,
      points: [],
    });
  }

  // A step nothing leads to follows the one before it in the outline, for the layout only.
  const reached = new Set(model.edges.map((e) => e.target));
  const order: BpmnEdge[] = nodes.flatMap((node, at) => (at > 0 && !reached.has(node.id)
    ? [{ id: `order-${node.id}`, kind: "sequence" as const, source: nodes[at - 1].id, target: node.id, label: "", points: [] }]
    : []));
  const arranged = arrange({ ...model, edges: [...model.edges, ...order] });
  const wanted = new Set(model.edges.map((e) => e.id));
  return {
    model: { ...arranged, edges: arranged.edges.filter((e) => wanted.has(e.id)) },
    placed, placedLanes, left, moved: moved && containers.length > 0,
  };
}
