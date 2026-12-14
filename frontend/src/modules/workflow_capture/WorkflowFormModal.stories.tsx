import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { requiredCaptions } from "../../testing/requiredMarkers";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { WorkflowFormModal } from "./WorkflowFormModal";
import { buildDetail, mockSharedReads, mockSharedReadsWithTypeRule, ORG_ID, PROJECT_ID } from "./workflowFixtures";

/** The create and edit dialog of a workflow. */
const meta: Meta<typeof WorkflowFormModal> = {
  title: "Modules/WorkflowCapture/WorkflowFormModal",
  component: WorkflowFormModal,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  beforeEach: mockSharedReads,
  args: {
    scope: { kind: "project", projectId: PROJECT_ID }, onCancel: fn(), onSave: fn(),
  },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof WorkflowFormModal>;

const dialog = async (name: string) => within(await within(document.body).findByRole("dialog", { name }));

export const CreatingInAProject: Story = {
  play: async ({ args }) => {
    const form = await dialog("New workflow");
    await expect(requiredCaptions(document.body)).toEqual(["Title"]);
    await expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.type(form.getByRole("textbox", { name: "Workflow title" }), "Order goods");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith(
      expect.objectContaining({ title: "Order goods" }),
      [], [],
    );
  },
};

/** A new workflow shows the core fields, then the closed Advanced options, whose changed value is saved. */
export const CreatingShowsAdvancedOptionsLast: Story = {
  play: async ({ args }) => {
    const form = await dialog("New workflow");
    const toggle = form.getByRole("button", { name: "Advanced options section" });
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(form.queryByRole("combobox", { name: "Lane labels" })).not.toBeInTheDocument();
    for (const name of ["Workflow title", "Purpose", "Description"]) {
      await expect(form.getByRole("textbox", { name }).compareDocumentPosition(toggle) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    await userEvent.type(form.getByRole("textbox", { name: "Workflow title" }), "Order goods");
    await userEvent.click(toggle);
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Boundary event symbol" }), "bolt");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith(
      expect.objectContaining({ title: "Order goods", boundary_symbol: "bolt" }),
      [], [],
    );
  },
};

/** A workflow is approved by an approver, so the form offers no Save and activate. */
export const CreatingOffersNoSaveAndActivate: Story = {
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

/** Editing opens the form of the record and offers no Save and activate. */
export const Editing: Story = {
  args: { initial: buildDetail() },
  play: async ({ args }) => {
    const form = await dialog("Edit WFL-001");
    await expect(form.queryByRole("button", { name: "Save and activate" })).not.toBeInTheDocument();
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(
      expect.objectContaining({ title: "Inspect a wind turbine" }), [], [],
    ));
  },
};

export const ServerRefusal: Story = {
  args: { error: "The workflow could not be saved." },
  play: async () => {
    await expect(await within(document.body).findByText(/could not be saved/)).toBeInTheDocument();
  },
};

/** A chosen type is saved with the other values; the rule that needs one on create marks the field and nothing else. */
export const CreatingWithARequiredType: Story = {
  beforeEach: mockSharedReadsWithTypeRule("required_on_create"),
  play: async ({ args }) => {
    const form = await dialog("New workflow");
    const type = await form.findByRole("combobox", { name: "Workflow type" });
    await waitFor(() => expect(type).toBeRequired());
    await expect(requiredCaptions(document.body)).toEqual(["Title", "Type"]);
    await userEvent.type(form.getByRole("textbox", { name: "Workflow title" }), "Order goods");
    await userEvent.selectOptions(type, "type-data-flow");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith(
      expect.objectContaining({ title: "Order goods", workflow_type_id: "type-data-flow" }), [], [],
    );
  },
};

/** An edit that leaves the type alone does not send it, so a type the list does not offer never blocks the save. */
export const EditingLeavesAnUnchangedTypeOut: Story = {
  args: { initial: buildDetail({ title: "Inspect" }) },
  play: async ({ args }) => {
    const form = await dialog("Edit WFL-001");
    await userEvent.type(form.getByRole("textbox", { name: "Workflow title" }), " again");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith(expect.not.objectContaining({ workflow_type_id: expect.anything() }), [], []);
    const [values] = (args.onSave as ReturnType<typeof fn>).mock.calls[0];
    await expect("workflow_type_id" in values).toBe(false);
  },
};
