/**
 * Module: modules/workflow_capture/contentIds.stories
 *
 * Browser-made ids in an edited content: carried to the server's ids after a save, repaired where no record is behind
 * them, and never sent by a save (including a second try after one that stopped part way).
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn } from "storybook/test";

import { ApiError } from "../../api/client";
import type { WorkflowApi, WorkflowScope } from "./api";
import { renameIds, settleReferences } from "./contentIds";
import { addFlow, addLane, addStage, addStep } from "./contentModel";
import { hasUnstored, syncContent, type Created } from "./contentSync";
import { autoKey } from "./drawingPlaces";
import type { WorkflowContent } from "./types";
import { buildContent, buildLane, buildStep, fakeWorkflowApi } from "./workflowFixtures";

const meta: Meta = { title: "Modules/WorkflowCapture/ContentIds" };
export default meta;

const render = () => <p>Browser-made ids in an edited content.</p>;
const SCOPE: WorkflowScope = { kind: "project", projectId: "project-1" };
const EMPTY = buildContent({ lanes: [], steps: [], flows: [] });

/** A content with a lane, a stage, a step in both and a second step, all made in the browser. */
function madeHere() {
  const lane = addLane(EMPTY, { name: "Technician", kind: "lane" });
  const stage = addStage(lane.content, "Arrive");
  const first = addStep(stage.content, { name: "Sand the surface", step_type: "task", lane_id: lane.id, stage_id: stage.id });
  const second = addStep(first.content, { name: "Inspect", step_type: "task", after_step_id: first.id });
  const flow = addFlow(second.content, { source: first.id, target: second.id, kind: "sequence" });
  return { content: flow.content, lane: lane.id, stage: stage.id, first: first.id, second: second.id, flow: flow.id };
}

export const RenamesEveryReference: StoryObj = {
  render,
  play: async () => {
    const made = madeHere();
    const withPlace = { ...made.content, drawing_places: { [autoKey("end", made.first, null)]: { x: 1, y: 2 } } };
    const map = new Map([[made.lane, "lane-9"], [made.stage, "stage-9"], [made.first, "step-8"], [made.second, "step-9"], [made.flow, "flow-9"]]);
    const stored = renameIds(withPlace, map);
    await expect(stored.lanes.map((l) => l.id)).toEqual(["lane-9"]);
    await expect(stored.stages.map((s) => s.id)).toEqual(["stage-9"]);
    await expect(stored.steps.map((s) => [s.id, s.lane_id, s.stage_id])).toEqual([["step-8", "lane-9", "stage-9"], ["step-9", null, null]]);
    await expect(stored.steps[1].effective_lane_id).toBe("lane-9");
    await expect(stored.flows.map((f) => [f.id, f.source_step_id, f.target_step_id])).toEqual([["flow-9", "step-8", "step-9"]]);
    await expect(Object.keys(stored.drawing_places)).toEqual([autoKey("end", "step-8", null)]);
    await expect(hasUnstored(stored)).toBe(false);
    await expect(renameIds(withPlace, new Map())).toBe(withPlace);
  },
};

export const SettlesAReferenceToAnEarlierId: StoryObj = {
  render,
  play: async () => {
    const stored = buildContent({ lanes: [buildLane({ id: "lane-9", name: "Technician" })], steps: [], flows: [] });
    const stale = addStep(stored, { name: "Sand", step_type: "task", lane_id: "new:earlier" });
    const settled = settleReferences(stale.content, new Map([["new:earlier", "lane-9"]]));
    await expect(settled.steps[0].lane_id).toBe("lane-9");
    await expect(settled.steps[0].effective_lane_id).toBe("lane-9");
  },
};

export const EmptiesAReferenceWithNoRecord: StoryObj = {
  render,
  play: async () => {
    const made = madeHere();
    const withoutLane = { ...made.content, lanes: [] };
    const settled = settleReferences(withoutLane, new Map());
    await expect(settled.steps.map((s) => s.lane_id)).toEqual([null, null]);
    await expect(settled.steps[0].stage_id).toBe(made.stage);
    const lone = { ...made.content, steps: made.content.steps.filter((s) => s.id === made.first) };
    await expect(settleReferences(lone, new Map()).flows).toEqual([]);
    await expect(settleReferences(made.content, new Map())).toBe(made.content);
  },
};

