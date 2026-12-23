import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { NewStepDialog } from "./StepDialogs";
import { buildContent, fakeWorkflowApi, PROJECT_ID, WORKFLOW_ID } from "./workflowFixtures";

const meta: Meta<typeof NewStepDialog> = {
  title: "Modules/WorkflowCapture/NewStepDialog",
  component: NewStepDialog,
  decorators: [withStatefulAuth(buildUser({ id: "user-1" })), withRouter(`/projects/${PROJECT_ID}`, "/projects/:projectId"), withToast()],
  args: {
    content: buildContent(),
    editor: { edit: fn() },
    calls: { client: fakeWorkflowApi(), scope: { kind: "project", projectId: PROJECT_ID }, workflowId: WORKFLOW_ID },
    onCreated: fn(), onCancel: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof NewStepDialog>;

const dialog = () => within(within(document.body).getByRole("dialog"));

/** A step is made from a name (and a type); the name is its one required field and Save stays unavailable until it is typed. */
export const ANewStepNeedsAName: Story = {
  play: async () => {
    const d = dialog();
    await expect(requiredCaptions(within(document.body).getByRole("dialog"))).toEqual(["Name", "Step"]);
    await expect(d.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.type(d.getByLabelText("Name"), "Brief the crew");
    await expect(d.getByRole("button", { name: "Save" })).toBeEnabled();
  },
};
