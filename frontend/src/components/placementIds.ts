/**
 * Module: components/placementIds
 *
 * Which records of a list page to read places and references for. Shared by the table and the tile view, so both make
 * the same reads.
 */

/** The row ids on the page grouped by record type, for the Components column's read (one type unless the list mixes several). */
export function placementIdsByType<Row>(
  rows: Row[],
  placements: { artefactType: string | ((row: Row) => string); rowId: (row: Row) => string; stored?: (row: Row) => boolean } | undefined,
): Record<string, string[]> {
  const found: Record<string, string[]> = {};
  if (!placements) return found;
  for (const row of rows) {
    if (placements.stored && !placements.stored(row)) continue;
    const type = typeof placements.artefactType === "string" ? placements.artefactType : placements.artefactType(row);
    (found[type] ??= []).push(placements.rowId(row));
  }
  return found;
}
