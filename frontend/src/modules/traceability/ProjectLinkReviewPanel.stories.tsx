import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildProject, withRouter, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { buildProjectLinkReview, mockGets, ORG_ID, PROJECT_ID, projectLinkReviewUrl } from "./policyFixtures";
import { ProjectLinkReviewPanel } from "./ProjectLinkReviewPanel";

const reads = (data = buildProjectLinkReview()) => ({
  [projectLinkReviewUrl]: data,
  [`/api/v1/projects/${PROJECT_ID}`]: buildProject({ id: PROJECT_ID, organization_id: ORG_ID }),
});

const meta: Meta<typeof ProjectLinkReviewPanel> = {
  title: "Modules/Governance/ProjectLinkReviewPanel",
  component: ProjectLinkReviewPanel,
  args: { projectId: PROJECT_ID },
  decorators: [withRouter("/"), withToast()],
  beforeEach: () => mockGets(reads()),
};
export default meta;

type Story = StoryObj<typeof ProjectLinkReviewPanel>;

export const ShowsTheRulesInForceWithSources: Story = {
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Link review rules in force" }));
    const row = table.getByRole("cell", { name: "Requirement" }).closest("tr")!;
    await expect(within(row).getByText("Review required · Not valid · Notified")).toBeInTheDocument();
    await expect(within(row).getByText("This project")).toBeInTheDocument();
  },
};

export const SavingSendsTheProjectsOwnRules: Story = {
  play: async ({ canvasElement }) => {
    spyOn(api, "put").mockResolvedValue(buildProjectLinkReview(true, [buildProjectLinkReview().own![1]]));
    const canvas = within(canvasElement);
    const form = within(await canvas.findByRole("region", { name: "Project policy" }));
    await userEvent.click(form.getByRole("button", { name: "Actions for Requirement, Derives from" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Remove" }));
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(projectLinkReviewUrl, { rules: [buildProjectLinkReview().own![1]] }));
    await expect(await within(document.body).findByText("Link review policy saved.")).toBeInTheDocument();
  },
};

export const UseInheritedValueFollowsTheParentProject: Story = {
  play: async ({ canvasElement }) => {
    spyOn(api, "put").mockResolvedValue(buildProjectLinkReview(true, null));
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Use inherited value" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(projectLinkReviewUrl, { rules: null }));
    await expect(await canvas.findByText("Inherited from Programme Atlas")).toBeInTheDocument();
  },
};

export const AReaderWhoCannotManageSeesOnlyWhatApplies: Story = {
  beforeEach: () => mockGets(reads(buildProjectLinkReview(false))),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Link review rules in force" });
    await expect(canvas.queryByRole("region", { name: "Project policy" })).not.toBeInTheDocument();
  },
};

export const NoRuleInForce: Story = {
  beforeEach: () => mockGets(reads({ ...buildProjectLinkReview(false), effective: [] })),
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText(/No rule is set: a marked link is reported/)).toBeInTheDocument();
  },
};

export const LongText: Story = {
  beforeEach: () => {
    let calls = 0;
    mockGets({
      ...reads(),
      [projectLinkReviewUrl]: () => {
        const data = buildProjectLinkReview(false);
        if (calls++ % 2 === 1) {
          data.record_types[0].label = STRESS_TEXT.name;
          data.link_types[0].forward_name = STRESS_TEXT.word;
          data.effective[0].source = STRESS_TEXT.name;
        }
        return data;
      },
    });
  },
  render: (args) => <TextStress render={() => <ProjectLinkReviewPanel {...args} />} width={900} />,
  play: async ({ canvasElement }) => {
    await within(canvasElement).findAllByRole("table", { name: "Link review rules in force" });
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = { ...ShowsTheRulesInForceWithSources, globals: { theme: "dark" } };
