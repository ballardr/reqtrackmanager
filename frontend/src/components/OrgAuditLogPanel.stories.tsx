import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { OrgAuditEntry } from "../api/types";
import { chooseMenuRow } from "../testing/menuTree";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../testing/storybook-helpers";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { OrgAuditLogPanel } from "./OrgAuditLogPanel";

const BASE = "/api/v1/orgs/org-1/audit-log";

const meta: Meta<typeof OrgAuditLogPanel> = {
  title: "Components/OrgAuditLogPanel",
  component: OrgAuditLogPanel,
  args: { orgId: "org-1" },
  decorators: [withToast(), withStatefulAuth(buildUser({ id: "user-1" }))],
};
export default meta;

type Story = StoryObj<typeof OrgAuditLogPanel>;

/** The section's address with `search`, declared per story so a story that opens from a link sets its own query. */
const at = (search = "") => [withRouter(`/orgs/org-1/admin/audit-log${search}`)];

function entry(over: Partial<OrgAuditEntry> = {}): OrgAuditEntry {
  return {
    id: "event-1", timestamp: "2026-11-30T23:15:00Z", entity_type: "governance_profile", entity_id: "profile-1",
    action: "updated", actor_id: "user-2", actor_display_name: "Alex Morgan", project_id: null, project_name: null,
    subject: "Regulated delivery",
    detail: { name: "Regulated delivery", before: { mode: "default" }, after: { mode: "enforced" } },
    ...over,
  };
}

const EXEMPTION = entry({
  id: "event-2", entity_type: "lifecycle_settings", action: "skip_exemption_added", subject: null, project_id: "project-1",
  project_name: "Apollo", actor_display_name: null, actor_id: null,
  detail: { before: null, after: { include_children: false } },
});

function mockReads(items: OrgAuditEntry[], total = items.length) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/facets")) {
      return { entity_types: ["governance_profile", "lifecycle_settings"], actions: ["skip_exemption_added", "updated"], total: 12 } as never;
    }
    return [] as never;
  });
  spyOn(api, "getPage").mockResolvedValue({ items, total });
}

/** Every column sorts; an organisation control names its project, and a system event says so. */
export const ShowsTheLog: Story = {
  decorators: at(),
  beforeEach: () => mockReads([entry(), EXEMPTION]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Organisation audit log" });
    for (const heading of ["Time", "Type", "Action", "Subject", "Project", "Person"]) {
      await expect(within(table).getByRole("button", { name: new RegExp(`^${heading}`) })).toBeInTheDocument();
    }
    await expect(within(table).getByText("Apollo")).toBeInTheDocument();
    await expect(within(table).getByText("System")).toBeInTheDocument();
    await userEvent.click(within(table).getByRole("button", { name: /^Person/ }));
    await waitFor(() => expect(api.getPage).toHaveBeenLastCalledWith(`${BASE}?sort=person&order=asc&limit=30&offset=0`));
  },
};

/** An event opens in full, with the values before and after the change. */
export const OpensAnEvent: Story = {
  decorators: at(),
  beforeEach: () => mockReads([entry()]),
  play: async ({ canvasElement }) => {
    const table = await within(canvasElement).findByRole("table", { name: "Organisation audit log" });
    await userEvent.click(within(within(table).getAllByRole("row")[1]).getAllByRole("button")[0]);
    const dialog = await within(document.body).findByRole("dialog", { name: "Audit event" });
    await expect(within(within(dialog).getByRole("region", { name: "Before" })).getByText("default")).toBeInTheDocument();
    await expect(within(within(dialog).getByRole("region", { name: "After" })).getByText("enforced")).toBeInTheDocument();
  },
};

/** The export is CSV only and asks for the shown filters. */
export const ExportsTheFilteredLog: Story = {
  decorators: at("?action=updated"),
  beforeEach: () => {
    mockReads([entry()]);
    spyOn(api, "getForBlob").mockResolvedValue(new Blob(["a"]));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Organisation audit log" });
    await userEvent.click(canvas.getByRole("button", { name: "List actions" }));
    await chooseMenuRow(/CSV/);
    await expect(within(document.body).queryByRole("menuitem", { name: /PDF/ })).not.toBeInTheDocument();
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalledWith(`${BASE}/export?action=updated`));
  },
};

export const Empty: Story = {
  decorators: at(),
  beforeEach: () => mockReads([]),
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("No events recorded.")).toBeInTheDocument();
  },
};

export const LoadFailure: Story = {
  decorators: at(),
  beforeEach: () => {
    mockReads([]);
    spyOn(api, "getPage").mockRejectedValue(new Error("down"));
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("The audit log could not be loaded.")).toBeInTheDocument();
  },
};

/** Long names in several cells of several rows keep the table's shape. */
export const LongText: Story = {
  decorators: at(),
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ entity_types: [], actions: [], total: 3 } as never);
    spyOn(api, "getPage").mockImplementation(async (path: string): Promise<never> => {
      const long = path.includes("/long/");
      const items = [1, 2, 3].map((n) => entry({
        id: `event-${n}`, subject: stressText(long, "Regulated", n === 2 ? "word" : "name"),
        project_name: stressText(long, "Apollo"), actor_display_name: stressText(long, "Alex Morgan", "word"),
      }));
      return { items, total: items.length } as never;
    });
  },
  render: () => <TextStress width={900} render={(long) => <OrgAuditLogPanel orgId={long ? "long" : "short"} />} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getAllByRole("table")).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = { ...ShowsTheLog, globals: { theme: "dark" } };
