/**
 * Module: modules/workflow_capture/blueprintModel
 *
 * What the service blueprint editor edits: the lanes, stages, steps and connections of one diagram as plain values, and
 * every change a person can make to them.
 *
 * Responsibilities:
 * - Read a stored diagram into this shape, and write the shape as the body of a save.
 * - Add, change, move and remove lanes, stages, steps and connections.
 * - Move a step across the grid one cell at a time, for the arrow keys.
 *
 * Design decisions:
 * - Pure functions returning new values, so undo and redo keep whole values.
 * - The order of each list is the order stored. Lanes are held by area, from the top of the grid down.
 * - A step is on the grid when it has both a lane and a stage; steps of one cell are drawn in list order.
 * - Something not yet stored has an id starting `new:`; a save answers with its real id (`remapIds`).
 */
import { BLUEPRINT_AREA_LABEL, type BlueprintArea, type BlueprintSave, type Diagram, type FlowKind } from "./types";

export const BLUEPRINT_AREAS = Object.keys(BLUEPRINT_AREA_LABEL) as BlueprintArea[];
/** The connections a blueprint draws: a failure path belongs to a process drawing. */
export const BLUEPRINT_FLOW_KINDS: readonly FlowKind[] = ["sequence", "message", "association"];
export const MAX_LANES = 100;
export const MAX_STAGES = 100;
export const MAX_STEPS = 500;
export const MAX_FLOWS = 1000;

export interface BlueprintLane { id: string; name: string; area: BlueprintArea }
export interface BlueprintStage { id: string; name: string }
export interface BlueprintStep { id: string; name: string; description: string; laneId: string | null; stageId: string | null }
export interface BlueprintFlow { id: string; sourceId: string; targetId: string; kind: FlowKind; label: string }

export interface BlueprintModel {
  lanes: BlueprintLane[];
  stages: BlueprintStage[];
  steps: BlueprintStep[];
  flows: BlueprintFlow[];
}

export type Direction = "up" | "down" | "left" | "right";

/** A change that made something, with its id. */
export interface Added {
  model: BlueprintModel;
  id: string;
}

let made = 0;

/** An id for something not yet stored, unique within the browser's drafts. */
export function newRef(): string {
  made += 1;
  return `new:${Date.now().toString(36)}-${made}-${Math.random().toString(36).slice(2, 8)}`;
}

export const isNewRef = (id: string) => id.startsWith("new:");

export function modelOfDiagram(diagram: Diagram): BlueprintModel {
  return {
    lanes: byArea(diagram.lanes.map((lane) => ({ id: lane.id, name: lane.name, area: lane.area ?? "customer_actions" }))),
    stages: diagram.stages.map((stage) => ({ id: stage.id, name: stage.name })),
    steps: diagram.steps.map((step) => ({
      id: step.id, name: step.name, description: step.description, laneId: step.lane_id, stageId: step.stage_id,
    })),
    flows: diagram.flows.map((flow) => ({
      id: flow.id, sourceId: flow.source_step_id, targetId: flow.target_step_id, kind: flow.flow_kind, label: flow.label,
    })),
  };
}

export function saveBody(model: BlueprintModel, rowVersion: number, linkedSteps: "keep" | "delete" | null): BlueprintSave {
  return {
    row_version: rowVersion,
    linked_steps: linkedSteps,
    lanes: model.lanes.map((lane) => ({ ref: lane.id, name: lane.name, area: lane.area })),
    stages: model.stages.map((stage) => ({ ref: stage.id, name: stage.name })),
    steps: model.steps.map((step) => ({
      ref: step.id, name: step.name, description: step.description, lane_ref: step.laneId, stage_ref: step.stageId,
    })),
    flows: model.flows.map((flow) => ({
      ref: flow.id, source_ref: flow.sourceId, target_ref: flow.targetId, flow_kind: flow.kind, label: flow.label,
    })),
  };
}

