import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, within } from "storybook/test";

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

/** A search and the filters narrow the rules; the actions of the list stand beside them. */
export const NarrowsTheRules: Story = {
  args: { actions: <button type="button" className="btn btn-primary">New rule</button> },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = () => within(canvas.getByRole("table", { name: "Traceability rules" }));
    await expect(table().getAllByRole("row")).toHaveLength(3);
    await userEvent.type(canvas.getByPlaceholderText(/^Search by/), "broken");
    await expect(table().getAllByRole("row")).toHaveLength(2);
    await expect(table().getByText("Broken rule")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Choose columns" })).toBeInTheDocument();
  },
};

/** With no rule there is nothing to search or to choose columns for; the actions stay. */
export const NoRules: Story = {
  args: { rules: [], actions: <button type="button" className="btn btn-primary">New rule</button> },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("No rule.")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "New rule" })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Choose columns" })).not.toBeInTheDocument();
    await expect(canvas.queryByPlaceholderText(/^Search by/)).not.toBeInTheDocument();
  },
};

/** A rule reads in words, and one that cannot be evaluated says why. */
export const DescribesRulesAndProblems: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByText("at least 1 link from the record with Requirement (Stakeholder Requirement)").length).toBeGreaterThan(0);
    await expect(within(canvas.getByRole("table", { name: "Traceability rules" })).getByText("Not evaluated")).toBeInTheDocument();
    await expect(canvas.getByText("The record type is no longer available.")).toBeInTheDocument();
    await expect(canvas.getByText("Not enforced: The rule is switched off or hidden")).toBeInTheDocument();
  },
};
