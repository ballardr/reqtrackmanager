import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { requiredCaptions } from "../testing/requiredMarkers";
import { buildCustomCriteriaScheme } from "../testing/storybook-helpers";
import { ScoringModelFormModal } from "./ScoringModelFormModal";

const scheme = buildCustomCriteriaScheme();

const meta: Meta<typeof ScoringModelFormModal> = {
  title: "Components/Scoring/ScoringModelFormModal",
  component: ScoringModelFormModal,
  args: { axes: scheme.axes, onCancel: fn(), onSave: fn() },
};
export default meta;

type Story = StoryObj<typeof ScoringModelFormModal>;

/** The form's own dialog, also while a confirmation is open over it. */
const dialog = () => within(within(document.body).getByRole("dialog", { name: /scoring model$/ }));

/** A product needs a name and at least one multiplied axis; an axis can be divided by, with an exponent. */
export const ProductNeedsAMultipliedAxis: Story = {
  play: async ({ args }) => {
    const d = dialog();
    await expect(requiredCaptions(document.body)).toEqual(["Name"]);
    const save = d.getByRole("button", { name: "Save" });
    await userEvent.type(d.getByLabelText("Name"), "Value for money");
    await expect(save).toBeDisabled();
    await expect(d.getByText("Multiply by at least one axis.")).toBeInTheDocument();
    await userEvent.selectOptions(d.getByLabelText("Impact role"), "multiply");
    await userEvent.selectOptions(d.getByLabelText("Strategic fit role"), "divide");
    await userEvent.clear(d.getByLabelText("Impact exponent"));
    await userEvent.type(d.getByLabelText("Impact exponent"), "2");
    await userEvent.click(save);
    await expect(args.onSave).toHaveBeenCalledWith({
      label: "Value for money", combination: "product",
      axes: [{ axis_key: "impact", role: "multiply", exponent: 2 }, { axis_key: "c_strategic_fit", role: "divide", exponent: 1 }],
    });
  },
};

/** A weighted sum saves only when the importances total 100 per cent. */
export const WeightedSumMustTotalOneHundred: Story = {
  play: async ({ args }) => {
    const d = dialog();
    await userEvent.type(d.getByLabelText("Name"), "Blend");
    await userEvent.selectOptions(d.getByLabelText("Combination"), "weighted_sum");
    await userEvent.selectOptions(d.getByLabelText("Impact role"), "sum");
    await userEvent.selectOptions(d.getByLabelText("Strategic fit role"), "sum");
    await userEvent.type(d.getByLabelText("Impact importance"), "70");
    await userEvent.type(d.getByLabelText("Strategic fit importance"), "20");
    const save = d.getByRole("button", { name: "Save" });
    await expect(save).toBeDisabled();
    await expect(d.getByText("Importance totals 90%; it must total 100%.")).toBeInTheDocument();
    await userEvent.clear(d.getByLabelText("Strategic fit importance"));
    await userEvent.type(d.getByLabelText("Strategic fit importance"), "30");
    await userEvent.click(d.getByRole("checkbox", { name: "Strategic fit lower is better" }));
    await userEvent.click(save);
    await expect(args.onSave).toHaveBeenCalledWith({
      label: "Blend", combination: "weighted_sum",
      axes: [
        { axis_key: "impact", role: "sum", importance: 70, lower_is_better: false },
        { axis_key: "c_strategic_fit", role: "sum", importance: 30, lower_is_better: true },
      ],
    });
  },
};

/** Editing starts from the model's own combination, roles and importances. */
export const EditStartsFromTheModel: Story = {
  args: { initial: scheme.models[1] },
  play: async () => {
    const d = dialog();
    await expect(d.getByRole("heading", { name: "Edit scoring model" })).toBeInTheDocument();
    await expect(d.getByLabelText("Name")).toHaveValue("Weighted value");
    await expect(d.getByLabelText("Combination")).toHaveValue("weighted_sum");
    await expect(d.getByLabelText("Impact importance")).toHaveValue(60);
    await expect(d.getByLabelText("Strategic fit importance")).toHaveValue(40);
    await expect(d.getByLabelText("Demand role")).toHaveValue("none");
    await expect(d.getByRole("button", { name: "Save" })).toBeEnabled();
  },
};

