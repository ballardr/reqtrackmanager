import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { buildVersion, fakeWorkflowApi, PROJECT_ID, WORKFLOW_ID } from "./workflowFixtures";
import { WorkflowVersionSwitcher } from "./WorkflowVersionSwitcher";

const VERSIONS = [
  buildVersion({ id: "version-2", version_no: 2, event: "saved", comment: "", is_served: false }),
  buildVersion({ is_served: true }),
];

/** The version control beside a workflow's title: a pill, and a popover of the current content and every kept version. */
const meta: Meta<typeof WorkflowVersionSwitcher> = {
  title: "Modules/WorkflowCapture/WorkflowVersionSwitcher",
  component: WorkflowVersionSwitcher,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  parameters: { a11y: { test: "error" } },
  args: {
    client: fakeWorkflowApi({ versions: async () => VERSIONS }),
    scope: { kind: "project", projectId: PROJECT_ID },
    workflowId: WORKFLOW_ID,
    status: "draft",
    refreshKey: "1",
    revision: null,
    shown: null,
    onChoose: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof WorkflowVersionSwitcher>;

const openPopover = async (canvasElement: HTMLElement) => {
  await userEvent.click(await within(canvasElement).findByRole("button", { name: /all versions$/ }));
  return within(await within(document.body).findByRole("dialog", { name: "Versions" }));
};

/** The current content is the first row and is marked shown; each version is a row with its event and date and a marker on the one in use. */
export const ListsTheCurrentContentAndEveryVersion: Story = {
  play: async ({ canvasElement }) => {
    const popover = await openPopover(canvasElement);
    await expect(popover.getByRole("button", { name: /Draft/ })).toHaveTextContent("Shown");
    await expect(popover.getByRole("button", { name: /Version 1/ })).toHaveTextContent("Approved");
    await expect(popover.getByRole("button", { name: /Version 2/ })).toHaveTextContent("Saved");
    await expect(popover.getByRole("button", { name: /Version 2/ })).not.toHaveTextContent("Shown");
  },
};

/** A row asks for that version; the current row asks for the current content. */
export const ChoosingARowReportsTheChoice: Story = {
  play: async ({ args, canvasElement }) => {
    const popover = await openPopover(canvasElement);
    await userEvent.click(popover.getByRole("button", { name: /Version 1/ }));
    await expect(args.onChoose).toHaveBeenLastCalledWith("version-1");
    const again = await openPopover(canvasElement);
    await userEvent.click(again.getByRole("button", { name: /Draft/ }));
    await expect(args.onChoose).toHaveBeenLastCalledWith(null);
  },
};

/** The pill reads the newest kept version the current content continues from. */
export const PillReadsTheVersionTheContentContinuesFrom: Story = {
  play: async ({ canvasElement }) => {
    const pill = await within(canvasElement).findByRole("button", { name: "Version 2, all versions" });
    await expect(pill).toHaveTextContent("Version 2");
  },
};

/** While a kept version is shown the pill reads it and its row is the one marked shown. */
export const PillReadsTheVersionShown: Story = {
  args: { shown: buildVersion({ is_served: true }) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("button", { name: "Version 1, all versions" })).toHaveTextContent("Version 1");
    const popover = await openPopover(canvasElement);
    await expect(popover.getByRole("button", { name: /Version 1/ })).toHaveTextContent("Shown");
    await expect(popover.getByRole("button", { name: /Draft/ })).not.toHaveTextContent("Shown");
  },
};

/** An Approved workflow with no revision has no separate current row: its version in use is the current content. */
export const ApprovedWorkflowListsOnlyVersions: Story = {
  args: { status: "approved" },
  play: async ({ args, canvasElement }) => {
    const popover = await openPopover(canvasElement);
    await expect(popover.queryByRole("button", { name: /Approved$/ })).not.toBeInTheDocument();
    await expect(popover.getByRole("button", { name: /Version 1/ })).toHaveTextContent("Shown");
    await userEvent.click(popover.getByRole("button", { name: /Version 1/ }));
    await expect(args.onChoose).toHaveBeenLastCalledWith(null);
  },
};

/** An approval names who gave it in the row; the other events do not. */
export const NamesWhoApproved: Story = {
  args: {
    client: fakeWorkflowApi({
      versions: async () => [
        buildVersion({
          id: "version-2", version_no: 2, event: "approved", comment: "", is_served: true,
          created_by: { type: "user", id: "user-2", label: "Priya Natarajan", member_count: null, exists: true },
        }),
        buildVersion({ id: "version-1", version_no: 1, event: "submitted", comment: "" }),
      ],
    }),
  },
  play: async ({ canvasElement }) => {
    const popover = await openPopover(canvasElement);
    await expect(popover.getByRole("button", { name: /Version 2/ })).toHaveTextContent(/Approved by Priya Natarajan,/);
    await expect(popover.getByRole("button", { name: /Version 1/ })).toHaveTextContent(/Submitted for review,/);
    await expect(popover.getByRole("button", { name: /Version 1/ })).not.toHaveTextContent("by Avery Quinn");
  },
};

/** While a revision is pending the current row is the draft revision and the popover offers to discard it. */
export const PendingRevisionOffersTheDraftAndDiscard: Story = {
  args: { status: "draft", revision: { approved_version_no: 1 }, onDiscard: fn() },
  play: async ({ args, canvasElement }) => {
    const popover = await openPopover(canvasElement);
    await expect(popover.getByRole("button", { name: /Draft revision/ })).toHaveTextContent("Shown");
    await userEvent.click(popover.getByRole("button", { name: "Discard revision" }));
    await expect(args.onDiscard).toHaveBeenCalled();
    await expect(within(document.body).queryByRole("dialog", { name: "Versions" })).not.toBeInTheDocument();
  },
};

export const NoDiscardWithoutTheRightToChange: Story = {
  args: { revision: { approved_version_no: 1 } },
  play: async ({ canvasElement }) => {
    const popover = await openPopover(canvasElement);
    await expect(popover.getByRole("button", { name: /Draft revision/ })).toBeInTheDocument();
    await expect(within(document.body).queryByRole("button", { name: "Discard revision" })).not.toBeInTheDocument();
  },
};

/** With no kept version there is nothing to choose, so no pill is drawn. */
export const NoVersions: Story = {
  args: { client: fakeWorkflowApi() },
  play: async ({ canvasElement }) => {
    await new Promise((resolve) => setTimeout(resolve, 0));
    await expect(within(canvasElement).queryByRole("button", { name: /all versions$/ })).not.toBeInTheDocument();
  },
};