/** Connections have no order of their own, so they are compared by id. */
export function blueprintSignature(model: BlueprintModel): string {
  return JSON.stringify([
    model.lanes.map((l) => [l.id, l.name, l.area]),
    model.stages.map((s) => [s.id, s.name]),
    model.steps.map((s) => [s.id, s.name, s.description, s.laneId, s.stageId]),
    model.flows.map((f) => [f.id, f.sourceId, f.targetId, f.kind, f.label]).sort((a, b) => a[0].localeCompare(b[0])),
  ]);
}

/** The model with each id in `ids` replaced by the one a save gave it. */
export function remapIds(model: BlueprintModel, ids: Record<string, string>): BlueprintModel {
  if (Object.keys(ids).length === 0) return model;
  const real = (id: string) => ids[id] ?? id;
  const maybe = (id: string | null) => (id === null ? null : real(id));
  return {
    lanes: model.lanes.map((lane) => ({ ...lane, id: real(lane.id) })),
    stages: model.stages.map((stage) => ({ ...stage, id: real(stage.id) })),
    steps: model.steps.map((step) => ({ ...step, id: real(step.id), laneId: maybe(step.laneId), stageId: maybe(step.stageId) })),
    flows: model.flows.map((flow) => ({ ...flow, id: real(flow.id), sourceId: real(flow.sourceId), targetId: real(flow.targetId) })),
  };
}

function byArea(lanes: BlueprintLane[]): BlueprintLane[] {
  return [...lanes].sort((a, b) => BLUEPRINT_AREAS.indexOf(a.area) - BLUEPRINT_AREAS.indexOf(b.area));
}

const changed = <T extends { id: string }>(items: T[], id: string, change: NoInfer<Partial<T>>): T[] =>
  items.map((item) => (item.id === id ? { ...item, ...change } : item));

/** Swaps an item with its neighbour, if it has one in that direction among those `alike` accepts. */
function swapped<T extends { id: string }>(items: T[], id: string, by: -1 | 1, alike: (a: T, b: T) => boolean = () => true): T[] {
  const at = items.findIndex((item) => item.id === id);
  if (at < 0) return items;
  for (let other = at + by; other >= 0 && other < items.length; other += by) {
    if (!alike(items[at], items[other])) continue;
    const out = [...items];
    [out[at], out[other]] = [out[other], out[at]];
    return out;
  }
  return items;
}

/** A name not yet used, such as "Lane 3". */
function nextName(prefix: string, used: readonly string[]): string {
  let number = used.length + 1;
  while (used.includes(`${prefix} ${number}`)) number += 1;
  return `${prefix} ${number}`;
}

export function addLane(model: BlueprintModel, area: BlueprintArea): Added {
  const id = newRef();
  const name = nextName("Lane", model.lanes.map((lane) => lane.name));
  return { id, model: { ...model, lanes: byArea([...model.lanes, { id, name, area }]) } };
}

export function updateLane(model: BlueprintModel, id: string, change: Partial<Omit<BlueprintLane, "id">>): BlueprintModel {
  return { ...model, lanes: byArea(changed(model.lanes, id, change)) };
}

/** Moves a lane among the lanes of its area. */
export function moveLane(model: BlueprintModel, id: string, by: -1 | 1): BlueprintModel {
  return { ...model, lanes: swapped(model.lanes, id, by, (a, b) => a.area === b.area) };
}

/** Removes a lane; its steps leave the grid and stay in the diagram. */
export function removeLane(model: BlueprintModel, id: string): BlueprintModel {
  return {
    ...model,
    lanes: model.lanes.filter((lane) => lane.id !== id),
    steps: model.steps.map((step) => (step.laneId === id ? { ...step, laneId: null } : step)),
  };
}

export function addStage(model: BlueprintModel): Added {
  const id = newRef();
  const name = nextName("Stage", model.stages.map((stage) => stage.name));
  return { id, model: { ...model, stages: [...model.stages, { id, name }] } };
}

