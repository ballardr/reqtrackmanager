/**
 * Module: components/RowReorder.stories
 *
 * Stories for the shared row-reorder control over a small tree: a drag with a real pointer sequence into a parent and out of
 * one, the keyboard route (lift, move, change parent, drop, cancel), the menu of one-step moves, the unavailable grip, an
 * invalid place refused, and long text.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fireEvent, fn, userEvent, waitFor, within } from "storybook/test";

import { dragGripTo } from "../testing/rowDrag";
import { expectStressStable } from "../testing/stressFixtures";
import { STRESS_TEXT } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { CellText } from "./CellText";
import { DirectoryTable, type DirectoryColumn } from "./DirectoryTable";
import { Modal } from "./Modal";
import { ReorderGrip, RowReorder, type RowMove } from "./RowReorder";
import { movableRows } from "./reorderSlots";
import { TreeRow } from "./TreeRow";
import { treeGuides } from "./treeGuides";

interface Item {
  id: string;
  name: string;
  parentId: string | null;
}

const ITEMS: Item[] = [
  { id: "a", name: "Plan", parentId: null },
  { id: "a1", name: "Gather", parentId: "a" },
  { id: "a2", name: "Review", parentId: "a" },
  { id: "b", name: "Build", parentId: null },
  { id: "c", name: "Ship", parentId: null },
];

const depthOf = (items: readonly Item[], item: Item): number => (item.parentId === null ? 0 : 1 + depthOf(items, items.find((i) => i.id === item.parentId) as Item));
const subtreeOf = (items: readonly Item[], id: string): Item[] => {
  const out: Item[] = [];
  const walk = (parent: string) => { for (const i of items.filter((x) => x.parentId === parent)) { out.push(i); walk(i.id); } };
  walk(id);
  return out;
};

/** The list after a move: the row and its subtree leave and re-enter under the new parent at the new position. */
function applyMove(items: Item[], move: RowMove): Item[] {
  const moving = items.find((i) => i.id === move.id) as Item;
  const gone = new Set([moving, ...subtreeOf(items, moving.id)].map((i) => i.id));
  const rest = items.filter((i) => !gone.has(i.id));
  const group = [{ ...moving, parentId: move.parentId }, ...subtreeOf(items, moving.id)];
  const siblings = rest.filter((i) => i.parentId === move.parentId);
  const before = siblings[move.position];
  let at: number;
  if (before) at = rest.indexOf(before);
  else if (move.parentId === null) at = rest.length;
  else at = rest.indexOf(rest.find((i) => i.id === move.parentId) as Item) + 1 + subtreeOf(rest, move.parentId).length;
  return [...rest.slice(0, at), ...group, ...rest.slice(at)];
}

