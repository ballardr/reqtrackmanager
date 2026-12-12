/**
 * Module: components/reorderSlots.stories
 *
 * Checks the places a row can be moved to, how a pointer and the arrow keys choose among them, and the one-step moves of the
 * grip's menu, on a small tree.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { menuMoves, movableRows, slotAfterKey, slotAtPoint, slotsFor, type ReorderGeometry, type ReorderRow } from "./reorderSlots";

const meta: Meta = { title: "Components/RowReorder/Slots" };
export default meta;

const row = (id: string, parentId: string | null, depth: number, childCount = 0): ReorderRow => ({ id, parentId, depth, childCount, expanded: true });

/** A (A1, A2), B, C: A holds two children; B and C are leaves at the top level. */
const TREE: ReorderRow[] = [row("A", null, 0, 2), row("A1", "A", 1), row("A2", "A", 1), row("B", null, 0), row("C", null, 0)];
const GEOMETRY: ReorderGeometry = { boundaries: [0, 30, 60, 90, 120, 150], xOf: (depth) => 20 + 16 * depth };

const places = (slots: ReturnType<typeof slotsFor>) => slots.map((s) => [s.gap, s.depth, s.parentId, s.position]);

type Story = StoryObj;

/** Each gap offers the depths from the next row's up to one deeper than the row above; a place the row already holds is not one. */
export const OffersEveryLegalPlace: Story = {
  render: () => <p>Slots of a tree.</p>,
  play: async () => {
    await expect(places(slotsFor(TREE, "C"))).toEqual([
      [0, 0, null, 0], [1, 1, "A", 0], [2, 1, "A", 1], [2, 2, "A1", 0], [3, 0, null, 1], [3, 1, "A", 2], [3, 2, "A2", 0], [4, 1, "B", 0],
    ]);
  },
};

/** A row never lands inside its own subtree, and a gap inside the subtree is not offered. */
export const NeverOffersTheRowsOwnSubtree: Story = {
  render: () => <p>Slots of a tree.</p>,
  play: async () => {
    const slots = slotsFor(TREE, "A");
    await expect(slots.some((s) => s.parentId === "A" || s.parentId === "A1" || s.parentId === "A2")).toBe(false);
    await expect(slots.some((s) => s.gap > 0 && s.gap < 3)).toBe(false);
    await expect(places(slots)).toEqual([[4, 0, null, 1], [4, 1, "B", 0], [5, 0, null, 2], [5, 1, "C", 0]]);
  },
};

/** The caller refuses a parent (a step that calls a workflow takes no children) and its places go. */
export const LeavesOutAParentTheCallerRefuses: Story = {
  render: () => <p>Slots of a tree.</p>,
  play: async () => {
    const slots = slotsFor(TREE, "C", { allowParent: (parent) => parent !== "A2" });
    await expect(slots.some((s) => s.parentId === "A2")).toBe(false);
    await expect(slots.length).toBe(7);
  },
};

/** A flat list offers only the gaps, at the top level. */
export const AFlatListHasNoDepths: Story = {
  render: () => <p>Slots of a list.</p>,
  play: async () => {
    const flat = [row("X", null, 0), row("Y", null, 0), row("Z", null, 0)];
    await expect(places(slotsFor(flat, "Y", { nest: false }))).toEqual([[0, 0, null, 0], [3, 0, null, 2]]);
    await expect(places(slotsFor(flat, "X", { nest: false }))).toEqual([[2, 0, null, 1], [3, 0, null, 2]]);
  },
};

/** The caller can keep a row to the places of its own kind (pools after the lanes of no pool). */
export const KeepsARowToItsOwnKind: Story = {
  render: () => <p>Slots of a list.</p>,
  play: async () => {
    const flat = [row("L1", null, 0), row("P1", null, 0), row("P2", null, 0)];
    const slots = slotsFor(flat, "P2", { nest: false, allowSlot: (_parent, position) => position >= 1 });
    await expect(places(slots)).toEqual([[1, 0, null, 1]]);
  },
};

