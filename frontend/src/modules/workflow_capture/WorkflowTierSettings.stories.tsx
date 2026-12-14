import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { fieldWidthViolations } from "../../testing/fieldWidths";
import { withToast } from "../../testing/storybook-helpers";
import type { WorkflowContentSettingsApi, WorkflowReviewSettingsApi } from "./api";
import { OrgWorkflowContentPanel, ProjectWorkflowContentPanel } from "./WorkflowContentPanel";
import { OrgWorkflowReviewPanel, ProjectWorkflowReviewPanel } from "./WorkflowReviewPanel";
import { ORG_ID, PROJECT_ID } from "./workflowFixtures";

const review: WorkflowReviewSettingsApi = {
  project: async () => ({ review_guard: true, source: "parent_project", own_review_guard: null, organization_default: false, locked: false }),
  setProject: async () => { throw new Error("not used"); },
  organization: async () => ({ review_guard: true, locked: false }),
  setOrganization: async (_id, settings) => settings,
};
const content: WorkflowContentSettingsApi = {
  project: async () => ({ content_rule: "optional", source: "default", own_content_rule: null, organization_default: "optional", locked: false }),
  setProject: async () => { throw new Error("not used"); },
  organization: async () => ({ content_rule: "optional", locked: true }),
  setOrganization: async (_id, settings) => settings,
};

/** The Workflow Settings page as the project and organisation admin menus draw it: one headed group per setting. */
const meta: Meta = {
  title: "Modules/WorkflowCapture/WorkflowSettingsPage",
  decorators: [withToast()],
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj;

/** Both project groups in one stack: each has its own heading and pill, and no field fills the page. */
export const ProjectPage: Story = {
  render: () => (
    <div className="stack">
      <ProjectWorkflowReviewPanel projectId={PROJECT_ID} client={review} />
      <ProjectWorkflowContentPanel projectId={PROJECT_ID} client={content} />
    </div>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("combobox", { name: "Content needed to approve" });
    await expect(canvas.getAllByRole("heading").map((h) => h.textContent)).toEqual(["Review", "Approval"]);
    await expect(canvas.getByText("Inherited from parent project")).toBeInTheDocument();
    await expect(canvas.getByText("Module default")).toBeInTheDocument();
    await expect(canvas.queryByText(/In effect/)).not.toBeInTheDocument();
    await expect(fieldWidthViolations(canvasElement)).toEqual([]);
  },
};

/** Both organisation groups: the default's control, then its lock. */
export const OrganisationPage: Story = {
  render: () => (
    <div className="stack">
      <OrgWorkflowReviewPanel orgId={ORG_ID} client={review} />
      <OrgWorkflowContentPanel orgId={ORG_ID} client={content} />
    </div>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("combobox", { name: "Content needed to approve" });
    await expect(canvas.getAllByRole("heading").map((h) => h.textContent)).toEqual(["Review", "Approval"]);
    await expect(canvas.getByRole("checkbox", { name: "Projects cannot change the content rule" })).toBeChecked();
    await expect(fieldWidthViolations(canvasElement)).toEqual([]);
  },
};
