import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { withRouter, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { OrgGrantAuthorityPanel } from "./OrgGrantAuthorityPanel";
import type { GrantAuthority } from "./types";

const URL = "/api/v1/orgs/org-1/modules/traceability/required-group-authority";
const SWITCH = "Require the right to grant a group's roles";

const meta: Meta<typeof OrgGrantAuthorityPanel> = {
  title: "Modules/Traceability/OrgGrantAuthorityPanel",
  component: OrgGrantAuthorityPanel,
  args: { orgId: "org-1" },
  decorators: [withToast(), withRouter("/orgs/org-1/admin/governance-required-groups")],
};
export default meta;

type Story = StoryObj<typeof OrgGrantAuthorityPanel>;

function state(over: Partial<GrantAuthority> = {}): GrantAuthority {
  return {
    required: false,
    can_change: true,
    groups: [{
      required_group_id: "rg-1", profile_id: "profile-1", profile_name: "Regulated delivery", mode: "enforced",
      group_name: "Safety team", defined: false, roles: ["Stakeholder"],
    }],
    ...over,
  };
}

/** Off by default; switching it on saves at once and lists the groups already in place. */
export const SwitchesItOn: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(state());
    spyOn(api, "put").mockResolvedValue(state({ required: true }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const toggle = await canvas.findByRole("switch", { name: SWITCH });
    await expect(toggle).not.toBeChecked();
    await expect(canvas.getByText("Safety team")).toBeInTheDocument();
    await userEvent.click(toggle);
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(URL, { required: true }));
  },
};

/** Switching it off relaxes a control, so it is confirmed first. */
export const ConfirmsBeforeSwitchingOff: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(state({ required: true }));
    spyOn(api, "put").mockResolvedValue(state());
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("switch", { name: SWITCH }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    const dialog = await within(document.body).findByRole("dialog", { name: "Stop checking the right to grant" });
    await expect(api.put).not.toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop checking" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(URL, { required: false }));
  },
};

/** Someone who manages governance but is not an administrator sees the setting and cannot change it. */
export const ReadOnlyForAGovernanceHolder: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(state({ can_change: false, groups: [] }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("switch", { name: SWITCH })).toHaveAttribute("aria-disabled", "true");
    await expect(canvas.getByText("Only an organisation administrator can change this.")).toBeInTheDocument();
    await expect(canvas.getByText("No profile requires a group.")).toBeInTheDocument();
  },
};

export const LoadFailure: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("down"));
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("The required group setting could not be loaded.")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string): Promise<never> => {
      const long = path.includes("/long/");
      const groups = [1, 2, 3].map((n) => ({
        required_group_id: `rg-${n}`, profile_id: "p", mode: "default" as const, defined: true,
        profile_name: stressText(long, "Regulated"), group_name: stressText(long, "Safety", n === 2 ? "word" : "name"),
        roles: [stressText(long, "Member", "word")],
      }));
      return state({ groups }) as never;
    });
  },
  render: () => <TextStress render={(long) => <OrgGrantAuthorityPanel orgId={long ? "long" : "short"} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table")).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = { ...SwitchesItOn, globals: { theme: "dark" } };
