import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { TextStress } from "../../testing/TextStress";
import { STRESS_TEXT, expectStressStable } from "../../testing/stressFixtures";
import { FlowCheckCard } from "./FlowCheckCard";
import type { FlowProblem } from "./types";

const problem = (overrides: Partial<FlowProblem> = {}): FlowProblem => ({
  severity: "error", code: "no_failure_path", message: '"Fly the pattern" has no failure path, and the workflow has no default failure mode.',
  diagram_id: "diagram-1", step_id: "step-2", step_code: "STP-002", ...overrides,
});

const RESULT = {
  error_count: 2, warning_count: 1,
  problems: [
    problem(),
    problem({ code: "missing_end", message: 'Diagram "Outline" has no end event.', step_id: null, step_code: null }),
    problem({ severity: "warning", code: "unlabelled_branch", message: '"Usable?" has outgoing connections with no label.', step_id: "step-3", step_code: "STP-003" }),
  ],
};

/** The flow check of a workflow: the action and what it found. */
const meta: Meta<typeof FlowCheckCard> = {
  title: "Modules/WorkflowCapture/FlowCheckCard",
  component: FlowCheckCard,
  args: { result: null, codeOf: (code: string) => code, onCheck: fn(), onOpenStep: fn() },
};
export default meta;

type Story = StoryObj<typeof FlowCheckCard>;

export const NotChecked: Story = {
  args: { onCheck: fn() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("status")).toHaveTextContent("Not checked.");
    await userEvent.click(canvas.getByRole("button", { name: "Check workflow" }));
    await expect(args.onCheck).toHaveBeenCalled();
  },
};

export const NoProblems: Story = {
  args: { result: { error_count: 0, warning_count: 0, problems: [] } },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("status")).toHaveTextContent("No problems found.");
  },
};

export const Problems: Story = {
  args: { result: RESULT, onOpenStep: fn() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("status")).toHaveTextContent("2 errors, 1 warning. Errors stop the workflow being activated.");
    const rows = within(canvas.getByRole("list", { name: "Problems found" })).getAllByRole("listitem");
    await expect(rows).toHaveLength(3);
    await expect(within(rows[1]).queryByRole("button")).toBeNull();
    await userEvent.click(within(rows[0]).getByRole("button", { name: "Open STP-002" }));
    await expect(args.onOpenStep).toHaveBeenCalledWith("step-2");
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress
      render={(long) => (
        <FlowCheckCard
          {...args}
          result={{
            error_count: 2, warning_count: 0,
            problems: [1, 2].map((n) => problem({ step_id: `step-${n}`, message: long ? `${STRESS_TEXT.word} ${STRESS_TEXT.word}` : "Short." })),
          }}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