/** A weighted sum can divide the sum by an axis (as Weighted Shortest Job First divides by job size); the divisor carries no importance. */
export const WeightedSumCanDivideByAnAxis: Story = {
  play: async ({ args }) => {
    const d = dialog();
    await userEvent.type(d.getByLabelText("Name"), "Fit per size");
    await userEvent.selectOptions(d.getByLabelText("Combination"), "weighted_sum");
    await expect(d.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.selectOptions(d.getByLabelText("Impact role"), "sum");
    await userEvent.type(d.getByLabelText("Impact importance"), "100");
    await userEvent.selectOptions(d.getByLabelText("Strategic fit role"), "divide");
    await expect(d.queryByLabelText("Strategic fit importance")).not.toBeInTheDocument();
    await userEvent.click(d.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith({
      label: "Fit per size", combination: "weighted_sum",
      axes: [
        { axis_key: "impact", role: "sum", importance: 100, lower_is_better: false },
        { axis_key: "c_strategic_fit", role: "divide" },
      ],
    });
  },
};

/** A weighted sum with only a divisor has nothing to sum, so it cannot be saved. */
export const WeightedSumNeedsASummedAxis: Story = {
  play: async () => {
    const d = dialog();
    await userEvent.type(d.getByLabelText("Name"), "Only a divisor");
    await userEvent.selectOptions(d.getByLabelText("Combination"), "weighted_sum");
    await userEvent.selectOptions(d.getByLabelText("Impact role"), "divide");
    await expect(d.getByText("Add at least one axis.")).toBeInTheDocument();
    await expect(d.getByRole("button", { name: "Save" })).toBeDisabled();
  },
};

/** Starts a weighted sum of the two axes, weighted by pairwise comparison. */
async function startPairwise() {
  const d = dialog();
  await userEvent.type(d.getByLabelText("Name"), "Judged");
  await userEvent.selectOptions(d.getByLabelText("Combination"), "weighted_sum");
  await expect(d.queryByRole("radio", { name: "Pairwise comparison" })).not.toBeInTheDocument();
  for (const axis of ["Impact", "Demand", "Strategic fit"]) await userEvent.selectOptions(d.getByLabelText(`${axis} role`), "sum");
  await userEvent.click(d.getByRole("radio", { name: "Pairwise comparison" }));
  return d;
}

/** Records the answer to the question on screen. */
async function answer(preferred: string, strength: string) {
  const question = within(dialog().getByRole("radiogroup", { name: "Which matters more?" }));
  await userEvent.click(question.getByRole("radio", { name: preferred }));
  await userEvent.selectOptions(dialog().getByLabelText("How much more"), strength);
  await userEvent.click(dialog().getByRole("button", { name: "Record answer" }));
}

/** The importances can be calculated from pairwise answers, which are saved in place of percentages. */
export const PairwiseComparisonGivesTheImportance: Story = {
  play: async ({ args }) => {
    const d = await startPairwise();
    await expect(d.queryByLabelText("Impact importance")).not.toBeInTheDocument();
    await expect(d.getByText("Pairwise comparison: compare more pairs. Not yet connected: Demand, Strategic fit.")).toBeInTheDocument();
    await expect(d.getByRole("button", { name: "Save" })).toBeDisabled();
    await answer("Impact", "3");
    await answer("Strategic fit", "2");
    await userEvent.click(d.getByRole("checkbox", { name: "Demand lower is better" }));
    await userEvent.click(d.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith({
      label: "Judged", combination: "weighted_sum",
      axes: [
        { axis_key: "impact", role: "sum", lower_is_better: false }, { axis_key: "demand", role: "sum", lower_is_better: true },
        { axis_key: "c_strategic_fit", role: "sum", lower_is_better: false },
      ],
      pairwise_judgements: [
        { preferred: "impact", other: "demand", strength: 3 }, { preferred: "c_strategic_fit", other: "impact", strength: 2 },
      ],
    });
  },
};

const judgedModel = {
  ...scheme.models[1], importance: { impact: 75, c_strategic_fit: 25 },
  pairwise_judgements: [{ preferred: "impact", other: "c_strategic_fit", strength: 3 }],
};

/** Returning to typed percentages asks first, then starts from the calculated ones; Cancel keeps the answers. */
export const EnteringPercentagesDirectlyDiscardsTheAnswers: Story = {
  args: { initial: judgedModel },
  play: async ({ args }) => {
    const d = dialog();
    await expect(d.getByRole("table", { name: "Result" })).toHaveTextContent("75%");
    const confirm = () => within(within(document.body).getByRole("dialog", { name: "Discard the answers?" }));
    await userEvent.click(d.getByRole("radio", { name: "Entered directly" }));
    await userEvent.click(confirm().getByRole("button", { name: "Cancel" }));
    await expect(d.getByRole("radio", { name: "Pairwise comparison" })).toBeChecked();
    await userEvent.click(d.getByRole("radio", { name: "Entered directly" }));
    await userEvent.click(confirm().getByRole("button", { name: "Discard answers" }));
    await expect(d.getByLabelText("Impact importance")).toHaveValue(75);
    await expect(d.getByLabelText("Strategic fit importance")).toHaveValue(25);
    await userEvent.click(d.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith({
      label: "Weighted value", combination: "weighted_sum",
      axes: [
        { axis_key: "impact", role: "sum", importance: 75, lower_is_better: false },
        { axis_key: "c_strategic_fit", role: "sum", importance: 25, lower_is_better: false },
      ],
    });
  },
};

/** A product takes no importance, so changing the combination asks before the answers are discarded. */
export const ChangingToAProductDiscardsTheAnswers: Story = {
  args: { initial: judgedModel },
  play: async () => {
    const d = dialog();
    await userEvent.selectOptions(d.getByLabelText("Combination"), "product");
    await userEvent.click(within(document.body).getByRole("button", { name: "Discard answers" }));
    await expect(d.getByLabelText("Combination")).toHaveValue("product");
    await expect(d.getByLabelText("Impact role")).toHaveValue("multiply");
    await expect(d.queryByRole("heading", { name: "Pairwise comparison" })).not.toBeInTheDocument();
  },
};

/** Leaving an axis out removes it from the comparison; adding it again brings its answers back. */
export const LeavingAnAxisOutKeepsItsAnswersUntilSaved: Story = {
  args: { initial: judgedModel },
  play: async () => {
    const d = dialog();
    await userEvent.selectOptions(d.getByLabelText("Demand role"), "sum");
    await expect(d.getByText("Pairwise comparison: compare more pairs. Not yet connected: Demand.")).toBeInTheDocument();
    await answer("Impact", "3");
    await userEvent.selectOptions(d.getByLabelText("Demand role"), "none");
    await expect(d.getByRole("table", { name: "Result" })).not.toHaveTextContent("Demand");
    await userEvent.selectOptions(d.getByLabelText("Demand role"), "sum");
    await expect(d.getByRole("table", { name: "Result" })).toHaveTextContent("Demand");
    await expect(d.getByRole("button", { name: "Save" })).toBeEnabled();
  },
};

/** Unsaved answers are changes: closing asks before they are lost. */
export const ClosingWithUnsavedAnswersAsks: Story = {
  args: { initial: judgedModel },
  play: async ({ args }) => {
    await userEvent.click(dialog().getByRole("button", { name: "Remove answer for Impact and Strategic fit" }));
    await userEvent.keyboard("{Escape}");
    await expect(await within(document.body).findByRole("button", { name: "Discard changes" })).toBeInTheDocument();
    await expect(args.onCancel).not.toHaveBeenCalled();
  },
};
