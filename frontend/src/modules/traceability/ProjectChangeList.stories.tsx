import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { ProjectChangeList } from "./ProjectChangeList";

const meta: Meta<typeof ProjectChangeList> = {
  title: "Modules/Traceability/ProjectChangeList",
  component: ProjectChangeList,
  args: { ariaLabel: "Affected projects", projects: [{ id: "p", name: "Harbour crossing", lines: ["Approval policy: its own stop applying"] }] },
};
export default meta;

type Story = StoryObj<typeof ProjectChangeList>;

export const OneProject: Story = {
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("Harbour crossing")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress
      render={(long) => (
        <ProjectChangeList
          ariaLabel="Affected projects"
          projects={[0, 1].map((n) => ({
            id: String(n), name: stressText(long, `Project ${n}`, "word"), lines: [stressText(long, "Switched on")],
          }))}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
