import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { expectNoSearch, expectSearchNarrows } from "../../testing/listSearch";
import { withRouter } from "../../testing/storybook-helpers";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { BaselineRecordsCard } from "./BaselineRecordsCard";
import type { BaselineRecord } from "./types";

const SEARCH = "Search by code or name";

/** Builds the elements of a baseline: `Pump 1` to `Pump n`. */
function elements(count: number): BaselineRecord[] {
  return Array.from({ length: count }, (_, index) => ({
    id: `element-${index + 1}`, item_type: "architecture_element", code: `ELM-${String(index + 1).padStart(3, "0")}`,
    name: `Pump ${index + 1}`, status: "active",
  }));
}

/** The records of one type in a baseline, each opening the record as it stood. */
const meta: Meta<typeof BaselineRecordsCard> = {
  title: "Modules/Architecture/BaselineRecordsCard",
  component: BaselineRecordsCard,
  decorators: [withRouter("/")],
  args: { itemType: "architecture_element", records: elements(3), onOpen: fn() },
};
export default meta;

type Story = StoryObj<typeof BaselineRecordsCard>;

/** A short card has no search, and a row opens its record. */
export const FewRecords: Story = {
  play: async ({ canvasElement, args }) => {
    await expectNoSearch(canvasElement, SEARCH);
    await userEvent.click(within(canvasElement).getByRole("button", { name: /ELM-002/ }));
    await expect(args.onOpen).toHaveBeenCalledWith(args.records[1]);
  },
};

/** A long card is searched by code or name. */
export const SearchNarrowsALongCard: Story = {
  args: { records: elements(14) },
  play: async ({ canvasElement }) => {
    await expectSearchNarrows(canvasElement, SEARCH, "Elements", "pump 14", ["Pump 14"]);
  },
};

export const Empty: Story = {
  args: { records: [] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("None in this baseline.")).toBeInTheDocument();
  },
};

export const DarkTheme: Story = { ...SearchNarrowsALongCard, globals: { theme: "dark" } };

/** Long names leave the table's shape unchanged. */
export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={900}
      render={(long) => <BaselineRecordsCard {...args} records={elements(3).map((record) => ({ ...record, name: stressText(long, record.name) }))} />}
    />
  ),
  play: async ({ canvasElement }) => expectStressStable(canvasElement),
};
