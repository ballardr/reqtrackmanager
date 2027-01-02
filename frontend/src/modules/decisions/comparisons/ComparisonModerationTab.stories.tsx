import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../../api/client";
import { withRouter, withToast } from "../../../testing/storybook-helpers";
import { ComparisonModerationTab } from "./ComparisonModerationTab";
import {
  buildComparison, buildCriteria, buildEvaluators, buildModeration, buildModerationCell, buildScores, COMPARISON_ID, mockComparisonReads, PROJECT_ID,
} from "./fixtures";

const OWN = `/api/v1/projects/${PROJECT_ID}/modules/decisions/comparisons/${COMPARISON_ID}`;

const meta: Meta<typeof ComparisonModerationTab> = {
  title: "Modules/Decisions/Comparisons/ComparisonModerationTab",
  component: ComparisonModerationTab,
  args: {
    projectId: PROJECT_ID, comparison: buildComparison({ scoring_mode: "independent", scoring_opened_at: "2027-01-16T09:00:00Z" }), criteria: buildCriteria(),
    evaluators: buildEvaluators({ scoring_stage: "moderation" }), grid: buildScores(), onChanged: fn(),
  },
  decorators: [withRouter("/"), withToast()],
  beforeEach: () => {
    mockComparisonReads();
    spyOn(api, "put").mockResolvedValue({ row_version: 4, notices: [] });
  },
};
export default meta;

type Story = StoryObj<typeof ComparisonModerationTab>;

/** Where evaluators differ widely the agreed score has to be entered with its rationale. */
export const AgreesAScoreTheEvaluatorsDifferOn: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const rows = within(await canvas.findByRole("table", { name: "Scores to agree" })).getAllByRole("row");
    await expect(rows[1]).toHaveTextContent("5 · 2");
    await expect(rows[1]).toHaveTextContent("To discuss");
    await userEvent.click(within(rows[1]).getByRole("button", { name: /Managed queue/ }));
    const dialog = within(await screen.findByRole("dialog", { name: "Managed queue: Fit with the need" }));
    await expect(dialog.getByRole("table", { name: "Values of the evaluators" })).toHaveTextContent("Platform Architecture");
    const score = dialog.getByRole("spinbutton");
    await expect(score).toHaveValue(null);
    await userEvent.type(score, "3");
    await expect(dialog.getByRole("button", { name: "Agree" })).toBeDisabled();
    await userEvent.type(dialog.getByRole("textbox", { name: "Rationale" }), "Ordering is kept per key.");
    await userEvent.click(dialog.getByRole("button", { name: "Agree" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${OWN}/scores`, {
      scores: [{ option_id: "option-1", criterion_id: "criterion-1", score: "3", rationale: "Ordering is kept per key." }],
    }));
    await waitFor(() => expect(args.onChanged).toHaveBeenCalled());
  },
};

/** Where they are close, the mean is offered and needs no rationale. */
export const OffersTheMean: Story = {
  play: async ({ canvasElement }) => {
    const rows = within(await within(canvasElement).findByRole("table", { name: "Scores to agree" })).getAllByRole("row");
    await userEvent.click(within(rows[2]).getByRole("button", { name: /Managed queue/ }));
    const dialog = within(await screen.findByRole("dialog"));
    await expect(dialog.getByRole("spinbutton")).toHaveValue(4);
    await expect(dialog.getByRole("button", { name: "Agree" })).toBeEnabled();
  },
};

/** A text has no common value to offer: the panel writes the agreed one from those the evaluators gave. */
export const AgreesAText: Story = {
  beforeEach: () => {
    const [value] = buildModerationCell().values;
    mockComparisonReads({
      moderation: buildModeration({
        total_count: 1,
        items: [buildModerationCell({
          criterion_label: "Known limits", criterion_type: "text", lowest: null, highest: null, mean: null, spread: null, is_marked: false, needs_agreement: false,
          values: [{ ...value, score: null, text_value: "**256 KB** in one message." }],
        })],
      }),
    });
  },
  play: async ({ canvasElement }) => {
    const row = within(await within(canvasElement).findByRole("table", { name: "Scores to agree" })).getAllByRole("row")[1];
    await expect(row).toHaveTextContent("256 KB in one message.");
    await expect(row).toHaveTextContent("Not needed");
    await userEvent.click(within(row).getByRole("button", { name: /Managed queue/ }));
    const dialog = within(await screen.findByRole("dialog", { name: "Managed queue: Known limits" }));
    await expect(dialog.getByRole("button", { name: "Agree" })).toBeDisabled();
    await userEvent.type(dialog.getByRole("textbox", { name: "Agreed text" }), "At most 256 KB.");
    await userEvent.click(dialog.getByRole("button", { name: "Agree" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${OWN}/scores`, {
      scores: [{ option_id: "option-1", criterion_id: "criterion-1", text_value: "At most 256 KB.", rationale: null }],
    }));
  },
};

/** The choice of what to show is answered by the server. */
export const ShowsWhatToDiscuss: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Scores to agree" });
    const filters = canvas.queryByRole("button", { name: /^Filters/ });
    if (filters) await userEvent.click(filters);
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Show" }), "marked");
    await waitFor(() => expect(api.get).toHaveBeenCalledWith(expect.stringContaining("/moderation?show=marked")));
  },
};

export const StillSealed: Story = {
  args: { evaluators: buildEvaluators() },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText(/A moderator opens them on the Evaluators tab/)).toBeInTheDocument();
    await expect(api.get).not.toHaveBeenCalledWith(expect.stringContaining("/moderation"));
  },
};

/** A reader who is neither a moderator nor an evaluator sees the mean and the agreed score, and not who gave what. */
export const AReader: Story = {
  args: { evaluators: buildEvaluators({ scoring_stage: "agreed", may_moderate: false }) },
  beforeEach: () => mockComparisonReads({
    moderation: buildModeration({
      shows_individual: false, items: [buildModerationCell({ values: [], is_agreed: true, agreed_score: "3.000", agreed_rationale: "Kept **per key**." })], total_count: 1,
    }),
  }),
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /Managed queue/ }));
    const dialog = within(await screen.findByRole("dialog"));
    await expect(dialog.getByText("per key").tagName).toBe("STRONG");
    await expect(dialog.queryByRole("table")).not.toBeInTheDocument();
    await expect(dialog.queryByRole("button", { name: "Agree" })).not.toBeInTheDocument();
  },
};
