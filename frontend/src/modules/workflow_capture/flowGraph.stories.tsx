/**
 * Module: modules/workflow_capture/flowGraph.stories
 *
 * The lane rules of the outline's branch graph, as a table of cases: a sequence, a branch and merge, a loop, parallel
 * branches, a failure beside the sequence, a folded parent and the lane cap.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { flowEdges, layoutFlowGraph, MAX_FLOW_LANES, visibleAnchors, type FlowEdge } from "./flowGraph";
import type { FlowKind } from "./types";

const meta: Meta = { title: "Modules/WorkflowCapture/FlowGraph" };
export default meta;

type Story = StoryObj;
const note = <p>Lane rules from a table of rows and connections.</p>;

const edge = (key: string, sourceId: string, targetId: string, kind: FlowKind = "sequence"): FlowEdge => ({ key, sourceId, targetId, kind, flow: null });
const same = (ids: string[]) => new Map(ids.map((id) => [id, id]));

/** `[lane, from, to]` of every connection, in the graph's order. */
const lanes = (graph: ReturnType<typeof layoutFlowGraph>) => graph.edges.map((e) => [e.lane, e.from, e.to]);

export const ASequenceIsOneStraightLane: Story = {
  render: () => note,
  play: async () => {
    const ids = ["a", "b", "c"];
    const graph = layoutFlowGraph(ids, [edge("1", "a", "b"), edge("2", "b", "c")], same(ids));
    await expect(lanes(graph)).toEqual([[0, 0, 1], [0, 1, 2]]);
    await expect(graph.laneCount).toBe(1);
    await expect(graph.rows.get("a")?.up).toBeNull();
    await expect(graph.rows.get("a")?.down?.key).toBe("1");
    await expect(graph.rows.get("b")?.up?.key).toBe("1");
    await expect(graph.rows.get("b")?.down?.key).toBe("2");
    await expect(graph.rows.get("c")?.down).toBeNull();
  },
};

export const AStepWithNoConnectionIsADotWithNoLine: Story = {
  render: () => note,
  play: async () => {
    const ids = ["a", "b", "c"];
    const graph = layoutFlowGraph(ids, [edge("1", "a", "b")], same(ids));
    await expect(graph.rows.get("c")).toEqual({ up: null, down: null, branches: [], hidden: 0 });
  },
};

export const ABranchLeavesTheSequenceAndRejoinsItsTarget: Story = {
  render: () => note,
  play: async () => {
    const ids = ["a", "b", "c"];
    const graph = layoutFlowGraph(ids, [edge("1", "a", "b"), edge("2", "b", "c"), edge("3", "a", "c")], same(ids));
    await expect(lanes(graph)).toEqual([[0, 0, 1], [1, 0, 2], [0, 1, 2]]);
    await expect(graph.laneCount).toBe(2);
    await expect(graph.rows.get("a")?.branches.map((p) => [p.lane, p.part, p.arrow])).toEqual([[1, "start", false]]);
    await expect(graph.rows.get("b")?.branches.map((p) => [p.lane, p.part, p.arrow])).toEqual([[1, "through", false]]);
    await expect(graph.rows.get("c")?.branches.map((p) => [p.lane, p.part, p.arrow])).toEqual([[1, "end", true]]);
  },
};

export const ABranchAndMergeUseOneLaneEach: Story = {
  render: () => note,
  play: async () => {
    // A gateway g sends work down b and past it to c; b and c then both reach m.
    const ids = ["g", "b", "c", "m"];
    const graph = layoutFlowGraph(ids, [edge("1", "g", "b"), edge("2", "g", "c"), edge("3", "b", "m"), edge("4", "c", "m")], same(ids));
    await expect(Object.fromEntries(graph.edges.map((e) => [e.key, e.lane]))).toEqual({ 1: 0, 2: 1, 3: 2, 4: 0 });
  },
};

export const ALoopReturnsByALaneOutsideTheBranchesItSpans: Story = {
  render: () => note,
  play: async () => {
    const ids = ["a", "b", "c"];
    const graph = layoutFlowGraph(ids, [edge("1", "a", "b"), edge("2", "b", "c"), edge("3", "c", "a")], same(ids));
    const loop = graph.edges.find((e) => e.key === "3");
    await expect(loop).toMatchObject({ lane: 1, loop: true, from: 2, to: 0 });
    // The arrowhead is where the loop arrives: its first row.
    await expect(graph.rows.get("a")?.branches.map((p) => [p.part, p.arrow])).toEqual([["start", true]]);
    await expect(graph.rows.get("c")?.branches.map((p) => [p.part, p.arrow])).toEqual([["end", false]]);

    // Beside a forward branch over the same rows, the loop is the outer lane.
    const both = layoutFlowGraph(ids, [edge("1", "a", "b"), edge("2", "b", "c"), edge("3", "a", "c"), edge("4", "c", "a")], same(ids));
    await expect(both.edges.find((e) => e.key === "3")?.lane).toBe(1);
    await expect(both.edges.find((e) => e.key === "4")?.lane).toBe(2);
  },
};

export const ParallelBranchesFromOneStepTakeTheirOwnLanes: Story = {
  render: () => note,
  play: async () => {
    const ids = ["a", "b", "c", "d", "e"];
    const graph = layoutFlowGraph(ids, [edge("1", "a", "c"), edge("2", "a", "d"), edge("3", "a", "e")], same(ids));
    await expect(lanes(graph)).toEqual([[1, 0, 2], [2, 0, 3], [3, 0, 4]]);
    await expect(graph.laneCount).toBe(4);
  },
};

