import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { TextStress } from "../testing/TextStress";
import { expectStressStable, STRESS_TEXT } from "../testing/stressFixtures";
import { withRouter } from "../testing/storybook-helpers";
import { UsageFiguresTable } from "./UsageFiguresTable";

const ROWS = [
  { key: "storage", measure: "File storage", value: "1.0 GB" },
  { key: "limit", measure: "Storage limit", value: "No limit" },
];

const meta: Meta<typeof UsageFiguresTable> = {
  title: "Components/UsageFiguresTable", component: UsageFiguresTable, decorators: [withRouter("/")], args: { rows: ROWS },
};
export default meta;
type Story = StoryObj<typeof UsageFiguresTable>;

/** One row to a figure, in the order given. */
export const Figures: Story = {
  play: async ({ canvasElement }) => {
    const table = within(within(canvasElement).getByRole("table", { name: "Usage" }));
    await expect(table.getAllByRole("row").slice(1).map((row) => row.textContent)).toEqual(["File storage1.0 GB", "Storage limitNo limit"]);
  },
};

export const LongText: Story = {
  render: () => <TextStress width={375} render={(long) => <UsageFiguresTable rows={long ? ROWS.map((r) => ({ ...r, value: STRESS_TEXT.name })) : ROWS} />} />,
  play: async ({ canvasElement }) => expectStressStable(canvasElement),
};
