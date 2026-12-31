import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";

import { fieldWidthViolations } from "../../testing/fieldWidths";
import { withToast } from "../../testing/storybook-helpers";
import type { WorkflowContentSettingsApi } from "./api";
import type { ProjectContentSettings } from "./types";
import { OrgWorkflowContentPanel, ProjectWorkflowContentPanel } from "./WorkflowContentPanel";
import { withOpenSettingCards } from "./settingCardsStory";
import { ORG_ID, PROJECT_ID } from "./workflowFixtures";

function project(overrides: Partial<ProjectContentSettings> = {}): ProjectContentSettings {
  return {
    content_rule: "optional", source: "default", own_content_rule: null, organization_default: "optional", locked: false,
    ...overrides,
  };
}

function fakeSettings(overrides: Partial<WorkflowContentSettingsApi> = {}): WorkflowContentSettingsApi {
  return {
    project: fn(async () => project()),
    setProject: fn(async (_id, rule) => project({
      content_rule: rule ?? "optional", own_content_rule: rule, source: rule === null ? "default" : "project",
    })),
    organization: fn(async () => ({ content_rule: "optional" as const, locked: false })),
    setOrganization: fn(async (_id, settings) => settings),
    ...overrides,
  };
}

/** The organisation and project rules for what content a workflow needs before it is activated. */
const meta: Meta<typeof ProjectWorkflowContentPanel> = {
  title: "Modules/WorkflowCapture/WorkflowContentPanel",
  component: ProjectWorkflowContentPanel,
  decorators: [withOpenSettingCards, withToast()],
  args: { projectId: PROJECT_ID, client: fakeSettings() },
};
export default meta;

type Story = StoryObj<typeof ProjectWorkflowContentPanel>;

/** A governance profile that locks the rule shows the value as text with the profile as the reason. */
export const LockedByAGovernanceProfile: Story = {
  args: { client: fakeSettings({ project: fn(async () => project({ content_rule: "steps_required", source: "project" })) }) },
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([{
      key: "workflow_capture:content_rule", name: "Workflow flow check", sources: ["House rules"], required: "Steps required", value: "steps_required",
    }]);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("note")).toHaveTextContent("Workflow flow check is locked by “House rules”, which requires Steps required.");
    await expect(canvas.queryByRole("combobox", { name: "Content needed to approve" })).not.toBeInTheDocument();
  },
};

export const ChoosingForAProjectSaves: Story = {
  args: { client: fakeSettings() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const select = await canvas.findByRole("combobox", { name: "Content needed to approve" });
    await expect(canvas.getByRole("heading", { name: "Approval" })).toBeInTheDocument();
    await expect(canvas.getByText("Module default")).toBeInTheDocument();
    await expect(select).toHaveValue("optional");
    await expect(fieldWidthViolations(canvasElement)).toEqual([]);
    await userEvent.selectOptions(select, "steps_required");
    await waitFor(() => expect(args.client?.setProject).toHaveBeenCalledWith(PROJECT_ID, "steps_required"));
    await expect(await within(document.body).findByText("Content rule saved.")).toBeInTheDocument();
    await expect(canvas.getByText("Custom")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Use inherited value" }));
    await waitFor(() => expect(args.client?.setProject).toHaveBeenLastCalledWith(PROJECT_ID, null));
    await expect(await canvas.findByText("Module default")).toBeInTheDocument();
  },
};

export const InheritedFromTheParentProject: Story = {
  args: { client: fakeSettings({ project: async () => project({ content_rule: "steps_required", source: "parent_project" }) }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Inherited from parent project")).toBeInTheDocument();
    await expect(canvas.getByRole("combobox", { name: "Content needed to approve" })).toHaveValue("steps_required");
  },
};

export const LockedByTheOrganisation: Story = {
  args: {
    client: fakeSettings({
      project: async () => project({ content_rule: "steps_required", source: "organization", locked: true }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText(/does not let projects change/)).toBeInTheDocument();
    await expect(canvas.queryByRole("combobox", { name: "Content needed to approve" })).not.toBeInTheDocument();
    await expect(canvas.getByText("The organisation does not let projects change the content rule.")).toBeInTheDocument();
  },
};

export const OrganisationRuleAndLock: StoryObj<typeof OrgWorkflowContentPanel> = {
  render: (args) => <OrgWorkflowContentPanel {...args} />,
  args: { orgId: ORG_ID, client: fakeSettings() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: "Approval" })).toBeInTheDocument();
    await expect(fieldWidthViolations(canvasElement)).toEqual([]);
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: "Content needed to approve" }), "steps_required");
    await waitFor(() => expect(args.client?.setOrganization).toHaveBeenCalledWith(ORG_ID, { content_rule: "steps_required", locked: false }));
    await userEvent.click(canvas.getByRole("checkbox", { name: "Projects cannot change the content rule" }));
    await waitFor(() => expect(args.client?.setOrganization).toHaveBeenLastCalledWith(ORG_ID, { content_rule: "steps_required", locked: true }));
  },
};