export const BranchesOverDifferentRowsShareALane: Story = {
  render: () => note,
  play: async () => {
    const ids = ["a", "b", "c", "d", "e", "f"];
    const graph = layoutFlowGraph(ids, [edge("1", "a", "c"), edge("2", "d", "f")], same(ids));
    await expect(lanes(graph)).toEqual([[1, 0, 2], [1, 3, 5]]);
    // A branch ending on a row where another starts is not the same lane: the two would read as one line.
    const touching = layoutFlowGraph(["a", "b", "c", "d"], [edge("1", "a", "c"), edge("2", "c", "d"), edge("3", "c", "d", "failure")], same(["a", "b", "c", "d"]));
    await expect(touching.edges.filter((e) => e.lane > 0).map((e) => [e.key, e.lane])).toEqual([["1", 2], ["3", 1]]);
  },
};

export const AFailureBesideTheSequenceRunsInALaneOfItsOwn: Story = {
  render: () => note,
  play: async () => {
    const ids = ["a", "b"];
    const graph = layoutFlowGraph(ids, [edge("1", "a", "b", "failure"), edge("2", "a", "b")], same(ids));
    await expect(Object.fromEntries(graph.edges.map((e) => [e.key, [e.lane, e.kind]]))).toEqual({ 1: [1, "failure"], 2: [0, "sequence"] });
    // With no sequence between them, the strongest kind present takes the main line.
    const alone = layoutFlowGraph(ids, [edge("1", "a", "b", "failure")], same(ids));
    await expect(alone.edges[0].lane).toBe(0);
    await expect(layoutFlowGraph(ids, [edge("1", "a", "b", "failure"), edge("2", "a", "b", "message")], same(ids)).edges.find((e) => e.key === "2")?.lane).toBe(0);
  },
};

export const AnAssociationHasNoArrow: Story = {
  render: () => note,
  play: async () => {
    const ids = ["a", "b", "c"];
    const graph = layoutFlowGraph(ids, [edge("1", "a", "c", "association")], same(ids));
    await expect(graph.rows.get("c")?.branches.map((p) => p.arrow)).toEqual([false]);
  },
};

export const AFoldedParentDrawsTheConnectionsOfItsHiddenSteps: Story = {
  render: () => note,
  play: async () => {
    const steps = [
      { id: "p", parent_step_id: null }, { id: "c1", parent_step_id: "p" }, { id: "c2", parent_step_id: "p" }, { id: "n", parent_step_id: null },
    ];
    const edges = [edge("1", "c1", "c2"), edge("2", "c2", "n"), edge("3", "p", "n")];
    const anchors = visibleAnchors(steps, new Set(["p", "n"]));
    await expect(Object.fromEntries(anchors)).toEqual({ p: "p", c1: "p", c2: "p", n: "n" });
    const graph = layoutFlowGraph(["p", "n"], edges, anchors);
    // c1 to c2 is inside the parent and is not drawn; c2 to n and p to n are one connection after folding.
    await expect(graph.edges).toHaveLength(1);
    await expect(graph.edges[0].keys).toEqual(["2", "3"]);
    await expect(graph.edges[0].lane).toBe(0);
    // Unfolded, each is drawn where it is.
    const open = layoutFlowGraph(["p", "c1", "c2", "n"], edges, visibleAnchors(steps, new Set(["p", "c1", "c2", "n"])));
    await expect(open.edges).toHaveLength(3);
  },
};

export const AnExplicitConnectionStandsForItsImpliedTwin: Story = {
  render: () => note,
  play: async () => {
    const stored = { id: "f", source_step_id: "a", target_step_id: "b", flow_kind: "sequence" as const, label: "" };
    const edges = flowEdges({ flows: [stored], implied_flows: [{ source_step_id: "a", target_step_id: "b", flow_kind: "sequence" }] });
    await expect(edges.map((e) => e.key)).toEqual(["f", "a:b"]);
    const graph = layoutFlowGraph(["a", "b"], [edges[1], edges[0]], same(["a", "b"]));
    await expect(graph.edges).toHaveLength(1);
    await expect(graph.edges[0].flow).toBe(stored);
    await expect(graph.edges[0].keys).toEqual(["a:b", "f"]);
  },
};

export const LanesPastTheCapAreCountedNotDrawn: Story = {
  render: () => note,
  play: async () => {
    const ids = ["a", "b", "c", "d", "e", "f", "g"];
    const targets = ["c", "d", "e", "f", "g"];
    const graph = layoutFlowGraph(ids, targets.map((t, i) => edge(`${i}`, "a", t)), same(ids));
    await expect(MAX_FLOW_LANES).toBe(4);
    await expect(graph.laneCount).toBe(5);
    await expect(graph.hidden).toBe(1);
    await expect(graph.edges.filter((e) => !e.drawn).map((e) => e.key)).toEqual(["4"]);
    await expect(graph.rows.get("a")?.hidden).toBe(1);
    await expect(graph.rows.get("g")?.hidden).toBe(1);
    await expect(graph.rows.get("a")?.branches).toHaveLength(4);
    // A cap of three hides two.
    await expect(layoutFlowGraph(ids, targets.map((t, i) => edge(`${i}`, "a", t)), same(ids), 3).hidden).toBe(2);
  },
};

export const ConnectionsToMissingStepsAreLeftOut: Story = {
  render: () => note,
  play: async () => {
    const graph = layoutFlowGraph(["a", "b"], [edge("1", "a", "gone"), edge("2", "a", "a")], same(["a", "b"]));
    await expect(graph.edges).toEqual([]);
    await expect(graph.laneCount).toBe(1);
  },
};
