/**
 * Module: utils/pairwise
 *
 * Pairwise comparison (the Analytic Hierarchy Process) in the browser: weights, order, consistency, conflicting
 * judgements, close neighbours and the next question from any number of judgements, so a person sees the effect of each
 * answer at once. The server calculates the stored result itself.
 *
 * Design: mirrors `backend/app/services/pairwise.py`, which explains the method and every rule; change them together.
 * Calculated numbers are rounded before they are compared and ties fall back on the items' given order, so both engines
 * choose the same question. `pairwiseCases.json` holds the cases both are tested against. It has no dependencies.
 */

/** One answer: `preferred` matters `strength` times as much as `other` (a whole number from 1, equal, to 9). */
export interface PairwiseJudgement {
  preferred: string;
  other: string;
  strength: number;
}

/** A judgement that disagrees with the result; `implied` is how many times as much `preferred` matters according to all judgements. */
export interface PairwiseConflict {
  judgement: PairwiseJudgement;
  implied: number;
}

/** Why a pair is asked next: no result without it, it could reverse neighbours, it checks a conflict, or it refines the weights. */
export type PairwiseReason = "connect" | "close" | "conflict" | "refine";

export interface PairwiseQuestion {
  first: string;
  second: string;
  reason: PairwiseReason;
}

export interface PairwiseResult {
  /** Each item's share, totalling 1; null until the judgements connect every item. */
  weights: Record<string, number> | null;
  /** The items from the greatest weight to the least; empty while not connected. */
  order: string[];
  /** The items not yet connected to the largest group of compared items. */
  missing: string[];
  judged: number;
  total: number;
  /** For a complete set of 3 to 15 items, else null. */
  consistencyRatio: number | null;
  conflicts: PairwiseConflict[];
  /** Neighbours in the order that one more answer could reverse. */
  close: [string, string][];
  settled: boolean;
  nextQuestion: PairwiseQuestion | null;
}

/** The nine-point scale in words, by strength. */
export const PAIRWISE_STRENGTH_LABEL: Record<number, string> = {
  1: "Equal", 2: "Equal to moderately more", 3: "Moderately more", 4: "Moderately to strongly more", 5: "Strongly more",
  6: "Strongly to very strongly more", 7: "Very strongly more", 8: "Very strongly to extremely more", 9: "Extremely more",
};
/** The usual limit of the consistency ratio. */
export const PAIRWISE_CONSISTENCY_LIMIT = 0.1;

const MAX_CONFLICTS = 5;
const RANDOM_INDEX: Record<number, number> = {
  3: 0.58, 4: 0.9, 5: 1.12, 6: 1.24, 7: 1.32, 8: 1.41, 9: 1.45, 10: 1.49, 11: 1.51, 12: 1.48, 13: 1.56, 14: 1.57, 15: 1.59,
};
const CONFLICT_FACTOR = Math.log(2);
const CLOSE_ANSWER = Math.log(3);

type Pair = [number, number];
interface Edge { pair: Pair; value: number; judgement: PairwiseJudgement }
interface Group { order: number[]; logWeight: Map<number, number>; resistance: (a: number, b: number) => number }

const round = (value: number, places = 9) => Math.round(value * 10 ** places) / 10 ** places;
const sum = (values: number[]) => values.reduce((total, value) => total + value, 0);
const pairKey = (a: number, b: number) => `${Math.min(a, b)}:${Math.max(a, b)}`;
const byPair = (p: Pair, q: Pair) => p[0] - q[0] || p[1] - q[1];

/** The connected groups of items, the largest first (then by lowest item). */
function components(count: number, edges: Edge[]): number[][] {
  const neighbours: number[][] = Array.from({ length: count }, () => []);
  for (const { pair: [a, b] } of edges) { neighbours[a].push(b); neighbours[b].push(a); }
  const seen = new Set<number>();
  const groups: number[][] = [];
  for (let start = 0; start < count; start += 1) {
    if (seen.has(start)) continue;
    seen.add(start);
    const group = [start];
    for (const item of group) {
      for (const other of neighbours[item]) if (!seen.has(other)) { seen.add(other); group.push(other); }
    }
    groups.push(group.sort((a, b) => a - b));
  }
  return groups.sort((a, b) => b.length - a.length || a[0] - b[0]);
}

/** The inverse of a symmetric positive definite matrix (Gauss-Jordan; no pivoting is needed for one). */
function inverse(matrix: number[][]): number[][] {
  const size = matrix.length;
  const rows = matrix.map((row, i) => [...row, ...row.map((_, j) => (i === j ? 1 : 0))]);
  for (let i = 0; i < size; i += 1) {
    const pivot = rows[i][i];
    rows[i] = rows[i].map((value) => value / pivot);
    for (let k = 0; k < size; k += 1) {
      const factor = rows[k][i];
      if (k !== i && factor !== 0) rows[k] = rows[k].map((value, column) => value - factor * rows[i][column]);
    }
  }
  return rows.map((row) => row.slice(size));
}

