import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api, ApiError } from "../../../api/client";
import { buildUser, withAuth, withRouter, withToast } from "../../../testing/storybook-helpers";
import { removeEditorDraft, writeEditorDraft } from "../../../utils/editorDrafts";
import { ComparisonMatrixTab } from "./ComparisonMatrixTab";
import {
  buildComparison, buildCriteria, buildCriterion, buildScores, COMPARISON_ID, EVERY_TYPE, EVERY_TYPE_OPTIONS, EVERY_TYPE_SCORES, mockComparisonReads, PROJECT_ID,
  TWO_SCALES, TWO_SCALES_SCORES,
} from "./fixtures";
import type { Comparison, Criteria } from "./types";
import { useMatrixContent } from "./useMatrixContent";
import { useShownNames } from "./useShownNames";

const OWN = `/api/v1/projects/${PROJECT_ID}/modules/decisions/comparisons/${COMPARISON_ID}`;
const DRAFT = `comparison-scores-${COMPARISON_ID}`;

/** The tab with the scores its page would read for it. */
function Tab({ comparison = buildComparison(), criteria = buildCriteria(), editable = true, onChanged = () => undefined }: {
  comparison?: Comparison; criteria?: Criteria; editable?: boolean; onChanged?: () => void;
}) {
  const content = useMatrixContent(PROJECT_ID, COMPARISON_ID, comparison.row_version, useShownNames());
  return (
    <ComparisonMatrixTab projectId={PROJECT_ID} comparison={comparison} criteria={criteria} content={content} editable={editable} onChanged={onChanged} />
  );
}

const meta: Meta<typeof Tab> = {
  title: "Modules/Decisions/Comparisons/ComparisonMatrixTab",
  component: Tab,
  args: { onChanged: fn() },
  decorators: [withAuth(buildUser({ id: "user-1" })), withRouter("/"), withToast()],
  beforeEach: () => {
    removeEditorDraft("user-1", DRAFT);
    mockComparisonReads();
    spyOn(api, "put").mockResolvedValue({ row_version: 4, notices: [] });
    spyOn(api, "post").mockResolvedValue({ row_version: 4, notices: [], option_id: "option-9" });
    return () => removeEditorDraft("user-1", DRAFT);
  },
};
export default meta;

type Story = StoryObj<typeof Tab>;

const scoreOf = (canvas: ReturnType<typeof within>, option: string, criterion: string) => (
  canvas.findByRole("spinbutton", { name: `Score of ${option} under ${criterion}` })
);

