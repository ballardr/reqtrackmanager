import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { freshArgs } from "../testing/freshArgs";
import { buildMemberRoleVisibilityApi, buildProjectVisibility } from "../testing/memberRoleVisibilityFixtures";
import { ProjectSettingsViewer } from "./ProjectSettingsViewer";

const fakes = freshArgs({ api: () => buildMemberRoleVisibilityApi(buildProjectVisibility({ can_manage: false })) });

/** What someone who can view a project but not manage it finds on its settings page. */
const meta: Meta<typeof ProjectSettingsViewer> = {
  title: "Components/ProjectSettingsViewer",
  component: ProjectSettingsViewer,
  beforeEach: fakes.beforeEach,
  args: { projectId: "project-1", canSeeRoles: true, ...fakes.args },
};
export default meta;

type Story = StoryObj<typeof ProjectSettingsViewer>;

export const ListsMembersWhenTheSettingAllowsIt: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: "Atlas Platform" })).toBeInTheDocument();
    await expect(await canvas.findByText("Priya Shah")).toBeInTheDocument();
  },
};

export const SaysSoWhenOnlyManagersMaySeeRoles: Story = {
  args: { canSeeRoles: false },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText(/visible to project managers only/)).toBeInTheDocument();
    await expect(canvas.queryByRole("table")).not.toBeInTheDocument();
    await expect(args.api!.members).not.toHaveBeenCalled();
  },
};

export const ReportsAFailedLoad: Story = {
  args: { api: buildMemberRoleVisibilityApi(buildProjectVisibility(), { members: async () => { throw new Error("down"); } }) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("alert")).toHaveTextContent("Could not load the members");
  },
};