/** The least-squares log weights of one connected group (mean zero). */
function solve(members: number[], edges: Edge[]): Group {
  const size = members.length;
  const position = new Map(members.map((item, i) => [item, i]));
  const at = (item: number) => position.get(item) ?? 0;
  const laplacian = members.map(() => members.map(() => 0));
  const totals = members.map(() => 0);
  for (const { pair: [a, b], value } of edges) {
    if (!position.has(a)) continue;
    const i = at(a);
    const j = at(b);
    laplacian[i][i] += 1;
    laplacian[j][j] += 1;
    laplacian[i][j] -= 1;
    laplacian[j][i] -= 1;
    totals[i] += value;
    totals[j] -= value;
  }
  // The first member is held at zero, which makes the remaining equations solvable; its row and column are zero.
  const reduced = inverse(laplacian.slice(1).map((row) => row.slice(1)));
  const full = [members.map(() => 0), ...reduced.map((row) => [0, ...row])];
  const raw = full.map((row) => sum(row.map((value, i) => value * totals[i])));
  const mean = sum(raw) / size;
  const logWeight = new Map(members.map((item, i) => [item, raw[i] - mean]));
  const order = [...members].sort((a, b) => round(raw[at(b)] - mean) - round(raw[at(a)] - mean) || a - b);
  return { order, logWeight, resistance: (a, b) => full[at(a)][at(a)] + full[at(b)][at(b)] - 2 * full[at(a)][at(b)] };
}

/** Saaty's consistency ratio of a complete set (the principal eigenvalue by power iteration), or null. */
function consistencyRatio(count: number, edges: Edge[]): number | null {
  if (!(count in RANDOM_INDEX) || edges.length !== (count * (count - 1)) / 2) return null;
  const matrix = Array.from({ length: count }, () => Array.from({ length: count }, () => 1));
  for (const { pair: [a, b], value } of edges) { matrix[a][b] = Math.exp(value); matrix[b][a] = Math.exp(-value); }
  let vector = matrix.map(() => 1 / count);
  let eigenvalue = count;
  for (let step = 0; step < 1000; step += 1) {
    const product = matrix.map((row) => sum(row.map((value, i) => value * vector[i])));
    const total = sum(product);
    vector = product.map((value) => value / total);
    const done = Math.abs(total - eigenvalue) < 1e-13;
    eigenvalue = total;
    if (done) break;
  }
  return Math.max(0, (eigenvalue - count) / (count - 1) / RANDOM_INDEX[count]);
}

/** Validates the judgements and gives each its pair and log value, in pair order. */
function toEdges(items: string[], judgements: PairwiseJudgement[]): Edge[] {
  const index = new Map(items.map((item, i) => [item, i]));
  const seen = new Set<string>();
  return judgements.map((judgement) => {
    const a = index.get(judgement.preferred);
    const b = index.get(judgement.other);
    if (a === undefined || b === undefined || a === b) throw new Error("A judgement must name two different items that are compared.");
    if (!(judgement.strength in PAIRWISE_STRENGTH_LABEL)) throw new Error("The strength of a judgement is a whole number from 1 to 9.");
    if (seen.has(pairKey(a, b))) throw new Error("A pair is judged twice.");
    seen.add(pairKey(a, b));
    const value = Math.log(judgement.strength);
    return { pair: [Math.min(a, b), Math.max(a, b)] as Pair, value: a < b ? value : -value, judgement };
  }).sort((p, q) => byPair(p.pair, q.pair));
}

/**
 * Calculates what a set of pairwise judgements says about the items.
 * @param items The keys of the items, in the order they are listed (the final tie-breaker); at least one, each once.
 * @param judgements At most one per pair, in any order.
 * @returns The result; `weights` is null until the judgements connect every item.
 * @throws Error for a judgement of an unknown item, an item with itself, a pair already judged, or an invalid strength.
 */
