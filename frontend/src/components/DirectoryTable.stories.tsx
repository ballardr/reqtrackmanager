import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import type { DirectoryColumn } from "./DirectoryTable";
import { DirectoryTable } from "./DirectoryTable";
import type { SortState } from "./sortState";
import { orphanedControlViolations } from "../testing/orphanedControls";
import { tableGroundViolations } from "../testing/tableGround";
import { buildPlace, buildPlacementsApi, PLACEMENTS_PROJECT_ID } from "../testing/placementsFixtures";
import { buildReference, buildReferencesApi } from "../testing/referencesFixtures";
import { expectOneLine } from "../testing/listTable";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { Badge } from "./Badge";
import { CellText } from "./CellText";

interface DemoRow {
  id: string;
  name: string;
  email: string;
  status: "active" | "invited";
  joined: string;
}

const ROWS: DemoRow[] = [
  { id: "u-alex", name: "Alex Morgan", email: "alex@example.com", status: "active", joined: "2026-01-14" },
  { id: "u-priya", name: "Priya Shah", email: "priya@example.com", status: "active", joined: "2026-03-02" },
  { id: "u-jordan", name: "Jordan Lee", email: "jordan@example.com", status: "invited", joined: "2026-08-20" },
];

const COLUMNS: DirectoryColumn<DemoRow>[] = [
  { key: "name", label: "Name", sortable: true, render: (row) => row.name },
  { key: "email", label: "Email", sortable: true, render: (row) => row.email },
  {
    key: "status",
    label: "Status",
    // Deliberately not sortable — a badge column has no natural order, per
    // style guide "Pattern: sortable column header".
    render: (row) => <Badge>{row.status === "active" ? "Active" : "Invited"}</Badge>,
  },
];

const meta: Meta<typeof DirectoryTable<DemoRow>> = {
  title: "Components/DirectoryTable",
  component: DirectoryTable,
  decorators: [
    (Story) => (
      <MemoryRouter>
        <Story />
      </MemoryRouter>
    ),
  ],
  args: {
    ariaLabel: "Demo directory",
    columns: COLUMNS,
    rows: ROWS,
    rowKey: (row: DemoRow) => row.id,
    emptyState: <p className="text-muted">No rows yet.</p>,
  },
};
export default meta;

type Story = StoryObj<typeof DirectoryTable<DemoRow>>;

/** A live sort demo: two sortable columns (Name, Email) and one non-sortable badge column (Status); a header
 * click cycles `aria-sort` via `SortableHeader`/`cycleSort`, and the table never sorts `rows` itself. */
function SortDemo() {
  const [sort, setSort] = useState<SortState | null>(null);
  const sorted = sort
    ? [...ROWS].sort((a, b) => {
        const dir = sort.direction === "asc" ? 1 : -1;
        const av = sort.key === "name" ? a.name : a.email;
        const bv = sort.key === "name" ? b.name : b.email;
        return av.localeCompare(bv) * dir;
      })
    : ROWS;
  return (
    <DirectoryTable
      ariaLabel="Demo directory"
      columns={COLUMNS}
      rows={sorted}
      rowKey={(row) => row.id}
      sort={sort}
      onSort={(key) => {
        setSort((current) => {
          if (!current || current.key !== key) return { key, direction: "asc" };
          if (current.direction === "asc") return { key, direction: "desc" };
          return null;
        });
      }}
      emptyState={<p className="text-muted">No rows yet.</p>}
    />
  );
}

export const BasicSortableTable: Story = {
  render: () => <SortDemo />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    // Non-sortable Status column renders as a plain columnheader, no button.
    await expect(canvas.getByRole("columnheader", { name: "Status" })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Status" })).not.toBeInTheDocument();

    const nameHeader = canvas.getByRole("button", { name: "Name" });
    await expect(nameHeader.closest("th")).toHaveAttribute("aria-sort", "none");
    await userEvent.click(nameHeader);
    await expect(nameHeader.closest("th")).toHaveAttribute("aria-sort", "ascending");

    const rows = canvas.getAllByRole("row").slice(1); // drop the header row
    await expect(within(rows[0]).getByText("Alex Morgan")).toBeInTheDocument();
  },
};

