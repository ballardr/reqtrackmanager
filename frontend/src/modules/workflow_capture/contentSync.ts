/**
 * Module: modules/workflow_capture/contentSync
 *
 * Stores what a person changed in the BPMN and Blueprint views: the difference between the content the server holds and
 * the content being edited, as the requests the API has.
 *
 * Responsibilities: `syncContent`, which makes the server's content equal the edited one and says what it could not.
 *
 * Design decisions:
 * - Writes go in an order that keeps every request valid: connections that are gone, then steps that are gone (deepest
 *   first, their remaining children lifted to be placed later), then areas, pools and lanes, stages, the steps in outline
 *   order (a new step created at its place, an existing one updated and moved), the new connections, and last the areas,
 *   lanes and stages that are gone.
 * - A step is placed with the same arithmetic as the server (`moveStep` renumbers its siblings densely), so a pass
 *   knows where each step is without asking. A second pass reads the content again and confirms nothing is left to write;
 *   a pass that still finds differences runs once more, so a rule the browser and server read differently cannot lose a
 *   change silently. A record the person did not edit takes the values another session stored since the page loaded, so
 *   the confirming pass never writes the person's stale copy over that session's change.
 * - A deletion the server refuses because a step has links or comments is collected; with no choice made the sync
 *   reports all such steps in one refusal, `keep` leaves them in place and `delete` removes them with their links.
 * - The places of the automatic start and end events and of the error boundary events are written once the steps they name
 *   exist, under the ids the server gave to the steps that were new.
 * - A removal of something already gone is not an error, and a record created in an earlier attempt is not created again
 *   (`created` maps the browser's id to the server's, and an attempt that follows one starts from what the server now
 *   holds), so a failed save can be tried again.
 * - A reference to a browser-only id with no record behind it is emptied before anything is sent (`settleReferences`).
 *
 * Dependencies: the module's API, `contentModel`.
 */
import { ApiError } from "../../api/client";
import type { WorkflowApi, WorkflowScope } from "./api";
import { actorChange, actorChoiceOf } from "./actorChoice";
import { isNew } from "./contentModel";
import { settleReferences } from "./contentIds";
import { samePlaces, storedPlaces } from "./drawingPlaces";
import { stepsInUse } from "./stepsInUse";
import type { Area, Flow, Lane, Stage, Step, WorkflowContent } from "./types";

export interface SyncDeps {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  /** Reads the draft content the server now holds. */
  load: () => Promise<WorkflowContent>;
}

/** What the server has been given in this editing session: the browser's ids and the server's they stand for. */
export type Created = Map<string, string>;

const gone = (error: unknown): boolean => error instanceof ApiError && error.status === 404;
const sorted = <T extends { position: number }>(items: readonly T[]): T[] => [...items].sort((a, b) => a.position - b.position);

