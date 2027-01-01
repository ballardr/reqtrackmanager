import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { expectStressStable, stressText } from "../../../testing/stressFixtures";
import { TextStress } from "../../../testing/TextStress";
import { ComparisonResult } from "./ComparisonResult";
import { buildCriteria, buildRanking } from "./fixtures";

const meta: Meta<typeof ComparisonResult> = {
  title: "Modules/Decisions/Comparisons/ComparisonResult",
  component: ComparisonResult,
  args: { ranking: buildRanking(), criteria: buildCriteria(), scale: { min: 1, max: 5 } },
};
export default meta;

type Story = StoryObj<typeof ComparisonResult>;

export const RankedOptions: Story = {
  args: { ranking: buildRanking({ options: buildRanking().options.map((o) => ({ ...o, is_recommended: o.rank === 1 })) }) },
  play: async ({ canvasElement }) => {
    const table = within(within(canvasElement).getByRole("table", { name: "Options by rank" }));
    const rows = table.getAllByRole("row").slice(1);
    await expect(rows.map((r) => r.querySelector("td")?.textContent)).toEqual(["1", "2", "Ruled out"]);
    await expect(rows[0]).toHaveTextContent("Managed queueRecommended4.25");
    await expect(within(canvasElement).getByRole("cell", { name: "75%" })).toBeInTheDocument();
  },
};

/** Nobody has seen the sealed scores, so no option or total is shown. */
export const SealedScores: Story = {
  args: { ranking: buildRanking({ scores_withheld: true, options: [] }) },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("note")).toHaveTextContent("The evaluators' scores are sealed.");
    await expect(within(canvasElement).queryByRole("table", { name: "Options by rank" })).not.toBeInTheDocument();
  },
};

export const ProvisionalWithoutWeights: Story = {
  args: { ranking: buildRanking({ is_provisional: true, weight_problem: "Every weight is zero." }) },
  play: async ({ canvasElement }) => {
    const notices = within(canvasElement).getAllByRole("status").map((n) => n.textContent);
    await expect(notices.join(" ")).toContain("Every weight is zero.");
    await expect(notices.join(" ")).toContain("The result is provisional");
  },
};

export const Empty: Story = {
  args: { ranking: buildRanking({ options: [] }), criteria: buildCriteria({ items: [] }) },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("This comparison has no options yet.")).toBeInTheDocument();
    await expect(within(canvasElement).getByText("This comparison has no evaluation criteria yet.")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress render={(long) => (
      <ComparisonResult
        scale={{ min: 1, max: 5 }}
        ranking={buildRanking({ options: buildRanking().options.map((o, i) => ({ ...o, label: stressText(long, o.label, i ? "name" : "word") })) })}
        criteria={buildCriteria({ items: buildCriteria().items.map((c, i) => ({
          ...c, label: stressText(long, c.label, i ? "word" : "name"), description: stressText(long, "How well it fits."),
        })) })}
      />
    )} />
  ),
  play: async ({ canvasElement }) => expectStressStable(canvasElement),
};