/** A list that marks rows names them with `rowExtras`: a class and an id the page finds under the pointer. */
export const RowExtrasMarkARowWithAClassAndAnId: Story = {
  render: () => (
    <DirectoryTable
      ariaLabel="Marked rows" columns={COLUMNS} rows={ROWS} rowKey={(r) => r.id}
      rowExtras={(r) => ({ rowId: r.id, className: r.id === "u-priya" ? "marked" : undefined })}
      emptyState={<p>None</p>}
    />
  ),
  play: async ({ canvasElement }) => {
    const rows = canvasElement.querySelectorAll("tbody tr");
    await expect(rows[0]).toHaveAttribute("data-row-id", "u-alex");
    await expect(rows[1]).toHaveClass("marked");
    await expect(rows[0]).not.toHaveClass("marked");
  },
};

/** `rowDetails` draws a panel in a row of its own under a record's row, starting level with the named column. */
export const RowDetailsOpenUnderARowFromANamedColumn: Story = {
  render: () => (
    <DirectoryTable
      ariaLabel="With details" columns={COLUMNS} rows={ROWS} rowKey={(r) => r.id} emptyState={<p>None</p>}
      rowDetails={{ from: "email", render: (r) => (r.id === "u-priya" ? <p>Settings of {r.name}</p> : null) }}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const panel = canvas.getByText("Settings of Priya Shah").closest("tr")!;
    await expect(panel).toHaveClass("directory-table-details");
    await expect(panel.previousElementSibling).toContainElement(canvas.getByText("Priya Shah"));
    await expect(canvasElement.querySelectorAll(".directory-table-details")).toHaveLength(1);
    const email = canvas.getByRole("columnheader", { name: "Email" }).getBoundingClientRect();
    await expect(Math.abs(panel.children[1].getBoundingClientRect().left - email.left)).toBeLessThan(1);
    await expect(panel.children[1]).toHaveAttribute("colspan", "2");
  },
};

/** `groupHeading` draws one heading row before each run of rows in the same group, spanning every column. */
export const GroupHeadingsNameEachRunOfRows: Story = {
  render: () => (
    <DirectoryTable
      ariaLabel="Grouped" columns={COLUMNS} rows={[...ROWS].sort((a, b) => a.status.localeCompare(b.status))} rowKey={(r) => r.id}
      emptyState={<p>None</p>} groupHeading={(r) => (r.status === "active" ? "Active people" : "Invited people")}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const headings = Array.from(canvasElement.querySelectorAll(".directory-table-group > th"));
    await expect(headings.map((h) => h.textContent)).toEqual(["Active people", "Invited people"]);
    await expect(headings[0]).toHaveAttribute("colspan", "3");
    await expect(headings[0].closest("tr")?.nextElementSibling).toContainElement(canvas.getByText("Alex Morgan"));
    await expect(headings[1].closest("tr")?.nextElementSibling).toContainElement(canvas.getByText("Jordan Lee"));
  },
};

/** Each cell after the first carries its column's text label, which the stacked phone layout draws above the value. */
export const CellsAfterTheFirstCarryTheirColumnLabel: Story = {
  render: () => <SortDemo />,
  play: async ({ canvasElement }) => {
    const row = within(canvasElement).getAllByRole("row")[1];
    const cells = Array.from(row.querySelectorAll("td"));
    await expect(cells[0]).not.toHaveAttribute("data-label");
    await expect(cells[1]).toHaveAttribute("data-label", "Email");
  },
};