/** Runs one pass and returns how many requests it made. */
async function pass(
  deps: SyncDeps, baseline: WorkflowContent, local: WorkflowContent, created: Created, choice: "keep" | "delete" | undefined,
): Promise<number> {
  const { client, scope, workflowId } = deps;
  let writes = 0;
  const real = (id: string | null): string | null => (id === null ? null : created.get(id) ?? id);
  const stored = <T extends { id: string }>(items: readonly T[]) => new Map(items.map((i) => [i.id, i]));
  const send = async <T,>(request: () => Promise<T>): Promise<T> => {
    const result = await request();
    writes += 1;
    return result;
  };

  // Connections that are gone.
  const wanted = new Set(local.flows.map((f) => real(f.id)));
  for (const flow of baseline.flows.filter((f) => !wanted.has(f.id))) {
    await send(() => client.removeFlow(scope, workflowId, flow.id)).catch((e) => { if (!gone(e)) throw e; });
  }

  // Steps that are gone, deepest first; the children that stay are lifted and placed below.
  const present = new Set(local.steps.map((s) => real(s.id)));
  const depth = (step: Step): number => {
    const byId = stored(baseline.steps);
    let found = 0;
    for (let at = step.parent_step_id; at; at = byId.get(at)?.parent_step_id ?? null) found += 1;
    return found;
  };
  const removed = baseline.steps.filter((s) => !present.has(s.id)).sort((a, b) => depth(b) - depth(a));
  const inUse: string[] = [];
  for (const step of removed) {
    try {
      await send(() => client.removeStep(scope, step.id, { deleteLinks: choice === "delete", children: "move_up" }));
    } catch (error) {
      const codes = stepsInUse(error);
      if (codes && choice !== "delete") inUse.push(...codes);
      else if (!gone(error)) throw error;
    }
  }
  if (inUse.length > 0 && choice === undefined) {
    throw new ApiError(409, "Some steps have links or comments.", { code: "steps_in_use", steps: [...new Set(inUse)] });
  }
  const kept = new Set(inUse);
  const stillThere = (id: string) => kept.has(baseline.steps.find((s) => s.id === id)?.unique_code ?? "");

  // Areas, pools and lanes, stages.
  const baseAreas = stored<Area>(baseline.areas);
  for (const area of sorted(local.areas)) {
    const values = { name: area.name, line_above: area.line_above, line_label: area.line_label };
    const had = baseAreas.get(real(area.id) as string);
    if (!had) {
      const made = await send(() => client.addArea(scope, workflowId, values));
      created.set(area.id, made.id);
    } else if (had.name !== area.name || had.line_above !== area.line_above || had.line_label !== area.line_label || had.position !== area.position) {
      await send(() => client.updateArea(scope, workflowId, had.id, { ...values, position: area.position }));
    }
  }
  const baseLanes = stored<Lane>(baseline.lanes);
  const laneOrder = [...local.lanes].sort((a, b) => Number(a.kind === "lane") - Number(b.kind === "lane") || a.position - b.position);
  for (const lane of laneOrder) {
    const had = baseLanes.get(real(lane.id) as string);
    const values = {
      name: lane.name, kind: lane.kind, pool_id: real(lane.pool_id), area_id: real(lane.area_id),
    };
    let laneId = had?.id ?? "";
    if (!had) {
      const made = await send(() => client.addLane(scope, workflowId, values));
      created.set(lane.id, made.id);
      laneId = made.id;
    } else if (had.name !== lane.name || had.pool_id !== values.pool_id || had.area_id !== values.area_id || had.position !== lane.position) {
      await send(() => client.updateLane(scope, workflowId, had.id, { name: lane.name, pool_id: values.pool_id, area_id: values.area_id, position: lane.position }));
    }
    const actor = actorChange(actorChoiceOf(had?.actor), actorChoiceOf(lane.actor));
    if (actor !== undefined) await send(() => client.setLaneActor(scope, workflowId, laneId, actor));
  }
  const baseStages = stored<Stage>(baseline.stages);
  for (const stage of sorted(local.stages)) {
    const had = baseStages.get(real(stage.id) as string);
    if (!had) {
      const made = await send(() => client.addStage(scope, workflowId, stage.name));
      created.set(stage.id, made.id);
    } else if (had.name !== stage.name || had.position !== stage.position) {
      await send(() => client.updateStage(scope, workflowId, had.id, { name: stage.name, position: stage.position }));
    }
  }

  // Steps, in outline order, tracking where each sits on the server.
  const baseSteps = stored<Step>(baseline.steps.filter((s) => present.has(s.id) || stillThere(s.id)));
  const order = new Map<string | null, string[]>();
  for (const step of sorted(baseline.steps.filter((s) => baseSteps.has(s.id)))) {
    // A kept child of a removed parent was lifted one level.
    let parent = step.parent_step_id;
    while (parent !== null && !baseSteps.has(parent)) parent = baseline.steps.find((s) => s.id === parent)?.parent_step_id ?? null;
    order.set(parent, [...(order.get(parent) ?? []), step.id]);
  }
  const places = new Map<string, string | null>();
  for (const [parent, ids] of order) for (const id of ids) places.set(id, parent);

  const children = new Map<string | null, Step[]>();
  for (const step of local.steps) children.set(step.parent_step_id, [...(children.get(step.parent_step_id) ?? []), step]);
  const queue: (string | null)[] = [null];
  while (queue.length > 0) {
    const parent = queue.shift() as string | null;
    const serverParent = real(parent);
    for (const [index, step] of sorted(children.get(parent) ?? []).entries()) {
      const id = real(step.id) as string;
      const values = {
        name: step.name, description: step.description, step_type: step.step_type, flow_role: step.flow_role,
        trigger: step.trigger, trigger_detail: step.trigger_detail, lane_id: real(step.lane_id), stage_id: real(step.stage_id), called_workflow_id: step.call?.workflow_id ?? null,
      };
      const list = order.get(serverParent) ?? [];
      if (!baseSteps.has(id)) {
        const made = await send(() => client.addStep(scope, workflowId, { ...values, parent_step_id: serverParent, position: index }));
        created.set(step.id, made.id);
        order.set(serverParent, [...list.slice(0, index), made.id, ...list.slice(index)]);
        places.set(made.id, serverParent);
        if (step.bpmn_x !== null && step.bpmn_y !== null) {
          await send(() => client.updateStep(scope, made.id, made.row_version, { bpmn_x: step.bpmn_x, bpmn_y: step.bpmn_y }));
        }
      } else {
        const had = baseSteps.get(id) as Step;
        if (
          had.name !== step.name || had.description !== step.description || had.step_type !== step.step_type
          || had.flow_role !== step.flow_role || had.trigger !== step.trigger || had.trigger_detail !== step.trigger_detail || had.lane_id !== values.lane_id || had.stage_id !== values.stage_id
          || (had.call?.workflow_id ?? null) !== values.called_workflow_id || had.bpmn_x !== step.bpmn_x || had.bpmn_y !== step.bpmn_y
        ) {
          await send(() => client.updateStep(scope, id, had.row_version, { ...values, bpmn_x: step.bpmn_x, bpmn_y: step.bpmn_y }));
        }
        const from = places.get(id) ?? null;
        if (from !== serverParent || list[index] !== id) {
          await send(() => client.moveStep(scope, id, { parent_step_id: serverParent, position: index }));
          const without = (order.get(from) ?? []).filter((i) => i !== id);
          order.set(from, without);
          const target = order.get(serverParent) ?? [];
          order.set(serverParent, [...target.slice(0, index), id, ...target.slice(index)]);
          places.set(id, serverParent);
        }
      }
      queue.push(step.id);
    }
  }

  // Connections that are new or changed.
  const baseFlows = stored<Flow>(baseline.flows);
  for (const flow of local.flows) {
    const values = { source_step_id: real(flow.source_step_id) as string, target_step_id: real(flow.target_step_id) as string, flow_kind: flow.flow_kind, label: flow.label };
    const had = baseFlows.get(real(flow.id) as string);
    if (!had) {
      const made = await send(() => client.addFlow(scope, workflowId, values));
      created.set(flow.id, made.id);
    } else if (
      had.source_step_id !== values.source_step_id || had.target_step_id !== values.target_step_id
      || had.flow_kind !== flow.flow_kind || had.label !== flow.label
    ) {
      await send(() => client.updateFlow(scope, workflowId, had.id, values));
    }
  }

  // Where the automatic and boundary events are drawn, named by the ids the server now has.
  const wantedPlaces = storedPlaces(local, created);
  if (!samePlaces(wantedPlaces, storedPlaces(baseline, new Map()))) {
    await send(() => client.setPlaces(scope, workflowId, wantedPlaces));
  }

  // Areas, lanes and stages that are gone.
  const wantedLanes = new Set(local.lanes.map((l) => real(l.id)));
  for (const lane of [...baseline.lanes].filter((l) => !wantedLanes.has(l.id)).sort((a, b) => Number(b.kind === "lane") - Number(a.kind === "lane"))) {
    await send(() => client.removeLane(scope, workflowId, lane.id)).catch((e) => { if (!gone(e)) throw e; });
  }
  const wantedAreas = new Set(local.areas.map((a) => real(a.id)));
  for (const area of baseline.areas.filter((a) => !wantedAreas.has(a.id))) {
    await send(() => client.removeArea(scope, workflowId, area.id)).catch((e) => { if (!gone(e)) throw e; });
  }
  const wantedStages = new Set(local.stages.map((s) => real(s.id)));
  for (const stage of baseline.stages.filter((s) => !wantedStages.has(s.id))) {
    await send(() => client.removeStage(scope, workflowId, stage.id)).catch((e) => { if (!gone(e)) throw e; });
  }
  return writes;
}

