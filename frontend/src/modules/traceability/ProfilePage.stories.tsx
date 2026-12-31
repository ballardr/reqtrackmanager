import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api, ApiError } from "../../api/client";
import { withRouter, withToast } from "../../testing/storybook-helpers";
import { DEFAULT_PROFILE, ENFORCED_PROFILE, enabledModules, ORG_ID, profileScreenResponse } from "./profileFixtures";
import { ProfilePage } from "./ProfilePage";
import { profileLifecycle, profileStageWorkflow } from "./approvalFixtures";
import { buildProfileLinkReview } from "./policyFixtures";

const meta: Meta<typeof ProfilePage> = {
  title: "Modules/Governance/ProfilePage",
  component: ProfilePage,
  args: { orgId: ORG_ID, profileId: ENFORCED_PROFILE.id, onBack: fn() },
  decorators: [withToast(), (Story, context) => withRouter((context.parameters.address as string | undefined) ?? "/")(Story, context)],
};
export default meta;

type Story = StoryObj<typeof ProfilePage>;

/** Reads the profile and the parts that are off; by default every policy part is on, so every tab is offered. */
function mockProfile(disabled = ["traceability_rules", "traceability_matrices"]) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/enabled-modules")) return enabledModules(disabled);
    if (path.endsWith("/approval")) return { types: [], role_options: [] };
    if (path.endsWith("/modules/traceability/profiles")) return [ENFORCED_PROFILE, DEFAULT_PROFILE];
    if (path.endsWith("/lifecycle")) return profileLifecycle();
    if (path.endsWith("/stage-workflow")) return profileStageWorkflow();
    if (path.endsWith("/review")) return { types: [] };
    if (path.includes("/link-review")) return buildProfileLinkReview([]);
    const found = profileScreenResponse(path, ENFORCED_PROFILE);
    if (found !== undefined) return found;
    return {};
  });
}

/** The header names the profile and its mode; Overview is open; Profiles returns to the list. */
export const ShowsTheOverview: Story = {
  beforeEach: () => mockProfile(),
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: "Safety critical" })).toBeInTheDocument();
    await expect(canvas.getByRole("tab", { name: "Overview", selected: true })).toBeInTheDocument();
    await expect(canvas.getAllByRole("tab").map((tab) => tab.textContent)).toEqual(
      ["Overview", "Approval", "Lifecycle and review", "Baseline", "Required setup"],
    );
    await userEvent.click(canvas.getByRole("button", { name: /Profiles/ }));
    await expect(args.onBack).toHaveBeenCalled();
  },
};

/** A chevron beside the name lists the organisation's other profiles and opens one by its address. */
export const SwitchesToAnotherProfile: Story = {
  beforeEach: () => mockProfile(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Switch profile" }));
    const other = await within(document.body).findByRole("link", { name: DEFAULT_PROFILE.name });
    await expect(other).toHaveAttribute("href", `/?profile=${DEFAULT_PROFILE.id}`);
    await expect(within(document.body).queryByRole("link", { name: ENFORCED_PROFILE.name })).not.toBeInTheDocument();
  },
};

/** The back control is drawn as a link, not a bordered button. */
export const BackIsALink: Story = {
  beforeEach: () => mockProfile(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const back = await canvas.findByRole("button", { name: /Profiles/ });
    await expect(back).toHaveClass("link-button");
    await expect(back).not.toHaveClass("btn");
  },
};

/** A part that is switched off for the organisation is left out, and so is a tab with no part left. */
export const LeavesOutTabsOfPartsThatAreOff: Story = {
  beforeEach: () => mockProfile([
    "lifecycle_policies", "review_policies", "baseline_policies", "required_groups", "traceability_rules", "traceability_matrices",
  ]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("tab", { name: "Approval" });
    await expect(canvas.queryByRole("tab", { name: "Lifecycle and review" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("tab", { name: "Baseline" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("tab", { name: "Required setup" })).not.toBeInTheDocument();
  },
};

/** The tab of similar policies heads each one with its name. */
export const HeadsEachSimilarPolicy: Story = {
  beforeEach: () => mockProfile(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("tab", { name: "Lifecycle and review" }));
    for (const name of ["Lifecycle", "Review schedules", "Link review"]) {
      await expect(await canvas.findByRole("region", { name })).toBeInTheDocument();
    }
  },
};

/** An address that names a part opens the tab the part is drawn on. */
export const OpensThePartNamedByTheAddress: Story = {
  parameters: { address: "/?tab=review" },
  beforeEach: () => mockProfile(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("tab", { name: "Lifecycle and review", selected: true })).toBeInTheDocument();
  },
};

/** Choosing a tab shows its panel. */
export const SwitchesTab: Story = {
  beforeEach: () => mockProfile(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("tab", { name: "Approval" }));
    await waitFor(() => expect(canvas.getByRole("tab", { name: "Approval", selected: true })).toBeInTheDocument());
    await expect(canvas.getByRole("tabpanel")).toBeInTheDocument();
  },
};

/** A profile that does not exist shows a message and the way back, never a spinner. */
export const NotFound: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new ApiError(404, "Profile not found."));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("This profile does not exist or has been deleted.")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: /Profiles/ })).toBeInTheDocument();
  },
};

/** A failed load offers Retry. */
export const LoadFailure: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new ApiError(500, "Server error."));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("button", { name: "Retry" })).toBeInTheDocument();
  },
};

/** A Default profile opens the same way, with no exemptions section. */
export const DefaultProfile: Story = {
  args: { profileId: DEFAULT_PROFILE.id },
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => profileScreenResponse(path, DEFAULT_PROFILE) ?? {});
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("heading", { name: "Standard review" });
    await expect(canvas.queryByRole("heading", { name: "Exemptions" })).not.toBeInTheDocument();
  },
};

export const DarkTheme: Story = { ...ShowsTheOverview, globals: { theme: "dark" } };