function HeaderActionDemo() {
  const [sort, setSort] = useState<SortState | null>(null);
  const [pressed, setPressed] = useState(0);
  const columns: DirectoryColumn<DemoRow>[] = [
    { ...COLUMNS[0], headerAction: <button type="button" aria-label="Name settings" onClick={() => setPressed((n) => n + 1)}>⚙</button> },
    { ...COLUMNS[2], headerAction: <button type="button" aria-label="Status settings">⚙</button> },
  ];
  return (
    <>
      <DirectoryTable
        ariaLabel="Demo directory" columns={columns} rows={ROWS} rowKey={(r) => r.id} sort={sort}
        onSort={(key) => setSort((s) => (s?.key === key ? null : { key, direction: "asc" }))} emptyState={null}
      />
      <output aria-label="Pressed">{pressed}</output>
    </>
  );
}

/** A column can carry its own control (a settings gear) beside its header: a sibling of the sort button,
 * so pressing it never sorts, and for a plain header it sits beside the text. */
/** A Components column appears when a row on the page is placed, with one read for the whole page. */
export const ComponentsColumnShowsWhereRowsArePlaced: Story = {
  args: {
    placements: {
      projectId: PLACEMENTS_PROJECT_ID, artefactType: "pain_point", rowId: (row: DemoRow) => row.id,
      api: buildPlacementsApi(undefined, {
        page: fn(async () => ({ "u-alex": [buildPlace("c-hw", "k-cool"), buildPlace("c-sw")] })),
      }),
    },
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("columnheader", { name: "Components" })).toBeInTheDocument();
    await expect(canvas.getByText("Hardware / Cooling, Software")).toBeInTheDocument();
    await expect(args.placements!.api!.page).toHaveBeenCalledTimes(1);
    await expect(args.placements!.api!.page).toHaveBeenCalledWith(PLACEMENTS_PROJECT_ID, "pain_point", ["u-alex", "u-priya", "u-jordan"]);
  },
};

/** A row whose record is not stored yet (made in the browser) is left out of the page read. */
export const ComponentsReadSkipsRowsNotStoredYet: Story = {
  args: {
    placements: {
      projectId: PLACEMENTS_PROJECT_ID, artefactType: "pain_point", rowId: (row: DemoRow) => row.id,
      stored: (row: DemoRow) => row.id !== "u-priya",
      api: buildPlacementsApi(undefined, { page: fn(async () => ({ "u-alex": [buildPlace("c-sw")] })) }),
    },
  },
  play: async ({ canvasElement, args }) => {
    await expect(await within(canvasElement).findByRole("columnheader", { name: "Components" })).toBeInTheDocument();
    await expect(args.placements!.api!.page).toHaveBeenCalledWith(PLACEMENTS_PROJECT_ID, "pain_point", ["u-alex", "u-jordan"]);
  },
};

/** No column when nothing on the page is placed, so a project that does not use components sees nothing new. */
export const NoComponentsColumnWhenNothingIsPlaced: Story = {
  args: {
    placements: {
      projectId: PLACEMENTS_PROJECT_ID, artefactType: "pain_point", rowId: (row: DemoRow) => row.id,
      api: buildPlacementsApi(),
    },
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(args.placements!.api!.page).toHaveBeenCalled());
    await expect(canvas.queryByRole("columnheader", { name: "Components" })).not.toBeInTheDocument();
  },
};

/** An External references column appears when a row on the page has a reference; a key with a link opens the item. */
export const ReferencesColumnShowsTheOutsideItemsOfRows: Story = {
  args: {
    placements: {
      projectId: PLACEMENTS_PROJECT_ID, artefactType: "pain_point", rowId: (row: DemoRow) => row.id,
      api: buildPlacementsApi(),
      referencesApi: buildReferencesApi(undefined, {
        page: fn(async () => ({ "u-alex": [buildReference(), buildReference({ key: "REQ-9", link: null }, "s-doors")] })),
      }),
    },
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("columnheader", { name: "External references" })).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "Open Jira: PROJ-1 in a new tab" })).toHaveAttribute("href", "https://tracker.example/browse/PROJ-1");
    await expect(canvas.getByText(/DOORS:/)).toBeInTheDocument();
    await expect(args.placements!.referencesApi!.page).toHaveBeenCalledWith(PLACEMENTS_PROJECT_ID, "pain_point", ["u-alex", "u-priya", "u-jordan"]);
  },
};

