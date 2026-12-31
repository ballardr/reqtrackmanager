/**
 * Module: utils/workLimit
 *
 * Reads the typed limit on large operations: a whole number from 1 to 1,000, or empty.
 */

/**
 * @param text The typed text (empty for none).
 * @returns The limit, `null` for empty text, or `undefined` when it is not a whole number in range.
 */
export function parseWorkLimit(text: string): number | null | undefined {
  if (text.trim() === "") return null;
  const value = Number(text);
  return Number.isInteger(value) && value >= 1 && value <= 1000 ? value : undefined;
}
