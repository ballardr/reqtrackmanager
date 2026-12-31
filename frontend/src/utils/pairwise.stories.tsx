import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { evaluatePairwise, toPercentages, type PairwiseJudgement } from "./pairwise";
import cases from "./pairwiseCases.json";

/** The pairwise comparison engine, run on the results the server's engine gives (`generate_pairwise_cases.py`). */
const meta: Meta = { title: "Utils/pairwise", render: () => <p>Pure helpers; see the interactions.</p> };
export default meta;

type Story = StoryObj;

/** Numbers cut to eight places, so the two languages' last binary digits do not count as a difference. */
function rounded(value: unknown): unknown {
  if (typeof value === "number") return Number(value.toFixed(8));
  if (Array.isArray(value)) return value.map(rounded);
  if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).map(([key, inner]) => [key, rounded(inner)]));
  return value;
}

export const AgreesWithTheServer: Story = {
  play: async () => {
    await expect(cases.length).toBeGreaterThan(10);
    for (const { name, items, judgements, expected } of cases) {
      const result = evaluatePairwise(items, judgements);
      const percentages = result.weights && toPercentages(result.weights);
      await expect({ name, ...(rounded({ ...result, percentages }) as object) }).toEqual({ name, ...(rounded(expected) as object) });
    }
  },
};

/** The order in which the answers were given changes nothing. */
export const AnswersInAnyOrderGiveOneResult: Story = {
  play: async () => {
    for (const { items, judgements } of cases) {
      await expect(rounded(evaluatePairwise(items, [...judgements].reverse()))).toEqual(rounded(evaluatePairwise(items, judgements)));
    }
  },
};

export const PercentagesTotalOneHundred: Story = {
  play: async () => {
    await expect(toPercentages({ a: 1 / 3, b: 1 / 3, c: 1 / 3 })).toEqual({ a: 33.4, b: 33.3, c: 33.3 });
    const tiny = toPercentages({ a: 0.99999, b: 0.000005, c: 0.000005 });
    await expect(tiny).toEqual({ a: 99.8, b: 0.1, c: 0.1 });
  },
};

export const InvalidAnswersAreRefused: Story = {
  play: async () => {
    const refused = (judgements: PairwiseJudgement[]) => expect(() => evaluatePairwise(["a", "b"], judgements));
    await refused([{ preferred: "a", other: "z", strength: 3 }]).toThrow("two different items");
    await refused([{ preferred: "a", other: "a", strength: 3 }]).toThrow("two different items");
    await refused([{ preferred: "a", other: "b", strength: 2.5 }]).toThrow("whole number");
    await refused([{ preferred: "a", other: "b", strength: 3 }, { preferred: "b", other: "a", strength: 3 }]).toThrow("judged twice");
  },
};
