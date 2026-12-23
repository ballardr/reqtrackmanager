import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, within } from "storybook/test";

import { api } from "../api/client";
import type { Category, Component, ProjectStage } from "../api/types";
import {
  buildRequirement, buildRequirementTypes, buildUser, withRouter, withStatefulAuth, withTerminology, withToast,
} from "../testing/storybook-helpers";
import { ChangeRequestCreateModal } from "./ChangeRequestCreateModal";

const PROJECT_ID = "project-1";

const components: Component[] = [{ id: "c1", project_id: PROJECT_ID, name: "Authentication", prefix: "AUTH", sort_order: 0 }];
const categories: Category[] = [{ id: "cat1", project_id: PROJECT_ID, component_id: "c1", name: "Login", prefix: "LOG", sort_order: 0 }];
const stages: ProjectStage[] = [
  { id: "s1", project_id: PROJECT_ID, name: "Build", workflow_id: "wf1", workflow_name: "Standard", phase_id: "ph-scoping", phase_name: "Scoping", phase_kind: "open", sort_order: 0, is_current: true, approved_at: null, completed_at: null, completed_by: null, owner: null, review_deadline: null },
];
const requirement = buildRequirement({
  id: "req-1", unique_code: "AUTH-LOG-001", name: "Reset password", component_id: "c1", category_id: "cat1", target_stage_id: "s1", status: "approved",
});

const meta: Meta<typeof ChangeRequestCreateModal> = {
  title: "Components/ChangeRequestCreateModal",
  component: ChangeRequestCreateModal,
  decorators: [
    withStatefulAuth(buildUser({ id: "user-1" })), withTerminology(),
    withRouter(`/projects/${PROJECT_ID}/change-requests`, "/projects/:projectId/change-requests"), withToast(),
  ],
  args: { projectId: PROJECT_ID, onCreated: fn(), onClose: fn() },
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.includes("/artefacts/") || path.includes("/link-")) return path.includes("/link-candidates") ? { items: [], truncated: false } : [];
      if (path.endsWith("/requirements")) return [requirement];
      if (path.includes("/components")) return components;
      if (path.includes("/categories")) return categories;
      if (path.includes("custom-fields")) return [];
      if (path.endsWith("/requirement-types")) return buildRequirementTypes();
      if (path.includes("/stages")) return stages;
      if (path.endsWith(`/projects/${PROJECT_ID}`)) return { organization_id: "org-1" };
      if (path.includes("/users") || path.includes("/resources")) return [];
      throw new Error(`unmocked path: ${path}`);
    });
  },
};
export default meta;

type Story = StoryObj<typeof ChangeRequestCreateModal>;

/** A request to modify a requirement opens ready to choose the requirement; a change request is approved by someone else, so
 * the form never offers Save and activate. */
export const OffersNoSaveAndActivate: Story = {
  play: async () => {
    const dialog = await within(document.body).findByRole("dialog");
    await expect(within(dialog).queryByRole("button", { name: "Save and activate" })).not.toBeInTheDocument();
  },
};
