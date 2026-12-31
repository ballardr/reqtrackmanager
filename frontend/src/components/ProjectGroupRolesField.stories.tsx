import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import type { GroupRoleOptions, ProjectGroup } from "../api/types";
import { ProjectGroupRolesField } from "./ProjectGroupRolesField";

const GROUP: ProjectGroup = {
  manager_count: 0,
  id: "g-1", name: "Assurance", roles: ["member"], member_user_ids: [], member_org_group_ids: [], member_source_project_ids: [],
  module_roles: [{ module_key: "traceability", role_key: "governance_manager" }], custom_roles: [], required_by: [],
};

const OFFERED: GroupRoleOptions = {
  may_grant_custom_roles: true,
  options: [
    { kind: "module", key: "traceability:governance_manager", label: "Traceability & Governance: Governance Manager" },
    { kind: "custom", key: "role-1", label: "Link editor" },
  ],
};

const meta: Meta<typeof ProjectGroupRolesField> = {
  title: "Components/ProjectGroupRolesField",
  component: ProjectGroupRolesField,
  args: { group: GROUP, offered: OFFERED, onToggle: fn() },
};
export default meta;

type Story = StoryObj<typeof ProjectGroupRolesField>;

/** Held roles are ticked; ticking another grants it, clearing one revokes it. */
export const GrantsAndRevokes: Story = {
  play: async ({ canvasElement, args }) => {
    const body = within(document.body);
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Module and custom roles of Assurance" }));
    await userEvent.click(await body.findByRole("checkbox", { name: "Grant Link editor to Assurance" }));
    await expect(args.onToggle).toHaveBeenCalledWith(expect.objectContaining({ kind: "custom", key: "role-1" }), true);
  },
};

/** A required group's roles are shown and cannot be changed. */
export const RequiredGroupIsReadOnly: Story = {
  args: { group: { ...GROUP, required_by: ["Regulated"] } },
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Module and custom roles of Assurance" }));
    for (const box of await body.findAllByRole("checkbox")) await expect(box).toBeDisabled();
  },
};

/** Custom roles need the right to grant them. */
export const WithoutTheCustomRoleRight: Story = {
  args: { offered: { ...OFFERED, may_grant_custom_roles: false } },
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Module and custom roles of Assurance" }));
    await expect(await body.findByRole("checkbox", { name: "Grant Link editor to Assurance" })).toBeDisabled();
    await expect(
      body.getByRole("checkbox", { name: "Revoke Traceability & Governance: Governance Manager from Assurance" }),
    ).toBeEnabled();
  },
};

/** A role carried by another role the group holds is ticked and unavailable, and names what carries it. */
export const CarriedByAnotherRole: Story = {
  args: {
    group: { ...GROUP, module_roles: [
      ...(GROUP.module_roles ?? []), { module_key: "decisions", role_key: "comparison_lead", through: "Decision roles" },
    ] },
    offered: { ...OFFERED, options: [
      ...OFFERED.options, { kind: "module", key: "decisions:comparison_lead", label: "Decision Management: Comparison Lead" },
    ] },
  },
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Module and custom roles of Assurance" }));
    await expect(await body.findByText("Decision Management: Comparison Lead (through Decision roles)")).toBeInTheDocument();
    const carried = body.getByRole("checkbox", { name: "Revoke Decision Management: Comparison Lead from Assurance" });
    await expect(carried).toBeChecked();
    await expect(carried).toBeDisabled();
    await expect(
      body.getByRole("checkbox", { name: "Revoke Traceability & Governance: Governance Manager from Assurance" }),
    ).toBeEnabled();
  },
};
