import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildProjectDefinitions, buildRefusedStatus } from "../../testing/projectDefinitionFixtures";
import { expectStressStable } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { withRouter, withToast } from "../../testing/storybook-helpers";
import { projectApproval, projectApprovalWithSubtypes, restrictedProjectApproval } from "./approvalFixtures";
import { ProjectApprovalPanel } from "./ProjectApprovalPanel";

const PROJECT_ID = "project-1";
const URL = `/api/v1/projects/${PROJECT_ID}/modules/traceability/approval-policies`;

const meta: Meta<typeof ProjectApprovalPanel> = {
  title: "Modules/Governance/ProjectApprovalPanel",
  component: ProjectApprovalPanel,
  args: { projectId: PROJECT_ID },
  decorators: [withRouter("/"), withToast()],
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(projectApproval());
  },
};
export default meta;

type Story = StoryObj<typeof ProjectApprovalPanel>;

/** Each type shows its effective approvers with where each comes from, and whether the project's own row, an ancestor's or only profiles supply them. */
export const ShowsEffectiveApproversAndSources: Story = {
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Approval policy by record type" }));
    await expect(table.getByText("Parent project, Regulated work")).toBeInTheDocument();
    await expect(table.getByText("This project")).toBeInTheDocument();
    await expect(table.getByText("Inherited from Programme Alpha")).toBeInTheDocument();
    await expect(table.getByText("Own")).toBeInTheDocument();
    await expect(table.getByText("Profiles only")).toBeInTheDocument();
  },
};

/** A restriction names who set it, marks the approvers it ignores and warns when nobody can approve. */
export const ShowsARestriction: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(restrictedProjectApproval());
  },
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Approval policy by record type" }));
    await expect(table.getByText("Only these may approve")).toBeInTheDocument();
    await expect(table.getByText("Set by Regulated work")).toBeInTheDocument();
    await expect(table.getByText("This project (ignored)")).toBeInTheDocument();
    await expect(table.getByText("Nobody can approve")).toBeInTheDocument();
  },
};

/** Saving the project's own roles sends them and shows the response. */
export const SavesTheProjectsOwnRoles: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(projectApproval());
    spyOn(api, "put").mockResolvedValue(projectApproval());
  },
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Actions for Strategy approvers" }));
    await userEvent.click(await body.findByRole("menuitem", { name: "Edit approvers" }));
    const dialog = within(await body.findByRole("dialog", { name: "Approvers: Strategy" }));
    await userEvent.click(dialog.getByRole("button", { name: "Approver roles" }));
    await userEvent.click(await body.findByRole("checkbox", { name: "Approver roles: Governance Manager" }));
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${URL}/strategy`, {
      roles: [{ kind: "module", key: "traceability:governance_manager" }], groups: [], only_these_may_approve: false,
      covers_change_requests: true,
    }));
    await expect(await body.findByText("Approvers of Strategy saved.")).toBeInTheDocument();
  },
};

/** A type that has its own roles can return to the inherited value, which sends `null`. */
export const ReturnsToTheInheritedValue: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(projectApproval());
    spyOn(api, "put").mockResolvedValue(projectApproval());
  },
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Actions for Decision approvers" }));
    await userEvent.click(await body.findByRole("menuitem", { name: "Edit approvers" }));
    const dialog = within(await body.findByRole("dialog", { name: "Approvers: Decision" }));
    await userEvent.click(dialog.getByRole("button", { name: "Use inherited value" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${URL}/decision`, { roles: null }));
    await expect(await body.findByText("Approvers of Decision now follow the inherited value.")).toBeInTheDocument();
  },
};

/** A policy limited to one type of record is a row under its record type, and a type missing from the list is flagged. */
export const ShowsPoliciesLimitedToOneType: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(projectApprovalWithSubtypes());
  },
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Approval policy by record type" }));
    await expect(table.getByText("Limited to Business Requirement")).toBeInTheDocument();
    await expect(table.getByText("Limited to Retired Requirement")).toBeInTheDocument();
    await expect(table.getByText("Type no longer in the list")).toBeInTheDocument();
    await expect(table.getByRole("button", { name: "Actions for Requirement (Business Requirement) approvers" })).toBeInTheDocument();
  },
};

