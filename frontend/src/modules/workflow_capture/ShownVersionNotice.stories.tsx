import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { ShownVersionNotice } from "./ShownVersionNotice";
import { buildVersion } from "./workflowFixtures";

/** The line a workflow page draws while it shows a kept version: read-only, with Return to current. */
const meta: Meta<typeof ShownVersionNotice> = {
  title: "Modules/WorkflowCapture/ShownVersionNotice",
  component: ShownVersionNotice,
  parameters: { a11y: { test: "error" } },
  args: { version: buildVersion({ event: "saved" }), revisionPending: false, onReturn: fn() },
};
export default meta;
type Story = StoryObj<typeof ShownVersionNotice>;

/** An older version says it is a kept version, and Return to current shows the current content again. */
export const KeptVersion: Story = {
  play: async ({ args, canvasElement }) => {
    const notice = within(canvasElement).getByRole("note", { name: "Version shown" });
    await expect(notice).toHaveTextContent("Version 1 is a kept version and is read-only.");
    await expect(notice).toHaveTextContent(/Saved by Avery Quinn, .*First agreed version/);
    await userEvent.click(within(notice).getByRole("button", { name: "Return to current" }));
    await expect(args.onReturn).toHaveBeenCalledTimes(1);
  },
};

/** The approved version in use names itself and says the revision is the current content. */
export const ApprovedVersionDuringARevision: Story = {
  args: { version: buildVersion({ id: "version-2", version_no: 2, is_served: true }), revisionPending: true },
  play: async ({ canvasElement }) => {
    const notice = within(canvasElement).getByRole("note", { name: "Version shown" });
    await expect(notice).toHaveTextContent("Version 2 is the approved version in use and is read-only. The revision being written is the current content.");
  },
};