/** A changed score moves the ranks at once; nothing is stored until Save, which sends only what changed. */
export const ATrialThenSave: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const score = await scoreOf(canvas, "Managed queue", "Fit with the need");
    await expect(canvas.getByText("Rank 1 · 4.75 / 5 (95%)")).toBeInTheDocument();
    await userEvent.clear(score);
    await userEvent.type(score, "1");
    await expect(canvas.getByText("Rank 2 (was 1) · 1.75 / 5 (35%)")).toBeInTheDocument();
    await expect(canvas.getByText("Trial result (not saved)")).toBeInTheDocument();
    await expect(api.put).not.toHaveBeenCalled();
    await userEvent.click(canvas.getByRole("button", { name: "Save 1 change" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${OWN}/scores`, { scores: [{ option_id: "option-1", criterion_id: "criterion-1", score: "1" }] }));
    await waitFor(() => expect(args.onChanged).toHaveBeenCalled());
    await expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled();
  },
};

/** Discarding returns to the stored scores; a score outside the scale cannot be saved. */
export const DiscardsAndRefusesAnImpossibleScore: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const score = await scoreOf(canvas, "Self-hosted broker", "Total cost");
    await userEvent.clear(score);
    await userEvent.type(score, "7");
    await expect(canvas.getByText("Between 1 and 5")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Save 1 change" })).toBeDisabled();
    await userEvent.click(canvas.getByRole("button", { name: "Discard changes" }));
    await expect(score).toHaveValue(5);
    await expect(canvas.queryByText("Between 1 and 5")).not.toBeInTheDocument();
  },
};

/** Unsaved scores are put back when the tab is opened again. */
export const PutsUnsavedScoresBack: Story = {
  beforeEach: () => writeEditorDraft("user-1", DRAFT, {
    baseVersion: 0, value: { "option-3:criterion-2": { value: "4", base: "" }, "option-1:criterion-1": { value: "2", base: "3" } },
  }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await scoreOf(canvas, "Shared database table", "Total cost")).toHaveValue(4);
    await expect(await scoreOf(canvas, "Managed queue", "Fit with the need")).toHaveValue(5);
    await expect(await screen.findByText(/1 value not saved earlier was not restored/)).toBeInTheDocument();
  },
};

/** A score somebody else changed meanwhile is not overwritten. */
export const KeepsWhatSomebodyElseChanged: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(await scoreOf(canvas, "Shared database table", "Total cost"), "4");
    mockComparisonReads({ scores: buildScores({ values: [[5, 4], [3, 5], [2, 1]] }) });
    await userEvent.click(canvas.getByRole("button", { name: "Save 1 change" }));
    await expect(await screen.findByText(/1 value changed by someone else since/)).toBeInTheDocument();
    await expect(api.put).not.toHaveBeenCalled();
  },
};

/** An option is added by typing its name and pressing Enter. */
export const AddsAnOption: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const name = await canvas.findByRole("textbox", { name: "Name of the new option" });
    await expect(canvas.getByRole("button", { name: "Add option" })).toBeDisabled();
    await userEvent.type(name, "Tender of Example Ltd{Enter}");
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${OWN}/options`, expect.objectContaining({ label: "Tender of Example Ltd", record: null })));
    await waitFor(() => expect(name).toHaveValue(""));
  },
};

/** Several records become options at once, each already present one left out. */
export const AddsOptionsFromRecords: Story = {
  beforeEach: () => {
    spyOn(api, "post").mockResolvedValue({ row_version: 4, notices: [], option_ids: ["a", "b"], already_present: 1 });
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Add from records…" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Add options from records" }));
    await dialog.findByRole("table");
    await userEvent.click(dialog.getAllByRole("checkbox")[1]);
    await userEvent.click(dialog.getByRole("button", { name: "Add 1 option" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${OWN}/options/from-records`, { records: [{ type: "pain_point", id: expect.any(String) }] }));
    await expect(await screen.findByText("2 options added. 1 already present.")).toBeInTheDocument();
  },
};

/** The dialog of a cell stores its value with the rationale. */
export const SavesARationale: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /^Details of Self-hosted broker under Fit with the need/ }));
    const dialog = within(await screen.findByRole("dialog", { name: "Self-hosted broker: Fit with the need" }));
    await expect(dialog.getByText("Proposed by AI")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${OWN}/scores`, {
      scores: [{ option_id: "option-2", criterion_id: "criterion-1", score: "3" }],
    }));
  },
};

