import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import {
  buildConnection, buildDiagramView, buildLeader, buildNote, buildState, buildStateMachineModel, buildTransition, buildViewBoundary, buildViewEdge, buildViewNode,
} from "./architectureFixtures";
import { arrange, centreOf, type ArrangeFrame, type ArrangeNode } from "./diagramArrange";
import { arrangeBlockDiagram, blockRoutesSet } from "./arrangeBlockDiagram";
import { layoutFromView } from "./diagramEditorModel";
import { arrangeStateMachine, stateRoutesSet } from "./arrangeStateMachine";
import { layoutFromModel } from "./stateMachineModel";
import { COMPOSITE_HEADER_HEIGHT, COMPOSITE_PADDING } from "./stateShapes";
import { growthRatio } from "../../testing/timeBudget";

/** The most the cost may grow for four times the boxes (measured 5 to 7; growth as the square of the box count would give 16). */
const RATIO_LIMIT = 12;

function Host() {
  return <p>Automatic placement: the layered arrangement and its mapping to both diagram editors.</p>;
}

const meta: Meta<typeof Host> = { title: "Modules/Architecture/DiagramArrange", component: Host };
export default meta;

type Story = StoryObj<typeof Host>;

const node = (id: string, extra: Partial<ArrangeNode> = {}): ArrangeNode => ({ id, width: 160, height: 80, ...extra });
const overlaps = (a: ArrangeFrame, b: ArrangeFrame): boolean => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
/** The pairs of frames that overlap (empty when the arrangement is clean). */
function overlapping(frames: ReadonlyMap<string, ArrangeFrame>, among: readonly string[]): string[] {
  const found: string[] = [];
  for (let i = 0; i < among.length; i += 1) {
    for (let j = i + 1; j < among.length; j += 1) {
      if (overlaps(frames.get(among[i])!, frames.get(among[j])!)) found.push(`${among[i]}/${among[j]}`);
    }
  }
  return found;
}
const contains = (outer: ArrangeFrame, inner: ArrangeFrame): boolean =>
  inner.x >= outer.x && inner.y >= outer.y && inner.x + inner.width <= outer.x + outer.width && inner.y + inner.height <= outer.y + outer.height;

const CHAIN = [node("a"), node("b"), node("c"), node("d")];
const CHAIN_EDGES = [{ source: "a", target: "b" }, { source: "b", target: "c" }, { source: "a", target: "d" }];

/** A chain runs along the chosen direction, with the same boxes in the same order in a different place for each. */
export const ALineRunsInTheChosenDirection: Story = {
  play: async () => {
    const across = arrange(CHAIN, CHAIN_EDGES, { direction: "LR" });
    await expect(across.get("a")!.x).toBeLessThan(across.get("b")!.x);
    await expect(across.get("b")!.x).toBeLessThan(across.get("c")!.x);
    const down = arrange(CHAIN, CHAIN_EDGES, { direction: "TB" });
    await expect(down.get("a")!.y).toBeLessThan(down.get("b")!.y);
    await expect(down.get("b")!.y).toBeLessThan(down.get("c")!.y);
    await expect(overlapping(across, ["a", "b", "c", "d"])).toEqual([]);
    await expect(overlapping(down, ["a", "b", "c", "d"])).toEqual([]);
  },
};

/** The same boxes, lines and order give the same frames, and arranging the result again changes nothing. */
export const TheResultIsStable: Story = {
  play: async () => {
    const first = arrange(CHAIN, CHAIN_EDGES, { direction: "LR" });
    await expect([...arrange(CHAIN, CHAIN_EDGES, { direction: "LR" })]).toEqual([...first]);
    // Feeding the arranged sizes back (they are the nodes' own) leaves every frame where it was.
    const again = arrange(CHAIN.map((n) => ({ ...n, ...first.get(n.id)! })), CHAIN_EDGES, { direction: "LR" });
    await expect([...again]).toEqual([...first]);
  },
};

/** Boxes with no line between them form a block about as wide as it is tall, not one very long row. */
export const UnconnectedBoxesArePackedIntoABlock: Story = {
  play: async () => {
    const many = Array.from({ length: 12 }, (_, i) => node(`n${i}`));
    const frames = arrange(many, [], { direction: "LR" });
    await expect(overlapping(frames, many.map((n) => n.id))).toEqual([]);
    const all = [...frames.values()];
    const width = Math.max(...all.map((f) => f.x + f.width)) - Math.min(...all.map((f) => f.x));
    const height = Math.max(...all.map((f) => f.y + f.height)) - Math.min(...all.map((f) => f.y));
    await expect(width / height).toBeLessThan(3);
    await expect(height).toBeGreaterThan(80);
  },
};

