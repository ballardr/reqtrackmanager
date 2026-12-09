import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { DeriveProposalDialog } from "./DeriveProposalDialog";
import { fakeWorkflowApi, PROJECT_ID, WORKFLOW_ID } from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };
const SOURCE = {
  id: WORKFLOW_ID, unique_code: "WFL-001", title: "Inspect a wind turbine", organization_id: null, has_pending_revision: false,
};

/** Starting a proposal from a workflow: the title and, with a draft revision, which content to copy. */
const meta: Meta<typeof DeriveProposalDialog> = {
  title: "Modules/WorkflowCapture/DeriveProposalDialog",
  component: DeriveProposalDialog,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: { client: fakeWorkflowApi(), scope: SCOPE, source: SOURCE, onClose: fn(), onDerived: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof DeriveProposalDialog>;

const dialogOf = async () => within(await within(document.body).findByRole("dialog", { name: /^Derive a proposal from / }));

/** With no title typed the server names the proposal, and nothing but the source is sent. */
export const DerivesWithTheDefaultTitle: Story = {
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await expect(requiredCaptions(document.querySelector("[role=dialog]")!)).toEqual([]);
    await expect(dialog.queryByRole("combobox", { name: "Content" })).not.toBeInTheDocument();
    await expect(dialog.getByText(/Links, comments, tags and places are not copied/)).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Derive" }));
    await waitFor(() => expect(args.client.derive).toHaveBeenCalledWith(SCOPE, { source_workflow_id: WORKFLOW_ID }));
    await expect(args.onDerived).toHaveBeenCalled();
  },
};

/** A source with a draft revision offers its approved content (the default) or the draft. */
export const ChoosesTheContentOfARevision: Story = {
  args: { source: { ...SOURCE, has_pending_revision: true } },
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await userEvent.type(dialog.getByRole("textbox", { name: "Title" }), "  Inspect by drone ");
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Content" }), "draft");
    await userEvent.click(dialog.getByRole("button", { name: "Derive" }));
    await waitFor(() => expect(args.client.derive).toHaveBeenCalledWith(SCOPE, {
      source_workflow_id: WORKFLOW_ID, title: "Inspect by drone", source: "draft",
    }));
  },
};

/** A refusal is shown and the dialog stays open, so the request can be corrected. */
export const ARefusalKeepsTheDialogOpen: Story = {
  args: {
    client: fakeWorkflowApi({ derive: fn(async () => { throw new ApiError(409, "You may not copy a draft of this workflow."); }) }),
  },
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await userEvent.click(dialog.getByRole("button", { name: "Derive" }));
    await expect(await dialog.findByText("You may not copy a draft of this workflow.")).toBeInTheDocument();
    await expect(args.onDerived).not.toHaveBeenCalled();
    await expect(dialog.getByRole("button", { name: "Derive" })).toBeEnabled();
  },
};

export const LongText: Story = {
  args: { source: { ...SOURCE, title: STRESS_TEXT.word } },
  play: async () => {
    const dialog = await dialogOf();
    await expect(dialog.getByRole("textbox", { name: "Title" })).toHaveAttribute("placeholder", `${STRESS_TEXT.word} (proposed)`);
  },
};
