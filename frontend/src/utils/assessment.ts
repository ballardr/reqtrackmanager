/**
 * Module: utils/assessment
 *
 * The result of a structured assessment in the browser: items assessed under criteria of several types, their totals, states and
 * ranks, and how far each weight can move before the result changes. A person therefore sees the effect of a score or
 * a weight before it is stored. The server calculates the stored result itself.
 *
 * Design: mirrors `backend/app/services/assessment.py` and `backend/app/services/sensitivity.py`, which explain every rule;
 * change them together. `assessmentCases.json` holds the cases both are tested against. It has no dependencies.
 */

export type AssessmentCriterionType = "scale" | "pass_fail" | "text" | "number";

export interface AssessmentCriterion {
  key: string;
  type: AssessmentCriterionType;
  /** Null for a criterion that adds nothing to the total. */
  weight: number | null;
  /** Whether an item has to meet it. */
  isMandatory: boolean;
  /** The lowest score that meets a mandatory criterion of the type `scale`. */
  minimum: number | null;
  /** The criterion's own lowest and highest score; null for the assessment's. */
  scale: AssessmentScale | null;
  /** Its scores are proportions to the best item, calculated from comparisons in pairs. */
  inPairs: boolean;
  /** What a pass and a fail count as on the criterion's scale; null for its highest and lowest score. */
  passScore: number | null;
  failScore: number | null;
  /** How a number becomes a score; null for a criterion without a weight. */
  numberScoring: NumberScoring | null;
}

export type NumberScoringMethod = "ranges" | "proportion" | "order";

/** The numbers above the range before it, up to and including `up_to`; null for the last range, which has no limit. */
export interface NumberRange {
  up_to: string | null;
  score: string;
}

/** How a number becomes a score, as the server stores it. The parameters of other methods are absent or null. */
export interface NumberScoring {
  method: NumberScoringMethod;
  ranges?: NumberRange[] | null;
  /** The numbers that get the lowest and the highest score. */
  lowest_at?: string | null;
  highest_at?: string | null;
  best?: "highest" | "lowest" | null;
  top?: string | null;
  middle?: string | null;
  bottom?: string | null;
}

/** A score, a number, the key of a result, a text, or null for no value. */
export type AssessmentValue = number | string | null;

export interface AssessmentScale {
  min: number;
  max: number;
}

export type AssessmentState = "ranked" | "incomplete" | "ruled_out" | "passed";

export interface AssessmentItemResult {
  key: string;
  state: AssessmentState;
  total: number | null;
  rank: number | null;
  /** The criteria that need a value and have none, in the criteria's order. */
  missing: string[];
  /** The mandatory criteria the item does not meet, in the criteria's order. */
  failed: string[];
}

export interface AssessmentSensitivity {
  criterion: string;
  /** The criterion's present percentage of the total weight. */
  share: number;
  /** The share at or below which the result changes, and the item that draws level there; null when it never does. */
  lower: number | null;
  lowerItem: string | null;
  /** The share at or above which the result changes, and the item that draws level there. */
  upper: number | null;
  upperItem: string | null;
  /** The smaller of the two moves in percentage points, negative for a reduction. */
  change: number | null;
}

/** Differences smaller than this are not a lead: the precision at which totals are compared. */
const LEVEL = 1e-6;

const round = (value: number, places = 6) => {
  const rounded = Number(Math.round(Number(`${value.toFixed(12)}e${places}`)) + `e-${places}`);
  return rounded === 0 ? 0 : rounded;
};
const sum = (values: number[]) => values.reduce((total, value) => total + value, 0);

/** Why the weights give no result, in the server's words, or null when they do. */
export function weightProblem(weights: readonly number[]): string | null {
  if (weights.some((weight) => weight < 0)) return "A weight cannot be negative.";
  if (weights.length > 0 && sum([...weights]) === 0) return "At least one weighted criterion needs a weight above zero.";
  return null;
}

/**
 * Weights as percentages of their total.
 *
 * @param weights A non-negative weight for each criterion.
 * @returns The share of each, unrounded; empty for no criteria.
 * @throws Error when a weight is negative or all of them are zero.
 */
export function weightShares(weights: Record<string, number>): Record<string, number> {
  const problem = weightProblem(Object.values(weights));
  if (problem) throw new Error(problem);
  const total = sum(Object.values(weights));
  return Object.fromEntries(Object.entries(weights).map(([key, weight]) => [key, (weight * 100) / total]));
}

/**
 * Weights from an order of importance (rank-order centroid).
 *
 * @param ranks The place of each criterion, 1 first. Equal numbers are tied and share the mean of the places they take up.
 * @returns The weights, which total 1.
 */