/** A rationale added to a cell is sent without the score, so it never stores an older one. */
export const ARationaleLeavesTheScore: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /^Details of Self-hosted broker under Total cost/ }));
    const dialog = within(await screen.findByRole("dialog", { name: "Self-hosted broker: Total cost" }));
    await expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.type(dialog.getByRole("textbox", { name: "Rationale" }), "No licence.");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${OWN}/scores`, {
      scores: [{ option_id: "option-2", criterion_id: "criterion-2", rationale: "No licence." }],
    }));
  },
};

/** A change that would delete scores asks first, in the server's words. */
export const AsksBeforeScoresAreDeleted: Story = {
  beforeEach: () => {
    spyOn(api, "put").mockImplementation(async (_path: string, body: unknown) => {
      if ((body as { discard_scores?: boolean }).discard_scores) return { row_version: 4, notices: [] };
      throw new ApiError(409, "This criterion has scores.", { message: "This criterion has scores.", confirm_with: "discard_scores" });
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Total cost" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Edit Total cost" }));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Type" }), "pass_fail");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    const question = within(await screen.findByRole("dialog", { name: "Delete the values of this criterion?" }));
    await expect(question.getByText("This criterion has scores.")).toBeInTheDocument();
    await userEvent.click(question.getByRole("button", { name: "Delete values and save" }));
    await waitFor(() => expect(api.put).toHaveBeenLastCalledWith(`${OWN}/criteria/criterion-2`, expect.objectContaining({ criterion_type: "pass_fail", discard_scores: true })));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  },
};

/** Each type has its own cell: a number is typed in the matrix, a text is read there, and a score below the minimum rules an option out. */
export const EveryType: Story = {
  args: { criteria: EVERY_TYPE },
  beforeEach: () => mockComparisonReads({ criteria: EVERY_TYPE, scores: EVERY_TYPE_SCORES, options: EVERY_TYPE_OPTIONS }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const score = await scoreOf(canvas, "Self-hosted broker", "Fit with the need");
    await expect(canvas.getByText("Ruled out")).toBeInTheDocument();
    await expect(canvas.getByText("At least 3 · 100% of the weight")).toBeInTheDocument();
    await expect(await canvas.findByText("256 KB in one message.")).toBeInTheDocument();
    await expect(canvas.getByRole("spinbutton", { name: "Number of Managed queue under Price" })).toHaveValue(12500.5);
    await userEvent.clear(score);
    await userEvent.type(score, "3");
    await expect(canvas.getByText(/^Rank 2 .* 3 \/ 5 \(60%\)$/)).toBeInTheDocument();
    await userEvent.type(canvas.getByRole("spinbutton", { name: "Number of Self-hosted broker under Price" }), "-20.5");
    await userEvent.click(canvas.getByRole("button", { name: "Save 2 changes" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${OWN}/scores`, { scores: [
      { option_id: "option-2", criterion_id: "criterion-1", score: "3" }, { option_id: "option-2", criterion_id: "criterion-number", number_value: "-20.5" },
    ] }));
  },
};

/** Each criterion keeps to its own scale, and what every number scores follows the numbers as they are typed, a ruled-out option's included. */
export const TwoScalesAndANumberThatCounts: Story = {
  args: { criteria: TWO_SCALES },
  beforeEach: () => mockComparisonReads({ criteria: TWO_SCALES, scores: TWO_SCALES_SCORES }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const fit = await scoreOf(canvas, "Managed queue", "Fit with the need");
    // 7.75 of 1 to 10 counts as 4, and the middle price scores 3.
    for (const line of ["Rank 1 · 3.5 / 5 (70%)", "50% of the weight · 1 to 10"]) {
      const shown = canvas.getByText(line);
      // The percentage and the scale stand at the end, where a cut would remove them.
      await expect(shown.scrollHeight - shown.clientHeight).toBeLessThanOrEqual(1);
      await expect(shown.scrollWidth - shown.clientWidth).toBeLessThanOrEqual(1);
    }
    const scored = () => canvas.getAllByText(/^Scores/).map((note) => note.textContent);
    await expect(scored()).toEqual(["Scores 3", "Scores 1", "Scores 5"]);
    await expect(canvas.getByRole("columnheader", { name: /Shared database table/ })).toHaveTextContent("Ruled out");
    const price = canvas.getByRole("spinbutton", { name: "Number of Shared database table under Price" });
    await userEvent.clear(price);
    await expect(scored()).toEqual(["Scores 5", "Scores 1"]);
    await userEvent.clear(fit);
    await userEvent.type(fit, "11");
    await expect(canvas.getByText("Between 1 and 10")).toBeInTheDocument();
  },
};

