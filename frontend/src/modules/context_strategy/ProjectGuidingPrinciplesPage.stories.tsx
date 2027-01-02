import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildRecordColumns } from "../../testing/recordTablesFixtures";
import { expectHeaderOrdersText } from "../../testing/sortHelpers";
import { buildProject, buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { ProjectGuidingPrinciplesPage } from "./ProjectGuidingPrinciplesPage";
import type { GuidingPrinciple } from "./types";
import { expectTilesShowTheRows } from "../../testing/tileView";
import { openListMenu, chooseExport } from "../../testing/listActionsMenu";
import { asReader } from "../../testing/recordAccessFixtures";
import { expectReaderList } from "../../testing/readerView";

const PROJECT_ID = "project-1";

function guidingPrinciple(overrides: Partial<GuidingPrinciple> = {}): GuidingPrinciple {
  return {
    id: "gp-1", scope: "project", organization_id: null, project_id: PROJECT_ID, unique_code: "GP-001", creator_id: "user-1",
    name: "Field data is captured once",
    principle_statement: "Every field observation is recorded exactly once, at the point of inspection.",
    rationale: "", priority: "high", status: "active", owner: null, version_number: 3, is_locked: true,
    created_at: "2026-01-10T09:00:00Z", updated_at: "2026-01-10T09:00:00Z",
    ...overrides,
  };
}

function mockPageApis(guidingPrinciples: GuidingPrinciple[]) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/records/guiding_principle/columns")) return buildRecordColumns({ label: "Guiding principles" });
    if (path === `/api/v1/projects/${PROJECT_ID}`) return buildProject({ id: PROJECT_ID, organization_id: "org-1" });
    if (path.startsWith(`/api/v1/projects/${PROJECT_ID}/modules/context_strategy/guiding-principles`)) return guidingPrinciples;
    throw new Error(`Unmocked GET: ${path}`);
  });
}

const meta: Meta<typeof ProjectGuidingPrinciplesPage> = {
  title: "Modules/ContextStrategy/ProjectGuidingPrinciplesPage",
  component: ProjectGuidingPrinciplesPage,
  decorators: [
    withRouter(`/projects/${PROJECT_ID}/modules/context_strategy/guiding-principles`, "/projects/:projectId/modules/context_strategy/guiding-principles"),
    withStatefulAuth(buildUser()),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof ProjectGuidingPrinciplesPage>;

export const ListsGuidingPrinciples: Story = {
  beforeEach: () => mockPageApis([guidingPrinciple(), guidingPrinciple({ id: "gp-2", name: "Operate safely under degraded connectivity", status: "draft" })]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Field data is captured once")).toBeInTheDocument());
    await expect(canvas.getByText("Operate safely under degraded connectivity")).toBeInTheDocument();
  },
};

/** The rows as tiles, and back. */
export const RowsAsTiles: Story = {
  ...ListsGuidingPrinciples,
  play: async ({ canvasElement }) => expectTilesShowTheRows(canvasElement, "Guiding principles"),
};

export const EmptyState: Story = {
  beforeEach: () => mockPageApis([]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No Guiding Principle recorded for this project yet.")).toBeInTheDocument());
  },
};

export const OpenCreateModal: Story = {
  beforeEach: () => mockPageApis([]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "New Guiding Principle" }));
    await userEvent.click(canvas.getByRole("button", { name: "New Guiding Principle" }));
    // `GuidingPrincipleFormModal` portals to `document.body`.
    await expect(within(document.body).getByRole("heading", { name: "New Guiding Principle (project)" })).toBeInTheDocument();
  },
};

export const LightTheme: Story = { ...ListsGuidingPrinciples };
export const DarkTheme: Story = { ...ListsGuidingPrinciples, globals: { theme: "dark" } };

/** Export and Import are on the title row; Export carries the page's filters (the server applies the same rules). */
export const ExportCarriesThePageFilters: Story = {
  beforeEach: () => {
    mockPageApis([guidingPrinciple()]);
    spyOn(api, "getForBlob").mockResolvedValue(new Blob(["code\n"], { type: "text/csv" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Field data is captured once")).toBeInTheDocument());
    await expect((await openListMenu(canvas)).getByRole("menuitem", { name: "Import from CSV" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await chooseExport(canvas, "CSV");
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalledWith("/api/v1/projects/project-1/records/guiding_principle/export?sort=code&order=asc"));
  },
};

/** The Name header orders the guiding principles, ascending then descending. */
export const NameHeaderSortsTheGuidingPrinciples: Story = {
  beforeEach: () => mockPageApis([guidingPrinciple(), guidingPrinciple({ id: "gp-2", name: "Operate safely under degraded connectivity", status: "draft" })]),
  play: async ({ canvasElement }) => {
    const table = await within(canvasElement).findByRole("table");
    await expectHeaderOrdersText(table, "Name");
  },
};

/** Version is off by default; the column chooser adds it and the reset puts it away again. */
export const VersionColumnIsOptionalAndOffByDefault: Story = {
  beforeEach: () => mockPageApis([guidingPrinciple()]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Guiding principles" });
    for (const name of ["Name", "Code", "Priority", "Status"]) {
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

/** A person who may not create records sees the list and is not offered a new one. */
export const AReaderIsNotOfferedANewRecord: Story = {
  beforeEach: () => {
    mockPageApis([guidingPrinciple()]);
    asReader();
  },
  play: async ({ canvasElement }) => {
    await expectReaderList(canvasElement, guidingPrinciple().name, "New Guiding Principle");
  },
};
