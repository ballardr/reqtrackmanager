/**
 * Module: components/GroupManagersSection.stories
 *
 * Stories for the shared managers section: no managers, managers seen by someone who may appoint, a manager who may
 * not appoint (who may only leave), a project group, the access the group grants (none, some, hidden), adding a
 * group as a manager, and long names. The calls are an in-memory fake, so the stories stay off the network.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { GroupManagersApi, GroupScope } from "../api/groupManagers";
import type { GroupManager, GroupManagers, OrgGroup } from "../api/types";
import { buildUser, withAuth, withToast } from "../testing/storybook-helpers";
import { TextStress } from "../testing/TextStress";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { GroupManagersSection } from "./GroupManagersSection";
import { clickThatCloses } from "../testing/clickThatCloses";

const ME = buildUser({ id: "user-me", display_name: "Robin Shaw" });
const ORG_SCOPE: GroupScope = { kind: "org_group", organizationId: "org-1", groupId: "group-1" };
const PROJECT_SCOPE: GroupScope = { kind: "project_group", organizationId: "org-1", projectId: "project-1", groupId: "pgroup-1" };

function manager(id: string, overrides: Partial<GroupManager> & { label?: string; type?: "user" | "org_group" | "project_group" } = {}): GroupManager {
  const { label = "Alex Morgan", type = "user", ...rest } = overrides;
  return {
    id,
    principal: { type, id: `${type}-${id}`, label, member_count: type === "user" ? null : 4, exists: true },
    handle: type === "user" ? "amorgan" : null,
    may_appoint: false,
    appointed_by: null,
    created_at: "2026-11-01T09:00:00Z",
    ...rest,
  };
}

const SELF = manager("m-self", { label: "Robin Shaw", principal: { type: "user", id: ME.id, label: "Robin Shaw", member_count: null, exists: true }, handle: "rshaw" });

const SECURITY_GROUP: OrgGroup = {
  manager_count: 0, id: "group-security", name: "Security team", member_user_ids: [], member_org_group_ids: [],
  idp_synced_group_name: null, granted_org_role: null,
};

/**
 * An in-memory stand-in for the calls, starting from `initial`.
 *
 * @param initial The group's managers and the caller's rights.
 */
function fakeApi(initial: GroupManagers): GroupManagersApi {
  let state = initial;
  return {
    list: fn(async () => state),
    members: fn(async () => []),
    add: fn(async (_scope, principal, mayAppoint) => {
      const entry = manager(`m-${state.managers.length + 1}`, { label: principal.type === "org_group" ? "Security team" : "New person", type: principal.type, may_appoint: mayAppoint });
      state = { ...state, managers: [...state.managers, entry] };
      return entry;
    }),
    setMayAppoint: fn(async (_scope, managerId, mayAppoint) => {
      state = { ...state, managers: state.managers.map((m) => (m.id === managerId ? { ...m, may_appoint: mayAppoint } : m)) };
      return state.managers.find((m) => m.id === managerId)!;
    }),
    remove: fn(async (_scope, managerId) => {
      state = { ...state, managers: state.managers.filter((m) => m.id !== managerId) };
    }),
    addMember: fn(async () => undefined),
    removeMember: fn(async () => undefined),
    managedGroups: fn(async () => ({ organizations: [], groups: [] })),
  };
}

/** Answers the group lists and the person search the add control reads. */
function mockDirectory() {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path === "/api/v1/orgs/org-1/groups") return [SECURITY_GROUP] as never;
    if (path === "/api/v1/projects/project-1/groups") return [] as never;
    if (path.startsWith("/api/v1/orgs/org-1/users/search")) return { members: [], external: null } as never;
    throw new Error(`unmocked path: ${path}`);
  });
}

const ADMIN_VIEW: GroupManagers = {
  managers: [manager("m-1", { may_appoint: true }), manager("m-2", { label: "Platform", type: "org_group" })],
  synced: false, can_change_members: true, can_appoint: true,
  access: [
    { label: "Member", project_id: null, project_name: null, via: null },
    { label: "Project manager", project_id: "project-1", project_name: "Billing", via: null },
    { label: "Stakeholder", project_id: "project-2", project_name: "Payments", via: "Finance" },
  ],
};

const meta: Meta<typeof GroupManagersSection> = {
  title: "Components/GroupManagersSection",
  component: GroupManagersSection,
  decorators: [withToast(), withAuth(ME)],
  args: { scope: ORG_SCOPE, groupName: "Engineering" },
  beforeEach: () => {
    mockDirectory();
  },
};
export default meta;

type Story = StoryObj<typeof GroupManagersSection>;