/** No column when no row has a reference. */
export const NoReferencesColumnWhenNothingIsReferenced: Story = {
  args: {
    placements: {
      projectId: PLACEMENTS_PROJECT_ID, artefactType: "pain_point", rowId: (row: DemoRow) => row.id,
      api: buildPlacementsApi(), referencesApi: buildReferencesApi(),
    },
  },
  play: async ({ canvasElement, args }) => {
    await waitFor(() => expect(args.placements!.referencesApi!.page).toHaveBeenCalled());
    await expect(within(canvasElement).queryByRole("columnheader", { name: "External references" })).not.toBeInTheDocument();
  },
};

export const HeaderActionDoesNotSort: Story = {
  render: () => <HeaderActionDemo />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const gear = canvas.getByRole("button", { name: "Name settings" });
    // The gear is beside the sort button, not inside it.
    await expect(gear.closest("button.th-sort")).toBeNull();
    await userEvent.click(gear);
    await expect(canvas.getByLabelText("Pressed")).toHaveTextContent("1");
    await expect(canvas.getByRole("columnheader", { name: /Name/ })).toHaveAttribute("aria-sort", "none");
    await expect(canvas.getByRole("button", { name: "Status settings" })).toBeInTheDocument();
  },
};

/** `onRowClick` renders the first column's content as a real `<button>` —
 * keyboard-operable, and firing the caller's callback with the clicked
 * row, not the whole `<tr>`. */
export const OnRowClickMakesFirstCellAButton: Story = {
  args: { onRowClick: fn() },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const trigger = canvas.getByRole("button", { name: "Alex Morgan" });
    await userEvent.click(trigger);
    await expect(args.onRowClick).toHaveBeenCalledWith(ROWS[0]);
    // Other columns in the same row stay plain, non-interactive text.
    await expect(canvas.queryByRole("button", { name: "alex@example.com" })).not.toBeInTheDocument();
  },
};

/** `rowHref` renders the first column's content as a real `<Link>` instead
 * — bookmarkable/deep-linkable, unlike a click handler. */
export const RowHrefMakesFirstCellALink: Story = {
  args: { rowHref: (row: DemoRow) => `/users/${row.id}` },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const link = canvas.getByRole("link", { name: "Alex Morgan" });
    await expect(link).toHaveAttribute("href", "/users/u-alex");
  },
};

/** `rowHref` wins if a caller somehow passes both — see the component's
 * own docstring for why. */
export const RowHrefTakesPriorityOverOnRowClick: Story = {
  args: { rowHref: (row: DemoRow) => `/users/${row.id}`, onRowClick: fn() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("link", { name: "Alex Morgan" })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Alex Morgan" })).not.toBeInTheDocument();
  },
};

/** Neither `onRowClick` nor `rowHref` set — every cell, including the
 * first column, is plain non-interactive text (Server Admin's Access
 * Review, which has no per-row detail panel). */
export const NeitherOnRowClickNorRowHref: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("cell", { name: "Alex Morgan" })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Alex Morgan" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: "Alex Morgan" })).not.toBeInTheDocument();
  },
};

/** No rows at all — the caller's `emptyState` renders in place of the
 * table entirely, not an empty `<table>` with a header row and no body. */
export const EmptyState: Story = {
  args: { rows: [], emptyState: <p className="text-muted">No members match this search.</p> },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("No members match this search.")).toBeInTheDocument();
    await expect(canvas.queryByRole("table")).not.toBeInTheDocument();
  },
};

/** More rows loaded than `total` — `LoadMoreButton` appears below the
 * table and calls `onLoadMore` on click, the same contract that component
 * already establishes elsewhere in the app. */
export const PaginatedWithLoadMore: Story = {
  args: { total: 45, onLoadMore: fn() },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const loadMore = canvas.getByRole("button", { name: /Load more/i });
    await expect(loadMore).toHaveTextContent("3/45");
    await userEvent.click(loadMore);
    await expect(args.onLoadMore).toHaveBeenCalledOnce();
  },
};

