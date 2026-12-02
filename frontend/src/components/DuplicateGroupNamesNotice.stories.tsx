import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { buildHandlesApi, HANDLE_ORG_ID } from "../testing/handleFixtures";
import { DuplicateGroupNamesNotice } from "./DuplicateGroupNamesNotice";

/** A warning above the group list when groups created before names had to be unique still share one. */
const meta: Meta<typeof DuplicateGroupNamesNotice> = {
  title: "Components/DuplicateGroupNamesNotice",
  component: DuplicateGroupNamesNotice,
  args: { organizationId: HANDLE_ORG_ID },
};
export default meta;

type Story = StoryObj<typeof DuplicateGroupNamesNotice>;

export const NamesTheSharedNames: Story = {
  args: { api: buildHandlesApi({ duplicateGroupNames: async () => [{ name: "Platform", group_ids: ["g1", "g2"] }, { name: "Support", group_ids: ["g3", "g4"] }] }) },
  play: async ({ canvasElement }) => {
    const notice = await within(canvasElement).findByRole("status");
    await expect(notice).toHaveTextContent("Groups that share a name");
    await expect(notice).toHaveTextContent("Platform, Support");
  },
};

export const NothingWhenNamesAreUnique: Story = {
  args: { api: buildHandlesApi() },
  play: async ({ canvasElement }) => {
    await new Promise((resolve) => setTimeout(resolve, 100));
    await expect(within(canvasElement).queryByRole("status")).not.toBeInTheDocument();
  },
};
