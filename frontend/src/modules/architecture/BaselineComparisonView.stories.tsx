import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { expectNoSearch } from "../../testing/listSearch";
import { withRouter } from "../../testing/storybook-helpers";
import { BaselineComparisonView } from "./BaselineComparisonView";
import type { BaselineComparison, BaselineRecordRef } from "./types";

const SEARCH = "Search differences by code or name";

/** Builds records numbered from 1, such as `ELM-001 Pump 1`. */
function records(prefix: string, name: string, count: number): BaselineRecordRef[] {
  return Array.from({ length: count }, (_, index) => ({
    code: `${prefix}-${String(index + 1).padStart(3, "0")}`, name: `${name} ${index + 1}`, status: "active",
  }));
}

/** Builds a comparison with the live model: elements added, one connection changed and the diagrams unchanged. */
function comparison(added: number): BaselineComparison {
  return {
    baseline_id: "baseline-1", baseline_label: "Preliminary design", against: "live", against_id: null, against_label: "Live model",
    types: [
      { item_type: "architecture_element", added: records("ELM", "Pump", added), removed: [], changed: [], unchanged: 4 },
      {
        item_type: "architecture_connection", added: [], removed: [], unchanged: 2,
        changed: [{ code: "CON-001", name: "Supply line", status: "active", fields: [{ field: "name", before: "Feed line", after: "Supply line", added: [], removed: [] }] }],
      },
      { item_type: "architecture_diagram", added: [], removed: [], changed: [], unchanged: 3 },
    ],
  };
}

/** What a baseline and the live model, or another baseline, differ in. */
const meta: Meta<typeof BaselineComparisonView> = {
  title: "Modules/Architecture/BaselineComparisonView",
  component: BaselineComparisonView,
  decorators: [withRouter("/")],
  args: { comparison: comparison(2) },
};
export default meta;

type Story = StoryObj<typeof BaselineComparisonView>;

/** A few differences are read at once, with no search, and a type with none says how many records are unchanged. */
export const FewDifferences: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText(/Pump 2/)).toBeInTheDocument();
    await expect(canvas.getByText("No differences (3 unchanged).")).toBeInTheDocument();
    await expectNoSearch(canvasElement, SEARCH);
  },
};

/** Many differences are searched by code or name; a type with no match is left out, and no match at all is stated. */
export const SearchNarrowsManyDifferences: Story = {
  args: { comparison: comparison(14) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const box = canvas.getByPlaceholderText(SEARCH);
    await userEvent.type(box, "supply");
    await waitFor(() => expect(canvas.queryByText(/Pump/)).not.toBeInTheDocument());
    await expect(canvas.getByRole("heading", { name: "Connections" })).toBeInTheDocument();
    await expect(canvas.queryByRole("heading", { name: "Diagrams" })).not.toBeInTheDocument();
    await userEvent.type(box, " missing");
    await expect(await canvas.findByText("No difference matches the search.")).toBeInTheDocument();
  },
};

export const DarkTheme: Story = { ...SearchNarrowsManyDifferences, globals: { theme: "dark" } };
