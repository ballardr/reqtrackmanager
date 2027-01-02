import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { expectHeaderOrdersText } from "../../testing/sortHelpers";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { OrgGuidingPrinciplesPanel } from "./OrgGuidingPrinciplesPanel";
import type { GuidingPrinciple } from "./types";
import { answerRecordAccess, asReader } from "../../testing/recordAccessFixtures";
import { expectReaderList } from "../../testing/readerView";

const ORG_ID = "org-1";

function guidingPrinciple(overrides: Partial<GuidingPrinciple> = {}): GuidingPrinciple {
  return {
    id: "gp-1", scope: "organization", organization_id: ORG_ID, project_id: null, unique_code: "GP-001", creator_id: "user-1",
    name: "Operate safely under degraded connectivity",
    principle_statement: "Field operations must degrade gracefully, never silently, when connectivity is lost.",
    rationale: "", priority: "high", status: "active", owner: null, version_number: 3, is_locked: true,
    created_at: "2026-01-10T09:00:00Z", updated_at: "2026-01-10T09:00:00Z",
    ...overrides,
  };
}

function mockPanelApis(guidingPrinciples: GuidingPrinciple[]) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    const access = answerRecordAccess(path);
    if (access) return access;
    if (path.startsWith(`/api/v1/orgs/${ORG_ID}/modules/context_strategy/guiding-principles`)) return guidingPrinciples;
    throw new Error(`Unmocked GET: ${path}`);
  });
}

const meta: Meta<typeof OrgGuidingPrinciplesPanel> = {
  title: "Modules/ContextStrategy/OrgGuidingPrinciplesPanel",
  component: OrgGuidingPrinciplesPanel,
  args: { orgId: ORG_ID },
  decorators: [withStatefulAuth(buildUser({ id: "user-1" })), withRouter("/org-overview"), withToast()],
};
export default meta;

type Story = StoryObj<typeof OrgGuidingPrinciplesPanel>;

export const ListsOrgGuidingPrinciples: Story = {
  beforeEach: () => mockPanelApis([guidingPrinciple(), guidingPrinciple({ id: "gp-2", name: "Field data is captured once", status: "draft" })]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Operate safely under degraded connectivity")).toBeInTheDocument());
    await expect(canvas.getByText("Field data is captured once")).toBeInTheDocument();
  },
};

/** The Version column is off by default; the column chooser adds it, Priority can be hidden, and the reset restores the defaults. */
export const VersionColumnIsOptionalAndOffByDefault: Story = {
  beforeEach: () => mockPanelApis([guidingPrinciple()]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Organisation guiding principles" });
    for (const name of ["Name", "Code", "Priority", "Status"]) {
      await expect(within(table).getByRole("columnheader", { name })).toBeInTheDocument();
    }
    await expect(within(table).queryByRole("columnheader", { name: "Version" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Version" }));
    await expect(within(table).getByRole("columnheader", { name: "Version" })).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Priority" }));
    await expect(within(table).queryByRole("columnheader", { name: "Priority" })).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Show the default columns" }));
    await expect(within(table).queryByRole("columnheader", { name: "Version" })).not.toBeInTheDocument();
    await expect(within(table).getByRole("columnheader", { name: "Priority" })).toBeInTheDocument();
  },
};

export const EmptyState: Story = {
  beforeEach: () => mockPanelApis([]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No organisation-scoped Guiding Principle recorded yet.")).toBeInTheDocument());
  },
};

export const OpenCreateModal: Story = {
  beforeEach: () => mockPanelApis([]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "New Guiding Principle" }));
    await userEvent.click(canvas.getByRole("button", { name: "New Guiding Principle" }));
    await expect(within(document.body).getByRole("heading", { name: "New Guiding Principle (organisation)" })).toBeInTheDocument();
  },
};

export const LightTheme: Story = { ...ListsOrgGuidingPrinciples };
export const DarkTheme: Story = { ...ListsOrgGuidingPrinciples, globals: { theme: "dark" } };

/** The Name header orders the guiding principles, ascending then descending. */
export const NameHeaderSortsTheGuidingPrinciples: Story = {
  beforeEach: () => mockPanelApis([guidingPrinciple(), guidingPrinciple({ id: "gp-2", name: "Field data is captured once", status: "draft" })]),
  play: async ({ canvasElement }) => {
    const table = await within(canvasElement).findByRole("table");
    await expectHeaderOrdersText(table, "Name");
  },
};

/** A person who may not create records sees the list and is not offered a new one. */
export const AReaderIsNotOfferedANewRecord: Story = {
  beforeEach: () => {
    mockPanelApis([guidingPrinciple()]);
    asReader();
  },
  play: async ({ canvasElement }) => {
    await expectReaderList(canvasElement, guidingPrinciple().name, "New Guiding Principle");
  },
};