/** A container is sized to its content with its padding and header strip, and its content does not leave it. */
export const AContainerIsSizedToItsContent: Story = {
  play: async () => {
    const space = { padding: COMPOSITE_PADDING, header: COMPOSITE_HEADER_HEIGHT };
    const nodes = [node("box", { minWidth: 160, minHeight: 64 }), node("x", { parentId: "box" }), node("y", { parentId: "box" }), node("z")];
    const frames = arrange(nodes, [{ source: "x", target: "y" }, { source: "y", target: "z" }], { direction: "LR", container: space });
    const box = frames.get("box")!;
    await expect(contains(box, frames.get("x")!)).toBe(true);
    await expect(contains(box, frames.get("y")!)).toBe(true);
    await expect(frames.get("x")!.x - box.x).toBeGreaterThanOrEqual(space.padding);
    await expect(frames.get("x")!.y - box.y).toBeGreaterThanOrEqual(space.padding + space.header);
    await expect(overlapping(frames, ["box", "z"])).toEqual([]);
    // The line from y (inside) to z (outside) places z beyond the container.
    await expect(frames.get("z")!.x).toBeGreaterThanOrEqual(box.x + box.width);
  },
};

/** A line between two boxes in different containers orders the containers; a line inside one container does not. */
export const ALineBetweenContainersOrdersThem: Story = {
  play: async () => {
    const space = { padding: 16, header: 32 };
    const nodes = [node("p"), node("q"), node("p1", { parentId: "p" }), node("p2", { parentId: "p" }), node("q1", { parentId: "q" })];
    const frames = arrange(nodes, [{ source: "p1", target: "q1" }, { source: "p1", target: "p2" }, { source: "p", target: "p1" }], { direction: "LR", container: space });
    await expect(frames.get("p")!.x + frames.get("p")!.width).toBeLessThanOrEqual(frames.get("q")!.x);
    await expect(contains(frames.get("p")!, frames.get("p2")!)).toBe(true);
    await expect(frames.get("p1")!.x).toBeLessThan(frames.get("p2")!.x);
  },
};

/** An unknown parent or a cycle of parents makes a box top level instead of losing it. */
export const ABrokenParentLeavesTheBoxTopLevel: Story = {
  play: async () => {
    const frames = arrange([node("a", { parentId: "ghost" }), node("b", { parentId: "c" }), node("c", { parentId: "b" })], [], { direction: "LR" });
    await expect([...frames.keys()].sort()).toEqual(["a", "b", "c"]);
  },
};

/** A line to a box that is not among the boxes (hidden, or removed) is ignored. */
export const ALineToAnUnknownBoxIsIgnored: Story = {
  play: async () => {
    const frames = arrange([node("a"), node("b")], [{ source: "a", target: "ghost" }, { source: "ghost", target: "b" }], { direction: "LR" });
    await expect([...frames.keys()].sort()).toEqual(["a", "b"]);
    await expect(overlapping(frames, ["a", "b"])).toEqual([]);
  },
};

/** Boxes with about as many lines, in a tree with some back lines. */
function treeWithBackLines(count: number): { many: ArrangeNode[]; lines: { source: string; target: string }[] } {
  const many = Array.from({ length: count }, (_, i) => node(`n${i}`));
  const lines = many.flatMap((n, i) => (i === 0 ? [] : [{ source: `n${Math.floor(i / 2)}`, target: n.id }, ...(i % 7 === 0 ? [{ source: n.id, target: `n${(i * 3) % count}` }] : [])]));
  return { many, lines };
}

/** Four hundred boxes arrange without overlap, and the cost grows no faster than it does for one hundred (judged as a ratio, so a busy machine does not fail it). */
export const ALargeDiagramArrangesQuickly: Story = {
  play: async () => {
    const small = treeWithBackLines(100);
    const large = treeWithBackLines(400);
    const { ratio } = growthRatio(
      () => arrange(small.many, small.lines, { direction: "LR" }),
      () => arrange(large.many, large.lines, { direction: "LR" }),
      { limit: RATIO_LIMIT },
    );
    const frames = arrange(large.many, large.lines, { direction: "LR" });
    await expect(frames.size).toBe(400);
    await expect(ratio).toBeLessThan(RATIO_LIMIT);
    await expect(overlapping(frames, large.many.map((n) => n.id))).toEqual([]);
  },
};