export function renameStage(model: BlueprintModel, id: string, name: string): BlueprintModel {
  return { ...model, stages: changed(model.stages, id, { name }) };
}

export function moveStage(model: BlueprintModel, id: string, by: -1 | 1): BlueprintModel {
  return { ...model, stages: swapped(model.stages, id, by) };
}

export function removeStage(model: BlueprintModel, id: string): BlueprintModel {
  return {
    ...model,
    stages: model.stages.filter((stage) => stage.id !== id),
    steps: model.steps.map((step) => (step.stageId === id ? { ...step, stageId: null } : step)),
  };
}

export const onGrid = (model: BlueprintModel, step: BlueprintStep) =>
  model.lanes.some((lane) => lane.id === step.laneId) && model.stages.some((stage) => stage.id === step.stageId);

export function addStep(model: BlueprintModel, laneId: string | null, stageId: string | null): Added {
  const id = newRef();
  const name = nextName("Step", model.steps.map((step) => step.name));
  return { id, model: { ...model, steps: [...model.steps, { id, name, description: "", laneId, stageId }] } };
}

export function updateStep(
  model: BlueprintModel, id: string, change: Partial<Pick<BlueprintStep, "name" | "description">>,
): BlueprintModel {
  return { ...model, steps: changed(model.steps, id, change) };
}

export function placeStep(model: BlueprintModel, id: string, laneId: string | null, stageId: string | null): BlueprintModel {
  return { ...model, steps: changed(model.steps, id, { laneId, stageId }) };
}

export function removeStep(model: BlueprintModel, id: string): BlueprintModel {
  return {
    ...model,
    steps: model.steps.filter((step) => step.id !== id),
    flows: model.flows.filter((flow) => flow.sourceId !== id && flow.targetId !== id),
  };
}

/**
 * Moves a step one place. Up and down first reorder it among the steps of its cell, then move it to the next lane; left
 * and right move it to the next stage. A step not on the grid, or at the grid's edge, stays.
 */
export function moveStep(model: BlueprintModel, id: string, direction: Direction): BlueprintModel {
  const step = model.steps.find((item) => item.id === id);
  if (!step || !onGrid(model, step)) return model;
  if (direction === "left" || direction === "right") {
    const stage = model.stages[model.stages.findIndex((s) => s.id === step.stageId) + (direction === "left" ? -1 : 1)];
    return stage ? placeStep(model, id, step.laneId, stage.id) : model;
  }
  const by = direction === "up" ? -1 : 1;
  const reordered = swapped(model.steps, id, by, (a, b) => a.laneId === b.laneId && a.stageId === b.stageId);
  if (reordered !== model.steps) return { ...model, steps: reordered };
  const lane = model.lanes[model.lanes.findIndex((l) => l.id === step.laneId) + by];
  return lane ? placeStep(model, id, lane.id, step.stageId) : model;
}

/** @returns Why a connection cannot be drawn, or `null`. */
export function connectProblem(model: BlueprintModel, sourceId: string, targetId: string): string | null {
  if (model.flows.length >= MAX_FLOWS) return `A diagram holds at most ${MAX_FLOWS} connections.`;
  if (sourceId === targetId) return "A step cannot be connected to itself.";
  if (model.flows.some((f) => f.sourceId === sourceId && f.targetId === targetId)) return "The steps are already connected.";
  return null;
}

export function addFlow(model: BlueprintModel, sourceId: string, targetId: string): Added {
  const id = newRef();
  return { id, model: { ...model, flows: [...model.flows, { id, sourceId, targetId, kind: "sequence", label: "" }] } };
}

export function updateFlow(
  model: BlueprintModel, id: string, change: Partial<Pick<BlueprintFlow, "kind" | "label">>,
): BlueprintModel {
  return { ...model, flows: changed(model.flows, id, change) };
}

export function removeFlow(model: BlueprintModel, id: string): BlueprintModel {
  return { ...model, flows: model.flows.filter((flow) => flow.id !== id) };
}
