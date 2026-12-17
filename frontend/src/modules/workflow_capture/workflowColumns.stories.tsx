import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { DirectoryTable } from "../../components/DirectoryTable";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { TextStress } from "../../testing/TextStress";
import { workflowColumns } from "./workflowColumns";
import { buildWorkflow, WORKFLOWS } from "./workflowFixtures";

const TYPED = [...WORKFLOWS, buildWorkflow({ id: "workflow-9", unique_code: "WFL-009", title: "Untyped", workflow_type_id: null, workflow_type_name: null, workflow_type_definition: null })];

/** The columns both workflow lists share, with the workflow's type beside its status. */
const meta: Meta = {
  title: "Modules/WorkflowCapture/WorkflowColumns",
  decorators: [withStatefulAuth(buildUser()), withRouter("/")],
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj;

/** A workflow shows its type's name, and one with none shows None. */
export const ShowsTheTypeOfEachWorkflow: Story = {
  render: () => (
    <DirectoryTable ariaLabel="Workflows" rows={TYPED} rowKey={(w) => w.id} columns={workflowColumns(undefined, TYPED)} emptyState={null} />
  ),
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Workflows" }));
    await expect(table.getByRole("columnheader", { name: /Type/ })).toBeInTheDocument();
    await expect(table.getByText("Data flow")).toBeInTheDocument();
    await expect(table.getByText("User interaction")).toBeInTheDocument();
    await expect(table.getByText("None")).toBeInTheDocument();
  },
};

/** A long or unbroken type name stays inside its cell and the other columns keep their places. */
export const LongText: Story = {
  render: () => (
    <TextStress
      width={720}
      render={(long) => {
        const rows = WORKFLOWS.map((w, index) => ({
          ...w, workflow_type_name: index === 0 ? stressText(long, "Data flow") : index === 1 ? stressText(long, "User interaction", "word") : null,
        }));
        return <DirectoryTable ariaLabel="Workflows" rows={rows} rowKey={(w) => w.id} columns={workflowColumns(undefined, rows)} emptyState={null} />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
