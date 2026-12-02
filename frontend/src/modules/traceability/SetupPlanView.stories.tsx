import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { SETUP_PLAN } from "./setupFileFixtures";
import { SetupPlanView } from "./SetupPlanView";

const meta: Meta<typeof SetupPlanView> = {
  title: "Modules/Governance/SetupPlanView",
  component: SetupPlanView,
  args: { plan: SETUP_PLAN },
};
export default meta;

type Story = StoryObj<typeof SetupPlanView>;

/** Each section shows its state and reason, each row its state and, for a change, the values before and after; the policy section is drawn as the policy plan. */
export const ShowsEverySection: Story = {
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    await expect(view.getByText("Traceability rules")).toBeInTheDocument();
    await expect(view.getByText("on: false → true")).toBeInTheDocument();
    await expect(view.getByText("Kept")).toBeInTheDocument();
    await expect(view.getByText(/baseline part is not available here/)).toBeInTheDocument();
    await expect(view.getByText("interval_days: 30 → 14")).toBeInTheDocument();
    await expect(view.getAllByText("Skipped").length).toBeGreaterThan(0);
    await expect(view.getByText(/right to manage the organisation's traceability/)).toBeInTheDocument();
    await expect(view.getByText(/nothing:here/)).toBeInTheDocument();
  },
};

/** A Replace import lists what it removes, with the values lost. */
export const ShowsRemovals: Story = {
  args: {
    plan: {
      ...SETUP_PLAN, replace: true,
      sections: [{
        ...SETUP_PLAN.sections[0],
        rows: [{ key: "x", label: "Stale setting", state: "remove", before: { kind: "part", on: true }, after: null, reason: null }],
      }],
    },
  },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    await expect(view.getByText("Removed")).toBeInTheDocument();
    await expect(view.getByText("on: true")).toBeInTheDocument();
  },
};

/** Long and unbroken section, row, reason and value text wraps inside the dialog without changing its shape. */
export const LongText: Story = {
  render: () => (
    <TextStress
      render={(long) => (
        <SetupPlanView
          plan={{
            ...SETUP_PLAN,
            warnings: [stressText(long, "A note.", "summary")],
            sections: SETUP_PLAN.sections.map((section) => ({
              ...section,
              name: stressText(long, section.name, "name"),
              reason: section.reason && stressText(long, section.reason, "summary"),
              rows: section.rows.map((row) => ({
                ...row,
                label: stressText(long, row.label, "word"),
                reason: row.reason && stressText(long, row.reason, "summary"),
                after: row.after && { ...row.after, note: stressText(long, "short", "word") },
              })),
            })),
          }}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = { globals: { theme: "dark" } };
