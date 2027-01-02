import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import {
  assessmentPoints, countedScores, rankItems, rankOrderWeights, sensitivity, weightShares, type AssessmentCriterion, type AssessmentValue,
} from "./assessment";
import cases from "./assessmentCases.json";

/** The assessment calculation, run on the results the server's calculation gives (`generate_assessment_cases.py`). */
const meta: Meta = { title: "Utils/assessment", render: () => <p>Pure helpers; see the interactions.</p> };
export default meta;

type Story = StoryObj;

/** Numbers cut to five places, so the two languages' last binary digits do not count as a difference. */
function rounded(value: unknown): unknown {
  if (typeof value === "number") return Number(value.toFixed(5)) + 0;
  if (Array.isArray(value)) return value.map(rounded);
  if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).map(([key, inner]) => [key, rounded(inner)]));
  return value;
}

export const AgreesWithTheServer: Story = {
  play: async () => {
    await expect(cases.length).toBeGreaterThan(10);
    for (const { name, scaleMin: min, scaleMax: max, criteria: listed, items, recommended, expected } of cases) {
      const criteria = listed.map(({ scale, ...c }) => ({ ...c, scale: scale && { min: scale[0], max: scale[1] } })) as AssessmentCriterion[];
      const held = new Map(items.map((item) => [item.key, item.values as Record<string, AssessmentValue | undefined>]));
      const value = (item: string, criterion: string) => held.get(item)?.[criterion] ?? null;
      const keys = items.map((item) => item.key);
      const results = rankItems(keys, criteria, value, { min, max });
      const pointsOf = assessmentPoints(keys, criteria, value, { min, max });
      const counted = countedScores(keys, criteria, value, { min, max });
      const points = Object.fromEntries(keys.map((key) => (
        [key, Object.fromEntries([...pointsOf].flatMap(([criterion, scores]) => (scores.has(key) ? [[criterion, scores.get(key)]] : [])))]
      )));
      const weighted = criteria.filter((c) => c.weight !== null);
      const shares = weightShares(Object.fromEntries(weighted.map((c) => [c.key, c.weight ?? 0])));
      const scores = Object.fromEntries(results.filter((r) => r.state === "ranked").map((r) => (
        [r.key, Object.fromEntries(weighted.map((c) => [c.key, counted.get(c.key)?.get(r.key) ?? 0]))]
      )));
      const first = results.filter((r) => r.rank === 1).map((r) => r.key).slice(0, 1);
      await expect(rounded({ name, points, shares, results, first: sensitivity(shares, scores, first), recommended: sensitivity(shares, scores, recommended) }))
        .toEqual(rounded({ name, ...expected }));
    }
  },
};

export const AnOrderOfImportanceGivesWeights: Story = {
  play: async () => {
    await expect(rounded(rankOrderWeights({ a: 1, b: 2, c: 3 }))).toEqual({ a: 0.61111, b: 0.27778, c: 0.11111 });
    await expect(rounded(rankOrderWeights({ a: 1, b: 1, c: 5 }))).toEqual({ a: 0.44444, b: 0.44444, c: 0.11111 });
    await expect(rankOrderWeights({})).toEqual({});
  },
};

export const UnusableWeightsAreRefused: Story = {
  play: async () => {
    await expect(() => weightShares({ a: 0, b: 0 })).toThrow("above zero");
    await expect(() => weightShares({ a: -1, b: 2 })).toThrow("cannot be negative");
  },
};