/** `total` already met by the loaded `rows` — no `LoadMoreButton` at all,
 * matching that component's own "loaded >= total renders nothing" rule. */
export const NoLoadMoreOnceFullyLoaded: Story = {
  args: { total: ROWS.length, onLoadMore: fn() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: /Load more/i })).not.toBeInTheDocument();
  },
};

export const LightTheme: Story = { globals: { theme: "light" } };
export const DarkTheme: Story = { globals: { theme: "dark" } };

/** A 200-character name and a 40-character status name: the pill stays a pill and no control drops to a new line. */
export const LongCellsKeepPillsAndControlsTidy: Story = {
  args: {
    rows: [{
      id: "u-long", name: "An exceptionally long person name that keeps going well past any sensible single line ".repeat(2),
      email: "long@example.com", status: "active", joined: "2026-01-01",
    }],
    columns: [
      COLUMNS[0], COLUMNS[1],
      { key: "status", label: "Status", render: () => <Badge tone="info">A forty-character status name goes here</Badge> },
    ],
  },
  play: async ({ canvasElement }) => {
    await expect(orphanedControlViolations(canvasElement)).toEqual([]);
  },
};

/** The selection demo: the caller owns the chosen keys; one row cannot be selected and shows no box, or a disabled one when the
 * list gives a reason. */
function SelectionDemo({ onChange, reason }: { onChange: (next: Set<string>) => void; reason?: string }) {
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  return (
    <DirectoryTable
      ariaLabel="Demo directory" columns={COLUMNS} rows={ROWS} rowKey={(row) => row.id}
      emptyState={<p className="text-muted">No rows yet.</p>}
      selection={{
        selected, label: (row) => `Select ${row.name}`, selectable: (row) => row.id !== "u-jordan", notSelectableReason: reason,
        onChange: (next) => { setSelected(next); onChange(next); },
      }}
    />
  );
}

export const SelectionColumnSelectsRowsAndTheHeaderSelectsAllThatCanBe: Story = {
  render: () => <SelectionDemo onChange={selectionChanged} />,
  play: async ({ canvasElement }) => {
    selectionChanged.mockClear();
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("checkbox", { name: "Select Jordan Lee" })).toBeNull();
    await userEvent.click(canvas.getByRole("checkbox", { name: "Select Alex Morgan" }));
    await expect(selectionChanged).toHaveBeenLastCalledWith(new Set(["u-alex"]));
    await expect((canvas.getByRole("checkbox", { name: "Select all rows" }) as HTMLInputElement).indeterminate).toBe(true);
    await userEvent.click(canvas.getByRole("checkbox", { name: "Select all rows" }));
    await expect(selectionChanged).toHaveBeenLastCalledWith(new Set(["u-alex", "u-priya"]));
    await userEvent.click(canvas.getByRole("checkbox", { name: "Select all rows" }));
    await expect(selectionChanged).toHaveBeenLastCalledWith(new Set());
  },
};

const selectionChanged = fn();

/** A row that cannot be selected says why: a disabled box with the reason as its tooltip, which the header box passes over. */
export const ARowThatCannotBeSelectedSaysWhy: Story = {
  render: () => <SelectionDemo onChange={selectionChanged} reason="This record belongs to another project." />,
  play: async ({ canvasElement }) => {
    selectionChanged.mockClear();
    const canvas = within(canvasElement);
    const box = canvas.getByRole("checkbox", { name: "Select Jordan Lee" });
    await expect(box).toBeDisabled();
    await userEvent.hover(box.parentElement!);
    await expect(await within(document.body).findByText("This record belongs to another project.")).toBeVisible();
    await userEvent.click(canvas.getByRole("checkbox", { name: "Select all rows" }));
    await expect(selectionChanged).toHaveBeenLastCalledWith(new Set(["u-alex", "u-priya"]));
  },
};

