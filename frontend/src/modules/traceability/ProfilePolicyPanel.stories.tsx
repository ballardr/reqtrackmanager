import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, within } from "storybook/test";

import { api } from "../../api/client";
import { withRouter } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { buildProfileView, HIDDEN_CHANGERS, OVERVIEW_PROJECT_ID, PROFILE_URL } from "./overviewFixtures";
import { mockGets } from "./policyFixtures";
import { ProfilePolicyPanel, ProfilePolicyView } from "./ProfilePolicyPanel";

const meta: Meta<typeof ProfilePolicyPanel> = {
  title: "Modules/Governance/ProfilePolicyPanel",
  component: ProfilePolicyPanel,
  args: { projectId: OVERVIEW_PROJECT_ID, profileId: "profile-1", onClose: () => undefined },
  decorators: [withRouter("/")],
  beforeEach: () => mockGets({ [PROFILE_URL("profile-1")]: buildProfileView() }),
};
export default meta;

type Story = StoryObj<typeof ProfilePolicyPanel>;

/** A project subject to a profile reads what it holds, what it requires and who can change it. */
export const ReadsTheProfileAsItAppliesToTheProject: Story = {
  play: async () => {
    const panel = within(await within(document.body).findByRole("dialog", { name: "Regulated delivery" }));
    await expect(await panel.findAllByText("Enforced")).toHaveLength(2);
    const table = within(panel.getByRole("table", { name: "Policy held by Regulated delivery" }));
    await expect(table.getByRole("link", { name: "Approval policy" })).toHaveAttribute(
      "href", `/projects/${OVERVIEW_PROJECT_ID}/admin/governance/governance-approval`,
    );
    await expect(table.getByText("3")).toBeInTheDocument();
    await expect(panel.getByText("Safety (Stakeholder)")).toBeInTheDocument();
    await expect(panel.getByText("Cara Doyle")).toBeInTheDocument();
    await expect(panel.queryByRole("link", { name: "Open the profile page" })).not.toBeInTheDocument();
  },
};

/** A person who may manage the organisation's profile is offered its own page. */
export const OffersTheProfilePageToItsManagers: Story = {
  beforeEach: () => mockGets({ [PROFILE_URL("profile-1")]: buildProfileView({ can_open: true }) }),
  play: async () => {
    const panel = within(await within(document.body).findByRole("dialog", { name: "Regulated delivery" }));
    await expect(await panel.findByRole("link", { name: "Open the profile page" })).toHaveAttribute(
      "href", "/orgs/org-1/admin/governance/governance-profiles?profile=profile-1",
    );
  },
};

/** A profile the project owns opens on the project's own profiles. */
export const AProfileOwnedByAProjectOpensOnThatProject: Story = {
  beforeEach: () => mockGets({
    [PROFILE_URL("profile-1")]: buildProfileView({
      owner_project_id: "project-9", owner_project_name: "Programme Atlas", can_open: true,
      changers: { right: "Manage project governance", names: ["Ana Ruiz"], more: 0, complete: true, names_hidden: false },
    }),
  }),
  play: async () => {
    const panel = within(await within(document.body).findByRole("dialog", { name: "Regulated delivery" }));
    await expect(await panel.findByText("Defined by Programme Atlas.")).toBeInTheDocument();
    await expect(panel.getByRole("link", { name: "Open the profile page" })).toHaveAttribute(
      "href", "/projects/project-9/admin/governance/governance-own-profiles?own_profile=profile-1",
    );
  },
};

/** A member who may not see member roles reads the right that is needed and whom to ask, and no name. */
export const HidesTheNamesFromAMemberWhoMayNotSeeRoles: Story = {
  beforeEach: () => mockGets({ [PROFILE_URL("profile-1")]: buildProfileView({ changers: HIDDEN_CHANGERS }) }),
  play: async () => {
    const panel = within(await within(document.body).findByRole("dialog", { name: "Regulated delivery" }));
    await expect(await panel.findByText("Requires Manage project governance. Ask a project manager.")).toBeInTheDocument();
    await expect(panel.queryByText(/^Right:/)).not.toBeInTheDocument();
  },
};

export const ProfileNotFound: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("Profile not found."));
  },
  play: async () => {
    await expect(await within(document.body).findByText("The profile could not be loaded.")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress
      width={640}
      render={(long) => (
        <ProfilePolicyView
          projectId={OVERVIEW_PROJECT_ID}
          view={buildProfileView(long ? {
            name: STRESS_TEXT.name, description: STRESS_TEXT.name, owner_project_name: STRESS_TEXT.word,
            required_groups: [{ name: STRESS_TEXT.word, defined: true, roles: [STRESS_TEXT.name] }],
            settings: [{ key: "traceability:approval", name: STRESS_TEXT.name, count: 12, row_key: "governance-approval" }],
            changers: { right: "Manage organisation governance", names: [STRESS_TEXT.name, STRESS_TEXT.word], more: 4, complete: false, names_hidden: false },
          } : {})}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await within(canvasElement).findAllByRole("table");
    await expectStressStable(canvasElement);
  },
};
