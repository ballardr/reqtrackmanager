/**
 * Module: modules/decisions/comparisons/recommendation
 *
 * Whether the recommended options need a reason, worked out in the browser so the conclude dialog asks for one as the choice is
 * made. The server applies the same rule (`conclusion.reason_required`) and decides.
 *
 * External dependencies: none.
 */
import type { RankedOption } from "./types";

/**
 * Whether the chosen options are not the highest ranked.
 *
 * @param options Every option with its place in the result.
 * @param chosen The ids of the recommended options.
 * @returns True when one of them is incomplete or ruled out, or their ranks are not the first of the ranking. Choosing none
 *   needs no reason.
 */
export function needsReason(options: readonly RankedOption[], chosen: readonly string[]): boolean {
  const picked = options.filter((o) => chosen.includes(o.option_id));
  if (picked.some((o) => o.state === "incomplete" || o.state === "ruled_out")) return true;
  const ranksOf = (rows: readonly RankedOption[]) => rows.flatMap((o) => (o.rank === null ? [] : [o.rank])).sort((a, b) => a - b);
  const first = ranksOf(options);
  return ranksOf(picked).some((rank, place) => rank !== first[place]);
}