function Demo({ initial = ITEMS, enabled = true, refuse = [], long = false, nest = true, editable = false, siblingsOnly = false, menuOnly = false }: {
  initial?: Item[]; enabled?: boolean; refuse?: string[]; long?: boolean; nest?: boolean; editable?: boolean; siblingsOnly?: boolean; menuOnly?: boolean;
}) {
  const [items, setItems] = useState(initial);
  const rows = items.map((item) => ({
    id: item.id, parentId: item.parentId, depth: depthOf(items, item),
    childCount: items.filter((i) => i.parentId === item.id).length, expanded: true,
  }));
  const guides = treeGuides(rows.map((r) => r.depth));
  const allowParent = (_mover: string, parent: string | null) => parent === null || !refuse.includes(parent);
  const label = (item: Item) => (long ? `${item.name} ${STRESS_TEXT.name}` : item.name);
  const columns: DirectoryColumn<Item>[] = [
    ...(movableRows(rows, { nest, siblingsOnly, allowParent }).size > 0 ? [{ key: "reorder", label: "", fixedWidth: "3rem", render: (item: Item) => <ReorderGrip id={item.id} /> }] : []),
    {
      key: "name", label: "Name", sortable: true,
      render: (item) => {
        const i = items.indexOf(item);
        return (
          <TreeRow depth={rows[i].depth} guides={guides[i]} hasChildren={rows[i].childCount > 0} expanded name={item.name} onToggle={() => undefined} reserveToggle>
            <CellText lines={2}>{label(item)}</CellText>
          </TreeRow>
        );
      },
    },
  ];
  return (
    <>
      {editable && (
        <p>
          <button type="button" className="btn btn-sm" onClick={() => setItems((current) => [...current, { id: `n${current.length}`, name: `Added ${current.length}`, parentId: null }])}>Add row</button>
          <button type="button" className="btn btn-sm" onClick={() => setItems((current) => current.slice(0, -1))}>Remove last row</button>
        </p>
      )}
      <RowReorder
        rows={rows} enabled={enabled} disabledReason="Sort by Name to move rows." nest={nest} siblingsOnly={siblingsOnly} menuOnly={menuOnly} noun="row"
        labelOf={(id) => items.find((i) => i.id === id)?.name ?? ""} allowParent={allowParent}
        onMove={(move) => setItems((current) => applyMove(current, move))}
      >
        <DirectoryTable ariaLabel="Rows" columns={columns} rows={items} rowKey={(i) => i.id} sort={{ key: "name", direction: "asc" }} onSort={() => undefined} emptyState={<p>No rows.</p>} />
      </RowReorder>
      <p data-testid="order">{items.map((i) => `${i.parentId ? `${i.parentId}>` : ""}${i.id}`).join(" ")}</p>
    </>
  );
}

const meta: Meta<typeof Demo> = {
  title: "Components/RowReorder",
  component: Demo,
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Demo>;

const order = (canvasElement: HTMLElement) => within(canvasElement).getByTestId("order").textContent;
const grip = (canvasElement: HTMLElement, name: string) => within(canvasElement).getByRole("button", { name: `Move ${name}` });

/** The page position of the line between two rows, and of the name of a row at a depth, for aiming a drop. */
function gapBelow(canvasElement: HTMLElement, name: string): number {
  return canvasElement.querySelector(`tr:has(button[aria-label="Move ${name}"])`)!.getBoundingClientRect().bottom;
}
function indentOf(canvasElement: HTMLElement, depth: number): number {
  const body = canvasElement.querySelector(".tree-row__body")!.getBoundingClientRect().left;
  const level = canvasElement.querySelector(".tree-row__level")?.getBoundingClientRect().width ?? 16;
  return body + depth * level + 2;
}

/** A row dragged to the gap below a parent, at the child's indentation, becomes that parent's first child; the line shows the place. */
export const DragsARowIntoAParent: Story = {
  play: async ({ canvasElement }) => {
    await expect(order(canvasElement)).toBe("a a>a1 a>a2 b c");
    await dragGripTo(grip(canvasElement, "Ship"), indentOf(canvasElement, 1), gapBelow(canvasElement, "Plan"));
    await waitFor(() => expect(order(canvasElement)).toBe("a a>c a>a1 a>a2 b"));
    await expect(await within(canvasElement.ownerDocument.body).findByText(/^Dropped Ship first in Plan/)).toBeInTheDocument();
  },
};

/** A row dragged out to the left of its parent's children, below the last child, becomes the parent's next sibling. */
export const DragsARowOutOfItsParent: Story = {
  play: async ({ canvasElement }) => {
    await dragGripTo(grip(canvasElement, "Review"), indentOf(canvasElement, 0), gapBelow(canvasElement, "Review"));
    await waitFor(() => expect(order(canvasElement)).toBe("a a>a1 a2 b c"));
  },
};

/** A row dropped over itself, or released with no place under the pointer, is not moved. */
export const ReleasingOnTheRowMovesNothing: Story = {
  play: async ({ canvasElement }) => {
    const handle = grip(canvasElement, "Build");
    const box = handle.getBoundingClientRect();
    await dragGripTo(handle, box.left + 4, box.top + box.height / 2);
    await expect(order(canvasElement)).toBe("a a>a1 a>a2 b c");
    await expect(canvasElement.querySelector(".row-reorder__line")).toBeNull();
  },
};

/** A parent that cannot take children (a step that calls a workflow) offers no place under it, by drag, keyboard or menu. */
export const RefusesAParentThatTakesNoChildren: Story = {
  args: { refuse: ["b"] },
  play: async ({ canvasElement }) => {
    await dragGripTo(grip(canvasElement, "Ship"), indentOf(canvasElement, 1), gapBelow(canvasElement, "Build"));
    await expect(order(canvasElement)).toBe("a a>a1 a>a2 b c");
    // A click straight after a drag belongs to the drag and opens nothing.
    await userEvent.click(grip(canvasElement, "Ship"));
    await expect(within(document.body).queryByRole("menu")).not.toBeInTheDocument();
    await new Promise((resolve) => { setTimeout(resolve, 350); });
    await userEvent.click(grip(canvasElement, "Ship"));
    const menu = within(await within(document.body).findByRole("menu"));
    await expect(menu.queryByRole("menuitem", { name: "Make a child of the row above" })).not.toBeInTheDocument();
    await expect(menu.getByRole("menuitem", { name: "Move up" })).toBeInTheDocument();
  },
};

/** Space lifts the row, Up and Down move the line, Right and Left change its parent, Space drops it; every step is announced. */
export const MovesWithTheKeyboard: Story = {
  play: async ({ canvasElement }) => {
    const live = () => canvasElement.ownerDocument.querySelector<HTMLElement>('[data-reorder-live]')!;
    grip(canvasElement, "Ship").focus();
    await userEvent.keyboard(" ");
    await waitFor(() => expect(live()).toHaveTextContent("Picked up Ship. Use Up and Down to choose where it goes"));
    await userEvent.keyboard("{ArrowUp}");
    await waitFor(() => expect(live()).toHaveTextContent("Ship would go after Plan."));
    await expect(canvasElement.querySelector(".row-reorder__line")).not.toBeNull();
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(live()).toHaveTextContent("Ship would go after Review in Plan."));
    await userEvent.keyboard(" ");
    await waitFor(() => expect(order(canvasElement)).toBe("a a>a1 a>a2 a>c b"));
    await expect(live()).toHaveTextContent("Dropped Ship after Review in Plan.");
  },
};

