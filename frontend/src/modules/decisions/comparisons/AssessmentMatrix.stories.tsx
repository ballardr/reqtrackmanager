import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";
import { page } from "vitest/browser";

import { expectStressStable, stressText } from "../../../testing/stressFixtures";
import { TextStress } from "../../../testing/TextStress";
import { AssessmentMatrix, type MatrixCellView } from "./AssessmentMatrix";

const CRITERIA = [
  { id: "c1", name: "Fit with the need", line: "75% of the weight", actions: [{ label: "Edit…", onSelect: () => undefined }] },
  { id: "c2", name: "Meets the security policy", line: "Mandatory" },
];
const OPTIONS = [
  { id: "o1", name: "Managed queue", line: "Rank 1 · 4.75 / 5 (95%)", isRecommended: true },
  { id: "o2", name: "Self-hosted broker", line: "", isRuledOut: true },
];
const scale = { min: 1, max: 5 };
const CELLS: Record<string, MatrixCellView> = {
  "o1:c1": { value: "5", control: "score", scale, hasDetails: true }, "o1:c2": { value: "pass", control: "result", scale },
  "o2:c1": { value: "9", control: "score", scale, isChanged: true, problem: "Between 1 and 5" }, "o2:c2": { value: "fail", control: "result", scale, note: "Proposed by AI" },
};
const cell = (option: string, criterion: string): MatrixCellView => CELLS[`${option}:${criterion}`] ?? { value: "", control: "score", scale };

const meta: Meta<typeof AssessmentMatrix> = {
  title: "Modules/Decisions/Comparisons/AssessmentMatrix",
  component: AssessmentMatrix,
  args: {
    label: "Evaluation matrix", criteria: CRITERIA, options: OPTIONS, turned: false, cell, onChange: fn(), onOpenCell: fn(),
    onOpenOption: fn(), onOpenCriterion: fn(), onVisibleOptions: fn(), reorder: { options: fn(), criteria: fn() },
  },
};
export default meta;

type Story = StoryObj<typeof AssessmentMatrix>;

/** Each cell is named by its option and criterion, says its state in words, and Enter moves down the column. */
export const ScoresInTheCells: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByRole("columnheader").slice(1).map((h) => h.textContent)).toEqual([
      expect.stringContaining("Managed queue"), expect.stringContaining("Self-hosted broker"),
    ]);
    const score = canvas.getByRole("spinbutton", { name: "Score of Managed queue under Fit with the need" });
    await userEvent.type(score, "4");
    await expect(args.onChange).toHaveBeenLastCalledWith("o1", "c1", "54");
    await userEvent.keyboard("{Enter}");
    await expect(canvas.getByRole("combobox", { name: "Result of Managed queue under Meets the security policy" })).toHaveFocus();
    await userEvent.keyboard("{Shift>}{Enter}{/Shift}");
    await expect(score).toHaveFocus();
    await expect(canvas.getByText("Between 1 and 5")).toBeInTheDocument();
    await expect(canvas.getByText("Proposed by AI")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Details of Managed queue under Fit with the need" }));
    await expect(args.onOpenCell).toHaveBeenCalledWith("o1", "c1");
  },
};

/** An empty cell shows the scale of its own criterion, and a ruled-out option is marked. */
export const AScaleForEachCriterion: Story = {
  args: { cell: (_option, criterion) => ({ value: "", control: "score", scale: criterion === "c1" ? { min: 1, max: 10 } : scale }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("spinbutton", { name: "Score of Managed queue under Fit with the need" })).toHaveAttribute("placeholder", "1–10");
    await expect(canvas.getByRole("spinbutton", { name: "Score of Managed queue under Meets the security policy" })).toHaveAttribute("placeholder", "1–5");
    await expect(canvas.getByRole("columnheader", { name: /Self-hosted broker/ })).toHaveTextContent("Ruled out");
  },
};

/** Options as rows, for a list longer than fits side by side. */
export const Turned: Story = {
  args: { turned: true },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getAllByRole("rowheader").map((h) => h.textContent)).toEqual([
      expect.stringContaining("Managed queue"), expect.stringContaining("Self-hosted broker"),
    ]);
  },
};

