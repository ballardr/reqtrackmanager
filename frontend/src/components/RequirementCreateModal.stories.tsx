import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, within } from "storybook/test";

import { api } from "../api/client";
import type { Category, Component, ProjectStage } from "../api/types";
import { requiredCaptions } from "../testing/requiredMarkers";
import {
  buildRequirementTypes, buildStageWorkflow, buildUser, withRouter, withStatefulAuth, withTerminology, withToast,
} from "../testing/storybook-helpers";
import { RequirementCreateModal } from "./RequirementCreateModal";

const PROJECT_ID = "project-1";

const components: Component[] = [{ id: "c1", project_id: PROJECT_ID, name: "Authentication", prefix: "AUTH", sort_order: 0 }];
const categories: Category[] = [{ id: "cat1", project_id: PROJECT_ID, component_id: "c1", name: "Login", prefix: "LOG", sort_order: 0 }];
const stages: ProjectStage[] = [
  { id: "s1", project_id: PROJECT_ID, name: "Build", workflow_id: "wf1", workflow_name: "Standard", phase_id: "ph-scoping", phase_name: "Scoping", phase_kind: "open", sort_order: 0, is_current: true, approved_at: null, completed_at: null, completed_by: null, owner: null, review_deadline: null },
];

const meta: Meta<typeof RequirementCreateModal> = {
  title: "Components/RequirementCreateModal",
  component: RequirementCreateModal,
  decorators: [
    withStatefulAuth(buildUser({ id: "user-1" })), withTerminology(),
    withRouter(`/projects/${PROJECT_ID}/requirements`, "/projects/:projectId/requirements"), withToast(),
  ],
  args: { projectId: PROJECT_ID, canManageProject: true, offerAttach: true, onCreated: fn(), onClose: fn() },
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.includes("/artefacts/")) return path.includes("/link-candidates") ? { items: [], truncated: false } : [];
      if (path.includes("/components")) return components;
      if (path.includes("/categories")) return categories;
      if (path.endsWith("/stage-workflows")) return [buildStageWorkflow()];
      if (path.endsWith("/requirement-types")) return buildRequirementTypes();
      if (path.includes("/stages")) return stages;
      if (path.includes("custom-fields")) return [];
      if (path.endsWith(`/projects/${PROJECT_ID}`)) return { organization_id: "org-1", name: "Atlas Platform" };
      if (path.includes("/suggest-prefix")) return { prefix: "" };
      if (path.includes("/users") || path.includes("/files") || path.includes("/links") || path.includes("/resources")) return [];
      throw new Error(`unmocked path: ${path}`);
    });
  },
};
export default meta;

type Story = StoryObj<typeof RequirementCreateModal>;

/** The create form marks its required fields, offers no Save and activate (a requirement is approved by someone else) and
 * carries the same field group as the requirement page's edit form. */
export const CreateMarksItsRequiredFieldsAndOffersNoActivate: Story = {
  play: async () => {
    const dialog = await within(document.body).findByRole("dialog", { name: "New requirement" });
    await within(dialog).findByPlaceholderText("Name");
    await expect(requiredCaptions(dialog).length).toBeGreaterThan(0);
    await expect(within(dialog).queryByRole("button", { name: "Save and activate" })).not.toBeInTheDocument();
  },
};
