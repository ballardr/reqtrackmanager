import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApprovalPolicyModal } from "./ApprovalPolicyModal";
import { approvalPolicy, GROUP_OPTIONS, ROLE_OPTIONS } from "./approvalFixtures";

const meta: Meta<typeof ApprovalPolicyModal> = {
  title: "Modules/Governance/ApprovalPolicyModal",
  component: ApprovalPolicyModal,
  args: {
    artefactType: "decision",
    typeLabel: "Decision",
    options: ROLE_OPTIONS,
    groups: GROUP_OPTIONS,
    initial: approvalPolicy({ roles: [{ kind: "custom", key: "role-qa", label: "Quality Lead" }] }),
    onSave: fn(async () => undefined),
    onClose: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof ApprovalPolicyModal>;

const dialog = () => within(document.body).findByRole("dialog", { name: "Approvers: Decision" });

/** Adding a role and saving sends the whole policy. */
export const SavesTheChosenRoles: Story = {
  play: async ({ args }) => {
    const modal = within(await dialog());
    await userEvent.click(modal.getByRole("button", { name: "Approver roles" }));
    await userEvent.click(await within(document.body).findByRole("checkbox", { name: "Approver roles: Project Manager" }));
    await userEvent.click(modal.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(expect.objectContaining({
      only_these_may_approve: false,
      roles: [expect.objectContaining({ key: "role-qa" }), { kind: "project", key: "project_manager" }],
    })));
  },
};

/** Choosing "Only these may approve" warns that others lose the right, and names a chosen group with no members. */
export const WarnsBeforeRestricting: Story = {
  args: { artefactType: "requirement", typeLabel: "Requirement", initial: approvalPolicy() },
  play: async ({ args }) => {
    const body = within(document.body);
    const modal = within(await body.findByRole("dialog", { name: "Approvers: Requirement" }));
    await userEvent.selectOptions(modal.getByRole("combobox", { name: /Rule/ }), "only");
    await expect(modal.getByText("Choose at least one role or group, or nobody could approve this record type.")).toBeInTheDocument();
    await expect(modal.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.click(modal.getByRole("button", { name: "Approver groups" }));
    await userEvent.click(await body.findByRole("checkbox", { name: "Approver groups: Review board" }));
    await expect(modal.getByText(/No members: Review board\./)).toBeInTheDocument();
    await expect(modal.getByText(/loses that right/)).toBeInTheDocument();
    await userEvent.click(modal.getByRole("checkbox", { name: "Change requests also need one of these approvers" }));
    await userEvent.click(modal.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith({
      roles: [], groups: [{ kind: "org_group", id: "group-empty" }], only_these_may_approve: true, covers_change_requests: false,
    }));
  },
};

/** A project that has its own roles can return to the inherited value, which saves `null`. */
export const UsesTheInheritedValue: Story = {
  args: { allowFollowParent: true, own: true, inheritedFrom: "Programme Alpha" },
  play: async ({ args }) => {
    const modal = within(await dialog());
    await userEvent.click(modal.getByRole("button", { name: "Use inherited value" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(null));
  },
};

/** A project with no row of its own names the tier it follows and offers no way back. */
export const NamesTheInheritedTier: Story = {
  args: { allowFollowParent: true, own: false, inheritedFrom: "Programme Alpha", initial: approvalPolicy() },
  play: async () => {
    const modal = within(await dialog());
    await expect(modal.getByText("Inherited from Programme Alpha")).toBeInTheDocument();
    await expect(modal.queryByRole("button", { name: "Use inherited value" })).toBeNull();
  },
};

/** A failed save stays in the dialog with the reason. */
export const ShowsAFailedSave: Story = {
  args: { onSave: fn(async () => { throw new Error("That role cannot approve."); }) },
  play: async () => {
    const modal = within(await dialog());
    await userEvent.click(modal.getByRole("button", { name: "Save" }));
    await expect(await modal.findByText("That role cannot approve.")).toBeInTheDocument();
  },
};

/** A new policy limited to one type asks which type and passes it to `onSave` with the policy. */
export const AsksWhichTypeToLimitTo: Story = {
  args: { artefactType: "requirement", typeLabel: "Requirement", subtypeChoices: ["Business Requirement", "Project Requirement"] },
  play: async ({ args }) => {
    const body = within(document.body);
    const modal = within(await body.findByRole("dialog", { name: "Approvers: Requirement" }));
    await userEvent.selectOptions(modal.getByRole("combobox", { name: /Limited to/ }), "Project Requirement");
    await userEvent.click(modal.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(expect.anything(), "Project Requirement"));
  },
};

/** Editing the policy of one type names the type in the title and offers the fallback to the policy for every type. */
export const NamesTheTypeItIsLimitedTo: Story = {
  args: {
    artefactType: "requirement", typeLabel: "Requirement", subtype: "Business Requirement", allowFollowParent: true, own: true,
    fallbackLabel: "Follows the policy for every Requirement type",
  },
  play: async () => {
    const modal = within(await within(document.body).findByRole("dialog", { name: "Approvers: Requirement (Business Requirement)" }));
    await expect(modal.getByRole("button", { name: "Use inherited value" })).toBeInTheDocument();
  },
};

export const DarkTheme: Story = { ...SavesTheChosenRoles, globals: { theme: "dark" } };
