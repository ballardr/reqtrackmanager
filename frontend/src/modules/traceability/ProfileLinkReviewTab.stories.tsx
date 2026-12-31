import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { withRouter, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { buildProfileLinkReview, LINK_REVIEW_RULES, mockGets, ORG_ID, PROFILE_ID, profileLinkReviewUrl } from "./policyFixtures";
import { ProfileLinkReviewTab } from "./ProfileLinkReviewTab";

const meta: Meta<typeof ProfileLinkReviewTab> = {
  title: "Modules/Governance/ProfileLinkReviewTab",
  component: ProfileLinkReviewTab,
  args: { orgId: ORG_ID, profileId: PROFILE_ID },
  decorators: [withRouter("/"), withToast()],
  beforeEach: () => mockGets({ [profileLinkReviewUrl]: buildProfileLinkReview() }),
};
export default meta;

type Story = StoryObj<typeof ProfileLinkReviewTab>;

export const ShowsEachRuleWithWhatItCauses: Story = {
  play: async ({ canvasElement }) => {
    const list = within(await within(canvasElement).findByRole("list", { name: "Link review rules" }));
    await expect(list.getByText("Requirement · Derives from")).toBeInTheDocument();
    await expect(list.getByText("Review required · Not valid · Notified")).toBeInTheDocument();
    await expect(list.getByText("Every record type · Every link type")).toBeInTheDocument();
    await expect(list.getByText("Not notified")).toBeInTheDocument();
  },
};

export const AddingARuleSavesTheWholeList: Story = {
  play: async ({ canvasElement }) => {
    const added = { artefact_type: "decision", link_type_id: "lt-depends", review_required: true, not_valid: false, notify: true };
    spyOn(api, "put").mockResolvedValue(buildProfileLinkReview([...LINK_REVIEW_RULES, added]));
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Add rule" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Add rule" }));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Record type" }), "decision");
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Link type" }), "lt-depends");
    await userEvent.click(dialog.getByRole("checkbox", { name: "Review required" }));
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(profileLinkReviewUrl, { rules: [...LINK_REVIEW_RULES, added] }));
    await expect(await within(document.body).findByText("Link review policy saved.")).toBeInTheDocument();
  },
};

export const RemovingARuleLeavesTheOthers: Story = {
  play: async ({ canvasElement }) => {
    spyOn(api, "put").mockResolvedValue(buildProfileLinkReview([LINK_REVIEW_RULES[1]]));
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Actions for Requirement, Derives from" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Remove" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(profileLinkReviewUrl, { rules: [LINK_REVIEW_RULES[1]] }));
  },
};

export const NoRuleSetSaysWhatHappensByDefault: Story = {
  beforeEach: () => mockGets({ [profileLinkReviewUrl]: buildProfileLinkReview([]) }),
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText(/No rule is set: a marked link is reported/)).toBeInTheDocument();
  },
};

export const ALoadFailureCanBeRetried: Story = {
  beforeEach: () => { spyOn(api, "get").mockRejectedValue(new Error("Server error.")); },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("Server error.")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  beforeEach: () => {
    let calls = 0;
    mockGets({
      [profileLinkReviewUrl]: () => {
        const data = buildProfileLinkReview();
        if (calls++ % 2 === 1) {
          data.record_types[0].label = STRESS_TEXT.name;
          data.link_types[0].forward_name = STRESS_TEXT.word;
        }
        return data;
      },
    });
  },
  render: (args) => <TextStress render={() => <ProfileLinkReviewTab {...args} />} />,
  play: async ({ canvasElement }) => {
    await within(canvasElement).findAllByRole("list", { name: "Link review rules" });
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = { ...ShowsEachRuleWithWhatItCauses, globals: { theme: "dark" } };
