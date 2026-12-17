import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { PROJECT_ID } from "./workflowFixtures";
import { WorkflowRefLink } from "./WorkflowRefLink";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };
const RECORD = {
  id: "workflow-2", locked: false, unique_code: "WFL-002", title: "Check the aircraft", project_id: "project-2",
  organization_id: null, from_project_code: "OPS",
};

/** Another workflow a record names. */
const meta: Meta<typeof WorkflowRefLink> = {
  title: "Modules/WorkflowCapture/WorkflowRefLink",
  component: WorkflowRefLink,
  decorators: [withStatefulAuth(buildUser()), withRouter("/")],
  args: { record: RECORD, scope: SCOPE },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof WorkflowRefLink>;

export const OfAnotherProject: Story = {
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("link", { name: "OPS-WFL-002 Check the aircraft" })).toHaveAttribute(
      "href", "/projects/project-2/modules/workflow_capture/workflow-2",
    );
  },
};

export const NotAvailable: Story = {
  args: { record: { id: "w", locked: true, unique_code: null, title: null, project_id: null, organization_id: null } },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("A workflow that is not available to you")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress width={320} render={(long) => (
      <div className="row" data-stress-row>
        <WorkflowRefLink scope={SCOPE} record={{ ...RECORD, title: long ? STRESS_TEXT.word : "Check" }} />
      </div>
    )} />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