/** An empty diagram arranges to nothing, and a single box sits at the origin. */
export const NothingAndOneBox: Story = {
  play: async () => {
    await expect(arrange([], [], { direction: "TB" }).size).toBe(0);
    await expect(arrange([node("only")], [], { direction: "TB" }).get("only")).toEqual({ x: 0, y: 0, width: 160, height: 80 });
    await expect(centreOf([])).toBeNull();
    await expect(centreOf([{ x: 0, y: 0, width: 100, height: 50 }, { x: 100, y: 50, width: 100, height: 50 }])).toEqual({ x: 100, y: 50 });
  },
};

// --- Block diagram ---

const at = (id: string, x: number, y: number) => ({ element_id: id, unique_code: `ELM-${id}`, name: id, x, y });
const lineOf = (id: string, source: string, target: string, connectionId = id) => buildViewEdge({
  id, source_element_id: source, target_element_id: target, connections: [buildConnection({ id: connectionId })],
});

function blockScene() {
  const view = buildDiagramView({
    nodes: [
      buildViewNode({ ...at("a", 500, 400) }), buildViewNode({ ...at("b", 100, 400) }), buildViewNode({ ...at("c", 300, 40) }),
      buildViewNode({ ...at("h", 40, 40), hidden: true }),
    ],
    edges: [lineOf("ab", "a", "b"), lineOf("bc", "b", "c")],
    anchors: [
      { source_element_id: "a", target_element_id: "b", connection_id: null, source_point: "left", target_point: "right", points: [{ x: 3, y: 4 }], line_shape: null },
      { source_element_id: "b", target_element_id: "c", connection_id: null, source_point: "top", target_point: null, points: [], line_shape: "curved" },
      { source_element_id: "a", target_element_id: "b", connection_id: "ab", source_point: "bottom", target_point: "bottom", points: [], line_shape: null },
    ],
  });
  return { layout: layoutFromView(view), lines: view.edges };
}
const boxOf = (layout: ReturnType<typeof layoutFromView>, id: string) => layout.boxes.find((b) => b.elementId === id)!;

/** The visible boxes follow their lines in the chosen direction, do not overlap and keep the corner they had. */
export const ABlockDiagramIsArrangedByItsLines: Story = {
  play: async () => {
    const { layout, lines } = blockScene();
    const across = arrangeBlockDiagram(layout, lines, new Set(["h"]), "LR");
    await expect(boxOf(across, "a").x).toBeLessThan(boxOf(across, "b").x);
    await expect(boxOf(across, "b").x).toBeLessThan(boxOf(across, "c").x);
    const down = arrangeBlockDiagram(layout, lines, new Set(["h"]), "TB");
    await expect(boxOf(down, "a").y).toBeLessThan(boxOf(down, "b").y);
    await expect(boxOf(down, "b").y).toBeLessThan(boxOf(down, "c").y);
    const visible = across.boxes.filter((b) => b.elementId !== "h");
    await expect(Math.min(...visible.map((b) => b.x))).toBe(100);
    await expect(Math.min(...visible.map((b) => b.y))).toBe(40);
    const frames = new Map(visible.map((b) => [b.elementId, { x: b.x, y: b.y, width: b.width, height: b.height }]));
    await expect(overlapping(frames, ["a", "b", "c"])).toEqual([]);
    // A box a view switch hides keeps its place.
    await expect(boxOf(across, "h")).toMatchObject({ x: 40, y: 40 });
    // The result is stable.
    await expect(arrangeBlockDiagram(across, lines, new Set(["h"]), "LR").boxes).toEqual(across.boxes);
  },
};

/** Attach points and vertices return to Automatic; a line's own shape and a connection's own route are kept. */
export const ArrangingReturnsRoutesToAutomatic: Story = {
  play: async () => {
    const { layout, lines } = blockScene();
    await expect(blockRoutesSet(layout)).toBe(3);
    const next = arrangeBlockDiagram(layout, lines, new Set(), "LR");
    await expect(next.anchors).toEqual([
      { source_element_id: "b", target_element_id: "c", connection_id: null, source_point: null, target_point: null, points: [], line_shape: "curved" },
      { source_element_id: "a", target_element_id: "b", connection_id: "ab", source_point: null, target_point: null, points: [], line_shape: null },
    ]);
    await expect(blockRoutesSet(next)).toBe(0);
  },
};

