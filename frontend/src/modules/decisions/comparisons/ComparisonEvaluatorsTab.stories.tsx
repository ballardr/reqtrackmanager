import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../../api/client";
import { buildUser, withAuth, withRouter, withToast } from "../../../testing/storybook-helpers";
import { expectStressStable, stressText } from "../../../testing/stressFixtures";
import { TextStress } from "../../../testing/TextStress";
import { removeEditorDraft } from "../../../utils/editorDrafts";
import { ComparisonEvaluatorsTab } from "./ComparisonEvaluatorsTab";
import {
  buildComparison, buildCriteria, buildEvaluator, buildEvaluators, buildOwnScores, COMPARISON_ID, mockComparisonReads, PROJECT_ID,
} from "./fixtures";

const OWN = `/api/v1/projects/${PROJECT_ID}/modules/decisions/comparisons/${COMPARISON_ID}`;
const DRAFT = "evaluator-scores-evaluator-1";

const meta: Meta<typeof ComparisonEvaluatorsTab> = {
  title: "Modules/Decisions/Comparisons/ComparisonEvaluatorsTab",
  component: ComparisonEvaluatorsTab,
  args: {
    projectId: PROJECT_ID, comparison: buildComparison({ scoring_mode: "independent" }), criteria: buildCriteria(), evaluators: buildEvaluators(),
    orgUsers: [], organizationId: "org-1", onChanged: fn(), onEvaluatorsChanged: fn(),
  },
  decorators: [withAuth(buildUser({ id: "user-1" })), withRouter("/"), withToast()],
  beforeEach: () => {
    removeEditorDraft("user-1", DRAFT);
    mockComparisonReads();
    spyOn(api, "put").mockResolvedValue({ row_version: 3, notices: [] });
    spyOn(api, "post").mockResolvedValue({ row_version: 3, notices: [] });
    return () => removeEditorDraft("user-1", DRAFT);
  },
};
export default meta;

type Story = StoryObj<typeof ComparisonEvaluatorsTab>;

/** An evaluator scores in a matrix of their own, without a rank, and cannot submit while a score is missing or unsaved. */
export const ScoresSeparately: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const matrix = within(await canvas.findByRole("table", { name: "Scores of Alex Morgan" }));
    await expect(matrix.queryByText(/^Rank/)).not.toBeInTheDocument();
    await expect(canvas.getByText("1 value missing")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Submit scores" })).toBeDisabled();
    await userEvent.type(matrix.getByRole("spinbutton", { name: "Score of Shared database table under Total cost" }), "4");
    await userEvent.click(canvas.getByRole("button", { name: "Save 1 change" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${OWN}/evaluators/evaluator-1/scores`, {
      scores: [{ option_id: "option-3", criterion_id: "criterion-2", score: "4" }],
    }));
    await waitFor(() => expect(args.onEvaluatorsChanged).toHaveBeenCalled());
  },
};

/** Complete scores are submitted, and a submission can be withdrawn while the scores are sealed. */
export const Submits: Story = {
  args: { evaluators: buildEvaluators({ items: [buildEvaluator({ is_own: true, missing: {} })] }) },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Submit scores" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${OWN}/evaluators/evaluator-1/submit`, {}));
  },
};

export const WithdrawsASubmission: Story = {
  args: { evaluators: buildEvaluators({ items: [buildEvaluator({ is_own: true, submitted_at: "2027-01-14T09:00:00Z", submitted_by_name: "Alex Morgan" })] }) },
  beforeEach: () => mockComparisonReads({ ownScores: buildOwnScores({ is_editable: false }) }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Withdraw submission" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${OWN}/evaluators/evaluator-1/withdraw-submission`, {}));
    await expect(canvas.queryByRole("spinbutton")).not.toBeInTheDocument();
  },
};