export function evaluatePairwise(items: string[], judgements: PairwiseJudgement[]): PairwiseResult {
  const edges = toEdges(items, judgements);
  const count = items.length;
  const total = (count * (count - 1)) / 2;
  const ask = (a: number, b: number, reason: PairwiseReason): PairwiseQuestion => (
    { first: items[Math.min(a, b)], second: items[Math.max(a, b)], reason }
  );
  const groups = components(count, edges);
  if (groups.length > 1) {
    // The middle of each group's order says most about where the other group belongs.
    const [a, b] = groups.slice(0, 2).map((members) => {
      const { order } = solve(members, edges);
      return order[Math.floor((order.length - 1) / 2)];
    });
    return {
      weights: null, order: [], missing: groups.slice(1).flat().sort((x, y) => x - y).map((i) => items[i]), judged: edges.length, total,
      consistencyRatio: null, conflicts: [], close: [], settled: false, nextQuestion: ask(a, b, "connect"),
    };
  }

  const { order, logWeight, resistance } = solve(groups[0], edges);
  const difference = (a: number, b: number) => (logWeight.get(a) ?? 0) - (logWeight.get(b) ?? 0);
  const scaled = items.map((_, i) => Math.exp(difference(i, order[0])));
  const whole = sum(scaled);
  const ratio = consistencyRatio(count, edges);

  const ranked = edges
    .map((edge) => ({ edge, size: round(Math.abs(edge.value - difference(...edge.pair))) }))
    .sort((p, q) => q.size - p.size || byPair(p.edge.pair, q.edge.pair));
  let conflicting = ranked.filter(({ size }) => size >= CONFLICT_FACTOR).slice(0, MAX_CONFLICTS);
  if (conflicting.length === 0 && ratio !== null && ratio > PAIRWISE_CONSISTENCY_LIMIT) conflicting = ranked.slice(0, 1);

  const judged = new Set(edges.map(({ pair }) => pairKey(...pair)));
  const neighbours = order.slice(1).map((item, i): Pair => [order[i], item]);
  const close = neighbours.filter(([a, b]) => !judged.has(pairKey(a, b)) && round(difference(a, b) - resistance(a, b) * CLOSE_ANSWER) < 0);

  const leastKnown = (pairs: Pair[]) => pairs
    .map((pair) => ({ pair, known: round(resistance(...pair)) }))
    .reduce((best, next) => (next.known > best.known ? next : best)).pair;
  const nextInResult = (): PairwiseQuestion | null => {
    if (close.length > 0) {
      // The pair most easily reversed: the smallest difference for its uncertainty.
      const margin = ([a, b]: Pair) => round(difference(a, b) / resistance(a, b));
      const [a, b] = close.reduce((best, next) => (margin(next) < margin(best) ? next : best));
      return ask(a, b, "close");
    }
    const unjudged: Pair[] = [];
    for (let a = 0; a < count; a += 1) for (let b = a + 1; b < count; b += 1) if (!judged.has(pairKey(a, b))) unjudged.push([a, b]);
    if (unjudged.length === 0) return null;
    for (const { edge } of conflicting) {
      const related = unjudged.filter((p) => p.some((item) => edge.pair.includes(item)));
      if (related.length > 0) return ask(...leastKnown(related), "conflict");
    }
    const beside = new Set(neighbours.map((p) => pairKey(...p)));
    const unjudgedNeighbours = unjudged.filter((p) => beside.has(pairKey(...p)));
    return ask(...leastKnown(unjudgedNeighbours.length > 0 ? unjudgedNeighbours : unjudged), "refine");
  };

  return {
    weights: Object.fromEntries(items.map((item, i) => [item, scaled[i] / whole])),
    order: order.map((i) => items[i]), missing: [], judged: edges.length, total, consistencyRatio: ratio,
    conflicts: conflicting.map(({ edge: { pair: [a, b], judgement } }) => (
      { judgement, implied: Math.exp(judgement.preferred === items[a] ? difference(a, b) : difference(b, a)) }
    )),
    close: close.map(([a, b]) => [items[a], items[b]]), settled: close.length === 0, nextQuestion: nextInResult(),
  };
}

/**
 * Rounds weights to percentages that total exactly 100 (the largest remainders are rounded up).
 * @param weights Shares that total 1.
 * @param decimals Decimal places kept.
 * @returns The percentage of each item, never below one unit of the last place, so no item is rounded away.
 */
export function toPercentages(weights: Record<string, number>, decimals = 1): Record<string, number> {
  const scale = 10 ** decimals;
  const units = 100 * scale;
  const keys = Object.keys(weights);
  const exact = keys.map((key) => weights[key] * units);
  // Rounding first keeps a value that is a whole number of units from falling one short through a binary fraction.
  const given = exact.map((value) => Math.max(1, Math.floor(round(value, 6))));
  let remaining = units - sum(given);
  while (remaining !== 0) {
    const step = remaining > 0 ? 1 : -1;
    const excess = (i: number) => round(step * (given[i] - exact[i]), 6);
    const chosen = keys.map((_, i) => i).filter((i) => step > 0 || given[i] > 1)
      .reduce((best, next) => (excess(next) < excess(best) ? next : best));
    given[chosen] += step;
    remaining -= step;
  }
  return Object.fromEntries(keys.map((key, i) => [key, given[i] / scale]));
}