/** A note keeps its place relative to the box it points at, and its leader returns to Automatic. */
export const ANoteFollowsWhatItPointsAt: Story = {
  play: async () => {
    const { layout: base, lines } = blockScene();
    const note = buildNote({
      id: "nt-1", x: 530, y: 330, width: 160, height: 60,
      leaders: [buildLeader({ kind: "element", element_id: "a", x: null, y: null, start_point: "bottom", points: [{ x: 1, y: 2 }] })],
    });
    const view = buildDiagramView({ nodes: base.boxes.map((b) => buildViewNode({ ...at(b.elementId, b.x, b.y) })), edges: lines, notes: [note] });
    const layout = layoutFromView(view);
    await expect(blockRoutesSet(layout)).toBe(1);
    const next = arrangeBlockDiagram(layout, lines, new Set(), "LR");
    const moved = { x: boxOf(next, "a").x - boxOf(layout, "a").x, y: boxOf(next, "a").y - boxOf(layout, "a").y };
    await expect(next.notes[0]).toMatchObject({ x: 530 + moved.x, y: 330 + moved.y });
    await expect(next.notes[0].leaders[0]).toMatchObject({ start_point: null, points: [] });
    // A note covering a box once the boxes have moved is put clear of it.
    const free = { ...layout, notes: [{ ...layout.notes[0], leaders: [], x: 120, y: 40 }] };
    const placed = arrangeBlockDiagram(free, lines, new Set(), "LR");
    const frames = placed.boxes.map((b) => ({ x: b.x, y: b.y, width: b.width, height: b.height }));
    const n = placed.notes[0];
    await expect(frames.some((f) => overlaps(f, { x: n.x, y: n.y, width: 160, height: 60 }))).toBe(false);
  },
};

/** Boundary boxes sit outside the arranged boxes: an output after them, an input and a two-way box before them. */
export const BoundaryBoxesStayOnTheEdge: Story = {
  play: async () => {
    const { layout: base, lines } = blockScene();
    const view = buildDiagramView({
      nodes: base.boxes.filter((b) => b.elementId !== "h").map((b) => buildViewNode({ ...at(b.elementId, b.x, b.y) })), edges: lines,
      boundaries: [
        buildViewBoundary({ id: "bx-out", connection_id: "c-out", shape: "output", scope_end_element_id: "c", x: 0, y: 0 }),
        buildViewBoundary({ id: "bx-in", connection_id: "c-in", shape: "input", scope_end_element_id: "a", x: 0, y: 0 }),
        buildViewBoundary({ id: "bx-in2", connection_id: "c-in2", shape: "input", scope_end_element_id: "a", x: 0, y: 0 }),
        buildViewBoundary({ id: "bx-two", connection_id: "c-two", shape: "bidirectional", scope_end_element_id: "b", x: 0, y: 0 }),
      ],
    });
    const layout = layoutFromView(view);
    const across = arrangeBlockDiagram(layout, lines, new Set(), "LR");
    const left = Math.min(...across.boxes.map((b) => b.x));
    const right = Math.max(...across.boxes.map((b) => b.x + b.width));
    const bx = (id: string) => across.boundaries.find((b) => b.connectionId === id)!;
    await expect(bx("c-out").x).toBeGreaterThanOrEqual(right);
    for (const id of ["c-in", "c-in2", "c-two"]) await expect(bx(id).x + bx(id).width).toBeLessThanOrEqual(left);
    // Two boxes beside the same end do not overlap.
    await expect(overlaps(bx("c-in"), bx("c-in2"))).toBe(false);
    const down = arrangeBlockDiagram(layout, lines, new Set(), "TB");
    const bottom = Math.max(...down.boxes.map((b) => b.y + b.height));
    await expect(down.boundaries.find((b) => b.connectionId === "c-out")!.y).toBeGreaterThanOrEqual(bottom);
    await expect(down.boundaries.find((b) => b.connectionId === "c-in")!.y + 56).toBeLessThanOrEqual(Math.min(...down.boxes.map((b) => b.y)));
  },
};

