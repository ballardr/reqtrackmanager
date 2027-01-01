import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../../api/client";
import type { LockedSetting } from "../../../api/configurationLocks";
import { buildUser, withStatefulAuth, withToast } from "../../../testing/storybook-helpers";
import { OrgComparisonSettingsPanel, ProjectComparisonSettingsPanel } from "./ComparisonSettingsPanel";
import { buildRoleLink, buildSettings, ORG_SETTINGS } from "./fixtures";

const meta: Meta<typeof ProjectComparisonSettingsPanel> = {
  title: "Modules/Decisions/Comparisons/ComparisonSettingsPanel",
  component: ProjectComparisonSettingsPanel,
  args: { projectId: "project-1" },
  decorators: [withToast(), withStatefulAuth(buildUser())],
};
export default meta;

type Story = StoryObj<typeof ProjectComparisonSettingsPanel>;

function mockReads(locks: LockedSetting[] = []) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/comparison-settings")) return path.includes("/orgs/") ? ORG_SETTINGS : buildSettings();
    if (path.endsWith("/module-role-links")) return [buildRoleLink()];
    if (path.endsWith("/configuration-locks")) return locks;
    throw new Error(`Unmocked GET: ${path}`);
  });
}

/** Returning to the inherited value shows it before it is saved, and only what changed is sent. */
export const ProjectFollowsAgain: Story = {
  beforeEach: () => {
    mockReads();
    spyOn(api, "put").mockResolvedValue(buildSettings({ moderation_by: "editors", moderation_by_source: "default", own_moderation_by: null }));
  },
  play: async ({ canvasElement }) => {
    const card = within(await within(canvasElement).findByRole("region", { name: "Options comparison settings" }));
    await expect(card.getByText("Inherited from organisation")).toBeInTheDocument();
    await expect(card.getByRole("checkbox", { name: "A concluded comparison counts as approved" })).toBeChecked();
    const moderation = card.getByRole("combobox", { name: "Who can moderate independent scores" });
    await expect(moderation).toHaveValue("moderator");
    await userEvent.click(card.getByRole("button", { name: "Use inherited value" }));
    await expect(moderation).toHaveValue("editors");
    await userEvent.click(card.getByRole("button", { name: "Save options comparison settings" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(
      "/api/v1/projects/project-1/modules/decisions/comparison-settings", { moderation_by: null },
    ));
    await waitFor(() => expect(card.getByRole("button", { name: "Save options comparison settings" })).toBeDisabled());
  },
};

/** A setting a governance profile locks is unavailable and says which profile holds it. */
export const LockedByAProfile: Story = {
  beforeEach: () => mockReads([{
    key: "decisions:comparison_moderation_by", name: "Who can moderate independent scores", sources: ["Procurement"],
    required: "Moderator only", value: "moderator",
  } as LockedSetting]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText(/locked by “Procurement”/)).toBeInTheDocument();
    await expect(canvas.getByRole("combobox", { name: "Who can moderate independent scores" })).toBeDisabled();
    await expect(canvas.queryByRole("button", { name: "Use inherited value" })).not.toBeInTheDocument();
  },
};

export const Organisation: Story = {
  render: () => <OrgComparisonSettingsPanel orgId="org-1" />,
  beforeEach: () => {
    mockReads();
    spyOn(api, "put").mockResolvedValue({ ...ORG_SETTINGS, concluded_counts_as_approved: true, own_concluded_counts_as_approved: true });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("checkbox", { name: "A concluded comparison counts as approved" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save options comparison settings" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(
      "/api/v1/orgs/org-1/modules/decisions/comparison-settings", { concluded_counts_as_approved: true },
    ));
    await expect(await canvas.findByRole("region", { name: "Linked roles" })).toBeInTheDocument();
  },
};