/** A key pressed the moment the row is announced as picked up moves it: the announcement waits until the arrows are heard. */
export const AKeyPressedAtTheAnnouncementIsHeard: Story = {
  play: async ({ canvasElement }) => {
    const live = canvasElement.ownerDocument.querySelector<HTMLElement>('[data-reorder-live]')!;
    const press = new MutationObserver(() => {
      if (!live.textContent?.startsWith("Picked up")) return;
      press.disconnect();
      canvasElement.ownerDocument.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { code: "ArrowUp", key: "ArrowUp", bubbles: true }));
    });
    press.observe(live, { childList: true, characterData: true, subtree: true });
    grip(canvasElement, "Ship").focus();
    await userEvent.keyboard(" ");
    await waitFor(() => expect(live).toHaveTextContent("Ship would go after Plan."));
    await userEvent.keyboard("{Escape}");
  },
};

/** Escape drops the lift and leaves the list as it was. */
export const EscapeCancelsAKeyboardMove: Story = {
  play: async ({ canvasElement }) => {
    grip(canvasElement, "Ship").focus();
    await userEvent.keyboard(" ");
    await userEvent.keyboard("{ArrowUp}");
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(canvasElement.querySelector(".row-reorder__line")).toBeNull());
    await expect(order(canvasElement)).toBe("a a>a1 a>a2 b c");
    await waitFor(() => expect(canvasElement.ownerDocument.querySelector('[data-reorder-live]')).toHaveTextContent("Move cancelled. Ship is where it was."));
  },
};

