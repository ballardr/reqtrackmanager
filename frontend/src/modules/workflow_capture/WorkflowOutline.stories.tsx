import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { WorkflowOutline } from "./WorkflowOutline";
import { buildDiagram, buildStep } from "./workflowFixtures";

const meta: Meta<typeof WorkflowOutline> = {
  title: "Modules/WorkflowCapture/WorkflowOutline",
  component: WorkflowOutline,
  decorators: [withStatefulAuth(buildUser()), withRouter("/")],
  args: { diagram: buildDiagram() },
};
export default meta;

type Story = StoryObj<typeof WorkflowOutline>;

export const StepsLanesAndConnections: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = canvas.getByRole("table", { name: "Steps of Outline" });
    await expect(within(table).getByText("User task")).toBeInTheDocument();
    await expect(within(table).getByText("Manual task")).toBeInTheDocument();
    await expect(within(table).getAllByText("Pilot")).toHaveLength(2);
    await expect(canvas.getByRole("list", { name: "Connections of Outline" })).toHaveTextContent(
      "Plan the flight → Fly the pattern · Plan agreed",
    );
    await expect(canvas.getByText("Written")).toBeInTheDocument();
  },
};

export const MarksTheSelectedStep: Story = {
  args: { highlightStepId: "step-2" },
  play: async ({ canvasElement }) => {
    const row = within(canvasElement).getByText("Fly the pattern", { selector: ".cell-text" }).closest("tr")!;
    await expect(within(row).getByText("Selected step")).toBeInTheDocument();
  },
};

export const NoSteps: Story = {
  args: { diagram: buildDiagram({ steps: [], flows: [] }) },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("This diagram has no steps.")).toBeInTheDocument();
    await expect(within(canvasElement).queryByRole("heading", { name: "Connections" })).not.toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress
      width={900}
      render={(long) => (
        <WorkflowOutline
          diagram={buildDiagram({
            steps: [1, 2].map((n) => buildStep({
              id: `step-${n}`, unique_code: `STP-00${n}`, position: n - 1,
              name: long ? STRESS_TEXT.name : "Plan", lane_name: long ? STRESS_TEXT.word : "Pilot",
            })),
          })}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
