import type { Meta, StoryObj } from "@storybook/react-vite";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { ProfileMatricesTab } from "./ProfileMatricesTab";
import { buildMatrix, buildMatrixOptions } from "./ruleFixtures";

const meta: Meta<typeof ProfileMatricesTab> = {
  title: "Modules/Traceability/ProfileMatricesTab",
  component: ProfileMatricesTab,
  args: { orgId: "org-1", profileId: "profile-1" },
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/"), withToast()],
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/matrices/options") ? buildMatrixOptions() : [buildMatrix()]));
  },
};
export default meta;

type Story = StoryObj<typeof ProfileMatricesTab>;

/** The profile's definitions, with a form to add one. */
export const ListsProfileMatrices: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Profile matrices" });
    await userEvent.click(canvas.getByRole("button", { name: "New matrix" }));
    await expect(await within(document.body).findByRole("dialog", { name: "New matrix" })).toBeInTheDocument();
  },
};

/** Long and unbroken names leave the table's shape unchanged. */
export const LongText: Story = {
  beforeEach: () => {
    let reads = 0;
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/matrices/options")) return buildMatrixOptions();
      if (path.endsWith("/matrices")) {
        const long = reads++ > 0;
        return [buildMatrix({ name: stressText(long, "Matrix"), description: stressText(long, "Description", "word") })];
      }
      throw new Error(`Unmocked GET: ${path}`);
    });
  },
  render: (args) => <TextStress width={900} render={() => <ProfileMatricesTab {...args} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table", { name: "Profile matrices" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
