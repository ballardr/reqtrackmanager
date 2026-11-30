import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, within } from "storybook/test";

import { api } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { buildCoverage, buildHierarchy, RULE_PROJECT_ID } from "./ruleFixtures";
import { TraceabilityPage } from "./TraceabilityPage";

function mockApis(parts: Record<string, boolean>) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/subcomponents")) {
      return Object.entries(parts).map(([subcomponent_key, effective_enabled]) => ({ subcomponent_key, effective_enabled }));
    }
    if (path.includes("/coverage?include=")) return buildCoverage();
    if (path.endsWith("/rules")) return { can_manage: false, rules: [] };
    if (path.endsWith("/rules/hierarchy")) return buildHierarchy();
    throw new Error(`Unmocked GET: ${path}`);
  });
}

const meta: Meta<typeof TraceabilityPage> = {
  title: "Modules/Traceability/TraceabilityPage",
  component: TraceabilityPage,
  decorators: [
    withStatefulAuth(buildUser({ ui_preferences: {} })),
    withRouter(`/projects/${RULE_PROJECT_ID}/modules/traceability/overview`, "/projects/:projectId/modules/traceability/overview"),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof TraceabilityPage>;

export const AllTabs: Story = {
  beforeEach: () => { mockApis({ traceability_rules: true, traceability_matrices: true }); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("tab", { name: "Coverage" })).toBeInTheDocument();
    await expect(canvas.getByRole("tab", { name: "Matrices" })).toBeInTheDocument();
    await expect(canvas.getByRole("tab", { name: "Hierarchy" })).toBeInTheDocument();
  },
};

/** A tab of a part that is off is left out. */
export const MatricesOff: Story = {
  beforeEach: () => { mockApis({ traceability_rules: true, traceability_matrices: false }); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("tab", { name: "Hierarchy" })).toBeInTheDocument();
    await expect(canvas.queryByRole("tab", { name: "Matrices" })).not.toBeInTheDocument();
  },
};