/** A reader sees values as text, with no field, grip or menu. */
export const ReadOnly: Story = {
  args: { onChange: undefined, reorder: undefined, criteria: CRITERIA.map((c) => ({ ...c, actions: undefined })) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("spinbutton")).not.toBeInTheDocument();
    await expect(canvas.queryByRole("combobox")).not.toBeInTheDocument();
    await expect(canvas.getByText("Pass")).toBeInTheDocument();
  },
};

/** Only the part in view is drawn of a matrix with 1,500 options and 100 criteria, and a scroll draws the next part. */
export const LargeMatrix: Story = {
  args: {
    turned: true, options: Array.from({ length: 1500 }, (_, i) => ({ id: `o${i}`, name: `Option ${i + 1}`, line: `Rank ${i + 1}` })),
    criteria: Array.from({ length: 100 }, (_, i) => ({ id: `c${i}`, name: `Criterion ${i + 1}`, line: "1%" })),
    cell: () => ({ value: "3", control: "score", scale }),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const table = canvas.getByRole("table", { name: "Evaluation matrix" });
    await expect(table).toHaveAttribute("aria-rowcount", "1501");
    await expect(canvas.getAllByRole("spinbutton").length).toBeLessThan(600);
    table.parentElement!.scrollTo({ top: 116 * 1000, left: 156 * 50 });
    await waitFor(() => expect(canvas.getByRole("spinbutton", { name: "Score of Option 1001 under Criterion 51" })).toBeInTheDocument());
    await expect(canvas.queryByRole("spinbutton", { name: "Score of Option 1 under Criterion 1" })).not.toBeInTheDocument();
    await expect(args.onVisibleOptions).toHaveBeenLastCalledWith(expect.any(Number), expect.any(Number));
  },
};

/** An option's own rating stands under its result as a column, and in the same line as a row. */
export const RatedOptions: Story = {
  args: { options: OPTIONS.map((o) => ({ ...o, name: `${o.name} with every part that the crew needs`, rating: "Rated High (12.0)" })) },
  render: (args) => <div className="stack"><AssessmentMatrix {...args} /><AssessmentMatrix {...args} label="Turned" turned /></div>,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(within(canvas.getByRole("columnheader", { name: /Managed queue/ })).getByText("Rated High (12.0)")).toBeInTheDocument();
    await expect(within(canvas.getByRole("rowheader", { name: /Managed queue/ })).getByText("Rank 1 · 4.75 / 5 (95%) · Rated High (12.0)")).toBeInTheDocument();
    for (const row of canvas.getAllByRole("rowheader", { name: /that the crew needs/ })) {
      await expect(row.getBoundingClientRect().height).toBeCloseTo(116, 0);
    }
  },
};

/** On a phone the matrix is still a table: an option's values stand under each other, in the column of its heading. */
export const Phone: Story = {
  play: async ({ canvasElement }) => {
    await page.viewport(390, 844);
    try {
      const canvas = within(canvasElement);
      const left = (element: HTMLElement) => element.closest("td, th")!.getBoundingClientRect().left;
      await waitFor(() => expect(canvas.getByRole("table")).toHaveClass("assessment-matrix--narrow"));
      const heading = canvas.getByRole("columnheader", { name: /Managed queue/ });
      const values = canvas.getAllByRole("spinbutton", { name: /Managed queue/ });
      for (const value of values) await expect(left(value)).toBeCloseTo(left(heading), 0);
      for (const row of canvas.getAllByRole("rowheader")) await expect(row.getBoundingClientRect().height).toBeCloseTo(144, 0);
    } finally {
      await page.viewport(1280, 720);
    }
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress render={(long) => (
      <AssessmentMatrix
        {...args} reorder={undefined} criteria={CRITERIA.map((c, i) => ({ ...c, name: stressText(long, c.name, i ? "word" : "name") }))}
        cell={(o, c) => (c === "c1" ? { value: stressText(long, "One message holds 256 KB.", o === "o1" ? "name" : "word"), control: "text", scale, hasDetails: true } : cell(o, c))}
        options={OPTIONS.map((o, i) => ({ ...o, name: stressText(long, o.name, i ? "name" : "word"), line: stressText(long, o.line) }))}
      />
    )} />
  ),
  play: async ({ canvasElement }) => expectStressStable(canvasElement),
};