/** A fake server that stores what it is sent, as the API does. */
function fakeServer(initial: WorkflowContent) {
  const state = { content: initial };
  let made = 0;
  const api: WorkflowApi = fakeWorkflowApi({
    addLane: fn(async (_s, _w, values) => {
      made += 1;
      const lane = buildLane({ id: `lane-${made}`, name: values.name, kind: values.kind, pool_id: values.pool_id ?? null, area_id: values.area_id ?? null, position: state.content.lanes.length });
      state.content = { ...state.content, lanes: [...state.content.lanes, lane] };
      return lane;
    }),
    addStage: fn(async (_s, _w, name) => {
      made += 1;
      const stage = { id: `stage-${made}`, name, position: state.content.stages.length };
      state.content = { ...state.content, stages: [...state.content.stages, stage] };
      return stage;
    }),
    addFlow: fn(async (_s, _w, values) => {
      made += 1;
      const flow = { id: `flow-${made}`, source_step_id: values.source_step_id, target_step_id: values.target_step_id, flow_kind: values.flow_kind, label: values.label ?? "" };
      state.content = { ...state.content, flows: [...state.content.flows, flow] };
      return flow;
    }),
    addStep: fn(async (_s, _w, values) => {
      made += 1;
      const step = buildStep({ ...values, id: `step-${made}`, unique_code: `STP-00${made}`, lane_id: values.lane_id ?? null, stage_id: values.stage_id ?? null, position: values.position ?? 0 });
      state.content = { ...state.content, steps: [...state.content.steps, step] };
      return step;
    }),
  });
  return { api, state, deps: { client: api, scope: SCOPE, workflowId: "workflow-1", load: async () => state.content } };
}

const sent = (api: WorkflowApi): string => JSON.stringify([
  (api.addLane as ReturnType<typeof fn>).mock.calls, (api.addStage as ReturnType<typeof fn>).mock.calls,
  (api.addStep as ReturnType<typeof fn>).mock.calls, (api.addFlow as ReturnType<typeof fn>).mock.calls,
  (api.updateStep as ReturnType<typeof fn>).mock.calls,
]);

export const SendsNoBrowserIdForAMissingLane: StoryObj = {
  render,
  play: async () => {
    const { api, deps } = fakeServer(EMPTY);
    const local = addStep(EMPTY, { name: "Sand", step_type: "task", lane_id: "new:gone", stage_id: "new:gone-too" }).content;
    await syncContent(deps, EMPTY, local, new Map());
    await expect(api.addStep).toHaveBeenCalledTimes(1);
    await expect(sent(api)).not.toContain("new:");
  },
};

export const NewRecordsAreSentWithTheServersIds: StoryObj = {
  render,
  play: async () => {
    const { api, deps } = fakeServer(EMPTY);
    const made = madeHere();
    await syncContent(deps, EMPTY, made.content, new Map());
    await expect(api.addLane).toHaveBeenCalledTimes(1);
    await expect(api.addStep).toHaveBeenCalledTimes(2);
    await expect(sent(api)).not.toContain("new:");
  },
};

export const ASecondTryDoesNotMakeTheLaneAgain: StoryObj = {
  render,
  play: async () => {
    const { api, deps } = fakeServer(EMPTY);
    const made = madeHere();
    const original = api.addStep as ReturnType<typeof fn>;
    const working = original.getMockImplementation() as NonNullable<ReturnType<typeof original.getMockImplementation>>;
    original.mockImplementationOnce(async () => { throw new ApiError(500, "Stopped."); });
    const created: Created = new Map();
    await expect(syncContent(deps, EMPTY, made.content, created)).rejects.toThrow();
    await expect(created.size).toBe(2);
    original.mockImplementation(working);
    await syncContent(deps, EMPTY, made.content, created);
    await expect(api.addLane).toHaveBeenCalledTimes(1);
    await expect(api.addStage).toHaveBeenCalledTimes(1);
    await expect(api.addStep).toHaveBeenCalledTimes(3);
    await expect(sent(api)).not.toContain("new:");
  },
};