export function rankOrderWeights(ranks: Record<string, number>): Record<string, number> {
  const ordered = Object.keys(ranks).sort((a, b) => ranks[a] - ranks[b]);
  const count = ordered.length;
  const centroid = new Array<number>(count).fill(0);
  let tail = 0;
  for (let place = count; place > 0; place -= 1) {
    tail += 1 / place;
    centroid[place - 1] = tail / count;
  }
  const weights: Record<string, number> = {};
  for (let start = 0; start < count;) {
    let end = start;
    while (end < count && ranks[ordered[end]] === ranks[ordered[start]]) end += 1;
    const shared = sum(centroid.slice(start, end)) / (end - start);
    for (const key of ordered.slice(start, end)) weights[key] = shared;
    start = end;
  }
  return weights;
}

/**
 * A score at the same place on another scale: 3 on 1 to 5 is 5.5 on 1 to 10.
 *
 * @param inPairs Whether the score is a proportion to the best item, which keeps its share of the highest score.
 */
export function onScale(score: number, from: AssessmentScale, to: AssessmentScale, inPairs = false): number {
  if (from.min === to.min && from.max === to.max) return score;
  return inPairs ? (score * to.max) / from.max : to.min + ((score - from.min) * (to.max - to.min)) / (from.max - from.min);
}

/** What a number scores on `scale`; `lowest` and `highest` are the extremes of all the items' numbers. */
function numberPoints(scoring: NumberScoring, number: number, scale: AssessmentScale, lowest: number, highest: number): number {
  if (scoring.method === "ranges") {
    return Number(scoring.ranges?.find(({ up_to: limit }) => limit === null || number <= Number(limit))?.score);
  }
  if (scoring.method === "proportion") {
    const share = (number - Number(scoring.lowest_at)) / (Number(scoring.highest_at) - Number(scoring.lowest_at));
    return scale.min + Math.min(1, Math.max(0, share)) * (scale.max - scale.min);
  }
  const [worst, best] = scoring.best === "highest" ? [lowest, highest] : [highest, lowest];
  return Number(number === best ? scoring.top : number === worst ? scoring.bottom : scoring.middle);
}

/**
 * What each value scores on the scale of its criterion, for the criteria that add to the total.
 *
 * @param items Every item, because the best and the worst number are found among all of them.
 * @param criteria The criteria.
 * @param value The value of an item under a criterion.
 * @param scale The scale of a criterion without its own.
 * @returns By criterion, the score of each item that has one.
 */
export function assessmentPoints(
  items: readonly string[], criteria: readonly AssessmentCriterion[], value: (item: string, criterion: string) => AssessmentValue,
  scale: AssessmentScale,
): Map<string, Map<string, number>> {
  return new Map(criteria.filter((c) => c.weight !== null).map((criterion) => {
    const { key, type, passScore, failScore, numberScoring } = criterion;
    const own = criterion.scale ?? scale;
    const held = items.map((item) => [item, value(item, key)] as const);
    const numbers = held.filter((entry): entry is readonly [string, number] => typeof entry[1] === "number");
    let scores: (readonly [string, number])[] = [];
    if (type === "pass_fail") {
      const counts = new Map<AssessmentValue, number>([["pass", passScore ?? own.max], ["fail", failScore ?? own.min]]);
      scores = held.flatMap(([item, result]) => (counts.has(result) ? [[item, counts.get(result)!] as const] : []));
    } else if (type === "scale") scores = numbers;
    else if (type === "number" && numberScoring) {
      const lowest = numbers.reduce((least, [, number]) => Math.min(least, number), Infinity);
      const highest = numbers.reduce((most, [, number]) => Math.max(most, number), -Infinity);
      scores = numbers.map(([item, number]) => [item, numberPoints(numberScoring, number, own, lowest, highest)] as const);
    }
    return [key, new Map(scores)] as const;
  }));
}

/** What each value adds to a total before its weight: its points on the assessment's scale. Parameters as `assessmentPoints`. */
export function countedScores(...[items, criteria, value, scale]: Parameters<typeof assessmentPoints>): Map<string, Map<string, number>> {
  const points = assessmentPoints(items, criteria, value, scale);
  for (const { key, scale: own, inPairs } of criteria) {
    const scores = points.get(key);
    if (own && scores) points.set(key, new Map([...scores].map(([item, score]) => [item, onScale(score, own, scale, inPairs)])));
  }
  return points;
}

/** Whether a value is there. "Not assessed" is none. */
const isGiven = (type: AssessmentCriterionType, value: AssessmentValue) => (
  type === "pass_fail" ? value === "pass" || value === "fail" : value !== null && value !== ""
);

/** Whether a value rules its item out. */
function isFailed({ type, isMandatory, minimum }: AssessmentCriterion, value: AssessmentValue): boolean {
  if (!isMandatory) return false;
  if (type === "scale") return typeof value === "number" && minimum !== null && round(value, 3) < minimum;
  return type === "pass_fail" && value === "fail";
}

/**
 * Totals, states and ranks of the items.
 *
 * @param items The items.
 * @param criteria The criteria, in display order.
 * @param value The value of an item under a criterion.
 * @param scale The assessment's lowest and highest score, which the totals are on.
 * @returns One result per item, in the order of `items`. Equal totals share a rank and the next one is skipped.
 * @throws Error when the weights cannot be used (`weightShares`).
 */
