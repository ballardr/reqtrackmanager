import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { requiredCaptions } from "../../testing/requiredMarkers";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { WorkflowFormModal } from "./WorkflowFormModal";
import { buildDetail, fakeWorkflowApi, mockSharedReads, ORG_ID, PROJECT_ID } from "./workflowFixtures";

/** The create and edit dialog of a workflow. */
const meta: Meta<typeof WorkflowFormModal> = {
  title: "Modules/WorkflowCapture/WorkflowFormModal",
  component: WorkflowFormModal,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi(), scope: { kind: "project", projectId: PROJECT_ID }, onCancel: fn(), onSave: fn(),
  },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof WorkflowFormModal>;

const dialog = async (name: string) => within(await within(document.body).findByRole("dialog", { name }));

export const CreatingInAProject: Story = {
  args: { canActivate: true },
  play: async ({ args }) => {
    const form = await dialog("New workflow");
    await expect(requiredCaptions(document.body)).toEqual(["Title"]);
    await expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.type(form.getByRole("textbox", { name: "Workflow title" }), "Order goods");
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Perspective" }), "proposed");
    await userEvent.selectOptions(await form.findByRole("combobox", { name: "Derived from" }), "workflow-2");
    await userEvent.click(form.getByRole("button", { name: "Save and activate" }));
    await expect(args.onSave).toHaveBeenCalledWith(
      expect.objectContaining({ title: "Order goods", perspective: "proposed", derived_from_workflow_id: "workflow-2" }),
      [], [], true,
    );
  },
};

/** Where approval is required there is no Save and activate. */
export const CreatingWhereApprovalIsRequired: Story = {
  args: { canActivate: false },
  play: async () => {
    const form = await dialog("New workflow");
    await expect(form.queryByRole("button", { name: "Save and activate" })).not.toBeInTheDocument();
  },
};

export const CreatingForTheOrganisation: Story = {
  args: { scope: { kind: "org", organizationId: ORG_ID } },
  play: async () => {
    const form = await dialog("New organisation workflow");
    await expect(form.queryByText("Link to")).not.toBeInTheDocument();
  },
};

/** Editing keeps a source the viewer cannot open, so saving does not clear it. */
export const EditingKeepsAnUnavailableSource: Story = {
  args: {
    initial: buildDetail({
      derived_from: { id: "w-0", locked: true, unique_code: null, title: null, project_id: null, organization_id: null },
    }),
  },
  play: async ({ args }) => {
    const form = await dialog("Edit WFL-001");
    await expect(form.getByRole("combobox", { name: "Derived from" })).toHaveValue("w-0");
    await expect(form.queryByRole("button", { name: "Save and activate" })).not.toBeInTheDocument();
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(
      expect.objectContaining({ derived_from_workflow_id: "w-0" }), [], [], false,
    ));
  },
};

export const ServerRefusal: Story = {
  args: { error: "The source workflow does not exist or cannot be used here." },
  play: async () => {
    await expect(await within(document.body).findByText(/cannot be used here/)).toBeInTheDocument();
  },
};
