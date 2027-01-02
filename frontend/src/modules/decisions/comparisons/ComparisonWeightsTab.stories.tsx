import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../../api/client";
import { fieldWidthViolations } from "../../../testing/fieldWidths";
import { buildUser, withAuth, withRouter, withToast } from "../../../testing/storybook-helpers";
import { expectStressStable, stressText } from "../../../testing/stressFixtures";
import { TextStress } from "../../../testing/TextStress";
import { removeEditorDraft } from "../../../utils/editorDrafts";
import { ComparisonWeightsTab } from "./ComparisonWeightsTab";
import { usualSettings } from "./criterionSettings";
import { buildComparison, buildCriteria, buildCriterion, buildScores, COMPARISON_ID, mockComparisonReads, PROJECT_ID, TWO_SCALES, TWO_SCALES_SCORES } from "./fixtures";

const OWN = `/api/v1/projects/${PROJECT_ID}/modules/decisions/comparisons/${COMPARISON_ID}`;
const THREE = buildCriteria({
  weighting_method: "ranked",
  items: [
    buildCriterion({ importance_rank: 1, weight: "0.611111", share: 61.1111 }),
    buildCriterion({ id: "criterion-2", label: "Total cost", importance_rank: 2, weight: "0.277778", share: 27.7778 }),
    buildCriterion({ id: "criterion-3", label: "Support", importance_rank: 3, weight: "0.111111", share: 11.1111 }),
  ],
});

const meta: Meta<typeof ComparisonWeightsTab> = {
  title: "Modules/Decisions/Comparisons/ComparisonWeightsTab",
  component: ComparisonWeightsTab,
  args: { projectId: PROJECT_ID, comparison: buildComparison(), criteria: buildCriteria(), grid: buildScores(), editable: true, onChanged: fn() },
  decorators: [withAuth(buildUser({ id: "user-1" })), withRouter("/"), withToast()],
  beforeEach: () => {
    const clear = () => ["direct", "ranked"].forEach((method) => removeEditorDraft("user-1", `comparison-weights-${method}-${COMPARISON_ID}`));
    clear();
    mockComparisonReads();
    spyOn(api, "put").mockResolvedValue({ row_version: 4, notices: [] });
    return clear;
  },
};
export default meta;

type Story = StoryObj<typeof ComparisonWeightsTab>;

/** The trial result says what each rank was; discarding it changes nothing. */
export const ATrialDiscarded: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const weight = canvas.getByRole("spinbutton", { name: "Weight of Total cost" });
    await userEvent.clear(weight);
    await userEvent.type(weight, "27");
    await expect(canvas.getByRole("cell", { name: "90%" })).toBeInTheDocument();
    const trial = within(canvas.getByRole("region", { name: "Trial result (not saved)" }));
    await expect(trial.getAllByRole("row")[1]).toHaveTextContent("1 (was 2)Self-hosted broker4.8");
    await userEvent.click(canvas.getByRole("button", { name: "Discard changes" }));
    await expect(weight).toHaveValue(1);
    await expect(canvas.getByRole("region", { name: "Result" })).toBeInTheDocument();
    await expect(api.put).not.toHaveBeenCalled();
    await expect(fieldWidthViolations(canvasElement)).toEqual([]);
  },
};

/** The trial leaves a ruled-out option out and says that the others are scored against its price. */
export const ATrialWithARuledOutOption: Story = {
  args: { criteria: TWO_SCALES, grid: TWO_SCALES_SCORES },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const result = within(canvas.getByRole("region", { name: "Result" }));
    await expect(result.getAllByRole("row")).toHaveLength(3);
    await expect(result.getByText(/is that of "Shared database table"/)).toBeInTheDocument();
    await expect(result.getAllByRole("row")[1]).toHaveTextContent("Managed queue3.5 / 5 (70%)");
    await userEvent.click(result.getByRole("checkbox", { name: "Show ruled-out options (1)" }));
    await expect(result.getAllByRole("row")).toHaveLength(4);
  },
};