/**
 * Long text in several cells of several rows: a 200-character name, a 60-character word and a long email in a
 * table that also holds a badge and a button. The columns stay in line, nothing overflows the table and the
 * button stays on its row.
 */
export const LongText: Story = {
  render: () => (
    <TextStress
      width={520}
      render={(long) => (
        <DirectoryTable<DemoRow>
          ariaLabel="Long text directory"
          rowKey={(row) => row.id}
          emptyState={null}
          rows={[
            { id: "a", name: stressText(long, "Alex Morgan"), email: stressText(long, "alex@example.com", "word"), status: "active", joined: "2026-01-14" },
            { id: "b", name: "Priya Shah", email: "priya@example.com", status: "invited", joined: "2026-03-02" },
            { id: "c", name: stressText(long, "Jordan Lee", "word"), email: stressText(long, "jordan@example.com", "summary"), status: "active", joined: "2026-08-20" },
          ]}
          columns={[
            { key: "name", label: "Name", sortable: true, render: (row) => <CellText lines={2}>{row.name}</CellText> },
            { key: "email", label: "Email", sortable: true, render: (row) => <CellText lines={2}>{row.email}</CellText> },
            { key: "status", label: "Status", render: (row) => <Badge>{row.status === "active" ? "Active" : "Invited"}</Badge> },
            { key: "actions", label: "", render: (row) => <button className="btn" aria-label={`Edit ${row.id}`}>Edit</button> },
          ]}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

/** The demo columns as two-line rows: Name spans both lines; Email sits over Joined, and Status over the button. */
const LINE_COLUMNS: DirectoryColumn<DemoRow>[] = [
  { key: "name", label: "Name", sortable: true, render: (row) => <CellText lines={2}>{row.name}</CellText> },
  { key: "email", label: "Email", sortable: true, tier: { slot: 0, line: "upper" }, render: (row) => <CellText lines={2}>{row.email}</CellText> },
  { key: "status", label: "Status", tier: { slot: 1, line: "upper" }, render: (row) => <Badge>{row.status === "active" ? "Active" : "Invited"}</Badge> },
  { key: "joined", label: "Joined", sortable: true, tier: { slot: 0, line: "lower" }, render: (row) => row.joined },
  { key: "actions", label: "Actions", tier: { slot: 1, line: "lower" }, render: (row) => <button className="btn" aria-label={`Edit ${row.id}`}>Edit</button> },
];

/**
 * Columns with a `tier` make two-line rows: one `<tbody>` a record, each cell naming its header, and the selection box
 * and the row link spanning both lines.
 */
export const TwoLineRows: Story = {
  render: (args) => (
    <DirectoryTable
      {...args} columns={LINE_COLUMNS} rowHref={(row) => `/users/${row.id}`} onSort={fn()}
      selection={{ selected: new Set(), onChange: fn(), label: (row) => `Select ${row.name}` }}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = canvas.getByRole("table");
    await expect(table.querySelectorAll("tbody")).toHaveLength(3);
    await expect(table.querySelectorAll("thead tr")).toHaveLength(2);
    await expect(canvas.getAllByRole("checkbox", { name: /^Select Alex/ })[0].closest("td")).toHaveAttribute("rowspan", "2");
    await expect(canvas.getByRole("link", { name: "Alex Morgan" }).closest("td")).toHaveAttribute("rowspan", "2");
    const joined = canvas.getByRole("columnheader", { name: "Joined" });
    const cell = canvas.getByText("2026-01-14").closest("td")!;
    await expect(cell).toHaveAttribute("headers", joined.id);
    await expect(cell).toHaveAttribute("data-label", "Joined");
    await expect(Math.round(cell.getBoundingClientRect().left)).toBe(Math.round(canvas.getByText("alex@example.com").closest("td")!.getBoundingClientRect().left));
  },
};

/** An outer column with `alignTop` starts level with the upper line; the others stand level with the middle of the record. */
export const AnOuterColumnCanStartLevelWithTheUpperLine: Story = {
  render: (args) => (
    <DirectoryTable
      {...args} onSort={fn()}
      columns={LINE_COLUMNS.map((c) => (c.key === "name" ? { ...c, alignTop: true, render: () => <input className="input" aria-label="Name field" /> } : c))}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const first = canvas.getAllByRole("textbox", { name: "Name field" })[0].closest("td")!;
    await expect(getComputedStyle(first).verticalAlign).toBe("top");
    await expect(Math.abs(first.getBoundingClientRect().top - canvas.getAllByText("alex@example.com")[0].closest("td")!.getBoundingClientRect().top)).toBeLessThan(1);
  },
};

/** In less than 49rem of room the two-line rows stack as cards, each cell captioned with its column. */
export const TwoLineRowsStackInANarrowRoom: Story = {
  render: (args) => (
    <div style={{ width: 500 }}>
      <DirectoryTable
        {...args} columns={LINE_COLUMNS} onSort={fn()}
        stackedSort={{ onChange: fn(), defaultLabel: "Given order", defaultHelp: "Given order: as listed." }}
      />
    </div>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("columnheader")).not.toBeInTheDocument();
    await expect(canvas.getByRole("combobox", { name: "Sort by" })).toHaveDisplayValue("Given order");
    const cell = canvas.getByText("2026-01-14").closest("td")!;
    await expect(getComputedStyle(cell).display).toBe("block");
    await expect(getComputedStyle(cell, "::before").content).toBe('"Joined"');
  },
};

/** With no slot holding two fields the rows are one line. */
export const TiersWithOneFieldEachAreOneLine: Story = {
  render: (args) => <DirectoryTable {...args} columns={LINE_COLUMNS.filter((c) => c.tier?.line !== "lower")} />,
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table");
    await expect(table.querySelectorAll("thead tr")).toHaveLength(1);
    await expect(within(table).getAllByRole("row")).toHaveLength(4);
  },
};

/** Long text in several cells of two-line rows does not change the shape of the table. */
export const TwoLineRowsLongText: Story = {
  render: (args) => (
    <TextStress
      width={820}
      render={(long) => (
        <DirectoryTable
          {...args} columns={LINE_COLUMNS}
          rows={[
            { ...ROWS[0], name: stressText(long, ROWS[0].name), email: stressText(long, ROWS[0].email, "word") },
            ROWS[1],
            { ...ROWS[2], name: stressText(long, ROWS[2].name, "word"), email: stressText(long, ROWS[2].email, "summary") },
          ]}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

/**
 * A column with `minWidth` holds that floor and stays at the left edge when the table scrolls sideways (sortable or
 * plain header alike); a `hideBelow` column drops while the table has under 40rem of room and returns when it has more.
 */
const floorAndDrop = (width: number): Story => ({
  render: (args) => (
    <div style={{ width }}>
      <DirectoryTable
        {...args}
        columns={[
          { key: "name", label: "Name", sortable: true, minWidth: "12rem", render: (row) => row.name },
          { key: "email", label: "Email", hideBelow: true, render: (row) => row.email },
          { key: "joined", label: "Joined", sortable: true, hideBelow: true, render: (row) => row.joined },
        ]}
        onSort={fn()}
      />
    </div>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const name = canvas.getByRole("columnheader", { name: "Name" });
    await expect(name.getBoundingClientRect().width).toBeGreaterThanOrEqual(12 * 16 - 1);
    await expect(name).toHaveClass("directory-table-floor");
    await expect(getComputedStyle(name).position).toBe("sticky");
    const dropped = width < 40 * 16;
    await expect(canvas.queryAllByRole("columnheader", { name: "Email" })).toHaveLength(dropped ? 0 : 1);
    await expect(canvas.queryAllByRole("columnheader", { name: "Joined" })).toHaveLength(dropped ? 0 : 1);
  },
});

/** Under 40rem of room the `hideBelow` columns are dropped and Name keeps its floor. */
export const FloorWidthAndNarrowDrop: Story = floorAndDrop(500);
/** With room to spare every column is drawn. */
export const FloorWidthAndRoomyTable: Story = floorAndDrop(900);

const GROUND_COLUMNS: DirectoryColumn<DemoRow>[] = [
  { key: "name", label: "Name", minWidth: "12rem", render: (row) => row.name },
  { key: "email", label: "Email", render: (row) => row.email },
];

/** The first, sticky column keeps an opaque fill that matches what is behind the table: the page, or the surface of a card. */
export const FloorColumnTakesItsGround: Story = {
  render: (args) => (
    <div>
      <div data-testid="on-page">
        <DirectoryTable {...args} columns={GROUND_COLUMNS} />
      </div>
      <div className="card" data-testid="on-card">
        <DirectoryTable {...args} columns={GROUND_COLUMNS} />
      </div>
    </div>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const nameCell = (testId: string) => within(canvas.getByTestId(testId)).getAllByRole("cell")[0];
    await expect(getComputedStyle(nameCell("on-page")).backgroundColor).toBe(getComputedStyle(document.body).backgroundColor);
    await expect(getComputedStyle(nameCell("on-card")).backgroundColor).toBe(getComputedStyle(canvas.getByTestId("on-card")).backgroundColor);
    await expect(tableGroundViolations(canvasElement)).toEqual([]);
  },
};

/** The check reports a cell that paints the card surface on the page, and not the same cell inside a card. */
export const WhiteCellOffACardIsReported: Story = {
  parameters: { tableGroundMayDiffer: "shows the defect the check must report" },
  render: () => (
    <div>
      <table data-testid="on-page">
        <tbody>
          <tr><td style={{ background: "var(--color-surface)" }}>White on the page</td></tr>
        </tbody>
      </table>
      <div className="card">
        <table data-testid="on-card">
          <tbody>
            <tr><td style={{ background: "var(--color-surface)" }}>White on a card</td></tr>
          </tbody>
        </table>
      </div>
    </div>
  ),
  play: async ({ canvasElement }) => {
    const reported = tableGroundViolations(canvasElement);
    await expect(reported).toHaveLength(1);
    await expect(reported[0]).toContain("White on the page");
  },
};

/** A record code stays on one line in a table too narrow for its columns, whatever key its list gives the column; the text beside it wraps. */
export const ACodeStaysOnOneLine: Story = {
  render: () => (
    <div style={{ width: 320 }}>
      {(["code", "unique_code"] as const).map((key) => (
        <DirectoryTable<{ id: string; code: string; name: string }>
          key={key} ariaLabel={key} rowKey={(row) => row.id} emptyState={null}
          rows={[{ id: "1", code: "F3IDLONGCO-DGM-0001", name: "Site-wide control network for the northern pumping station" }]}
          columns={[
            { key: "name", label: "Name", render: (row) => row.name },
            { key, label: "Code", render: (row) => row.code },
          ]}
        />
      ))}
    </div>
  ),
  play: async ({ canvasElement }) => {
    for (const cell of within(canvasElement).getAllByRole("cell", { name: "F3IDLONGCO-DGM-0001" })) {
      const range = document.createRange();
      range.selectNodeContents(cell);
      await expect(range.getClientRects()).toHaveLength(1);
    }
  },
};

/** A calendar date stays on one line in a squeezed table, whether the cell is the bare date or an element around it. */
export const ADateStaysOnOneLineInsideAnElement: Story = {
  args: {
    columns: [
      { key: "email", label: "Email", render: (row: DemoRow) => <CellText lines={2}>{`${row.email} `.repeat(6)}</CellText> },
      { key: "joined", label: "Joined", render: (row: DemoRow) => <span className="text-muted">{row.joined}</span> },
      { key: "seen", label: "Last seen", render: (row: DemoRow) => row.joined },
    ],
  },
  decorators: [(Story) => <div style={{ width: 230 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    for (const date of within(canvasElement).getAllByText("2026-01-14")) {
      await expect(date.closest("td")).toHaveClass("directory-table-date");
      await expectOneLine(date);
    }
  },
};
