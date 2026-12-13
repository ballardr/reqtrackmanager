import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { CopyWorkflowDialog } from "./CopyWorkflowDialog";
import { fakeWorkflowApi, PROJECT_ID, WORKFLOW_ID } from "./workflowFixtures";

const SOURCE = {
  id: WORKFLOW_ID, unique_code: "WFL-001", title: "Inspect a wind turbine", organization_id: null, has_pending_revision: false,
};

/** Copying a workflow: a title, the content when a revision is pending, and whether the copy replaces the source. */
const meta: Meta<typeof CopyWorkflowDialog> = {
  title: "Modules/WorkflowCapture/CopyWorkflowDialog",
  component: CopyWorkflowDialog,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: {
    client: fakeWorkflowApi(), scope: { kind: "project", projectId: PROJECT_ID }, source: SOURCE, canReplace: true,
    onClose: fn(), onCopied: fn(),
  },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof CopyWorkflowDialog>;

const dialogOf = async () => within(await within(document.body).findByRole("dialog", { name: /^Copy / }));

/** Nothing is written until Copy is pressed; with nothing chosen the copy replaces nothing. */
export const CopiesWithoutReplacing: Story = {
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await expect(args.client.copy).not.toHaveBeenCalled();
    await expect(dialog.getByRole("checkbox", { name: /Replaces this workflow/ })).not.toBeChecked();
    await expect(requiredCaptions(document.querySelector("[role=dialog]")!)).toEqual([]);
    await userEvent.click(dialog.getByRole("button", { name: "Copy" }));
    await waitFor(() => expect(args.client.copy).toHaveBeenCalledWith(
      { kind: "project", projectId: PROJECT_ID }, { source_workflow_id: WORKFLOW_ID, replaces: false },
    ));
    await expect(args.onCopied).toHaveBeenCalled();
  },
};

export const CopiesAsAReplacement: Story = {
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await userEvent.type(dialog.getByRole("textbox", { name: "Title" }), "Inspect, version 2");
    await userEvent.click(dialog.getByRole("checkbox", { name: /Replaces this workflow/ }));
    await userEvent.click(dialog.getByRole("button", { name: "Copy" }));
    await waitFor(() => expect(args.client.copy).toHaveBeenCalledWith(
      expect.anything(), { source_workflow_id: WORKFLOW_ID, title: "Inspect, version 2", replaces: true },
    ));
  },
};

/** An organisation's workflow cannot be replaced from a project, so the choice is not offered. */
export const NoReplacementOffered: Story = {
  args: { canReplace: false },
  play: async () => {
    const dialog = await dialogOf();
    await expect(dialog.queryByRole("checkbox", { name: /Replaces this workflow/ })).not.toBeInTheDocument();
  },
};

/** A pending revision offers the choice of the approved or the draft content. */
export const ChoosesTheContentOfARevision: Story = {
  args: { source: { ...SOURCE, has_pending_revision: true } },
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Content" }), "draft");
    await userEvent.click(dialog.getByRole("button", { name: "Copy" }));
    await waitFor(() => expect(args.client.copy).toHaveBeenCalledWith(
      expect.anything(), expect.objectContaining({ source: "draft" }),
    ));
  },
};

export const ARefusalIsShown: Story = {
  args: { client: fakeWorkflowApi({ copy: fn(async () => { throw new ApiError(403, "You may not copy this workflow."); }) }) },
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await userEvent.click(dialog.getByRole("button", { name: "Copy" }));
    await expect(await dialog.findByText("You may not copy this workflow.")).toBeInTheDocument();
    await expect(args.onCopied).not.toHaveBeenCalled();
  },
};

export const LongText: Story = {
  args: { source: { ...SOURCE, title: STRESS_TEXT.word } },
  play: async () => {
    const dialog = await within(document.body).findByRole("dialog", { name: /^Copy / });
    await expect(dialog.scrollWidth).toBeLessThanOrEqual(dialog.clientWidth + 1);
  },
};
