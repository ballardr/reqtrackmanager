import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, within } from "storybook/test";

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
    await expect(rows.map((r) => r.querySelector("td")?.textContent)).toEqual(["1", "2", "Incomplete"]);
    await expect(rows[0]).toHaveTextContent("Managed queueRecommended4.75 / 5 (95%)");
    await expect(rows[2]).toHaveTextContent('No value for "Total cost"');
    const first = within(within(canvasElement).getByRole("table", { name: "Sensitivity of the first ranked option" })).getAllByRole("row")[1];
    await expect(first).toHaveTextContent("Fit with the need75%16.7%Same total as Self-hosted brokerNever");
  },
};

/** Each thing that keeps an option from a rank names its criterion, and an incomplete pairwise comparison names the options left out. */
export const WhyAnOptionHasNoRank: Story = {
  args: {
    ranking: buildRanking({
      rescored_after_opening: true, unconnected_options: { "criterion-1": ["option-3"] }, first_ranked: null,
      options: [{ ...buildRanking().options[2], state: "ruled_out", missing_criterion_ids: [], failed_criterion_ids: ["criterion-2"] }],
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText(/^Every option is ruled out/)).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("checkbox", { name: "Show ruled-out options (1)" }));
    await expect(canvas.getByRole("table", { name: "Options by rank" })).toHaveTextContent('Does not meet "Total cost"');
    await expect(canvas.getByText("Not compared with the others yet: Shared database table.")).toBeInTheDocument();
    await expect(canvas.queryByRole("region", { name: "Sensitivity" })).not.toBeInTheDocument();
  },
};

/** A ruled-out option is left out until it is asked for, and named where the others are scored against its number. */
export const ARuledOutOptionWithTheBestNumber: Story = {
  args: {
    ranking: buildRanking({
      ruled_out_extremes: { "criterion-2": ["option-3"] },
      options: buildRanking().options.map((o) => (o.rank ? o : { ...o, state: "ruled_out", total: "4.9", missing_criterion_ids: [], failed_criterion_ids: ["criterion-1"] })),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const names = () => within(canvas.getByRole("table", { name: "Options by rank" })).getAllByRole("row").slice(1).map((r) => r.querySelector("td")?.textContent);
    await expect(names()).toEqual(["1", "2"]);
    await expect(canvas.getByText(/is that of "Shared database table"/)).toBeInTheDocument();
    const choice = canvas.getByRole("checkbox", { name: "Show ruled-out options (1)" });
    await userEvent.click(choice);
    await expect(names()).toEqual(["1", "2", "Ruled out"]);
    await userEvent.click(choice);
    await expect(names()).toEqual(["1", "2"]);
  },
};

/** Where the recommended options are not the first ranked, both leads are examined. */
export const TwoLeadsExamined: Story = {
  args: { ranking: buildRanking({ recommended: [{ ...buildRanking().first_ranked![0], lower: null, lower_option_id: null, change: null }] }) },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("table", { name: "Sensitivity of the recommended options" })).toBeInTheDocument();
    await expect(within(canvasElement).getByRole("table", { name: "Sensitivity of the first ranked option" })).toBeInTheDocument();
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
  args: { ranking: buildRanking({ options: [], first_ranked: null }), criteria: buildCriteria({ items: [] }) },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("This comparison has no options yet.")).toBeInTheDocument();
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