/** Only the changed weight is sent; weights that are all zero are refused before they are. */
export const SavesAWeight: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const [fit, cost] = [canvas.getByRole("spinbutton", { name: "Weight of Fit with the need" }), canvas.getByRole("spinbutton", { name: "Weight of Total cost" })];
    for (const field of [fit, cost]) { await userEvent.clear(field); await userEvent.type(field, "0"); }
    await expect(canvas.getByText("At least one weighted criterion needs a weight above zero.")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Save 2 changes" })).toBeDisabled();
    await userEvent.clear(fit);
    await userEvent.type(fit, "3");
    await userEvent.click(canvas.getByRole("button", { name: "Save 1 change" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${OWN}/weights`, { row_version: 3, weights: [{ criterion_id: "criterion-2", weight: "0" }] }));
    await waitFor(() => expect(args.onChanged).toHaveBeenCalled());
  },
};

/** A tie gives two criteria the same share, and the next one the place after both. */
export const AnOrderOfImportance: Story = {
  args: { comparison: buildComparison({ weighting_method: "ranked" }), criteria: THREE },
  beforeEach: () => mockComparisonReads({ criteria: THREE }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const shares = () => within(canvas.getByRole("table", { name: "Weights" })).getAllByRole("row").slice(1).map((row) => row.textContent?.match(/[\d.]+%/)?.[0]);
    await expect(shares()).toEqual(["61.1%", "27.8%", "11.1%"]);
    await userEvent.click(canvas.getByRole("checkbox", { name: "Total cost is as important as Fit with the need" }));
    await expect(shares()).toEqual(["44.4%", "44.4%", "11.1%"]);
    await userEvent.click(canvas.getByRole("button", { name: "Save 1 change" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${OWN}/weights`, { row_version: 3, weights: [{ criterion_id: "criterion-2", importance_rank: 1 }] }));
  },
};

/** Answers about the criteria are given in a dialog and sent with their reason. */
export const ComparedInPairs: Story = {
  args: { comparison: buildComparison({ weighting_method: "pairwise" }), criteria: buildCriteria({ weighting_method: "pairwise" }) },
  beforeEach: () => mockComparisonReads({ judgements: [] }),
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Compare in pairs…" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Compare the criteria in pairs" }));
    await userEvent.click(await dialog.findByRole("radio", { name: "Fit with the need" }));
    await userEvent.selectOptions(dialog.getByRole("combobox"), "3");
    await userEvent.click(dialog.getByRole("button", { name: "Record answer" }));
    await userEvent.type(dialog.getByRole("textbox", { name: "Reason for the changed answers" }), "Agreed in the workshop.");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${OWN}/weight-judgements`, {
      judgements: [{ preferred_id: "criterion-1", other_id: "criterion-2", strength: expect.any(Number), rationale: "Agreed in the workshop." }], remove: [],
    }));
  },
};

/** A reader sees the shares and reasons, and a criterion without a weight stands apart. */
export const ReadOnly: Story = {
  args: {
    editable: false,
    criteria: buildCriteria({ items: [...buildCriteria().items, buildCriterion({ id: "criterion-3", ...usualSettings("pass_fail"), label: "Meets the security policy", share: null })] }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("spinbutton")).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
    const others = within(canvas.getByRole("region", { name: "Criteria without a weight" }));
    await expect(others.getByRole("row", { name: /Meets the security policy/ })).toHaveTextContent("Pass or FailYes");
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress render={(long) => (
      <ComparisonWeightsTab
        {...args}
        criteria={buildCriteria({ items: buildCriteria().items.map((c, i) => ({
          ...c, label: stressText(long, c.label, i ? "word" : "name"), importance_rationale: stressText(long, "It decides."),
        })) })}
      />
    )} />
  ),
  play: async ({ canvasElement }) => expectStressStable(canvasElement),
};