// --- State machine diagram ---

/** Initial, a state holding Idle and Busy (with a transition between them), and Done outside it. */
function machineScene() {
  const model = buildStateMachineModel({
    states: [
      buildState({ id: "i", unique_code: "STE-001", name: "Start", kind: "initial", x: 900, y: 700, width: 20, height: 20 }),
      buildState({ id: "g", unique_code: "STE-002", name: "Group", x: 40, y: 40, width: 600, height: 300 }),
      buildState({ id: "p", unique_code: "STE-003", name: "Idle", parent_state_id: "g", x: 700, y: 500 }),
      buildState({ id: "q", unique_code: "STE-004", name: "Busy", parent_state_id: "g", x: 50, y: 500 }),
      buildState({ id: "d", unique_code: "STE-005", name: "Done", x: 40, y: 900 }),
    ],
    transitions: [
      buildTransition({ id: "t1", source_state_id: "i", target_state_id: "g", source_point: "right", target_point: "left", points: [{ x: 5, y: 5 }], line_shape: "curved" }),
      buildTransition({ id: "t2", source_state_id: "p", target_state_id: "q" }),
      buildTransition({ id: "t3", source_state_id: "q", target_state_id: "d", source_point: "bottom" }),
    ],
  });
  return { model, layout: layoutFromModel(model) };
}
const stateBox = (layout: ReturnType<typeof layoutFromModel>, id: string) => layout.boxes.find((b) => b.id === id)!;

/** A state holding others is sized to hold them, nested states stay inside it and lines fix the order. */
export const AStateMachineIsArrangedLevelByLevel: Story = {
  play: async () => {
    const { model, layout } = machineScene();
    const next = arrangeStateMachine(model, layout, "LR");
    const group = stateBox(next, "g");
    for (const id of ["p", "q"]) {
      const child = stateBox(next, id);
      await expect(contains(group, child)).toBe(true);
      await expect(child.x - group.x).toBeGreaterThanOrEqual(COMPOSITE_PADDING);
      await expect(child.y - group.y).toBeGreaterThanOrEqual(COMPOSITE_PADDING + COMPOSITE_HEADER_HEIGHT);
      await expect(child.parent_state_id).toBe("g");
    }
    await expect(stateBox(next, "p").x).toBeLessThan(stateBox(next, "q").x);
    await expect(stateBox(next, "i").x).toBeLessThan(group.x);
    await expect(stateBox(next, "d").x).toBeGreaterThanOrEqual(group.x + group.width);
    const frames = new Map(next.boxes.filter((b) => b.id !== "p" && b.id !== "q").map((b) => [b.id, { x: b.x, y: b.y, width: b.width, height: b.height }]));
    await expect(overlapping(frames, ["i", "g", "d"])).toEqual([]);
    await expect(arrangeStateMachine(model, next, "LR").boxes).toEqual(next.boxes);
    await expect(arrangeStateMachine(model, layout, "TB").boxes.find((b) => b.id === "d")!.y).toBeGreaterThan(stateBox(next, "g").y);
  },
};

/** Transition routes return to Automatic and keep each transition's own shape; notes follow the state they point at. */
export const AStateMachineKeepsShapesAndMovesNotes: Story = {
  play: async () => {
    const { model, layout: base } = machineScene();
    const note = buildNote({
      id: "n1", x: 30, y: 980, leaders: [buildLeader({ kind: "state", state_id: "d", x: null, y: null, start_point: "top", points: [{ x: 9, y: 9 }] })],
    });
    const withNote = buildStateMachineModel({ ...model, notes: [note] });
    const layout = layoutFromModel(withNote);
    await expect(stateRoutesSet(layout)).toBe(3);
    await expect(stateRoutesSet(base)).toBe(2);
    const next = arrangeStateMachine(withNote, layout, "LR");
    await expect(next.points.find((p) => p.id === "t1")).toEqual({ id: "t1", source_point: null, target_point: null, points: [], line_shape: "curved" });
    await expect(stateRoutesSet(next)).toBe(0);
    const d0 = stateBox(layout, "d");
    const d1 = stateBox(next, "d");
    await expect(next.notes[0]).toMatchObject({ x: 30 + (d1.x - d0.x), y: 980 + (d1.y - d0.y) });
    await expect(next.notes[0].leaders[0]).toMatchObject({ start_point: null, points: [] });
  },
};
