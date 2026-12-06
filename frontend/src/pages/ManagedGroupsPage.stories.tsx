/**
 * Module: pages/ManagedGroupsPage.stories
 *
 * Stories for Groups I manage: nobody's groups, an organisation group and a project group listed and sorted, a group
 * page opened to add and remove members, a directory group with locked users, a failed load and long names. The calls are
 * an in-memory fake, so the stories stay off the network.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { GroupManagersApi } from "../api/groupManagers";
import type { ManagedGroup, OrgGroup, Organization } from "../api/types";
import { expectHeaderSorts } from "../testing/sortHelpers";
import { buildUser, withAuth, withRouter, withToast } from "../testing/storybook-helpers";
import { TextStress } from "../testing/TextStress";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { ManagedGroupsPage } from "./ManagedGroupsPage";

const ME = buildUser({ id: "user-me", display_name: "Robin Shaw" });

const ORG: Organization = {
  id: "org-1", name: "Acme Corp", created_at: "2026-01-01T00:00:00Z", logo_file_id: null,
  default_template_project_id: null, login_background_file_id: null, slug: "acme", is_active: true,
  disabled_at: null, accent_color_hex: null, logo_band_color_hex: null, logo_band_text_color_hex: null, footer_position: null, report_accent_color_hex: null, report_include_logo: true, header_title: null,
  email_footer_company_name: null, email_footer_website: null, email_footer_address: null,
  code: "ACME", project_code_policy: { kind: "alphanumeric", min_length: 2, max_length: 6, assignment: "auto", locked: false }, enforce_code_everywhere: false,
  force_require_change_request_for_approved_links: false,
  allow_ai_approvals: false,
};

const SELF_MANAGER = {
  id: "m-self", principal: { type: "user" as const, id: ME.id, label: "Robin Shaw", member_count: null, exists: true },
  handle: "rshaw", may_appoint: false, appointed_by: null, created_at: "2026-11-01T09:00:00Z",
};

/** A group the person manages, with sensible defaults. */
function group(overrides: Partial<ManagedGroup>): ManagedGroup {
  return {
    kind: "org_group", id: "group-1", name: "Engineering", organization_id: ORG.id, project_id: null, project_name: null,
    synced: false, can_appoint: false, manager_count: 1,
    members: [
      { type: "user", id: "user-1", label: "Alex Morgan", handle: "amorgan" },
      { type: "org_group", id: "group-9", label: "Contractors", handle: null },
    ],
    managers: [SELF_MANAGER],
    access: [{ label: "Member", project_id: null, project_name: null, via: null }],
    ...overrides,
  };
}

const ENGINEERING = group({});
const RELEASE_BOARD = group({
  kind: "project_group", id: "pgroup-1", name: "Release board", project_id: "project-1", project_name: "Billing",
  manager_count: 2, members: [{ type: "project", id: "project-2", label: "Payments", handle: null }],
});
const DIRECTORY = group({ id: "group-2", name: "Directory staff", synced: true });

const NESTABLE: OrgGroup = {
  manager_count: 0, id: "group-security", name: "Security team", member_user_ids: [], member_org_group_ids: [],
  idp_synced_group_name: null, granted_org_role: null,
};

/**
 * An in-memory stand-in for the calls: the listed groups, and each group's managers from its own entry.
 *
 * @param groups The groups the person manages.
 */
function fakeApi(groups: ManagedGroup[]): GroupManagersApi {
  return {
    list: fn(async (scope) => {
      const found = groups.find((g) => g.id === scope.groupId);
      return { managers: found?.managers ?? [], synced: found?.synced ?? false, can_change_members: true, can_appoint: found?.can_appoint ?? false, access: found?.access ?? [] };
    }),
    add: fn(async () => SELF_MANAGER),
    setMayAppoint: fn(async () => SELF_MANAGER),
    remove: fn(async () => undefined),
    members: fn(async (scope) => groups.find((g) => g.id === scope.groupId)?.members ?? []),
    addMember: fn(async () => undefined),
    removeMember: fn(async () => undefined),
    managedGroups: fn(async () => ({ organizations: [ORG], groups })),
  };
}

/** Answers the organisation group list (the nest choice) and the person search. */
function mockDirectory() {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path === "/api/v1/orgs/org-1/groups") return [NESTABLE] as never;
    if (path.includes("/history?")) return { entries: [], total: 0 } as never;
    if (path.startsWith("/api/v1/orgs/org-1/users/search")) {
      return { members: [{ ...buildOrgUserFor("user-5", "Sam Taylor") }], external: null } as never;
    }
    throw new Error(`unmocked path: ${path}`);
  });
}

/** A minimal organisation user for the person search. */
function buildOrgUserFor(id: string, name: string) {
  return {
    user_id: id, email: "sam@example.com", display_name: name, is_active: true, is_archived: false, roles: ["member"],
    display_name_locked: false, last_login_at: null, is_2fa_enabled: false, module_roles: [], custom_roles: [],
  };
}

const meta: Meta<typeof ManagedGroupsPage> = {
  title: "Pages/ManagedGroupsPage",
  component: ManagedGroupsPage,
  decorators: [withToast(), withAuth(ME), withRouter("/my-groups", "/my-groups/:kind?/:groupId?")],
  beforeEach: () => {
    mockDirectory();
  },
};
export default meta;

