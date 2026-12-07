import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { withToast } from "../../testing/storybook-helpers";
import type { WorkflowSettingsApi } from "./api";
import type { ProjectApprovalSettings } from "./types";
import { OrgWorkflowApprovalPanel, ProjectWorkflowApprovalPanel } from "./WorkflowApprovalPanel";
import { ORG_ID, PROJECT_ID } from "./workflowFixtures";

function project(overrides: Partial<ProjectApprovalSettings> = {}): ProjectApprovalSettings {
  return {
    approval_required: false, source: "default", own_approval_required: null, organization_default: false, locked: false,
    ...overrides,
  };
}

function fakeSettings(overrides: Partial<WorkflowSettingsApi> = {}): WorkflowSettingsApi {
  return {
    project: fn(async () => project()),
    setProject: fn(async (_id, value: boolean | null) => project({
      approval_required: value ?? false, own_approval_required: value, source: value === null ? "default" : "project",
    })),
    organization: fn(async () => ({ approval_required: false, locked: false })),
    setOrganization: fn(async (_id, settings) => settings),
    ...overrides,
  };
}

/** The organisation and project settings that require approval of workflows. */
const meta: Meta<typeof ProjectWorkflowApprovalPanel> = {
  title: "Modules/WorkflowCapture/WorkflowApprovalPanel",
  component: ProjectWorkflowApprovalPanel,
  decorators: [withToast()],
  args: { projectId: PROJECT_ID, client: fakeSettings() },
};
export default meta;

type Story = StoryObj<typeof ProjectWorkflowApprovalPanel>;

export const ChoosingForAProjectSaves: Story = {
  args: { client: fakeSettings() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const select = await canvas.findByRole("combobox", { name: "Approval of workflows" });
    await expect(canvas.getByTestId("workflow-approval-effective")).toHaveTextContent("Approval not required, from the default");
    await userEvent.selectOptions(select, "required");
    await waitFor(() => expect(args.client?.setProject).toHaveBeenCalledWith(PROJECT_ID, true));
    await expect(await within(document.body).findByText("Approval setting saved.")).toBeInTheDocument();
    await expect(canvas.getByTestId("workflow-approval-effective")).toHaveTextContent("Approval required, from this project");
  },
};

export const LockedByTheOrganisation: Story = {
  args: {
    client: fakeSettings({
      project: async () => project({ approval_required: true, source: "organization", organization_default: true, locked: true }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("combobox", { name: "Approval of workflows" })).toBeDisabled();
    await expect(canvas.getByText("The organisation does not let projects change this setting.")).toBeInTheDocument();
  },
};

export const OrganisationDefaultAndLock: StoryObj<typeof OrgWorkflowApprovalPanel> = {
  render: (args) => <OrgWorkflowApprovalPanel {...args} />,
  args: { orgId: ORG_ID, client: fakeSettings() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("checkbox", { name: "Require approval" }));
    await waitFor(() => expect(args.client?.setOrganization).toHaveBeenCalledWith(ORG_ID, { approval_required: true, locked: false }));
    await userEvent.click(canvas.getByRole("checkbox", { name: "Projects cannot change this setting" }));
    await waitFor(() => expect(args.client?.setOrganization).toHaveBeenLastCalledWith(ORG_ID, { approval_required: true, locked: true }));
  },
};
