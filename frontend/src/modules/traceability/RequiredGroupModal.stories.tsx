import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, within } from "storybook/test";

import { api } from "../../api/client";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { withRouter, withToast } from "../../testing/storybook-helpers";
import { RequiredGroupModal } from "./RequiredGroupModal";
import type { ApproverRoleOption } from "./types";

const OPTIONS: ApproverRoleOption[] = [
  { kind: "project", key: "stakeholder", label: "Stakeholder", scope: "project" },
  { kind: "project", key: "member", label: "Member", scope: "project" },
  { kind: "module", key: "traceability:governance_manager", label: "Traceability & Governance: Governance Manager", scope: "project" },
];

const meta: Meta<typeof RequiredGroupModal> = {
  title: "Modules/Governance/RequiredGroupModal",
  component: RequiredGroupModal,
  args: { orgId: "org-1", options: OPTIONS, onSave: fn(async () => true), onClose: fn() },
  decorators: [withToast(), withRouter("/")],
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([{ id: "g-1", name: "Safety", member_user_ids: [], member_org_group_ids: [] }]);
  },
};
export default meta;

type Story = StoryObj<typeof RequiredGroupModal>;

/** A defined project group needs a name and at least one role before it can be saved. */
export const DefinesAProjectGroup: Story = {
  play: async ({ args }) => {
    const body = within(document.body);
    const dialog = within(await body.findByRole("dialog", { name: "Add required group" }));
    await expect(requiredCaptions(document.body)).toEqual(expect.arrayContaining(["Group type", "Organisation group", "Roles"]));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: /Group type/ }), "project_group");
    await expect(requiredCaptions(document.body)).toEqual(expect.arrayContaining(["Group type", "Group name", "Roles"]));
    const save = dialog.getByRole("button", { name: "Save" });
    await expect(save).toBeDisabled();
    await userEvent.type(dialog.getByRole("textbox", { name: /Group name/ }), "Safety team");
    await userEvent.click(dialog.getByRole("button", { name: "Roles" }));
    await userEvent.click(await body.findByRole("checkbox", { name: "Roles: Member" }));
    await userEvent.click(save);
    await expect(args.onSave).toHaveBeenCalledWith({ org_group_id: null, group_name: "Safety team", roles: [{ kind: "project", key: "member" }] });
  },
};

/** A chosen organisation group that has managers carries the warning that whoever its managers add receives the roles. */
export const ManagedGroupIsFlagged: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([
      { id: "g-1", name: "Safety", member_user_ids: [], member_org_group_ids: [], idp_synced_group_name: null, granted_org_role: null, manager_count: 1 },
    ]);
  },
  play: async () => {
    const body = within(document.body);
    const dialog = within(await body.findByRole("dialog", { name: "Add required group" }));
    await userEvent.type(dialog.getByRole("combobox", { name: "Organisation group" }), "Saf");
    await userEvent.click(await body.findByRole("option", { name: /Safety/ }));
    await expect(await dialog.findByText("This group has 1 manager who can change its members.")).toBeInTheDocument();
  },
};

/** An existing requirement keeps its organisation group and changes only its roles. */
export const EditsAnOrganisationGroupsRoles: Story = {
  args: {
    initial: {
      id: "r-1", org_group_id: "g-1", org_group_name: "Safety", group_name: null,
      roles: [{ kind: "project", key: "stakeholder", label: "Stakeholder" }],
    },
  },
  play: async () => {
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Edit required group" }));
    await expect(dialog.getByText("Safety")).toBeInTheDocument();
    await expect(dialog.queryByRole("combobox", { name: /Group type/ })).toBeNull();
    await expect(dialog.getByRole("button", { name: "Save" })).toBeEnabled();
  },
};

/** A refused save keeps the dialog open with the reason. */
export const SaveFails: Story = {
  args: {
    onSave: fn(async () => { throw new Error("The profile already requires this group."); }),
    initial: {
      id: "r-2", org_group_id: null, org_group_name: null, group_name: "Safety team",
      roles: [{ kind: "project", key: "member", label: "Member" }],
    },
  },
  play: async () => {
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Edit required group" }));
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(await dialog.findByText("The profile already requires this group.")).toBeInTheDocument();
  },
};
