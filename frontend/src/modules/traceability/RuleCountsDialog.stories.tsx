import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, within } from "storybook/test";

import { api } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { RuleCountsDialog } from "./RuleCountsDialog";
import { buildEvaluation, RULE_PROJECT_ID } from "./ruleFixtures";

const meta: Meta<typeof RuleCountsDialog> = {
  title: "Modules/Traceability/RuleCountsDialog",
  component: RuleCountsDialog,
  args: { projectId: RULE_PROJECT_ID, ruleId: "rule-1", ruleName: "Requirements are verified", sourceType: "requirement", onClose: fn() },
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/")],
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/scope-options")) return { has_parents: false, has_children: true, truncated: false };
      if (path.endsWith(`/projects/${RULE_PROJECT_ID}`)) return { id: RULE_PROJECT_ID, parent_project_id: null, can_be_parent: true };
      return buildEvaluation({ links_left_out: true });
    });
  },
};
export default meta;

type Story = StoryObj<typeof RuleCountsDialog>;

/** Excepted records are counted apart, per project of a widened scope. */
export const ShowsCountsPerProject: Story = {
  play: async () => {
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Results: Requirements are verified" }));
    await expect(await dialog.findByRole("heading", { name: "Child" })).toBeInTheDocument();
    await expect(dialog.getAllByText("Excepted").length).toBeGreaterThan(0);
    await expect(dialog.getByRole("button", { name: "Help: Records" })).toBeInTheDocument();
    await expect(await dialog.findByText(/Baseline and approval checks count every link/)).toBeInTheDocument();
    await expect(dialog.getByRole("link", { name: "Show the records and their status" })).toHaveAttribute("href", expect.stringContaining("view=coverage&type=requirement"));
  },
};

/** Evaluating a rule over a large or widened scope takes seconds, and says so. */
export const SaysWhileItIsEvaluating: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation((path: string) => (path.includes("/evaluation")
      ? new Promise<never>(() => {})
      : Promise.resolve({ has_parents: false, has_children: false, truncated: false } as never)));
  },
  play: async () => {
    await expect(await within(document.body).findByText("Evaluating the rule…")).toBeInTheDocument();
  },
};
