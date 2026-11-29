import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { buildRule, buildRuleOptions } from "./ruleFixtures";
import { RulesTable } from "./RulesTable";

const meta: Meta<typeof RulesTable> = {
  title: "Modules/Traceability/RulesTable",
  component: RulesTable,
  args: {
    project: true, ariaLabel: "Traceability rules", options: buildRuleOptions(), rowMenu: () => [], emptyText: "No rule.",
    rules: [
      buildRule(),
      buildRule({ id: "rule-2", name: "Broken rule", problems: ["The record type is no longer available."], enforced_at: [], not_enforced_reason: "rule_not_active" }),
    ],
  },
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof RulesTable>;

/** A rule reads in words, and one that cannot be evaluated says why. */
export const DescribesRulesAndProblems: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByText("at least 1 link from the record with Requirement (Stakeholder Requirement)").length).toBeGreaterThan(0);
    await expect(canvas.getByText("Not evaluated")).toBeInTheDocument();
    await expect(canvas.getByText("The record type is no longer available.")).toBeInTheDocument();
    await expect(canvas.getByText("Not enforced: The rule is switched off or hidden")).toBeInTheDocument();
  },
};
