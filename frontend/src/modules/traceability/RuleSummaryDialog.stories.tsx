import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, within } from "storybook/test";

import { withRouter } from "../../testing/storybook-helpers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { buildRule, buildRuleOptions } from "./ruleFixtures";
import { RuleSummaryDialog } from "./RuleSummaryDialog";

const meta: Meta<typeof RuleSummaryDialog> = {
  title: "Modules/Traceability/RuleSummaryDialog",
  component: RuleSummaryDialog,
  args: { rule: buildRule({ refuse_move: true, refuse_move_states: ["approved"], refuses_moves: true }), options: buildRuleOptions(), onClose: fn() },
  decorators: [withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof RuleSummaryDialog>;

const dialogOf = () => within(document.body.querySelector<HTMLElement>("[role=dialog]")!);

/** The rule reads as one sentence with where it is enforced; a person who may not edit it is offered no way to. */
export const StatesTheRule: Story = {
  play: async () => {
    const dialog = dialogOf();
    await expect(dialog.getByText(/^Every Requirement \(Project Requirement\) must have .* It is refused a change to Approved\.$/)).toBeInTheDocument();
    await expect(dialog.getByText("Stage baselines, Status changes")).toBeInTheDocument();
    await expect(dialog.queryByRole("link")).not.toBeInTheDocument();
  },
};

export const OffersTheEditor: Story = {
  args: { editPath: "/projects/p-1/admin/governance/traceability-rules" },
  play: async () => {
    await expect(dialogOf().getByRole("link", { name: "Open in project settings" })).toHaveAttribute("href", "/projects/p-1/admin/governance/traceability-rules");
  },
};

/** A long name and description wrap inside the dialog. */
export const LongText: Story = {
  args: { rule: buildRule({ name: STRESS_TEXT.name, description: STRESS_TEXT.word, source: "profile", source_name: STRESS_TEXT.name }) },
  play: async () => {
    const dialog = document.body.querySelector<HTMLElement>("[role=dialog]")!;
    await expect(dialog.scrollWidth).toBeLessThanOrEqual(dialog.clientWidth + 1);
  },
};
