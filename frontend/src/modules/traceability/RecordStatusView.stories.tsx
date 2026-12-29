import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { TextStress } from "../../testing/TextStress";
import { RecordStatusView } from "./RecordStatusView";
import { buildTypeStatus, RULE_PROJECT_ID } from "./ruleFixtures";

const meta: Meta<typeof RecordStatusView> = {
  title: "Modules/Traceability/RecordStatusView",
  component: RecordStatusView,
  args: { projectId: RULE_PROJECT_ID, artefactType: "requirement", label: "Requirement" },
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/"), withToast()],
};
export default meta;

type Story = StoryObj<typeof RecordStatusView>;

/** The server's answer to a status filter: the matching records only. */
function filtered(path: string) {
  const wanted = new URLSearchParams(path.split("?")[1] ?? "").get("status");
  const found = buildTypeStatus({ links_left_out: true });
  const records = found.records.filter((row) => !wanted || row.status === wanted);
  return { ...found, records, total: records.length };
}

/** The status filter narrows the rows, and the notice says that links the viewer cannot follow are left out. */
export const FiltersByStatus: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/scope-options")) return { has_parents: false, has_children: true, truncated: false };
      if (path.endsWith(`/projects/${RULE_PROJECT_ID}`)) return { id: RULE_PROJECT_ID, parent_project_id: null, can_be_parent: true };
      return filtered(path);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Record status" });
    await expect(await canvas.findByText(/Baseline and approval checks count every link/)).toBeInTheDocument();
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Traceability status" }), "excepted");
    await waitFor(() => expect(canvas.queryByRole("link", { name: "Respond within one second" })).not.toBeInTheDocument());
    const table = within(canvas.getByRole("table", { name: "Record status" }));
    await expect(table.getByRole("link", { name: "Child project requirement" })).toHaveAttribute("href", "/projects/p-2/requirements/req-9");
    await expect(api.get).toHaveBeenCalledWith(expect.stringContaining("status=excepted&sort=code&order=asc&limit=100&offset=0"));
  },
};

/** A large type is read a page at a time, and a header orders it on the server. */
export const LoadsAPageAtATimeAndSortsOnTheServer: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (!path.includes("/status/")) return { has_parents: false, has_children: false, truncated: false };
      const offset = Number(new URLSearchParams(path.split("?")[1]).get("offset"));
      const found = buildTypeStatus();
      return { ...found, records: [found.records[offset === 0 ? 0 : 1]], total: 2 };
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Load more (1/2)" }));
    await canvas.findByRole("link", { name: "Child project requirement" });
    await expect(canvas.getByRole("link", { name: "Respond within one second" })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /Load more/ })).not.toBeInTheDocument();
    await userEvent.click(within(canvas.getByRole("table", { name: "Record status" })).getByRole("button", { name: /Rules not met/ }));
    await waitFor(() => expect(api.get).toHaveBeenCalledWith(expect.stringContaining("sort=unmet")));
  },
};

/** Reading a large type takes seconds, and says so. */
export const SaysWhileItIsReading: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation((path: string) => (path.includes("/status/")
      ? new Promise<never>(() => {})
      : Promise.resolve({ has_parents: false, has_children: false, truncated: false } as never)));
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("Reading the record statuses…")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  beforeEach: () => {
    let reads = 0;
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (!path.includes("/status/")) return { has_parents: false, has_children: false, truncated: false };
      const long = reads++ > 0;
      const found = buildTypeStatus();
      return { ...found, records: found.records.map((row) => ({ ...row, title: stressText(long, row.title) })) };
    });
  },
  render: (args) => <TextStress width={1000} render={() => <RecordStatusView {...args} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table", { name: "Record status" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
