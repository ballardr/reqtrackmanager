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

/** The status filter narrows the rows, and the notice says that checks count every link. */
export const FiltersByStatus: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/scope-options")) return { has_parents: false, has_children: true, truncated: false };
      if (path.endsWith(`/projects/${RULE_PROJECT_ID}`)) return { id: RULE_PROJECT_ID, parent_project_id: null, can_be_parent: true };
      return buildTypeStatus();
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Record status" });
    await expect(await canvas.findByText(/Baseline and approval checks count every link/)).toBeInTheDocument();
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Traceability status" }), "excepted");
    const table = within(canvas.getByRole("table", { name: "Record status" }));
    await expect(table.queryByRole("link", { name: "Respond within one second" })).not.toBeInTheDocument();
    await expect(table.getByRole("link", { name: "Child project requirement" })).toHaveAttribute("href", "/projects/p-2/requirements/req-9");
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