/** Adding approvers for one type asks which type, sends it with the policy and names it in the confirmation. */
export const AddsApproversLimitedToOneType: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(projectApproval());
    spyOn(api, "put").mockResolvedValue(projectApprovalWithSubtypes());
  },
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Actions for Requirement approvers" }));
    await userEvent.click(await body.findByRole("menuitem", { name: "Add approvers limited to one Requirement type" }));
    const dialog = within(await body.findByRole("dialog", { name: "Approvers: Requirement" }));
    await userEvent.click(dialog.getByRole("button", { name: "Approver roles" }));
    await userEvent.click(await body.findByRole("checkbox", { name: "Approver roles: Governance Manager" }));
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${URL}/requirement`, {
      roles: [{ kind: "module", key: "traceability:governance_manager" }], groups: [], only_these_may_approve: false,
      covers_change_requests: true, subtype: "Business Requirement",
    }));
    await expect(await body.findByText("Approvers of Requirement (Business Requirement) saved.")).toBeInTheDocument();
  },
};

/** A type's own policy can be removed, which sends `null` roles for that type only. */
export const RemovesThePolicyOfOneType: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(projectApprovalWithSubtypes());
    spyOn(api, "put").mockResolvedValue(projectApproval());
  },
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Actions for Requirement (Business Requirement) approvers" }));
    await userEvent.click(await body.findByRole("menuitem", { name: "Edit approvers" }));
    const dialog = within(await body.findByRole("dialog", { name: "Approvers: Requirement (Business Requirement)" }));
    await userEvent.click(dialog.getByRole("button", { name: "Use inherited value" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${URL}/requirement`, { roles: null, subtype: "Business Requirement" }));
  },
};

/** Without the permission to manage governance the table is read-only: no row menu. */
export const ReadOnlyWithoutPermission: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(projectApproval({ can_manage: false }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Approval policy by record type" });
    await expect(canvas.queryByRole("button", { name: /Actions for/ })).toBeNull();
  },
};

/** An organisation with no record type that has a gate says so. */
export const NoGatedTypes: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(projectApproval({ types: [] }));
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("No record type of this organisation has an approval gate.")).toBeInTheDocument();
  },
};

/** A failed read shows the reason and a Retry. */
export const LoadFails: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("Forbidden"));
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("The approval policy could not be loaded.")).toBeInTheDocument();
  },
};

export const DarkTheme: Story = { ...ShowsEffectiveApproversAndSources, globals: { theme: "dark" } };

/** Long type, role and profile names keep every row's columns and menu aligned. */
export const LongText: Story = {
  beforeEach: () => {
    const long = "An exceptionally long record type name that keeps going well past any sensible single line of text";
    const word = "Supercalifragilisticexpialidocious_Supercalifragilisticexpial";
    spyOn(api, "get").mockImplementation(async (path: string) => {
      const isLong = path.includes("project-long");
      return projectApproval({
        types: ["Risk", "Decision", "Requirement"].map((label, i) => ({
          artefact_type: `type-${i}`, label: isLong ? `${long} ${i}` : label, module_key: "", own: null, subtype_options: [],
          specific: true, only_these_may_approve: true, restricted_by: [isLong ? long : "Profile"], covers_change_requests: false, no_approver: true,
          inherited_from: isLong ? `Programme ${word}` : "Alpha",
          effective: [{
            role: { kind: "custom" as const, key: `r${i}`, label: isLong ? word : "Lead" }, group: null,
            sources: [isLong ? long : "Profile"], applies: true,
          }],
          subtypes: i !== 0 ? [] : [{
            subtype: isLong ? `${long} type` : "Safety", own: null, available: false, inherited_from: isLong ? `Programme ${word}` : "Alpha",
            only_these_may_approve: true, restricted_by: [isLong ? long : "Profile"], covers_change_requests: false, no_approver: true,
            effective: [{
              role: { kind: "custom" as const, key: "rs", label: isLong ? word : "Lead" }, group: null,
              sources: [isLong ? long : "Profile"], applies: true,
            }],
          }],
        })),
      });
    });
  },
  render: () => <TextStress render={(long) => <ProjectApprovalPanel projectId={long ? "project-long" : "project-short"} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table")).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};

/** A project that may not define its approval policy marks its own and offers only to remove it. */
export const NotAllowedToDefineItsOwn: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) =>
      path.endsWith("/definition-control") ? buildProjectDefinitions([buildRefusedStatus()]) : projectApproval(),
    );
    spyOn(api, "put").mockResolvedValue(projectApproval());
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Own (not in effect)")).toBeInTheDocument();
    await expect(canvas.getByRole("status")).toHaveTextContent("does not allow this project to define its own approval policy");
    await expect(canvas.queryByRole("button", { name: "Actions for Requirement approvers" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Actions for Decision approvers" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Remove own approvers" }));
    await userEvent.click(await within(document.body).findByRole("button", { name: "Remove" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${URL.replace("approval-policies", "approval-policies/decision")}`, { roles: null }));
  },
};