/**
 * Makes the server's content equal `local`.
 *
 * @param baseline The content the server held when editing began (or last saved).
 * @param local The content being edited.
 * @param created The ids the server has already given to records made in this editing session; kept by the caller across
 *   attempts so a record is not created twice.
 * @param choice What to do with steps that have links or comments and are no longer in `local`; omit to be told.
 * @throws ApiError 409 `steps_in_use` naming the steps, when `choice` is omitted; any other refusal of the server.
 */
export async function syncContent(
  deps: SyncDeps, baseline: WorkflowContent, local: WorkflowContent, created: Created, choice?: "keep" | "delete",
): Promise<void> {
  // A record made in an earlier attempt is already stored, so the first pass compares with what the server holds now.
  let current = created.size > 0 ? await deps.load() : baseline;
  // Nothing refers to a browser-only id that has no record behind it, so no such id can be sent.
  const edited = settleReferences(local, new Map());
  let wanted = created.size > 0 ? adoptOthersEdits(baseline, current, edited) : edited;
  for (let attempt = 0; attempt < 4; attempt += 1) {
    if ((await pass(deps, current, wanted, created, choice)) === 0) return;
    current = await deps.load();
    wanted = adoptOthersEdits(baseline, current, edited);
  }
  throw new Error("The changes could not be stored consistently. Reload the workflow and make them again.");
}

