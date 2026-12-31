import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, within } from "storybook/test";

import { fieldWidthViolations } from "../testing/fieldWidths";
import { expectStressStable, STRESS_TEXT, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import type { PairwiseJudgement } from "../utils/pairwise";
import { PairwiseJudgements } from "./PairwiseJudgements";
import type { PairwiseItem } from "./PairwiseQuestion";

const COST = { key: "cost", label: "Cost" };
const SAFETY = { key: "safety", label: "Safety" };
const SUPPORT = { key: "support", label: "Support" };
const THREE = [COST, SAFETY, SUPPORT];
const judged = (preferred: string, other: string, strength: number): PairwiseJudgement => ({ preferred, other, strength });

/** Holds the answers, as the screen around the component does. */
function Held({ items, judgements, onChange }: { items: PairwiseItem[]; judgements: PairwiseJudgement[]; onChange: (j: PairwiseJudgement[]) => void }) {
  const [held, setHeld] = useState(judgements);
  return <PairwiseJudgements items={items} judgements={held} onChange={(next) => { setHeld(next); onChange(next); }} />;
}

const meta: Meta<typeof PairwiseJudgements> = {
  title: "Components/PairwiseJudgements",
  component: PairwiseJudgements,
  args: { items: THREE, judgements: [], onChange: fn() },
  render: ({ items, judgements, onChange }) => <Held items={items} judgements={judgements} onChange={onChange} />,
};
export default meta;

type Story = StoryObj<typeof PairwiseJudgements>;

/** The rows of a table as the texts of their cells. */
const rowsOf = (canvasElement: HTMLElement, name: string) => within(within(canvasElement).getByRole("table", { name }))
  .getAllByRole("row").slice(1).map((row) => within(row).getAllByRole("cell").map((cell) => cell.textContent));

/** Each answer brings the next question; percentages appear once every item is connected. */
export const AnswersBuildTheResult: Story = {
  play: async ({ canvasElement, args }) => {
    const c = within(canvasElement);
    await expect(c.getByRole("status")).toHaveTextContent("0 of 3 pairs compared.");
    const record = () => c.getByRole("button", { name: "Record answer" });
    await expect(record()).toBeDisabled();
    await userEvent.click(c.getByRole("radio", { name: "Safety" }));
    await expect(record()).toBeDisabled();
    await userEvent.selectOptions(c.getByLabelText("How much more"), "Moderately more (3)");
    await expect(fieldWidthViolations(canvasElement)).toEqual([]);
    await userEvent.click(record());
    await expect(args.onChange).toHaveBeenLastCalledWith([judged("safety", "cost", 3)]);

    await expect(c.getByText("No percentages yet")).toBeInTheDocument();
    await expect(c.getByText(/Not yet connected to the others: Support\./)).toBeInTheDocument();
    await expect(c.queryByRole("table", { name: "Result" })).not.toBeInTheDocument();
    // The new question starts empty, so the last answer does not suggest this one.
    for (const radio of c.getAllByRole("radio")) await expect(radio).not.toBeChecked();

    await userEvent.click(c.getByRole("radio", { name: "Both equally" }));
    await expect(c.queryByLabelText("How much more")).not.toBeInTheDocument();
    await userEvent.click(record());
    await expect(c.getByRole("status")).toHaveTextContent("Estimated from 2 of 3 pairs.");
    await expect(rowsOf(canvasElement, "Result").map((cells) => cells[1])).toHaveLength(3);
  },
};

/** The whole comparison can be done from the keyboard: the focus follows the questions and ends on the status. */
export const KeyboardOnly: Story = {
  args: { items: [COST, SAFETY] , judgements: [] },
  play: async ({ canvasElement, args }) => {
    const c = within(canvasElement);
    c.getByRole("radio", { name: "Cost" }).focus();
    await userEvent.keyboard(" ");
    await userEvent.keyboard("{ArrowDown}");
    await expect(c.getByRole("radio", { name: "Safety" })).toBeChecked();
    await userEvent.tab();
    // The caption's help button stands before the select.
    if (document.activeElement?.tagName !== "SELECT") await userEvent.tab();
    await expect(c.getByLabelText("How much more")).toHaveFocus();
    await userEvent.selectOptions(c.getByLabelText("How much more"), "4");
    await userEvent.tab();
    await expect(c.getByRole("button", { name: "Record answer" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    await expect(args.onChange).toHaveBeenCalledWith([judged("safety", "cost", 4)]);
    await expect(c.getByRole("status")).toHaveFocus();
    await expect(c.getByRole("status")).toHaveTextContent("1 of 1 pairs compared. Every pair is compared.");
    await expect(rowsOf(canvasElement, "Result")).toEqual([["Safety", "80%", "Settled"], ["Cost", "20%", "Settled"]]);
  },
};

/** After an answer the focus is on the next question, not lost with the button that recorded it. */
export const FocusMovesToTheNextQuestion: Story = {
  play: async ({ canvasElement }) => {
    const c = within(canvasElement);
    await userEvent.click(c.getByRole("radio", { name: "Both equally" }));
    await userEvent.click(c.getByRole("button", { name: "Record answer" }));
    await expect(c.getAllByRole("radio")).toContain(document.activeElement);
  },
};

/** Answers that go round in a circle are named and can still be kept; the result says how consistent they are. */
export const ContradictoryAnswers: Story = {
  args: { judgements: [judged("cost", "safety", 3), judged("safety", "support", 3), judged("support", "cost", 3)] },
  play: async ({ canvasElement }) => {
    const c = within(canvasElement);
    await expect(c.getByText("Some answers disagree with the rest")).toBeInTheDocument();
    await expect(c.getByText("Cost over Safety: answered 3, all answers together give equal.")).toBeInTheDocument();
    await expect(c.getByText("Consistency ratio 1.15 (usual limit 0.10).")).toBeInTheDocument();
    await expect(rowsOf(canvasElement, "Result").map((cells) => cells[1])).toEqual(["33.4%", "33.3%", "33.3%"]);
  },
};

/** An answer is changed in place through its Edit button, and removed. */
export const EditAndRemoveAnAnswer: Story = {
  args: { judgements: [judged("cost", "safety", 3), judged("safety", "support", 3), judged("cost", "support", 5)] },
  play: async ({ canvasElement, args }) => {
    const c = within(canvasElement);
    await expect(rowsOf(canvasElement, "Result").map((cells) => cells[1])).toEqual(["63.7%", "25.8%", "10.5%"]);
    await expect(c.queryByRole("radio")).not.toBeInTheDocument();
    await userEvent.click(c.getByRole("button", { name: "Edit answer for Cost and Safety" }));
    await expect(c.getByRole("radio", { name: "Cost" })).toBeChecked();
    await expect(c.getByLabelText("How much more")).toHaveValue("3");
    await userEvent.click(c.getByRole("radio", { name: "Safety" }));
    await userEvent.click(c.getByRole("button", { name: "Record answer" }));
    await expect(args.onChange).toHaveBeenLastCalledWith([judged("safety", "cost", 3), judged("safety", "support", 3), judged("cost", "support", 5)]);
    await userEvent.click(c.getByRole("button", { name: "Remove answer for Cost and Support" }));
    await expect(args.onChange).toHaveBeenLastCalledWith([judged("safety", "cost", 3), judged("safety", "support", 3)]);
    await expect(c.getByRole("status")).toHaveTextContent("Estimated from 2 of 3 pairs.");
  },
};

/** A person may judge a pair other than the suggested one, and return to the suggestion. */
export const ChooseAnotherPair: Story = {
  play: async ({ canvasElement, args }) => {
    const c = within(canvasElement);
    await userEvent.click(c.getByRole("button", { name: "Choose another pair" }));
    await userEvent.selectOptions(c.getByLabelText("First criterion"), "Support");
    await userEvent.click(c.getByRole("radio", { name: "Support" }));
    await userEvent.selectOptions(c.getByLabelText("How much more"), "9");
    await userEvent.click(c.getByRole("button", { name: "Record answer" }));
    await expect(args.onChange).toHaveBeenCalledWith([judged("support", "safety", 9)]);
    await userEvent.click(c.getByRole("button", { name: "Choose another pair" }));
    await userEvent.click(c.getByRole("button", { name: "Use the suggested pair" }));
    await expect(c.queryByLabelText("First criterion")).not.toBeInTheDocument();
  },
};

/** Neighbours that one more answer could exchange say so, and are asked about next. */
export const CloseNeighbours: Story = {
  args: { judgements: [judged("cost", "safety", 3), judged("cost", "support", 4)] },
  play: async ({ canvasElement }) => {
    const c = within(canvasElement);
    await expect(rowsOf(canvasElement, "Result").map((cells) => cells[2])).toEqual(["Settled", "Could change", "Could change"]);
    await expect(c.getByRole("status")).toHaveTextContent("The order of some criteria could still change.");
    await expect(c.getAllByRole("radio").slice(0, 2).map((radio) => radio.closest("label")?.textContent)).toEqual(["Safety", "Support"]);
  },
};

const MANY = Array.from({ length: 8 }, (_, i) => ({ key: `k${i}`, label: `Criterion ${i + 1}` }));

/** More than ten answers have a search. */
export const ManyAnswersCanBeSearched: Story = {
  args: { items: MANY, judgements: MANY.flatMap((a, i) => MANY.slice(i + 1).map((b) => judged(a.key, b.key, 2))).slice(0, 15) },
  play: async ({ canvasElement }) => {
    const c = within(canvasElement);
    await expect(rowsOf(canvasElement, "Answers")).toHaveLength(15);
    await userEvent.type(c.getByPlaceholderText("Search the answers by criterion"), "Criterion 8");
    await expect(rowsOf(canvasElement, "Answers")).toHaveLength(2);
  },
};

/** Long names wrap inside their cells; the buttons and columns keep their places. */
export const LongText: Story = {
  render: () => (
    <TextStress
      render={(long) => (
        <PairwiseJudgements
          items={[
            { key: "cost", label: stressText(long, "Cost") }, { key: "safety", label: stressText(long, "Safety", "word") },
            { key: "support", label: long ? `${STRESS_TEXT.name} again` : "Support" },
          ]}
          judgements={[judged("cost", "safety", 3), judged("safety", "support", 5), judged("support", "cost", 2)]} onChange={fn()}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => { await expectStressStable(canvasElement); },
};