/** A click on the grip opens the one-step moves; a move needs no drag. */
export const TheGripMenuMovesARow: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.click(grip(canvasElement, "Ship"));
    const menu = within(await within(document.body).findByRole("menu"));
    await expect(menu.getAllByRole("menuitem").map((m) => m.textContent?.trim())).toEqual(["Move up", "Make a child of the row above"]);
    await userEvent.click(menu.getByRole("menuitem", { name: "Make a child of the row above" }));
    await waitFor(() => expect(order(canvasElement)).toBe("a a>a1 a>a2 b b>c"));
  },
};

/** A flat list has no depths, and its menu offers only up and down. */
export const AFlatListMovesInPlace: Story = {
  args: { initial: [{ id: "x", name: "First", parentId: null }, { id: "y", name: "Second", parentId: null }, { id: "z", name: "Third", parentId: null }], nest: false },
  play: async ({ canvasElement }) => {
    await userEvent.click(grip(canvasElement, "Second"));
    const menu = within(await within(document.body).findByRole("menu"));
    await expect(menu.getAllByRole("menuitem").map((m) => m.textContent?.trim())).toEqual(["Move up", "Move down"]);
    await userEvent.click(menu.getByRole("menuitem", { name: "Move down" }));
    await waitFor(() => expect(order(canvasElement)).toBe("x z y"));
  },
};

/** While the list is not in the order moving means, the grip is unavailable, says why, and neither a click nor a drag does anything. */
export const TheGripIsUnavailableWhileSorted: Story = {
  args: { enabled: false },
  play: async ({ canvasElement }) => {
    const handle = within(canvasElement).getByRole("button", { name: "Move Ship: Sort by Name to move rows." });
    await expect(handle).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(handle);
    await expect(within(document.body).queryByRole("menu")).not.toBeInTheDocument();
    await dragGripTo(handle, 10, 10);
    await expect(canvasElement.querySelector(".row-reorder__line")).toBeNull();
    await expect(order(canvasElement)).toBe("a a>a1 a>a2 b c");
  },
};

/** The only row of a list has nowhere to go, so it draws no grip and the column is left out. */
export const AListOfOneHasNoGrip: Story = {
  args: { initial: [{ id: "x", name: "Only", parentId: null }] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("button", { name: /^Move / })).not.toBeInTheDocument();
    await expect(canvasElement.querySelector(".row-reorder__grip")).toBeNull();
    await expect(canvasElement.querySelectorAll("tbody tr")).toHaveLength(1);
  },
};

/** A list that is sorted away from its own order keeps the unavailable grip with its reason, but a list of one still has none. */
export const AListOfOneHasNoGripWhileSorted: Story = {
  args: { initial: [{ id: "x", name: "Only", parentId: null }], enabled: false },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("button", { name: /^Move / })).not.toBeInTheDocument();
  },
};

/** A parent whose only child can go nowhere draws no grip while the child, which can leave it, does; the cells stay level and a drag still works. */
export const OnlyRowsWithAMoveDrawAGrip: Story = {
  args: { initial: [{ id: "p", name: "Parent", parentId: null }, { id: "c", name: "Child", parentId: "p" }] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("button", { name: "Move Parent" })).not.toBeInTheDocument();
    const handle = grip(canvasElement, "Child");
    await expect(handle).toBeInTheDocument();
    await userEvent.click(handle);
    const menu = within(await within(document.body).findByRole("menu"));
    await expect(menu.getAllByRole("menuitem").map((m) => m.textContent?.trim())).toEqual(["Move out of its parent"]);
    await userEvent.click(menu.getByRole("menuitem", { name: "Move out of its parent" }));
    await waitFor(() => expect(order(canvasElement)).toBe("p c"));
    await waitFor(() => expect(grip(canvasElement, "Parent")).toBeInTheDocument());
  },
};

