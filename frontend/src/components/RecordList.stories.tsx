import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { withRouter } from "../testing/storybook-helpers";
import { ActionMenu } from "./ActionMenu";
import { Badge } from "./Badge";
import type { DirectoryColumn } from "./DirectoryTable";
import { RecordList } from "./RecordList";
import type { ViewMode } from "./ViewToggle";

interface Item { id: string; code: string; name: string; type: string; owner: string; locked?: boolean }

const ITEMS: Item[] = [
  { id: "1", code: "DGM-001", name: "Site-wide control network", type: "Block diagram", owner: "Control systems" },
  { id: "2", code: "DGM-002", name: "Pump start sequence", type: "State machine diagram", owner: "Robin Hale" },
  { id: "3", code: "DGM-003", name: "Shared switchboard", type: "Block diagram", owner: "Electrical", locked: true },
];
const LONG_ITEMS: Item[] = ITEMS.map((item) => ({
  ...item, code: stressText(true, item.code, "code"), name: stressText(true, item.name), type: stressText(true, item.type, "word"), owner: stressText(true, item.owner, "word"),
}));

const COLUMNS: DirectoryColumn<Item>[] = [
  { key: "code", label: "Code", sortable: true, render: (row) => row.code },
  { key: "name", label: "Name", sortable: true, render: (row) => row.name },
  { key: "type", label: "Type", render: (row) => row.type },
  { key: "owner", label: "Owner", render: (row) => row.owner },
  { key: "status", label: "Status", render: () => <Badge tone="info">Active</Badge> },
  { key: "actions", label: "", render: (row) => <ActionMenu triggerLabel={`Actions for ${row.code}`} items={[{ label: "Delete", onSelect: () => undefined }]} /> },
];

/** The list with its view and selection held here, as a page holds them. */
function Demo({ rows = ITEMS, columns = COLUMNS, initial = "list", grid, tree, matrix }: { rows?: Item[]; columns?: DirectoryColumn<Item>[]; initial?: ViewMode; grid?: boolean; tree?: boolean; matrix?: boolean }) {
  const view = useState<ViewMode>(initial);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  return (
    <RecordList<Item>
      view={view} tile={{ name: (row) => row.name }} grid={grid && <p>Edit grid</p>} tree={tree && <p>Tree of diagrams</p>} matrix={matrix && <p>Matrix of diagrams</p>}
      toolbar={selected.size > 0 && `${selected.size} selected`}
      ariaLabel="Diagrams" columns={columns} rows={rows} rowKey={(row) => row.id} rowHref={(row) => `/diagrams/${row.id}`}
      emptyState={<p>No diagrams match these filters.</p>}
      selection={{
        selected, onChange: setSelected, label: (row) => `Select ${row.code}`, selectable: (row) => !row.locked,
        notSelectableReason: "Belongs to another project.", allLabel: "Select all diagrams",
      }}
    />
  );
}

const meta: Meta<typeof Demo> = { title: "Components/RecordList", component: Demo, decorators: [withRouter("/diagrams")] };
export default meta;
type Story = StoryObj<typeof Demo>;

/** The table is the default, and the toggle draws the same rows as tiles; the selection holds across the change. */
export const TableAndTilesShowTheSameRows: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("table", { name: "Diagrams" })).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "List view" })).toHaveAttribute("aria-pressed", "true");
    await expect(canvas.queryByRole("button", { name: "Grid view" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("checkbox", { name: "Select DGM-001" }));
    await userEvent.click(canvas.getByRole("button", { name: "Tile view" }));
    await expect(canvas.queryByRole("table")).not.toBeInTheDocument();
    const tiles = canvas.getByRole("group", { name: "Diagrams" });
    await expect(within(tiles).getAllByRole("link")).toHaveLength(3);
    await expect(within(tiles).getByRole("link", { name: "Pump start sequence" })).toHaveAttribute("href", "/diagrams/2");
    await expect(within(tiles).getByText("State machine diagram")).toBeInTheDocument();
    await expect(within(tiles).getAllByText("Active")).toHaveLength(3);
    await expect(within(tiles).getByRole("checkbox", { name: "Select DGM-001" })).toBeChecked();
    await expect(within(tiles).getByRole("checkbox", { name: "Select DGM-003" })).toBeDisabled();
    await userEvent.click(canvas.getByRole("checkbox", { name: "Select all diagrams" }));
    await expect(canvas.getByText("2 selected")).toBeInTheDocument();
  },
};

/** The row menu is on the tile, and a column the person hid is on neither view. */
export const ATileFollowsTheShownColumns: Story = {
  args: { initial: "tiles", columns: COLUMNS.filter((column) => column.key !== "owner") },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: "Actions for DGM-001" })).toBeInTheDocument();
    await expect(canvas.queryByText("Owner")).not.toBeInTheDocument();
    await expect(canvas.queryByText("Control systems")).not.toBeInTheDocument();
  },
};

/** A list with an edit grid offers it as a third view. */
export const AnEditGridIsAThirdView: Story = {
  args: { grid: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Grid view" }));
    await expect(canvas.getByText("Edit grid")).toBeInTheDocument();
    await expect(canvas.queryByRole("table")).not.toBeInTheDocument();
  },
};

/** A tree and a matrix of the same rows are views of the one toggle. */
export const TreeAndMatrixAreViewsOfTheOneToggle: Story = {
  args: { tree: true, matrix: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Tree view" }));
    await expect(canvas.getByText("Tree of diagrams")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Matrix view" }));
    await expect(canvas.getByText("Matrix of diagrams")).toBeInTheDocument();
    await expect(canvas.queryByRole("table")).not.toBeInTheDocument();
    await expect(canvas.queryByRole("tab")).not.toBeInTheDocument();
  },
};

/** A remembered grid view is read as the table for a person who is offered no grid. */
export const ARememberedGridWithoutTheRightIsTheTable: Story = {
  args: { initial: "grid" },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("table", { name: "Diagrams" })).toBeInTheDocument();
  },
};

/** Nothing to show reads the same in either view. */
export const EmptyTiles: Story = {
  args: { rows: [], initial: "tiles" },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("No diagrams match these filters.")).toBeInTheDocument();
  },
};

/** Long and unbroken text in every value keeps each tile inside its track, at 375px and beside another tile. */
const longTextAt = (width: number): Story => ({
  render: () => <TextStress width={width} render={(long) => <Demo rows={long ? LONG_ITEMS : ITEMS} initial="tiles" />} />,
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
    for (const grid of canvasElement.querySelectorAll(".tile-grid")) await expect(grid.scrollWidth).toBeLessThanOrEqual(grid.clientWidth);
  },
});
export const LongText: Story = longTextAt(760);
export const LongTextNarrow: Story = longTextAt(375);