export function rankItems(
  items: readonly string[], criteria: readonly AssessmentCriterion[], value: (item: string, criterion: string) => AssessmentValue,
  scale: AssessmentScale,
): AssessmentItemResult[] {
  const shares = weightShares(Object.fromEntries(criteria.flatMap((c) => (c.weight === null ? [] : [[c.key, c.weight]]))));
  const isWeighted = Object.keys(shares).length > 0;
  const counted = countedScores(items, criteria, value, scale);
  const needed = criteria.filter((c) => c.isMandatory || c.weight !== null);
  const results = items.map((item): AssessmentItemResult => {
    const failed: string[] = [];
    const missing: string[] = [];
    let total = 0;
    let complete = isWeighted;
    for (const criterion of needed) {
      const { key, type, weight } = criterion;
      const held = value(item, key);
      if (isFailed(criterion, held)) failed.push(key);
      if (!isGiven(type, held)) missing.push(key);
      if (weight === null) continue;
      const score = counted.get(key)?.get(item);
      if (score === undefined) complete = false;
      else total += (shares[key] * score) / 100;
    }
    const state = failed.length > 0 ? "ruled_out" : missing.length > 0 || needed.length === 0 ? "incomplete" : isWeighted ? "ranked" : "passed";
    return { key: item, state, total: complete ? round(total) : null, rank: null, missing, failed };
  });
  const places = new Map<number, number>();
  results.flatMap((r) => (r.state === "ranked" && r.total !== null ? [r.total] : [])).sort((a, b) => b - a)
    .forEach((total, index) => { if (!places.has(total)) places.set(total, index + 1); });
  return results.map((r) => (r.state === "ranked" && r.total !== null ? { ...r, rank: places.get(r.total) ?? null } : r));
}

/** The first share, coming back from `start`, at which the leading lines are level with the others; each line is `[total at 0, slope]`. */
function threshold(
  leading: [number, number][], others: [number, number][], names: string[], start: number,
): { share: number; item: string } | null {
  let share = start;
  let found: string | null = null;
  const at = ([base, slope]: [number, number]) => base + slope * share;
  for (let step = 0; step < leading.length + others.length; step += 1) {
    const last = leading.reduce((low, line) => (at(line) < at(low) ? line : low));
    const place = others.reduce((high, line, index) => (at(line) > at(others[high]) ? index : high), 0);
    const first = others[place];
    if (at(last) - at(first) >= -LEVEL || last[1] === first[1]) break;
    share = (first[0] - last[0]) / (last[1] - first[1]);
    found = names[place];
  }
  return found === null ? null : { share, item: found };
}

/**
 * How far each weight can move, the others keeping their proportions, before a set of leading items stops being ahead.
 *
 * @param shares Each weighted criterion's percentage of the total weight.
 * @param scores `{item: {criterion: score}}` for the items that have a total.
 * @param leading The items whose lead is examined.
 * @returns One entry per criterion, or null when the set is not ahead now.
 */
export function sensitivity(
  shares: Record<string, number>, scores: Record<string, Record<string, number>>, leading: readonly string[],
): AssessmentSensitivity[] | null {
  if (leading.length === 0 || leading.some((item) => !(item in scores))) return null;
  const inside = Object.keys(scores).filter((item) => leading.includes(item));
  const outside = Object.keys(scores).filter((item) => !leading.includes(item));
  const totals = Object.fromEntries(Object.entries(scores).map(([item, held]) => (
    [item, sum(Object.entries(shares).map(([key, share]) => (share / 100) * held[key]))]
  )));
  if (Math.min(...inside.map((i) => totals[i])) - Math.max(...outside.map((i) => totals[i])) < -LEVEL) return null;
  return Object.entries(shares).map(([criterion, exact]) => {
    const share = round(exact);
    const weight = exact / 100;
    const rest = 1 - weight;
    if (outside.length === 0 || rest <= LEVEL) return { criterion, share, lower: null, lowerItem: null, upper: null, upperItem: null, change: null };
    const line = (item: string): [number, number] => {
      const score = scores[item][criterion];
      const base = (totals[item] - weight * score) / rest;
      return [base, score - base];
    };
    const ahead = inside.map(line);
    const behind = outside.map(line);
    const lower = threshold(ahead, behind, outside, 0);
    const upper = threshold(ahead, behind, outside, 1);
    const moves = [lower, upper].flatMap((found) => (found ? [found.share * 100 - exact] : []));
    return {
      criterion, share, lower: lower && round(lower.share * 100), lowerItem: lower?.item ?? null, upper: upper && round(upper.share * 100),
      upperItem: upper?.item ?? null, change: moves.length === 0 ? null : round(moves.reduce((near, move) => (Math.abs(move) < Math.abs(near) ? move : near))),
    };
  });
}
