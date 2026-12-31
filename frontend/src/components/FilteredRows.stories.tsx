import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { buildUser, withStatefulAuth } from "../testing/storybook-helpers";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { CellText } from "./CellText";
import { DirectoryTable } from "./DirectoryTable";
import { FilteredRows } from "./FilteredRows";

interface Exempt { id: string; project: string; code: string; effect: "Allowed" | "Not allowed"; kinds: string[] }

const ROWS: Exempt[] = [
  { id: "1", project: "Harbour crossing", code: "HAR", effect: "Allowed", kinds: ["approval"] },
  { id: "2", project: "Signalling upgrade", code: "SIG", effect: "Not allowed", kinds: ["approval", "review"] },
  { id: "3", project: "Depot refit", code: "DEP", effect: "Allowed", kinds: ["review"] },
];

/** A table of projects with a search, a filter with one value per row and one with several. */
function Interactive({ rows = ROWS, searchAbove, long = false }: { rows?: Exempt[]; searchAbove?: number; long?: boolean }) {
  const [search, setSearch] = useState("");
  const [effect, setEffect] = useState("");
  const [kind, setKind] = useState("");
  return (
    <FilteredRows
      sectionKey="story" rows={rows} noun="projects" search={search} onSearch={setSearch} searchAbove={searchAbove}
      searchPlaceholder="Search by project or code" searchText={(row) => [row.project, row.code]}
      choices={[
        {
          key: "effect", label: "Effect", allLabel: "Any", value: effect, onChange: setEffect, of: (row) => row.effect,
          options: [{ value: "Allowed", label: "Allowed" }, { value: "Not allowed", label: "Not allowed" }],
        },
        {
          key: "kind", label: "Kind", allLabel: "All kinds", value: kind, onChange: setKind, of: (row) => row.kinds,
          options: [{ value: "approval", label: "Approval policy" }, { value: "review", label: "Review policy" }],
        },
      ]}
    >
      {(matching) => (
        <DirectoryTable
          ariaLabel="Projects" rows={matching} rowKey={(row) => row.id}
          columns={[
            { key: "project", label: "Project", render: (row) => <CellText lines={2}>{stressText(long, row.project)}</CellText> },
            { key: "code", label: "Code", render: (row) => <CellText lines={2}>{stressText(long, row.code, "code")}</CellText> },
          ]}
          emptyState={<p className="text-muted">No project is listed.</p>}
        />
      )}
    </FilteredRows>
  );
}

const meta: Meta<typeof Interactive> = {
  title: "Components/FilteredRows",
  component: Interactive,
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} }))],
};
export default meta;

type Story = StoryObj<typeof Interactive>;

/** The search looks in every text the caller names, whatever the case. */
export const SearchesEveryNamedText: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(canvas.getByPlaceholderText("Search by project or code"), "sig");
    await expect(canvas.getByText("Signalling upgrade")).toBeInTheDocument();
    await expect(canvas.queryByText("Depot refit")).not.toBeInTheDocument();
  },
};

/** A filter matches a row that holds the value among several, and filters combine. */
export const CombinesFilters: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    if (!canvas.queryByRole("combobox", { name: "Kind" })) await userEvent.click(canvas.getByRole("button", { name: /Filter/ }));
    const body = within(document.body);
    await userEvent.selectOptions(body.getByRole("combobox", { name: "Kind" }), "review");
    await expect(canvas.queryByText("Harbour crossing")).not.toBeInTheDocument();
    await userEvent.selectOptions(body.getByRole("combobox", { name: "Effect" }), "Allowed");
    await expect(canvas.getByText("Depot refit")).toBeInTheDocument();
    await expect(canvas.queryByText("Signalling upgrade")).not.toBeInTheDocument();
  },
};

/** Nothing matching says so and keeps the search, so it can be changed. */
export const NoMatch: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(canvas.getByPlaceholderText("Search by project or code"), "zzz");
    await expect(canvas.getByText("No projects match the search and filters.")).toBeInTheDocument();
    await expect(canvas.getByPlaceholderText("Search by project or code")).toHaveValue("zzz");
  },
};

/** A list with no rows is the table's own empty state, with no search over nothing. */
export const NoRows: Story = {
  args: { rows: [] },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("No project is listed.")).toBeInTheDocument();
    await expect(canvas.queryByRole("searchbox")).not.toBeInTheDocument();
    await expect(canvas.queryByPlaceholderText("Search by project or code")).not.toBeInTheDocument();
  },
};

/** A short read-out leaves the search out. */
export const ShortReadOut: Story = {
  args: { searchAbove: 3 },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Depot refit")).toBeInTheDocument();
    await expect(canvas.queryByPlaceholderText("Search by project or code")).not.toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: () => <TextStress render={(long) => <Interactive long={long} />} />,
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = { globals: { theme: "dark" } };
