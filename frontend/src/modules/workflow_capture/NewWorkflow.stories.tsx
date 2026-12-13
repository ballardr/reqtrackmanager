import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { CreateWorkflowDialog, NewWorkflowButton } from "./NewWorkflow";
import { buildDetail, fakeWorkflowApi, mockSharedReads, PROJECT_ID } from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };

/** The primary "New workflow" button and the dialog another record's Links panel opens. */
const meta: Meta<typeof NewWorkflowButton> = {
  title: "Modules/WorkflowCapture/NewWorkflow",
  component: NewWorkflowButton,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  beforeEach: mockSharedReads,
  args: { scope: SCOPE, onCreated: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof NewWorkflowButton>;

export const CreatesAWorkflow: Story = {
  args: { client: fakeWorkflowApi({ create: fn(async () => buildDetail({ id: "workflow-9", unique_code: "WFL-009" })) }) },
  play: async ({ args, canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "New workflow" }));
    const form = within(await within(document.body).findByRole("dialog", { name: "New workflow" }));
    await userEvent.type(form.getByRole("textbox", { name: "Workflow title" }), "Order goods");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.client!.create).toHaveBeenCalledWith(
      SCOPE, expect.objectContaining({ title: "Order goods" }),
    ));
    await expect(args.onCreated).toHaveBeenCalled();
    await expect(await within(document.body).findByText(/WFL-009 created/)).toBeInTheDocument();
  },
};

/** Someone who may not author workflows is offered nothing. */
export const HiddenWithoutTheRight: Story = {
  args: {
    client: fakeWorkflowApi({
      capabilities: fn(async () => ({
        manage_workflows: false, manage_steps: false, approve_workflows: false, publish_workflows: false,
      })),
    }),
  },
  play: async ({ args, canvasElement }) => {
    await waitFor(() => expect(args.client!.capabilities).toHaveBeenCalled());
    await expect(within(canvasElement).queryByRole("button", { name: "New workflow" })).not.toBeInTheDocument();
  },
};

export const FromAnotherRecordsLinks: Story = {
  render: () => (
    <CreateWorkflowDialog
      projectId={PROJECT_ID} pageRecord={{ type: "pain_point", id: "pp-1" }} onCreated={fn()} onCancel={fn()}
      client={fakeWorkflowApi()}
    />
  ),
  play: async () => {
    const form = within(await within(document.body).findByRole("dialog", { name: "New workflow" }));
    await expect(await form.findByRole("button", { name: "Save" })).toBeInTheDocument();
    await expect(form.queryByRole("button", { name: "Save and activate" })).not.toBeInTheDocument();
  },
};
