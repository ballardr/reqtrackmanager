/**
 * Module: components/GroupHistorySection.stories
 *
 * Stories for the History section of one group: an organisation group and a project group each read the history of
 * their own address.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, within } from "storybook/test";

import type { GroupHistoryApi } from "../api/groupHistory";
import type { GroupHistoryEntry } from "../api/types";
import { buildUser, withStatefulAuth, withToast } from "../testing/storybook-helpers";
import { GroupHistorySection } from "./GroupHistorySection";

const ENTRY: GroupHistoryEntry = {
  id: "e1", timestamp: "2026-11-30T23:15:00Z", group_kind: "org_group", group_id: "group-1", group_name: "Engineering",
  group_exists: true, project_id: null, project_name: null, change: "created", category: "settings", source: "manual",
  actor: { type: "user", id: "u", label: "Robin Shaw", member_count: null, exists: true }, member: null, member_project_name: null,
  role_kind: null, role_key: null, role_label: null, before: null, after: { name: "Engineering" },
};

function fakeApi(): GroupHistoryApi {
  return {
    page: fn(async () => ({ entries: [ENTRY], total: 1 })),
    exportFile: fn(async () => new Blob(["a"])),
    people: fn(async () => []),
  };
}

const meta: Meta<typeof GroupHistorySection> = {
  title: "Components/GroupHistorySection",
  component: GroupHistorySection,
  decorators: [withToast(), withStatefulAuth(buildUser({ id: "user-admin" }))],
};
export default meta;

type Story = StoryObj<typeof GroupHistorySection>;

/** An organisation group reads its own history. */
export const OrganisationGroup: Story = {
  args: { scope: { kind: "org_group", organizationId: "org-1", groupId: "group-1" }, api: fakeApi() },
  play: async ({ canvasElement, args }) => {
    await expect(await within(canvasElement).findByRole("heading", { name: "History" })).toBeInTheDocument();
    await expect(await within(canvasElement).findByText("Created the group")).toBeInTheDocument();
    await expect(args.api!.page).toHaveBeenCalledWith("/api/v1/orgs/org-1/groups/group-1/history", expect.anything(), 0, 20);
  },
};

/** A project group reads the history under its project. */
export const ProjectGroup: Story = {
  args: { scope: { kind: "project_group", organizationId: "org-1", projectId: "project-1", groupId: "pgroup-1" }, api: fakeApi() },
  play: async ({ canvasElement, args }) => {
    await expect(await within(canvasElement).findByText("Created the group")).toBeInTheDocument();
    await expect(args.api!.page).toHaveBeenCalledWith("/api/v1/projects/project-1/groups/pgroup-1/history", expect.anything(), 0, 20);
  },
};