/** Scores already given are kept or converted as the person says; no answer is chosen in advance. */
export const AsksWhetherScoresAreConverted: Story = {
  beforeEach: () => {
    spyOn(api, "put").mockImplementation(async (_path: string, body: unknown) => {
      if ((body as { existing_scores?: string }).existing_scores) return { row_version: 4, notices: [] };
      throw new ApiError(409, "Scores were given on the present scale.", { message: "Scores were given on the present scale.", confirm_with: "existing_scores" });
    });
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Total cost" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Edit Total cost" }));
    await userEvent.click(dialog.getByRole("checkbox", { name: "Has a scale of its own" }));
    const highest = dialog.getByRole("spinbutton", { name: "Highest score of the criterion" });
    await userEvent.clear(highest);
    await expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.type(highest, "10");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    const question = within(await screen.findByRole("dialog", { name: "Keep or convert the scores?" }));
    await expect(question.getByText("Scores were given on the present scale.")).toBeInTheDocument();
    await expect(question.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.click(question.getByRole("radio", { name: "Convert the scores" }));
    await userEvent.click(question.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenLastCalledWith(
      `${OWN}/criteria/criterion-2`, expect.objectContaining({ scale_min: 1, scale_max: 10, existing_scores: "convert" }),
    ));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  },
};

/** While the evaluators' scores are sealed, a text or number entered once is still read and written. */
export const FactsWhileScoresAreSealed: Story = {
  args: { comparison: buildComparison({ scoring_mode: "independent" }), criteria: EVERY_TYPE },
  beforeEach: () => mockComparisonReads({
    criteria: EVERY_TYPE, options: EVERY_TYPE_OPTIONS,
    scores: { ...EVERY_TYPE_SCORES, scores_withheld: true, values: [[null, null, "given", 12500.5], [null, null, null, null]] },
  }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(await canvas.findByRole("spinbutton", { name: "Number of Self-hosted broker under Price" }), "900");
    await expect(canvas.queryByText("Trial result (not saved)")).not.toBeInTheDocument();
    await expect(canvas.queryByRole("spinbutton", { name: /^Score of/ })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /under Fit with the need/ })).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Details of Self-hosted broker under Known limits" })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Save 1 change" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${OWN}/scores`, {
      scores: [{ option_id: "option-2", criterion_id: "criterion-number", number_value: "900" }],
    }));
  },
};

/** A criterion scored in pairs opens its comparison of the options, and its scores are read. */
export const ACriterionScoredInPairs: Story = {
  args: { criteria: buildCriteria({ items: [buildCriterion({ score_method: "pairwise" }), buildCriterion({ id: "criterion-2", label: "Total cost", share: 25 })] }) },
  beforeEach: () => mockComparisonReads({ judgements: [] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await scoreOf(canvas, "Managed queue", "Total cost");
    await expect(canvas.queryByRole("spinbutton", { name: /under Fit with the need/ })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: /^Details of Managed queue under Fit with the need/ }));
    await expect(await screen.findByRole("dialog", { name: "Compare options: Fit with the need" })).toBeInTheDocument();
  },
};

/** With independent evaluators the matrix is read, and a reader has no control that changes it. */
export const SealedForIndependentEvaluators: Story = {
  args: { comparison: buildComparison({ scoring_mode: "independent" }), editable: false },
  beforeEach: () => mockComparisonReads({ scores: buildScores({ scores_withheld: true, values: [[null, null], [null, null], [null, null]] }) }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText(/The evaluators' scores are sealed/)).toBeInTheDocument();
    await expect(canvas.queryByRole("spinbutton")).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Add option" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
  },
};

/** An enforced criterion carries its mark, and its menu says why it cannot be deleted. */
export const AnEnforcedCriterionStays: Story = {
  args: { criteria: buildCriteria({ items: [buildCriterion({ enforced_by_type: "Tender evaluation" }), buildCriterion({ id: "criterion-2", label: "Total cost" })] }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("button", { name: "Enforced by Tender evaluation" })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Actions for Fit with the need" }));
    await expect(await screen.findByRole("menuitem", { name: /^Delete….*Enforced by Tender evaluation$/ })).toBeDisabled();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(canvas.getByRole("button", { name: "Actions for Total cost" }));
    await expect(await screen.findByRole("menuitem", { name: "Delete…" })).toBeEnabled();
  },
};
