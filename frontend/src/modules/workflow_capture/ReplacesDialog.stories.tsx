import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { ReplacesDialog } from "./ReplacesDialog";
import {
  buildDetail, buildWorkflow, buildWorkflowRef, fakeWorkflowApi, PROJECT_ID, WORKFLOW_ID,
} from "./workflowFixtures";

const OTHER = buildWorkflow({ id: "workflow-2", unique_code: "WFL-002", title: "Inspect with automatic upload" });

/** Choosing the workflow of the project that this workflow replaces. */
const meta: Meta<typeof ReplacesDialog> = {
  title: "Modules/WorkflowCapture/ReplacesDialog",
  component: ReplacesDialog,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: {
    client: fakeWorkflowApi({ list: fn(async () => [buildWorkflow(), OTHER]) }), projectId: PROJECT_ID,
    workflow: { id: WORKFLOW_ID, unique_code: "WFL-001", replaces: [] }, onClose: fn(), onReplaced: fn(),
  },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof ReplacesDialog>;

const dialogOf = async () => within(await within(document.body).findByRole("dialog", { name: /replaces$/ }));

/** The workflow itself is not offered; choosing another records the link. */
export const RecordsTheChosenWorkflow: Story = {
  play: async ({ args }) => {
    const dialog = await dialogOf();
    const choice = await dialog.findByRole("combobox", { name: /Workflow replaced/ });
    await expect(requiredCaptions(document.querySelector("[role=dialog]")!)).toEqual(["Workflow replaced"]);
    await expect(within(choice).queryByRole("option", { name: /WFL-001/ })).not.toBeInTheDocument();
    await expect(dialog.getByRole("button", { name: "Record" })).toBeDisabled();
    await userEvent.selectOptions(choice, "workflow-2");
    await userEvent.click(dialog.getByRole("button", { name: "Record" }));
    await waitFor(() => expect(args.client.supersede).toHaveBeenCalledWith(PROJECT_ID, WORKFLOW_ID, "workflow-2"));
    await expect(args.onReplaced).toHaveBeenCalled();
  },
};

/** A workflow already replaced is not offered again. */
export const OffersNoWorkflowAlreadyReplaced: Story = {
  args: { workflow: { id: WORKFLOW_ID, unique_code: "WFL-001", replaces: [buildWorkflowRef()] } },
  play: async () => {
    const dialog = await dialogOf();
    await expect(await dialog.findByText("The project has no other workflow to replace.")).toBeInTheDocument();
  },
};

export const ARefusalIsShown: Story = {
  args: {
    client: fakeWorkflowApi({
      list: fn(async () => [buildWorkflow(), OTHER]),
      supersede: fn(async () => { throw new ApiError(409, "That would make a workflow replace itself."); }),
    }),
  },
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await userEvent.selectOptions(await dialog.findByRole("combobox", { name: /Workflow replaced/ }), "workflow-2");
    await userEvent.click(dialog.getByRole("button", { name: "Record" }));
    await expect(await dialog.findByText("That would make a workflow replace itself.")).toBeInTheDocument();
    await expect(args.onReplaced).not.toHaveBeenCalled();
  },
};

/** A replaced workflow that is withdrawn at once is reported by the page, from the answer's outcomes. */
export const PassesTheOutcomesOn: Story = {
  args: {
    client: fakeWorkflowApi({
      list: fn(async () => [buildWorkflow(), OTHER]),
      supersede: fn(async () => buildDetail({
        replaces: [buildWorkflowRef()], archive_outcomes: [{ workflow: buildWorkflowRef(), archived: true, reason: "" }],
      })),
    }),
  },
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await userEvent.selectOptions(await dialog.findByRole("combobox", { name: /Workflow replaced/ }), "workflow-2");
    await userEvent.click(dialog.getByRole("button", { name: "Record" }));
    await waitFor(() => expect(args.onReplaced).toHaveBeenCalledWith(expect.objectContaining({
      archive_outcomes: [expect.objectContaining({ archived: true })],
    })));
  },
};
