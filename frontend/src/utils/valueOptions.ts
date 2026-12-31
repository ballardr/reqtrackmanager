/**
 * Module: utils/valueOptions
 *
 * The options of a filter whose choices are the values the rows hold (a record type's name, a source), so it never offers
 * one that matches nothing.
 */

/** @param values The values rows hold. @returns The distinct, non-empty ones as sorted filter options. */
export function valueOptions(values: readonly string[]): { value: string; label: string }[] {
  return [...new Set(values)].filter((value) => value !== "").sort((a, b) => a.localeCompare(b)).map((value) => ({ value, label: value }));
}
