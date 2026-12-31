/**
 * Stories for `utils/endedFilter`: the rule itself, and a check over the source of every list page that a page holding a
 * Status filter asks the server for ended records through it (or sends the status, which the server applies the rule to).
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { showsEnded } from "./endedFilter";

const SOURCES = import.meta.glob<string>("../modules/**/*.tsx", { query: "?raw", import: "default", eager: true });

/** The rule's outcomes in a table. */
function Rule() {
  const statuses = ["", "active", "withdrawn", "abandoned"];
  return (
    <ul>
      {statuses.map((status) => <li key={status}>{status || "All statuses"}: {showsEnded(false, status) ? "ended records shown" : "ended records left out"}</li>)}
    </ul>
  );
}

const meta: Meta<typeof Rule> = { title: "Utils/EndedFilter", component: Rule };
export default meta;

type Story = StoryObj<typeof Rule>;

export const AStatusThatNamesAnEndStateShowsEndedRecords: Story = {
  play: async () => {
    expect(["", "active", "completed", "rejected"].map((status) => showsEnded(false, status))).toEqual([false, false, false, false]);
    expect(["withdrawn", "abandoned"].map((status) => showsEnded(false, status))).toEqual([true, true]);
    expect(showsEnded(true, "")).toBe(true);
  },
};

export const EveryListPageWithAStatusFilterFollowsTheRule: Story = {
  play: async () => {
    const files = Object.entries(SOURCES).filter(([path]) => !path.includes(".stories."));
    expect(files.length).toBeGreaterThan(100);
    const missing = files
      .filter(([, text]) => /include_archived: includeArchived,?(?!.*listSort)/.test(text) && /[sS]tatusFilter/.test(text))
      .filter(([, text]) => !/^\s*status: statusFilter \|\| undefined,/m.test(text))
      .map(([path]) => path);
    expect(missing).toEqual([]);
  },
};
