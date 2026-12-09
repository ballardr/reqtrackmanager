import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { AdoptDialog } from "./AdoptDialog";
import { buildAdoptPreview, fakeWorkflowApi, PROJECT_ID, USED_BY } from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };
const PROPOSAL = { id: "workflow-9", unique_code: "WFL-009", organization_id: null };

/** Adopting a proposal as the current workflow, with the choice to archive the workflow it replaces. */
const meta: Meta<typeof AdoptDialog> = {
  title: "Modules/WorkflowCapture/AdoptDialog",
  component: AdoptDialog,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: { client: fakeWorkflowApi(), scope: SCOPE, workflow: PROPOSAL, onClose: fn(), onAdopted: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof AdoptDialog>;

const dialogOf = async () => within(await within(document.body).findByRole("dialog", { name: /^Adopt / }));

/** The previous workflow is left alone unless the box is ticked, and the box starts unticked. */
export const LeavesThePreviousWorkflowByDefault: Story = {
  play: async ({ args }) => {
    const dialog = await dialogOf();
    const archive = await dialog.findByRole("checkbox", { name: /Archive WFL-001 with this change/ });
    await expect(archive).not.toBeChecked();
    await expect(requiredCaptions(document.querySelector("[role=dialog]")!)).toEqual([]);
    await userEvent.click(dialog.getByRole("button", { name: "Adopt" }));
    await waitFor(() => expect(args.client.adopt).toHaveBeenCalledWith(SCOPE, "workflow-9", {
      row_version: 3, archive_previous: false, comment: "",
    }));
    await expect(args.onAdopted).toHaveBeenCalled();
  },
};

export const ArchivesThePreviousWorkflowWhenTicked: Story = {
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await userEvent.click(await dialog.findByRole("checkbox", { name: /Archive WFL-001/ }));
    await userEvent.type(dialog.getByRole("textbox", { name: "Comment" }), "Agreed at the review");
    await userEvent.click(dialog.getByRole("button", { name: "Adopt" }));
    await waitFor(() => expect(args.client.adopt).toHaveBeenCalledWith(SCOPE, "workflow-9", {
      row_version: 3, archive_previous: true, comment: "Agreed at the review",
    }));
  },
};

/** A previous workflow that is still called cannot be archived, and the steps that call it are named. */
export const ArchiveBlockedByCallers: Story = {
  args: { client: fakeWorkflowApi({ adoptPreview: fn(async () => buildAdoptPreview({ archive_blocked_by: USED_BY })) }) },
  play: async () => {
    const dialog = await dialogOf();
    await expect(await dialog.findByRole("checkbox", { name: /Archive WFL-001/ })).toBeDisabled();
    await expect(dialog.getByText(/cannot be archived while steps call it: STP-009 Inspect before flight and 1 you cannot open/)).toBeInTheDocument();
  },
};

/** A proposal that calls a proposed workflow cannot be adopted. */
export const BlockedByAProposedCall: Story = {
  args: {
    client: fakeWorkflowApi({
      adoptPreview: fn(async () => buildAdoptPreview({
        proposed_calls: [{ id: "w-5", locked: false, unique_code: "WFL-005", title: "Check by drone", project_id: PROJECT_ID, organization_id: null }],
      })),
    }),
  },
  play: async () => {
    const dialog = await dialogOf();
    await expect(await dialog.findByText(/A current workflow cannot call a proposed one.*WFL-005 Check by drone/)).toBeInTheDocument();
    await expect(dialog.getByRole("button", { name: "Adopt" })).toBeDisabled();
  },
};

/** No previous workflow offers no archive choice. */
export const WithNothingToReplace: Story = {
  args: { client: fakeWorkflowApi({ adoptPreview: fn(async () => buildAdoptPreview({ previous: null, previous_status: null, can_archive_previous: false })) }) },
  play: async () => {
    const dialog = await dialogOf();
    await dialog.findByRole("button", { name: "Adopt" });
    await waitFor(() => expect(dialog.queryByRole("checkbox")).not.toBeInTheDocument());
  },
};

/** A refusal (a change made in between) is shown, and the preview is read again. */
export const ARefusalReloadsThePreview: Story = {
  args: { client: fakeWorkflowApi({ adopt: fn(async () => { throw new ApiError(409, "The proposal was changed. Reload it."); }) }) },
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await userEvent.click(await dialog.findByRole("button", { name: "Adopt" }));
    await expect(await dialog.findByText("The proposal was changed. Reload it.")).toBeInTheDocument();
    await waitFor(() => expect(args.client.adoptPreview).toHaveBeenCalledTimes(2));
    await expect(args.onAdopted).not.toHaveBeenCalled();
  },
};

export const LongText: Story = {
  args: {
    client: fakeWorkflowApi({
      adoptPreview: fn(async () => buildAdoptPreview({
        previous: { id: "w-1", locked: false, unique_code: "WFL-001", title: STRESS_TEXT.word, project_id: PROJECT_ID, organization_id: null },
      })),
    }),
  },
  play: async () => {
    const dialog = await dialogOf();
    await expect(await dialog.findByText(new RegExp(`Derived from WFL-001 ${STRESS_TEXT.word}`))).toBeInTheDocument();
  },
};
