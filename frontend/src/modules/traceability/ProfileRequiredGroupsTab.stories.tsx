import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { withRouter, withToast } from "../../testing/storybook-helpers";
import { ProfileRequiredGroupsTab } from "./ProfileRequiredGroupsTab";
import type { ProfileRequiredGroups } from "./types";

const ORG_ID = "org-1";
const URL = `/api/v1/orgs/${ORG_ID}/modules/traceability/profiles/p-1`;

const DATA: ProfileRequiredGroups = {
  groups: [
    { id: "r-1", org_group_id: "g-1", org_group_name: "Safety", group_name: null, roles: [{ kind: "project", key: "stakeholder", label: "Stakeholder" }] },
    { id: "r-2", org_group_id: null, org_group_name: null, group_name: "Assurance team", roles: [{ kind: "project", key: "member", label: "Member" }] },
  ],
  role_options: [{ kind: "project", key: "member", label: "Member", scope: "project" }],
};

const PREVIEW = {
  projects: [{
    project_id: "proj-1", project_name: "HBR Harbour crossing", created_groups: [], added: [],
    removed: [{ group_name: "Safety", role_label: "Stakeholder", source_name: "Regulated" }], kept: [],
  }],
};

const meta: Meta<typeof ProfileRequiredGroupsTab> = {
  title: "Modules/Governance/ProfileRequiredGroupsTab",
  component: ProfileRequiredGroupsTab,
  args: { orgId: ORG_ID, profileId: "p-1", onChanged: fn() },
  decorators: [withRouter("/"), withToast()],
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(DATA);
  },
};
export default meta;

type Story = StoryObj<typeof ProfileRequiredGroupsTab>;

/** Each required group shows its kind and the roles it holds. */
export const ListsTheGroups: Story = {
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Required groups" }));
    await expect(table.getByText("Safety")).toBeInTheDocument();
    await expect(table.getByText("Organisation group")).toBeInTheDocument();
    await expect(table.getByText("Assurance team")).toBeInTheDocument();
    await expect(table.getByText("Project group")).toBeInTheDocument();
  },
};

/** Removing a requirement asks, then shows the access it withdraws before anything is saved. */
export const RemovesAfterShowingTheAccessChange: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(DATA);
    spyOn(api, "post").mockResolvedValue(PREVIEW);
    spyOn(api, "delete").mockResolvedValue({ ...DATA, groups: [DATA.groups[1]] });
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(await canvas.findByRole("button", { name: "Actions for Safety" }));
    await userEvent.click(await body.findByRole("menuitem", { name: "Remove requirement" }));
    const confirm = within(await body.findByRole("dialog", { name: "Remove requirement" }));
    await userEvent.click(confirm.getByRole("button", { name: "Remove requirement" }));
    const access = within(await body.findByRole("dialog", { name: "Project access changes" }));
    await expect(api.post).toHaveBeenCalledWith(`${URL}/access-preview`, { remove_required_group_id: "r-1" });
    await expect(api.delete).not.toHaveBeenCalled();
    await userEvent.click(access.getByRole("button", { name: "Apply change" }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith(`${URL}/required-groups/r-1`));
    await expect(await body.findByText("Required group removed.")).toBeInTheDocument();
    await expect(args.onChanged).toHaveBeenCalled();
  },
};

export const Empty: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ groups: [], role_options: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("This profile requires no group.")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Add required group" })).toBeInTheDocument();
  },
};

export const LoadFails: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("Forbidden"));
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("The required groups could not be loaded.")).toBeInTheDocument();
  },
};

export const DarkTheme: Story = { ...ListsTheGroups, globals: { theme: "dark" } };

/** Long group and role names keep the columns aligned. */
export const LongText: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      const long = path.includes("p-long");
      return {
        ...DATA,
        groups: DATA.groups.map((g) => ({
          ...g,
          org_group_name: g.org_group_name && stressText(long, g.org_group_name),
          group_name: g.group_name && stressText(long, g.group_name),
          roles: g.roles.map((r) => ({ ...r, label: stressText(long, r.label) })),
        })),
      };
    });
  },
  render: () => <TextStress render={(long) => <ProfileRequiredGroupsTab orgId={ORG_ID} profileId={long ? "p-long" : "p-short"} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table")).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