type Story = StoryObj<typeof ManagedGroupsPage>;

/** Someone who manages nothing is told so. */
export const NoGroups: Story = {
  args: { api: fakeApi([]) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: "Groups I manage" })).toBeInTheDocument();
    await expect(canvas.getByText("You do not manage any groups.")).toBeInTheDocument();
  },
};

/** An organisation group and a project group: each says where it applies, and every column sorts. */
export const OrganisationAndProjectGroups: Story = {
  args: { api: fakeApi([ENGINEERING, RELEASE_BOARD]) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Groups I manage" });
    await expect(within(table).getByText("Acme Corp (organisation group)")).toBeInTheDocument();
    await expect(within(table).getByText("Billing (project group)")).toBeInTheDocument();
    await expectHeaderSorts(table, "Name", ["Engineering", "Release board"]);
    await expectHeaderSorts(table, "Managers", ["1", "2"]);
  },
};

/** Opening a group shows its page with its members and managers; a member is added and another removed. */
export const OpenGroupAddsAndRemovesMembers: Story = {
  args: { api: fakeApi([ENGINEERING]) },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByText("Engineering"));
    const panel = await canvas.findByRole("region", { name: "Engineering details" });
    const inPanel = within(panel);
    await expect(inPanel.getByText("Alex Morgan")).toBeInTheDocument();
    await expect(inPanel.getByText("Contractors (nested group)")).toBeInTheDocument();
    await expect(await inPanel.findByText("Robin Shaw")).toBeInTheDocument();
    await expect(await inPanel.findByRole("heading", { name: "History" })).toBeInTheDocument();
    await expect(await inPanel.findByText("No changes recorded.")).toBeInTheDocument();

    await userEvent.type(inPanel.getByPlaceholderText("Type a name or email to add…"), "Sam");
    await userEvent.click(await screen.findByText("Sam Taylor"));
    await waitFor(() =>
      expect(args.api!.addMember).toHaveBeenCalledWith({ kind: "org_group", organizationId: "org-1", groupId: "group-1" }, { type: "user", id: "user-5" }),
    );
    await expect(await screen.findByText("Member added.")).toBeInTheDocument();

    await userEvent.click(inPanel.getByRole("button", { name: "Remove Alex Morgan" }));
    await waitFor(() =>
      expect(args.api!.removeMember).toHaveBeenCalledWith({ kind: "org_group", organizationId: "org-1", groupId: "group-1" }, "user-1"),
    );

    await userEvent.selectOptions(inPanel.getByRole("combobox", { name: "Add a group…" }), "group-security");
    await userEvent.click(inPanel.getByRole("button", { name: "Add the chosen group" }));
    await waitFor(() =>
      expect(args.api!.addMember).toHaveBeenCalledWith({ kind: "org_group", organizationId: "org-1", groupId: "group-1" }, { type: "org_group", id: "group-security" }),
    );
  },
};

/** A group's page names the list it came from and returns to it. */
export const GroupPageReturnsToTheList: Story = {
  args: { api: fakeApi([ENGINEERING]) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("link", { name: /Engineering/ }));
    await expect(await canvas.findByRole("heading", { name: "Engineering" })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("link", { name: /Groups I manage$/ }));
    await expect(await canvas.findByRole("table", { name: "Groups I manage" })).toBeInTheDocument();
  },
};

/** A project group: another project's members are listed read-only. */
export const ProjectGroupShowsOtherProjectMembersReadOnly: Story = {
  args: { api: fakeApi([RELEASE_BOARD]) },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByText("Release board"));
    const panel = within(await within(canvasElement).findByRole("region", { name: "Release board details" }));
    await expect(panel.getByText("Payments's members")).toBeInTheDocument();
    await expect(panel.queryByRole("button", { name: /Remove Payments/ })).not.toBeInTheDocument();
  },
};

/** A directory group: its users are locked with the reason, and nested groups stay editable. */
export const DirectoryGroupLocksUsers: Story = {
  args: { api: fakeApi([DIRECTORY]) },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByText("Directory staff"));
    const panel = within(await within(canvasElement).findByRole("region", { name: "Directory staff details" }));
    await expect(panel.getByText(/come from the organisation's directory/)).toBeInTheDocument();
    await expect(panel.queryByRole("button", { name: "Remove Alex Morgan" })).not.toBeInTheDocument();
    await expect(panel.getByRole("button", { name: "Remove Contractors (nested group)" })).toBeInTheDocument();
  },
};

/** A refused load shows the failure with Retry. */
export const LoadFailed: Story = {
  args: { api: { ...fakeApi([]), managedGroups: fn(async () => { throw new Error("The server is down."); }) } },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("The groups you manage could not be loaded.")).toBeInTheDocument();
  },
};

/** Long group and project names never change the shape of the table. */
export const LongText: Story = {
  render: () => (
    <TextStress
      render={(long) => (
        <ManagedGroupsPage
          api={fakeApi([
            group({ name: stressText(long, "Engineering") }),
            group({ id: "pgroup-1", kind: "project_group", name: stressText(long, "Release board", "word"), project_id: "p1", project_name: stressText(long, "Billing") }),
          ])}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table")).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