/** Opening while an evaluator has not submitted names them and needs a reason. */
export const OpensWithAReason: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Open scores…" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Open the evaluators' scores?" }));
    await expect(dialog.getByText("Not submitted: Alex Morgan.")).toBeInTheDocument();
    await expect(dialog.getByRole("button", { name: "Open scores" })).toBeDisabled();
    await userEvent.type(dialog.getByRole("textbox", { name: "Reason" }), "On leave until the due date.");
    await userEvent.click(dialog.getByRole("button", { name: "Open scores" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${OWN}/scoring/open`, { row_version: 3, reason: "On leave until the due date." }));
  },
};

/** An evaluator is assigned other criteria, or withdrawn with a reason. */
export const AssignsAndWithdraws: Story = {
  args: { evaluators: buildEvaluators({ items: [buildEvaluator()] }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const choose = async (row: string) => {
      await userEvent.click(canvas.getByRole("button", { name: "Actions for Alex Morgan" }));
      await userEvent.click(await screen.findByRole("menuitem", { name: row }));
    };
    await choose("Change criteria…");
    const criteria = within(await screen.findByRole("dialog", { name: "Criteria of Alex Morgan" }));
    await userEvent.click(criteria.getByRole("button", { name: /^Criteria to score/ }));
    await userEvent.click(await screen.findByRole("checkbox", { name: "Total cost" }));
    await userEvent.keyboard("{Escape}");
    await userEvent.click(criteria.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${OWN}/evaluators/evaluator-1`, { criterion_ids: ["criterion-2"] }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await choose("Withdraw…");
    const withdraw = within(await screen.findByRole("dialog", { name: "Withdraw Alex Morgan?" }));
    await userEvent.type(withdraw.getByRole("textbox", { name: "Reason" }), "Works for a bidder.");
    await userEvent.click(withdraw.getByRole("button", { name: "Withdraw evaluator" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${OWN}/evaluators/evaluator-1/withdraw`, { reason: "Works for a bidder." }));
  },
};

/** A reader sees who evaluates and who has submitted, with no control. */
export const ReadOnly: Story = {
  args: {
    evaluators: buildEvaluators({
      may_moderate: false, may_edit: false, scoring_stage: "moderation", opened_at: "2027-01-16T09:00:00Z", opened_by_name: "Sam Lee", opened_reason: "Due date reached.",
      items: [buildEvaluator({ submitted_at: "2027-01-14T09:00:00Z" })],
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText(/by Sam Lee\. Reason: Due date reached\./)).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /Add evaluator|Open scores|Reopen|Actions/ })).not.toBeInTheDocument();
  },
};

/** Reopening seals the scores again and names who scores again. */
export const Reopens: Story = {
  args: { evaluators: buildEvaluators({ scoring_stage: "agreed", items: [buildEvaluator({ submitted_at: "2027-01-14T09:00:00Z" })] }) },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Reopen scoring…" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Reopen the scoring?" }));
    await userEvent.type(dialog.getByRole("textbox", { name: "Reason" }), "A revised offer arrived.");
    await userEvent.click(dialog.getByRole("button", { name: "Reopen" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${OWN}/scoring/reopen`, { row_version: 3, reason: "A revised offer arrived.", evaluator_ids: null }));
  },
};

export const AddsAnEvaluator: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Add evaluator…" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Add evaluator" }));
    await expect(dialog.getByRole("button", { name: "Add" })).toBeDisabled();
    await expect(dialog.queryByRole("checkbox", { name: "Add each member separately" })).not.toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress render={(long) => (
      <ComparisonEvaluatorsTab
        {...args} criteria={buildCriteria({ items: buildCriteria().items.map((c) => ({ ...c, label: stressText(long, c.label, "word") })) })}
        evaluators={buildEvaluators({ items: buildEvaluators().items.map((e) => ({
          ...e, is_own: false, all_criteria: false, evaluator: { ...e.evaluator, label: stressText(long, e.evaluator.label, "name") },
        })) })}
      />
    )} />
  ),
  play: async ({ canvasElement }) => expectStressStable(canvasElement),
};