/** `edited` with, for each record the person left as it was loaded, the values another session has stored since. */
function adoptOthersEdits(loaded: WorkflowContent, stored: WorkflowContent, edited: WorkflowContent): WorkflowContent {
  const byId = <T extends { id: string }>(items: readonly T[]) => new Map(items.map((i) => [i.id, i]));
  const adopt = <T extends { id: string }>(edits: readonly T[], was: readonly T[], now: readonly T[], keys: readonly (keyof T)[]): T[] => {
    const before = byId(was);
    const after = byId(now);
    return edits.map((edit) => {
      const had = before.get(edit.id);
      const has = after.get(edit.id);
      if (!had || !has || keys.some((k) => JSON.stringify(had[k]) !== JSON.stringify(edit[k]))) return edit;
      return { ...edit, ...Object.fromEntries(keys.map((k) => [k, has[k]])) };
    });
  };
  return {
    ...edited,
    steps: adopt(edited.steps, loaded.steps, stored.steps, ["name", "description", "step_type", "flow_role", "trigger", "trigger_detail", "lane_id", "stage_id", "call", "bpmn_x", "bpmn_y"]),
    areas: adopt(edited.areas, loaded.areas, stored.areas, ["name", "line_above", "line_label"]),
    lanes: adopt(edited.lanes, loaded.lanes, stored.lanes, ["name", "pool_id", "area_id"]),
    stages: adopt(edited.stages, loaded.stages, stored.stages, ["name"]),
    flows: adopt(edited.flows, loaded.flows, stored.flows, ["source_step_id", "target_step_id", "flow_kind", "label"]),
  };
}

/** Whether any record of `content` is not stored yet. */
export const hasUnstored = (content: WorkflowContent): boolean =>
  content.steps.some((s) => isNew(s.id)) || content.lanes.some((l) => isNew(l.id)) || content.flows.some((f) => isNew(f.id));
