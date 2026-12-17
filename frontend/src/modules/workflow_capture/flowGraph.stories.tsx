/**
 * Module: modules/workflow_capture/flowGraph.stories
 *
 * The lane rules of the outline's branch graph, as a table of cases: a sequence, a branch and merge, a loop, parallel
 * branches, a failure beside the sequence, a folded parent, an expanded parent's connections drawn through its
 * sub-steps and the lane cap.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { flowEdges, layoutFlowGraph, MAX_FLOW_LANES, routeThroughSubSteps, visibleAnchors, type FlowEdge } from "./flowGraph";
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

/** The graph of `rows` (in order, all shown) with each expanded parent's connections run through its sub-steps. */
const through = (parents: Record<string, string | null>, rows: string[], edges: FlowEdge[]) => {
  const steps = Object.entries(parents).map(([id, parent_step_id]) => ({ id, parent_step_id }));
  const visible = new Set(rows);
  return layoutFlowGraph(rows, routeThroughSubSteps(edges, steps, visible), visibleAnchors(steps, visible));
};

/** `[from, to, lane, through, stored step it belongs to]` of every connection, in the graph's order. */
const drawn = (graph: ReturnType<typeof layoutFlowGraph>, rows: string[]) =>
  graph.edges.map((e) => [rows[e.from], rows[e.to], e.lane, Boolean(e.through), e.sourceId]);

export const AnExpandedParentRunsIntoItsFirstSubStepAndOutOfItsLast: Story = {
  render: () => note,
  play: async () => {
    const parents = { p: null, c1: "p", c2: "p", n: null };
    const rows = ["p", "c1", "c2", "n"];
    const edges = [edge("1", "c1", "c2"), edge("2", "p", "n")];
    // Expanded: the parent's own line to its next step is not drawn; it enters c1 and leaves c2.
    await expect(drawn(through(parents, rows, edges), rows)).toEqual([
      ["p", "c1", 0, true, "p"], ["c1", "c2", 0, false, "c1"], ["c2", "n", 0, true, "p"],
    ]);
    // Folded: the direct line is back, and it is the connection itself.
    const folded = ["p", "n"];
    await expect(drawn(through(parents, folded, edges), folded)).toEqual([["p", "n", 0, false, "p"]]);
  },
};

export const SeveralFirstAndLastSubStepsEachGetALine: Story = {
  render: () => note,
  play: async () => {
    const parents = { p: null, c1: "p", c2: "p", c3: "p", n: null };
    const rows = ["p", "c1", "c2", "c3", "n"];
    const graph = through(parents, rows, [edge("1", "c1", "c2"), edge("2", "p", "n")]);
    // c1 and c3 have nothing leading to them inside; c2 and c3 lead nowhere inside.
    await expect(drawn(graph, rows).map(([from, to]) => `${from}>${to}`).sort()).toEqual(["c1>c2", "c2>n", "c3>n", "p>c1", "p>c3"]);
    await expect(graph.edges.filter((e) => e.through).every((e) => e.sourceId === "p")).toBe(true);
  },
};

export const ABranchInsideTheParentLeavesOnlyFromItsEnd: Story = {
  render: () => note,
  play: async () => {
    const parents = { p: null, c1: "p", c2: "p", c3: "p", n: null };
    const rows = ["p", "c1", "c2", "c3", "n"];
    const graph = through(parents, rows, [edge("1", "c1", "c2"), edge("2", "c1", "c3"), edge("3", "c2", "c3"), edge("4", "p", "n")]);
    await expect(graph.edges.filter((e) => e.through).map((e) => [rows[e.from], rows[e.to]])).toEqual([["p", "c1"], ["c3", "n"]]);
  },
};

export const AFailureLeavingTheParentLeavesFromItsLastSubStepsWithItsKind: Story = {
  render: () => note,
  play: async () => {
    const parents = { p: null, c1: "p", c2: "p", n: null, r: null };
    const rows = ["p", "c1", "c2", "n", "r"];
    const graph = through(parents, rows, [edge("1", "c1", "c2"), edge("2", "p", "n"), edge("3", "p", "r", "failure")]);
    const failure = graph.edges.find((e) => e.kind === "failure");
    await expect(failure).toMatchObject({ from: 2, to: 4, through: true, sourceId: "p" });
    await expect(failure?.flow).toBeNull();
  },
};

export const AParentWithNoNextStepOnlyEntersItsSubSteps: Story = {
  render: () => note,
  play: async () => {
    const parents = { p: null, c1: "p", c2: "p" };
    const rows = ["p", "c1", "c2"];
    await expect(drawn(through(parents, rows, [edge("1", "c1", "c2")]), rows)).toEqual([["p", "c1", 0, true, "p"], ["c1", "c2", 0, false, "c1"]]);
  },
};

export const NestedParentsRunThroughEachLevel: Story = {
  render: () => note,
  play: async () => {
    const parents = { p: null, q: "p", a: "q", b: "q", c: "p", n: null };
    const rows = ["p", "q", "a", "b", "c", "n"];
    // q leads to its sibling c, and p to n: each leaves from the innermost last sub-step.
    const graph = through(parents, rows, [edge("1", "a", "b"), edge("2", "q", "c"), edge("3", "p", "n")]);
    await expect(drawn(graph, rows)).toEqual([
      ["p", "q", 0, true, "p"], ["q", "a", 0, true, "q"], ["a", "b", 0, false, "a"], ["b", "c", 0, true, "q"], ["c", "n", 0, true, "p"],
    ]);
    // With q folded its own connection is whole again, and p's still leaves from c.
    const folded = ["p", "q", "c", "n"];
    await expect(drawn(through(parents, folded, [edge("1", "a", "b"), edge("2", "q", "c"), edge("3", "p", "n")]), folded)).toEqual([
      ["p", "q", 0, true, "p"], ["q", "c", 0, false, "q"], ["c", "n", 0, true, "p"],
    ]);
  },
};

export const AConnectionOfTheSubStepStandsForTheDrawnOne: Story = {
  render: () => note,
  play: async () => {
    const parents = { p: null, c1: "p", c2: "p", n: null };
    const rows = ["p", "c1", "c2", "n"];
    const graph = through(parents, rows, [edge("1", "c1", "c2"), edge("2", "p", "n"), edge("3", "c2", "n")]);
    const last = graph.edges.find((e) => e.from === 2 && e.to === 3);
    await expect(last).toMatchObject({ key: "3", sourceId: "c2" });
    await expect(last?.through).toBeFalsy();
    await expect(last?.keys.sort()).toEqual(["2@c2", "3"]);
  },
};

export const AParentWhoseSubStepsAllLeadOnInsideKeepsItsDirectLine: Story = {
  render: () => note,
  play: async () => {
    const parents = { p: null, c1: "p", c2: "p", n: null };
    const rows = ["p", "c1", "c2", "n"];
    // c1 and c2 lead to each other, so neither is a first or a last sub-step: nothing is rerouted.
    const graph = through(parents, rows, [edge("1", "c1", "c2"), edge("2", "c2", "c1"), edge("3", "p", "n")]);
    await expect(graph.edges.some((e) => e.through)).toBe(false);
    await expect(graph.edges.find((e) => e.key === "3")).toMatchObject({ from: 0, to: 3 });
  },
};

export const AParentWhoseSubStepsAreFoldedAwayIsNotRerouted: Story = {
  render: () => note,
  play: async () => {
    const parents = { p: null, c1: "p", n: null };
    const rows = ["p", "n"];
    await expect(drawn(through(parents, rows, [edge("1", "p", "n")]), rows)).toEqual([["p", "n", 0, false, "p"]]);
  },
};
