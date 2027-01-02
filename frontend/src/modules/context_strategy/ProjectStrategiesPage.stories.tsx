import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildRecordColumns } from "../../testing/recordTablesFixtures";
import { expectHeaderOrdersText } from "../../testing/sortHelpers";
import { buildProject, buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { ProjectStrategiesPage } from "./ProjectStrategiesPage";
import type { ModuleNavEntry } from "../../api/types";
import { groupedModules } from "../../testing/navGroupFixtures";
import type { Strategy } from "./types";
import { buildStrategy, effectiveStrategyTypes } from "./strategyFixtures";
import { expectTilesShowTheRows } from "../../testing/tileView";
import { openListMenu, chooseExport } from "../../testing/listActionsMenu";
import { asReader } from "../../testing/recordAccessFixtures";
import { expectReaderList } from "../../testing/readerView";

const PROJECT_ID = "project-1";

function strategy(overrides: Partial<Strategy> = {}): Strategy {
  return buildStrategy({ project_id: PROJECT_ID, ...overrides });
}

function mockPageApis(strategies: Strategy[] | ((path: string) => Strategy[]), modules: ModuleNavEntry[] = []) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path === `/api/v1/projects/${PROJECT_ID}/enabled-modules`) return modules;
    if (path.endsWith("/records/strategy/columns")) return buildRecordColumns({ label: "Strategies" });
    if (path === `/api/v1/projects/${PROJECT_ID}`) return buildProject({ id: PROJECT_ID, organization_id: "org-1" });
    if (path.endsWith("/strategy-types")) return effectiveStrategyTypes();
    if (path.startsWith(`/api/v1/projects/${PROJECT_ID}/modules/context_strategy/strategies`)) return typeof strategies === "function" ? strategies(path) : strategies;
    throw new Error(`Unmocked GET: ${path}`);
  });
}

const meta: Meta<typeof ProjectStrategiesPage> = {
  title: "Modules/ContextStrategy/ProjectStrategiesPage",
  component: ProjectStrategiesPage,
  decorators: [
    withRouter(`/projects/${PROJECT_ID}/modules/context_strategy/strategies`, "/projects/:projectId/modules/context_strategy/strategies"),
    withStatefulAuth(buildUser()),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof ProjectStrategiesPage>;

export const ListsStrategies: Story = {
  beforeEach: () => mockPageApis([strategy(), strategy({ id: "strategy-2", title: "Modernise the delivery pipeline", status: "draft" })]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Lead the regional market")).toBeInTheDocument());
    await expect(canvas.getByText("Modernise the delivery pipeline")).toBeInTheDocument();
  },
};

/** The rows as tiles, and back. */
export const RowsAsTiles: Story = {
  ...ListsStrategies,
  play: async ({ canvasElement }) => expectTilesShowTheRows(canvasElement, "Strategies"),
};

export const EmptyState: Story = {
  beforeEach: () => mockPageApis([]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No Strategy recorded for this project yet.")).toBeInTheDocument());
  },
};

export const OpenCreateModal: Story = {
  beforeEach: () => mockPageApis([]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "New Strategy" }));
    await userEvent.click(canvas.getByRole("button", { name: "New Strategy" }));
    // `StrategyFormModal` portals to `document.body`.
    await expect(within(document.body).getByRole("heading", { name: "New Strategy (project)" })).toBeInTheDocument();
  },
};

/** The page shares a tab strip with Guiding principles, its own tab selected, and the list is the active tab's panel. */
export const ShowsTheStrategyGroupTabs: Story = {
  beforeEach: () => mockPageApis([strategy()], groupedModules(PROJECT_ID)),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const tabs = await canvas.findAllByRole("tab");
    await expect(tabs.map((tab) => tab.textContent)).toEqual(["Strategies", "Guiding principles"]);
    await expect(canvas.getByRole("tab", { name: "Strategies" })).toHaveAttribute("aria-selected", "true");
    const panel = canvas.getByRole("tabpanel");
    await expect(within(panel).getByText("Lead the regional market")).toBeInTheDocument();
  },
};

/** Without the other members there is no strip. */
export const ShowsNoTabsForALoneMember: Story = {
  beforeEach: () => mockPageApis([strategy()], groupedModules(PROJECT_ID, ["guiding_principle"])),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByText("Lead the regional market");
    await expect(canvas.queryByRole("tablist")).not.toBeInTheDocument();
  },
};

export const LightTheme: Story = { ...ListsStrategies };
export const DarkTheme: Story = { ...ListsStrategies, globals: { theme: "dark" } };

/** Export and Import are on the title row; Export carries the page's filters (the server applies the same rules). */
export const ExportCarriesThePageFilters: Story = {
  beforeEach: () => {
    mockPageApis([strategy()]);
    spyOn(api, "getForBlob").mockResolvedValue(new Blob(["code\n"], { type: "text/csv" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Lead the regional market")).toBeInTheDocument());
    await expect((await openListMenu(canvas)).getByRole("menuitem", { name: "Import from CSV" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await chooseExport(canvas, "CSV");
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalledWith("/api/v1/projects/project-1/records/strategy/export?sort=code&order=asc"));
  },
};

/** The Title header orders the strategies, ascending then descending. */
export const TitleHeaderSortsTheStrategies: Story = {
  beforeEach: () => mockPageApis([strategy(), strategy({ id: "strategy-2", title: "Modernise the delivery pipeline", status: "draft" })]),
  play: async ({ canvasElement }) => {
    const table = await within(canvasElement).findByRole("table");
    await expectHeaderOrdersText(table, "Title");
  },
};

/** Version is off by default; the column chooser adds it and the reset puts it away again. */
export const VersionColumnIsOptionalAndOffByDefault: Story = {
  beforeEach: () => mockPageApis([strategy()]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Strategies" });
    for (const name of ["Title", "Code", "Priority", "Status"]) {
      await expect(within(table).getByRole("columnheader", { name })).toBeInTheDocument();
    }
    await expect(within(table).queryByRole("columnheader", { name: "Version" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Version" }));
    await expect(within(table).getByRole("columnheader", { name: "Version" })).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Show the default columns" }));
    await expect(within(table).queryByRole("columnheader", { name: "Version" })).not.toBeInTheDocument();
  },
};

/** Choosing Withdrawn asks the server for ended records, which the list leaves out by default, without Show ended. */
export const TheWithdrawnStatusFindsWithdrawnRecords: Story = {
  beforeEach: () => {
    const live = strategy();
    mockPageApis((path) => (path.includes("include_archived=true") ? [live, strategy({ id: "strategy-2", title: "Enter the retail market", status: "withdrawn" })] : [live]));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByText("Lead the regional market");
    await userEvent.selectOptions(canvas.getByLabelText("Status"), "withdrawn");
    await expect(await canvas.findByText("Enter the retail market")).toBeInTheDocument();
    await expect(canvas.queryByText("Lead the regional market")).not.toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: /Show ended/ })).not.toBeChecked();
  },
};

/** A person who may not create records sees the list and is not offered a new one. */
export const AReaderIsNotOfferedANewRecord: Story = {
  beforeEach: () => {
    mockPageApis([strategy()]);
    asReader();
  },
  play: async ({ canvasElement }) => {
    await expectReaderList(canvasElement, strategy().title, "New Strategy");
  },
};
