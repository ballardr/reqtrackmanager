/**
 * Tests of the build's chunk size rule (`vite-plugins/bundleBudget`), run with the stories.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { budgetProblems, CHUNK_LIMIT, type BudgetChunk } from "../../vite-plugins/bundleBudget";

const meta: Meta = { title: "Testing/bundleBudget", render: () => <p>The chunk size rule; see the interactions.</p> };
export default meta;
type Story = StoryObj;

const EXEMPTIONS = [{ library: "node_modules/elkjs/", cap: CHUNK_LIMIT * 3 }];
const chunk = (over: Partial<BudgetChunk>): BudgetChunk => ({
  fileName: "assets/a.js", size: 1_000, moduleIds: ["src/a.ts"], initial: false, ...over,
});
const elk = (over: Partial<BudgetChunk> = {}) =>
  chunk({ fileName: "assets/elk.js", size: CHUNK_LIMIT * 2, moduleIds: ["/app/node_modules/elkjs/lib/elk.js"], ...over });

export const WithinBudget: Story = {
  play: async () => {
    await expect(budgetProblems([chunk({ size: CHUNK_LIMIT }), elk()], EXEMPTIONS)).toEqual([]);
  },
};

export const Breaches: Story = {
  play: async () => {
    const problems = (chunks: BudgetChunk[]) => budgetProblems(chunks, EXEMPTIONS).join(" ");
    await expect(problems([chunk({ size: CHUNK_LIMIT + 1 }), elk()])).toContain("over the 500000 byte limit");
    await expect(problems([elk({ size: CHUNK_LIMIT * 3 + 1 })])).toContain("byte cap");
    await expect(problems([elk({ initial: true })])).toContain("downloaded with the first page");
    await expect(problems([chunk({})])).toContain("is not needed by any chunk");
  },
};