/** A group with no managers says administrators change its members; an administrator may add one. */
export const NoManagers: Story = {
  args: { api: fakeApi({ managers: [], synced: false, can_change_members: true, can_appoint: true, access: [] }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("This group has no managers. Administrators change its members.")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Add manager" })).toBeInTheDocument();
    await expect(canvas.getByText("This group grants no roles.")).toBeInTheDocument();
  },
};

/** Someone who may appoint sees each manager's switch and remove control, and the access the group grants. */
export const WithManagers: Story = {
  args: { api: fakeApi(ADMIN_VIEW) },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Alex Morgan")).toBeInTheDocument();
    await expect(canvas.getByText("@amorgan")).toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: "Alex Morgan may appoint managers" })).toBeChecked();
    await userEvent.click(canvas.getByRole("checkbox", { name: "Platform may appoint managers" }));
    await waitFor(() => expect(args.api!.setMayAppoint).toHaveBeenCalledWith(ORG_SCOPE, "m-2", true));
    await expect(canvas.getByText("Billing: Project manager")).toBeInTheDocument();
    await expect(canvas.getByText("through Finance")).toBeInTheDocument();

    await userEvent.click(canvas.getByRole("button", { name: "Remove Alex Morgan as a manager" }));
    const dialog = await screen.findByRole("dialog", { name: "Remove Alex Morgan as a manager?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Remove manager" }));
    await waitFor(() => expect(args.api!.remove).toHaveBeenCalledWith(ORG_SCOPE, "m-1"));
    await waitFor(() => expect(canvas.queryByText("Alex Morgan")).not.toBeInTheDocument());
  },
};

/** A manager without the right to appoint sees no switches and may only leave, on their own entry, after confirming. */
export const CallerCannotAppoint: Story = {
  args: {
    api: fakeApi({
      managers: [manager("m-1", { may_appoint: true }), SELF],
      synced: false, can_change_members: true, can_appoint: false, access: ADMIN_VIEW.access,
    }),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Robin Shaw")).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Add manager" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("checkbox")).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Remove Alex Morgan as a manager" })).not.toBeInTheDocument();
    await expect(canvas.getByText("May appoint managers")).toBeInTheDocument();
    await expect(canvas.getByText("You")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Stop managing this group" }));
    const dialog = await screen.findByRole("dialog", { name: "Stop managing Engineering?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Stop managing" }));
    await waitFor(() => expect(args.api!.remove).toHaveBeenCalledWith(ORG_SCOPE, "m-self"));
    await expect(await screen.findByText("You no longer manage this group.")).toBeInTheDocument();
  },
};

/** A caller who neither administers nor manages the group is not shown what it grants. */
export const AccessHidden: Story = {
  args: { api: fakeApi({ managers: [manager("m-1")], synced: false, can_change_members: false, can_appoint: false, access: null }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Alex Morgan")).toBeInTheDocument();
    await expect(canvas.queryByRole("heading", { name: "Access this group grants" })).not.toBeInTheDocument();
  },
};

/** A project group: an administrator adds an organisation group as a manager from the search. */
export const ProjectGroupAddsAGroupManager: Story = {
  args: { scope: PROJECT_SCOPE, groupName: "Release board", api: fakeApi({ ...ADMIN_VIEW, managers: [] }) },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Add manager" }));
    await userEvent.type(await screen.findByRole("combobox", { name: "Manager to add" }), "Secur");
    clickThatCloses(await screen.findByText("Security team"));
    await waitFor(() =>
      expect(args.api!.add).toHaveBeenCalledWith(PROJECT_SCOPE, { type: "org_group", id: "group-security" }, false),
    );
    await expect(await screen.findByText("Manager added.")).toBeInTheDocument();
  },
};

/** The managers could not be read. */
export const LoadFailed: Story = {
  args: { api: { ...fakeApi(ADMIN_VIEW), list: fn(async () => { throw new Error("Forbidden"); }) } },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("The managers of this group could not be loaded.")).toBeInTheDocument();
  },
};

/** Long names, handles and access lines never move a control off its row. */
export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={520}
      render={(long) => (
        <GroupManagersSection
          {...args}
          api={fakeApi({
            managers: [
              manager("m-1", { label: stressText(long, "Alex Morgan"), handle: stressText(long, "amorgan", "word"), may_appoint: true }),
              manager("m-2", { label: stressText(long, "Platform", "word"), type: "org_group" }),
            ],
            synced: false, can_change_members: true, can_appoint: true,
            access: [{ label: stressText(long, "Member"), project_id: "p", project_name: stressText(long, "Billing", "word"), via: stressText(long, "Finance") }],
          })}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("checkbox")).toHaveLength(4));
    await expectStressStable(canvasElement);
  },
};
