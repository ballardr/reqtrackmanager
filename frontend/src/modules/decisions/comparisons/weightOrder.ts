/**
 * Module: modules/decisions/comparisons/weightOrder
 *
 * The order of importance as the Weights tab edits it: places with ties, a move, and a tie set or removed.
 *
 * Design decisions: criteria that share a place are tied, and the next one takes the place after all of them (1, 1, 3), so a place
 * is always the number of criteria ahead plus one.
 *
 * External dependencies: none.
 */

/** One criterion and whether it is as important as the one above it. */
export interface PlacedCriterion {
  id: string;
  isTied: boolean;
}

/**
 * @param ids The criteria in display order.
 * @param rank The place of a criterion; null for one that has none yet, which stands last.
 * @returns The criteria in order of importance.
 */
export function placed(ids: readonly string[], rank: (id: string) => number | null): PlacedCriterion[] {
  const order = [...ids].sort((a, b) => (rank(a) ?? Infinity) - (rank(b) ?? Infinity) || 0);
  return order.map((id, index) => ({ id, isTied: index > 0 && rank(id) !== null && rank(id) === rank(order[index - 1]) }));
}

/** The place of every criterion, 1 first. */
export function ranksOf(order: readonly PlacedCriterion[]): Record<string, number> {
  let place = 1;
  return Object.fromEntries(order.map(({ id, isTied }, index) => {
    if (!isTied || index === 0) place = index + 1;
    return [id, place];
  }));
}

/**
 * Moves a criterion. Dropped between two tied ones it joins them; otherwise it stands alone, and a tie it headed stays one.
 *
 * @param order The order before the move.
 * @param id The criterion moved.
 * @param position Its place among the others.
 */
export function moved(order: readonly PlacedCriterion[], id: string, position: number): PlacedCriterion[] {
  const ranks = ranksOf(order);
  const rest = order.filter((criterion) => criterion.id !== id);
  const tiedTo = (a: PlacedCriterion | undefined, b: PlacedCriterion | undefined) => a !== undefined && b !== undefined && ranks[a.id] === ranks[b.id];
  const joins = tiedTo(rest[position - 1], rest[position]);
  const next = rest.map((criterion, index) => ({ ...criterion, isTied: tiedTo(rest[index - 1], criterion) }));
  next.splice(position, 0, { id, isTied: joins });
  return next;
}
