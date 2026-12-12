import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { buildVersion, buildVersionDetail, fakeWorkflowApi, PROJECT_ID, WORKFLOW_ID } from "./workflowFixtures";
import { WorkflowVersionSwitcher } from "./WorkflowVersionSwitcher";

const VERSIONS = [
  buildVersion({ id: "version-2", version_no: 2, event: "saved", comment: "", is_active: false }),
  buildVersion({ is_active: true }),
];

/** The versions beside a workflow's title: a popover of rows, a viewer for one version and its restore. */
const meta: Meta<typeof WorkflowVersionSwitcher> = {
  title: "Modules/WorkflowCapture/WorkflowVersionSwitcher",
  component: WorkflowVersionSwitcher,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  parameters: { a11y: { test: "error" } },
  args: {
    client: fakeWorkflowApi({ versions: async () => VERSIONS, version: fn(async () => buildVersionDetail()) }),
    scope: { kind: "project", projectId: PROJECT_ID },
    workflowId: WORKFLOW_ID,
    rowVersion: 3,
    canRestore: true,
    refreshKey: "1",
    revision: null,
    onShow: fn(),
    onRestored: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof WorkflowVersionSwitcher>;

/** Each version is a row with its event and date and a marker on the one in use; a row opens the version. */
export const ListsAndShowsAVersion: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /all versions$/ }));
    const popover = within(await within(document.body).findByRole("dialog", { name: "Versions" }));
    await expect(popover.getByRole("button", { name: /Version 1/ })).toHaveTextContent("Activated");
    await expect(popover.getByRole("button", { name: /Version 1/ })).toHaveTextContent("Active");
    await expect(popover.getByRole("button", { name: /Version 2/ })).toHaveTextContent("Saved");
    await userEvent.click(popover.getByRole("button", { name: /Version 1/ }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Version 1" }));
    await expect(dialog.getByRole("table", { name: "Steps" })).toBeInTheDocument();
    await expect(dialog.getByText("First agreed version")).toBeInTheDocument();
  },
};

/** The pill reads the version the page shows: the newest kept version, or the served one while the active version of a pending revision is shown. */
export const PillReadsTheVersionShown: Story = {
  play: async ({ canvasElement }) => {
    const pill = await within(canvasElement).findByRole("button", { name: "Version 2, all versions" });
    await expect(pill).toHaveTextContent("Version 2");
  },
};

export const PillReadsTheActiveVersionWhileItIsShown: Story = {
  args: { revision: { active_version_no: 1, showing: "active" } },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("button", { name: "Version 1, all versions" })).toHaveTextContent("Version 1");
  },
};

/** An approval names who gave it in the row; the other events do not. */
export const NamesWhoApproved: Story = {
  args: {
    client: fakeWorkflowApi({
      versions: async () => [
        buildVersion({
          id: "version-2", version_no: 2, event: "approved", comment: "", is_active: true,
          created_by: { type: "user", id: "user-2", label: "Priya Natarajan", member_count: null, exists: true },
        }),
        buildVersion({ id: "version-1", version_no: 1, event: "submitted", comment: "" }),
      ],
      version: fn(async () => buildVersionDetail()),
    }),
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /all versions$/ }));
    const popover = within(await within(document.body).findByRole("dialog", { name: "Versions" }));
    await expect(popover.getByRole("button", { name: /Version 2/ })).toHaveTextContent(/Approved by Priya Natarajan,/);
    await expect(popover.getByRole("button", { name: /Version 1/ })).toHaveTextContent(/Submitted for review,/);
    await expect(popover.getByRole("button", { name: /Version 1/ })).not.toHaveTextContent("by Avery Quinn");
  },
};

/** Where steps with links would be removed, the person chooses before the restore runs. */
export const RestoreAsksAboutLinkedSteps: Story = {
  args: {
    client: fakeWorkflowApi({
      versions: async () => VERSIONS,
      version: async () => buildVersionDetail(),
      restoreVersion: fn(async (_scope, _workflow, _version, _row, linked) => {
        if (!linked) throw new ApiError(409, "These steps have links or comments.", { code: "steps_in_use", steps: ["STP-003"] });
        return undefined as never;
      }),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const body = within(document.body);
    const restore = async () => {
      const dialog = within(await body.findByRole("dialog", { name: "Restore version 1?" }));
      await userEvent.click(dialog.getByRole("button", { name: "Restore" }));
    };
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /all versions$/ }));
    await userEvent.click(within(await body.findByRole("dialog", { name: "Versions" })).getByRole("button", { name: /Version 1/ }));
    await userEvent.click(within(await body.findByRole("dialog", { name: "Version 1" })).getByRole("button", { name: "Restore as draft" }));
    await restore();
    await expect(await body.findByText(/STP-003/)).toBeInTheDocument();
    await userEvent.selectOptions(body.getByRole("combobox", { name: "These steps" }), "delete");
    await restore();
    await waitFor(() => expect(args.client.restoreVersion).toHaveBeenLastCalledWith(
      expect.anything(), WORKFLOW_ID, "version-1", 3, "delete",
    ));
    await waitFor(() => expect(args.onRestored).toHaveBeenCalled());
  },
};

/** While a revision is pending the popover chooses which content the page shows and offers to discard the revision. */
export const PendingRevisionChoosesTheContent: Story = {
  args: { revision: { active_version_no: 1, showing: "draft" }, onDiscard: fn() },
  play: async ({ args, canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /all versions$/ }));
    const popover = within(await within(document.body).findByRole("dialog", { name: "Versions" }));
    await userEvent.selectOptions(popover.getByRole("combobox", { name: "Content shown" }), "active");
    await expect(args.onShow).toHaveBeenCalledWith("active");
    await expect(within(document.body).queryByRole("dialog", { name: "Versions" })).not.toBeInTheDocument();
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /all versions$/ }));
    await userEvent.click(await within(document.body).findByRole("button", { name: "Discard revision" }));
    await expect(args.onDiscard).toHaveBeenCalled();
  },
};

export const NoDiscardWithoutTheRightToChange: Story = {
  args: { revision: { active_version_no: 1, showing: "draft" }, canRestore: false },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /all versions$/ }));
    await within(document.body).findByRole("combobox", { name: "Content shown" });
    await expect(within(document.body).queryByRole("button", { name: "Discard revision" })).not.toBeInTheDocument();
  },
};

/** A reader reads a version; nothing offers to restore it. */
export const ReaderCannotRestore: Story = {
  args: { canRestore: false },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /all versions$/ }));
    const popover = within(await within(document.body).findByRole("dialog", { name: "Versions" }));
    await userEvent.click(popover.getByRole("button", { name: /Version 1/ }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Version 1" }));
    await expect(dialog.queryByRole("button", { name: "Restore as draft" })).not.toBeInTheDocument();
  },
};

/** With no kept version there is nothing to open, so no chevron is drawn. */
export const NoVersions: Story = {
  args: { client: fakeWorkflowApi() },
  play: async ({ canvasElement }) => {
    await new Promise((resolve) => setTimeout(resolve, 0));
    await expect(within(canvasElement).queryByRole("button", { name: "Versions" })).not.toBeInTheDocument();
  },
};
