import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { ComparisonConclusion } from "./ComparisonConclusion";
import { buildComparison, buildConcluded } from "./fixtures";

const meta: Meta<typeof ComparisonConclusion> = {
  title: "Modules/Decisions/Comparisons/ComparisonConclusion",
  component: ComparisonConclusion,
};
export default meta;

type Story = StoryObj<typeof ComparisonConclusion>;

export const Approved: Story = {
  args: {
    conclusion: buildConcluded({
      recommendation_reason: "The cheaper option is available **sooner**.", approved_at: "2027-01-21T09:00:00Z", approved_by_name: "Sam Lee",
      approval_comment: "Agreed by the board.",
    }),
  },
  play: async ({ canvasElement }) => {
    const card = within(within(canvasElement).getByRole("region", { name: "Conclusion" }));
    await expect(card.getByRole("listitem")).toHaveTextContent("Managed queue");
    await expect(card.getByText("sooner").tagName).toBe("STRONG");
    await expect(card.getByText(/by Sam Lee$/)).toBeInTheDocument();
    await expect(card.getByText("Agreed by the board.")).toBeInTheDocument();
  },
};

export const NothingRecommended: Story = {
  args: { conclusion: buildConcluded({ recommended_options: [] }) },
  play: async ({ canvasElement }) => expect(within(canvasElement).getByText("None")).toBeInTheDocument(),
};

/** No card while nothing is concluded or written. */
export const NothingYet: Story = {
  args: { conclusion: buildComparison() },
  play: async ({ canvasElement }) => expect(within(canvasElement).queryByRole("region")).not.toBeInTheDocument(),
};
