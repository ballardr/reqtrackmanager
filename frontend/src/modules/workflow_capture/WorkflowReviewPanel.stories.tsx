import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { withToast } from "../../testing/storybook-helpers";
import type { WorkflowReviewSettingsApi } from "./api";
import type { ProjectReviewSettings } from "./types";
import { OrgWorkflowReviewPanel, ProjectWorkflowReviewPanel } from "./WorkflowReviewPanel";
import { ORG_ID, PROJECT_ID } from "./workflowFixtures";

function project(overrides: Partial<ProjectReviewSettings> = {}): ProjectReviewSettings {
  return {
    review_guard: false, source: "default", own_review_guard: null, organization_default: false, locked: false,
    ...overrides,
  };
}

function fakeSettings(overrides: Partial<WorkflowReviewSettingsApi> = {}): WorkflowReviewSettingsApi {
  return {
    project: fn(async () => project()),
    setProject: fn(async (_id, guard) => project({
      review_guard: guard ?? false, own_review_guard: guard, source: guard === null ? "default" : "project",
    })),
    organization: fn(async () => ({ review_guard: false, locked: false })),
    setOrganization: fn(async (_id, settings) => settings),
    ...overrides,
  };
}

/** The organisation and project choice of whether changes made during a review are guarded. */
const meta: Meta<typeof ProjectWorkflowReviewPanel> = {
  title: "Modules/WorkflowCapture/WorkflowReviewPanel",
  component: ProjectWorkflowReviewPanel,
  decorators: [withToast()],
  args: { projectId: PROJECT_ID, client: fakeSettings() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof ProjectWorkflowReviewPanel>;

export const ChoosingForAProjectSaves: Story = {
  args: { client: fakeSettings() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const select = await canvas.findByRole("combobox", { name: "Changes during review" });
    await expect(canvas.getByTestId("workflow-review-effective")).toHaveTextContent("Not guarded, from the default");
    await userEvent.selectOptions(select, "guarded");
    await waitFor(() => expect(args.client?.setProject).toHaveBeenCalledWith(PROJECT_ID, true));
    await expect(await within(document.body).findByText("Review guard saved.")).toBeInTheDocument();
    await expect(canvas.getByTestId("workflow-review-effective")).toHaveTextContent("Guarded, from this project");
    await userEvent.selectOptions(select, "");
    await waitFor(() => expect(args.client?.setProject).toHaveBeenLastCalledWith(PROJECT_ID, null));
  },
};

export const LockedByTheOrganisation: Story = {
  args: {
    client: fakeSettings({ project: async () => project({ review_guard: true, source: "organization", locked: true }) }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("combobox", { name: "Changes during review" })).toBeDisabled();
    await expect(canvas.getByText("The organisation does not let projects change the review guard.")).toBeInTheDocument();
  },
};

export const OrganisationDefaultAndLock: StoryObj<typeof OrgWorkflowReviewPanel> = {
  render: (args) => <OrgWorkflowReviewPanel {...args} />,
  args: { orgId: ORG_ID, client: fakeSettings() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("checkbox", { name: "Guard changes made during review" }));
    await waitFor(() => expect(args.client?.setOrganization).toHaveBeenCalledWith(ORG_ID, { review_guard: true, locked: false }));
    await userEvent.click(canvas.getByRole("checkbox", { name: "Projects cannot change the review guard" }));
    await waitFor(() => expect(args.client?.setOrganization).toHaveBeenLastCalledWith(ORG_ID, { review_guard: true, locked: true }));
  },
};
