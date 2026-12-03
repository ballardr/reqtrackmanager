/**
 * Module: components/GroupMembersEditor.stories
 *
 * Stories for the shared group member editor: an editable group, a directory group whose users are locked, a
 * read-only group, an empty group, a nest refusal and long names.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import type { OrgUser } from "../api/types";
import { TextStress } from "../testing/TextStress";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { GroupMembersEditor } from "./GroupMembersEditor";

const candidate: OrgUser = {
  user_id: "user-3", email: "sam@example.com", display_name: "Sam Taylor", is_active: true, is_archived: false,
  roles: ["member"], display_name_locked: false, last_login_at: null, is_2fa_enabled: false, module_roles: [], custom_roles: [],
};

const USERS = [
  { id: "user-1", label: "Alex Morgan", detail: "alex@example.com" },
  { id: "user-2", label: "Jamie Lee", detail: "@jlee" },
];
const NESTED = [{ id: "group-2", label: "Platform (nested group)" }];
const CANDIDATES = [{ id: "group-3", label: "Security" }];

const meta: Meta<typeof GroupMembersEditor> = {
  title: "Components/GroupMembersEditor",
  component: GroupMembersEditor,
  args: {
    users: USERS,
    nestedGroups: NESTED,
    userSearch: { candidates: [candidate] },
    onAddUser: fn(),
    onRemoveUser: fn(),
    groupCandidates: CANDIDATES,
    onAddGroup: fn(async () => true),
    onRemoveGroup: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof GroupMembersEditor>;

/** Users and nested groups each have a remove control; a user is found by name and a group is chosen to nest. */
export const Editable: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Remove Jamie Lee" }));
    await expect(args.onRemoveUser).toHaveBeenCalledWith("user-2", "Jamie Lee");
    await userEvent.click(canvas.getByRole("button", { name: "Remove Platform (nested group)" }));
    await expect(args.onRemoveGroup).toHaveBeenCalledWith("group-2", "Platform (nested group)");
    await userEvent.type(canvas.getByPlaceholderText("Type a name or email to add…"), "Sam");
    await userEvent.click(await canvas.findByText("Sam Taylor"));
    await expect(args.onAddUser).toHaveBeenCalledWith("user-3");
    const nest = canvas.getByRole("button", { name: "Add the chosen group" });
    await expect(nest).toBeDisabled();
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Add a group…" }), "group-3");
    await userEvent.click(nest);
    await expect(args.onAddGroup).toHaveBeenCalledWith("group-3");
    await waitFor(() => expect(canvas.getByRole("combobox", { name: "Add a group…" })).toHaveValue(""));
  },
};

/** A directory group: its users are read-only and the reason is stated; nested groups stay editable. */
export const DirectorySyncedGroup: Story = {
  args: { usersLocked: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText(/come from the organisation's directory/)).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Remove Alex Morgan" })).not.toBeInTheDocument();
    await expect(canvas.queryByPlaceholderText("Type a name or email to add…")).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Remove Platform (nested group)" })).toBeInTheDocument();
  },
};

/** No callbacks: the members are listed with no controls. */
export const ReadOnly: Story = {
  args: { onAddUser: undefined, onRemoveUser: undefined, onAddGroup: undefined, onRemoveGroup: undefined },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Alex Morgan")).toBeInTheDocument();
    await expect(canvas.queryAllByRole("button", { name: /^Remove/ })).toHaveLength(0);
    await expect(canvas.queryByRole("combobox", { name: "Add a group…" })).not.toBeInTheDocument();
  },
};

/** A group with no members says so. */
export const Empty: Story = {
  args: { users: [], nestedGroups: [] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("This group has no members.")).toBeInTheDocument();
  },
};

/** A refused nest (a cycle) is shown beside the control. */
export const NestRefused: Story = {
  args: { groupError: "This would create a cycle of nested groups." },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("alert")).toHaveTextContent("This would create a cycle of nested groups.");
  },
};

/** Long names and addresses never move a remove control off its row. */
export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={480}
      render={(long) => (
        <GroupMembersEditor
          {...args}
          users={[
            { id: "u1", label: stressText(long, "Alex Morgan"), detail: stressText(long, "alex@example.com", "word") },
            { id: "u2", label: stressText(long, "Jamie Lee", "word"), detail: "@jlee" },
          ]}
          nestedGroups={[{ id: "g1", label: stressText(long, "Platform (nested group)") }]}
          groupCandidates={[{ id: "g2", label: stressText(long, "Security") }]}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