/** A folded row takes a drop as its last child, which it can have although none is shown. */
export const AFoldedRowTakesALastChild: Story = {
  render: () => <p>Slots of a tree.</p>,
  play: async () => {
    const folded = [{ ...row("F", null, 0, 3), expanded: false }, row("G", null, 0)];
    await expect(slotsFor(folded, "G").find((s) => s.parentId === "F")?.position).toBe(3);
  },
};

/** The pointer chooses the nearest gap and, at that gap, the depth whose indentation is nearest; over the row itself it chooses none. */
export const ThePointerChoosesAGapAndADepth: Story = {
  render: () => <p>A pointer.</p>,
  play: async () => {
    const slots = slotsFor(TREE, "C");
    const at = (x: number, y: number) => {
      const slot = slotAtPoint(slots, GEOMETRY, { x, y }, TREE, "C");
      return slot && [slot.gap, slot.depth, slot.parentId, slot.position];
    };
    await expect(at(40, 61)).toEqual([2, 1, "A", 1]);
    await expect(at(60, 61)).toEqual([2, 2, "A1", 0]);
    await expect(at(10, 91)).toEqual([3, 0, null, 1]);
    await expect(at(10, 2)).toEqual([0, 0, null, 0]);
    await expect(at(10, 135)).toBeNull();
    await expect(at(10, 149)).toBeNull();
  },
};

/** Up and Down change the gap, Right and Left the depth at the same gap; the first key starts from the row's own place. */
export const TheArrowKeysWalkThePlaces: Story = {
  render: () => <p>Keys.</p>,
  play: async () => {
    const slots = slotsFor(TREE, "C");
    const press = (from: ReturnType<typeof slotAfterKey>, key: "up" | "down" | "left" | "right") => slotAfterKey(slots, from, key, TREE, "C");
    const name = (s: ReturnType<typeof slotAfterKey>) => s && [s.gap, s.depth, s.parentId, s.position];
    const up = press(null, "up");
    await expect(name(up)).toEqual([3, 0, null, 1]);
    await expect(name(press(up, "up"))).toEqual([2, 1, "A", 1]);
    await expect(name(press(up, "right"))).toEqual([3, 1, "A", 2]);
    await expect(name(press(press(up, "right"), "left"))).toEqual([3, 0, null, 1]);
    await expect(name(press(up, "left"))).toBeNull();
    const down = press(up, "down");
    await expect(name(down)).toEqual([4, 1, "B", 0]);
    await expect(name(press(down, "down"))).toBeNull();
    await expect(name(press(null, "down"))).toBeNull();
    await expect(name(press(null, "right"))).toEqual([4, 1, "B", 0]);
  },
};

/** The menu's one-step moves are the same places: up, down, into the row above and out of the parent, each only when it is legal. */
export const TheMenuOffersOneStepMoves: Story = {
  render: () => <p>Menu.</p>,
  play: async () => {
    const kinds = (id: string) => menuMoves(slotsFor(TREE, id), TREE, id).map((m) => m.kind);
    await expect(kinds("B")).toEqual(["up", "down", "into"]);
    await expect(kinds("A2")).toEqual(["up", "into", "out"]);
    await expect(kinds("A")).toEqual(["down"]);
  },
};

/** A row has a grip only when `slotsFor` offers it a place: the only row of a list and a parent that holds only its own child have none. */
export const OnlyRowsWithAPlaceAreMovable: Story = {
  render: () => <p>Movable rows.</p>,
  play: async () => {
    await expect([...movableRows(TREE)]).toEqual(["A", "A1", "A2", "B", "C"]);
    await expect([...movableRows([row("only", null, 0)])]).toEqual([]);
    await expect([...movableRows([row("A", null, 0, 1), row("A1", "A", 1)])]).toEqual(["A1"]);
    await expect([...movableRows(TREE, { allowParent: (_id, parent) => parent === null })].sort()).toEqual(["A1", "A2", "B", "C", "A"].sort());
    await expect([...movableRows(TREE, { allowSlot: () => false })]).toEqual([]);
  },
};
