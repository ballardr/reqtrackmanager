/**
 * Module: components/directoryLines
 *
 * Arranges the columns of a two-line `DirectoryTable` row: which cells are drawn on the upper line, which on the lower
 * one, and which span both.
 *
 * Responsibilities: split a column set into the lines of its header and of each row. A column with no `tier` is an outer
 * cell spanning both lines. Tiered columns share a table column per `slot`, one on each line. A column drawn `under`
 * another has no heading: its values stand in the other column's cell.
 *
 * Design decisions:
 * - A column names its own slot, so hiding one (`useOptionalColumns` filters before the table sees the set) never
 *   moves another into a different table column.
 * - A field whose partner is hidden spans both lines from the top, and a slot with neither field takes no column.
 * - A column drawn under one that is not in the set stands as an outer cell, so no value is lost.
 * - A set with nothing on a lower line is drawn as one line.
 */
import type { DirectoryColumn } from "./DirectoryTable";

/** One cell of a line: its column, whether it spans both lines of a row, and the width its table column has. */
export interface LineCell<Row> {
  column: DirectoryColumn<Row>;
  spans: boolean;
  /** The column's index in the set given, so the first column keeps its row trigger. */
  index: number;
  /** The column whose values are drawn in this cell, beneath its own. */
  under?: DirectoryColumn<Row>;
}

/** The lines of a table: the cells of each row's two lines, and the headings of the lower header line. */
export interface DirectoryLines<Row> {
  upper: LineCell<Row>[];
  /** Empty when a row needs only one line. */
  lower: LineCell<Row>[];
  /** In table-column order; empty when the header needs only one line. */
  headerLower: DirectoryColumn<Row>[];
}

/**
 * @param columns The columns to draw, in order. The tiered block stands where its first column stands among the outer
 *   columns; slots are ordered by their number.
 * @returns The cells and headings of each line.
 */
export function directoryLines<Row>(columns: DirectoryColumn<Row>[]): DirectoryLines<Row> {
  const hosted = new Map<string, DirectoryColumn<Row>>();
  for (const column of columns) {
    if (column.under && !hosted.has(column.under) && columns.some((host) => host.key === column.under && !host.tier && !host.under)) {
      hosted.set(column.under, column);
    }
  }
  const drawnUnder = new Set(hosted.values());
  const cells: LineCell<Row>[] = columns
    .map((column, index) => ({ column, index, spans: true, under: hosted.get(column.key) }))
    .filter((cell) => !drawnUnder.has(cell.column));

  const slots = new Map<number, Partial<Record<"upper" | "lower", LineCell<Row>>>>();
  for (const cell of cells) {
    const tier = cell.column.tier;
    if (!tier) continue;
    const slot = slots.get(tier.slot) ?? {};
    slot[tier.line] = cell;
    slots.set(tier.slot, slot);
  }

  const tiered: LineCell<Row>[] = [];
  const lower: LineCell<Row>[] = [];
  const partners = new Map<string, DirectoryColumn<Row>>();
  for (const [, slot] of [...slots].sort(([a], [b]) => a - b)) {
    if (slot.upper && slot.lower) {
      // The table column has one width, so both lines take the upper field's.
      const column = { ...slot.lower.column, fixedWidth: slot.upper.column.fixedWidth };
      tiered.push({ ...slot.upper, spans: false });
      lower.push({ ...slot.lower, spans: false, column });
      partners.set(slot.upper.column.key, column);
    } else {
      const only = slot.upper ?? slot.lower;
      if (only) tiered.push(only);
    }
  }

  const first = cells.find((cell) => cell.column.tier)?.index ?? columns.length;
  const outer = cells.filter((cell) => !cell.column.tier);
  const upper = [...outer.filter((cell) => cell.index < first), ...tiered, ...outer.filter((cell) => cell.index > first)];
  const headerLower = upper.flatMap((cell) => {
    const below = partners.get(cell.column.key);
    return below ? [below] : [];
  });
  return { upper, lower, headerLower };
}
