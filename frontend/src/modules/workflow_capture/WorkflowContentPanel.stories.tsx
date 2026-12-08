import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { withToast } from "../../testing/storybook-helpers";
import type { WorkflowContentSettingsApi } from "./api";
import type { ProjectContentSettings } from "./types";
import { OrgWorkflowContentPanel, ProjectWorkflowContentPanel } from "./WorkflowContentPanel";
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

/** The organisation and project rules for what diagrams a workflow needs before it is activated. */
const meta: Meta<typeof ProjectWorkflowContentPanel> = {
  title: "Modules/WorkflowCapture/WorkflowContentPanel",
  component: ProjectWorkflowContentPanel,
  decorators: [withToast()],
  args: { projectId: PROJECT_ID, client: fakeSettings() },
};
export default meta;

type Story = StoryObj<typeof ProjectWorkflowContentPanel>;

export const ChoosingForAProjectSaves: Story = {
  args: { client: fakeSettings() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const select = await canvas.findByRole("combobox", { name: "Diagrams needed to activate" });
    await expect(canvas.getByTestId("workflow-content-effective")).toHaveTextContent("Not required, from the default");
    await userEvent.selectOptions(select, "diagram_required");
    await waitFor(() => expect(args.client?.setProject).toHaveBeenCalledWith(PROJECT_ID, "diagram_required"));
    await expect(await within(document.body).findByText("Diagram rule saved.")).toBeInTheDocument();
    await expect(canvas.getByTestId("workflow-content-effective")).toHaveTextContent("A diagram with steps required, from this project");
  },
};

export const LockedByTheOrganisation: Story = {
  args: {
    client: fakeSettings({
      project: async () => project({ content_rule: "no_empty_diagrams", source: "organization", locked: true }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("combobox", { name: "Diagrams needed to activate" })).toBeDisabled();
    await expect(canvas.getByText("The organisation does not let projects change the diagram rule.")).toBeInTheDocument();
  },
};

export const OrganisationRuleAndLock: StoryObj<typeof OrgWorkflowContentPanel> = {
  render: (args) => <OrgWorkflowContentPanel {...args} />,
  args: { orgId: ORG_ID, client: fakeSettings() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(await canvas.findByRole("combobox", { name: "Diagrams needed to activate" }), "no_empty_diagrams");
    await waitFor(() => expect(args.client?.setOrganization).toHaveBeenCalledWith(ORG_ID, { content_rule: "no_empty_diagrams", locked: false }));
    await userEvent.click(canvas.getByRole("checkbox", { name: "Projects cannot change the diagram rule" }));
    await waitFor(() => expect(args.client?.setOrganization).toHaveBeenLastCalledWith(ORG_ID, { content_rule: "no_empty_diagrams", locked: true }));
  },
};