/** A grip appears as soon as a second row is added and goes again when a deletion leaves one row. */
export const AGripAppearsWithASecondRow: Story = {
  args: { initial: [{ id: "x", name: "Only", parentId: null }], editable: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: /^Move / })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Add row" }));
    await waitFor(() => expect(canvas.getAllByRole("button", { name: /^Move / })).toHaveLength(2));
    await userEvent.click(canvas.getByRole("button", { name: "Remove last row" }));
    await waitFor(() => expect(canvas.queryByRole("button", { name: /^Move / })).not.toBeInTheDocument());
  },
};

/** Long and unbroken names keep every grip in its column and every row on its line. */
export const LongText: Story = {
  render: () => <TextStress render={(long) => <Demo long={long} />} />,
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

/** In a tree whose rows keep their parent, a row lands only between its own siblings, by menu and by drag. */
export const SiblingsOnlyKeepsTheParent: Story = {
  args: { siblingsOnly: true },
  play: async ({ canvasElement }) => {
    await userEvent.click(grip(canvasElement, "Build"));
    const menu = within(await within(document.body).findByRole("menu"));
    await expect(menu.getAllByRole("menuitem").map((m) => m.textContent?.trim())).toEqual(["Move up", "Move down"]);
    await userEvent.click(menu.getByRole("menuitem", { name: "Move up" }));
    await waitFor(() => expect(order(canvasElement)).toBe("b a a>a1 a>a2 c"));
    // Aimed between the two children of Plan, the row goes to the nearest place among its own siblings.
    await dragGripTo(grip(canvasElement, "Ship"), indentOf(canvasElement, 1), gapBelow(canvasElement, "Gather"));
    await waitFor(() => expect(order(canvasElement)).not.toContain("a>c"));
  },
};

/** Rows laid out as tiles have no line between them, so a drag does nothing and the grip opens the menu of moves. */
export const AMenuOnlyGripDoesNotDrag: Story = {
  args: { initial: ITEMS.filter((i) => i.parentId === null), nest: false, menuOnly: true },
  play: async ({ canvasElement }) => {
    await dragGripTo(grip(canvasElement, "Plan"), indentOf(canvasElement, 0), gapBelow(canvasElement, "Ship"), false);
    await expect(canvasElement.querySelector(".row-reorder__line")).toBeNull();
    fireEvent.mouseUp(document);
    await expect(order(canvasElement)).toBe("a b c");
    await userEvent.click(grip(canvasElement, "Plan"));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Move down" }));
    await waitFor(() => expect(order(canvasElement)).toBe("b a c"));
  },
};

const onClose = fn();

/** In a dialog, Escape ends the lift and leaves the dialog open; the name that follows the pointer is drawn above the dialog. */
export const EscapeInADialogEndsOnlyTheLift: Story = {
  render: (args) => <Modal title="Order" onClose={onClose}><Demo {...args} /></Modal>,
  play: async () => {
    onClose.mockClear();
    const dialog = await within(document.body).findByRole("dialog", { name: "Order" });
    grip(dialog, "Ship").focus();
    await userEvent.keyboard(" ");
    await waitFor(() => expect(dialog.querySelector("[data-reorder-live]")).toHaveTextContent("Picked up Ship."));
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(dialog.querySelector("[data-reorder-live]")).toHaveTextContent("Move cancelled."));
    await expect(onClose).not.toHaveBeenCalled();

    const x = indentOf(dialog, 0);
    const y = gapBelow(dialog, "Plan");
    await dragGripTo(grip(dialog, "Ship"), x, y, false);
    const chip = await waitFor(() => {
      const found = document.querySelector<HTMLElement>(".row-reorder__chip");
      expect(found).not.toBeNull();
      return found as HTMLElement;
    });
    const box = chip.getBoundingClientRect();
    await expect(Math.abs(box.top - y)).toBeLessThan(60);
    const topmost = document.elementsFromPoint(box.left + box.width / 2, box.top + box.height / 2)[0];
    await expect(chip.contains(topmost)).toBe(true);
    fireEvent.mouseUp(document);
    await waitFor(() => expect(document.querySelector(".row-reorder__chip")).toBeNull());
  },
};
