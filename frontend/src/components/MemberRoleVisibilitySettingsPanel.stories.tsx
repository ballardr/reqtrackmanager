import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { freshArgs } from "../testing/freshArgs";
import { buildMemberRoleVisibilityApi, buildProjectVisibility } from "../testing/memberRoleVisibilityFixtures";
import { MemberRoleVisibilitySettingsPanel } from "./MemberRoleVisibilitySettingsPanel";

const fakes = freshArgs({ api: () => buildMemberRoleVisibilityApi() });

/**
 * The "Who can see members' roles" setting: the organisation's default with its enforcement, and a project's own value
 * with the source of an inherited one.
 */
const meta: Meta<typeof MemberRoleVisibilitySettingsPanel> = {
  title: "Components/MemberRoleVisibilitySettingsPanel",
  component: MemberRoleVisibilitySettingsPanel,
  beforeEach: fakes.beforeEach,
  args: { scope: { kind: "project", projectId: "project-1" }, ...fakes.args },
};
export default meta;

type Story = StoryObj<typeof MemberRoleVisibilitySettingsPanel>;

export const AProjectNamesWhereTheValueCameFrom: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Inherited from organisation")).toBeInTheDocument();
    await expect(canvas.getByRole("combobox", { name: /Members' roles are visible to/ })).toHaveValue("inherit");
  },
};

export const SettingAProjectValueAndGoingBack: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: /Members' roles are visible to/ }), "members");
    await expect(args.api!.setProjectVisibility).not.toHaveBeenCalled();
    await userEvent.click(canvas.getByRole("button", { name: "Save who can see members' roles" }));
    await waitFor(() => expect(args.api!.setProjectVisibility).toHaveBeenCalledWith("project-1", "members"));
    await userEvent.click(await canvas.findByRole("button", { name: "Use inherited value" }));
    await waitFor(() => expect(args.api!.setProjectVisibility).toHaveBeenLastCalledWith("project-1", null));
  },
};

export const AParentProjectIsNamedAsTheSource: Story = {
  args: { api: buildMemberRoleVisibilityApi(buildProjectVisibility({ source: "parent_project", visibility: "members", has_parent: true })) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("Inherited from parent project")).toBeInTheDocument();
  },
};

/** The organisation limits every project, so the choice is unavailable and says why. */
export const AnEnforcedProjectCannotChoose: Story = {
  args: { api: buildMemberRoleVisibilityApi(buildProjectVisibility({ enforced: true, own_visibility: "members" })) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const select = await canvas.findByRole("combobox", { name: /Members' roles are visible to/ });
    await expect(select).toBeDisabled();
    await expect(select).toHaveValue("managers");
    await expect(canvas.getByRole("status")).toHaveTextContent("limits members' roles to project managers");
  },
};

export const AnOrganisationChoosesAndEnforces: Story = {
  args: { scope: { kind: "organization", organizationId: "org-1" } },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const select = await canvas.findByRole("combobox", { name: /Members' roles are visible to/ });
    await expect(within(select).queryByRole("option", { name: /Follow the parent/ })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("switch", { name: /Limit every project to project managers/ }));
    await userEvent.click(canvas.getByRole("button", { name: "Save who can see members' roles" }));
    await waitFor(() => expect(args.api!.setOrganizationSettings).toHaveBeenCalledWith("org-1", "managers", true));
    await userEvent.selectOptions(select, "members");
    await userEvent.click(canvas.getByRole("button", { name: "Save who can see members' roles" }));
    await waitFor(() => expect(args.api!.setOrganizationSettings).toHaveBeenLastCalledWith("org-1", "members", false));
    await expect(canvas.queryByRole("switch", { name: /Limit every project/ })).not.toBeInTheDocument();
  },
};

export const ReadOnlyForSomeoneWhoCannotEdit: Story = {
  args: { canEdit: false },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("combobox", { name: /Members' roles are visible to/ })).toBeDisabled();
  },
};
