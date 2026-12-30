/**
 * Module: hooks/useRowKeys
 *
 * Keys for the rows of an ordered list whose items carry no id of their own (the columns of a report table, a status that
 * is not saved yet), so a row keeps its element, its open settings and the keyboard focus when it changes place.
 *
 * Design decisions: the keys live beside the list, not in its items, so nothing extra reaches what is saved. An item added
 * at the end needs no call; a move and a removal are reported, because the list alone cannot tell them from an edit.
 */
import { useState } from "react";

import { moveItem } from "../components/reorderSlots";

/**
 * @param count How many items the list holds now.
 * @returns `keys`, one per item in order, and the two calls to make with the change to the list itself: `moved` with the
 *   item's index and its new index, `removed` with the index of the item taken out.
 */
export function useRowKeys(count: number): {
  keys: string[];
  moved: (from: number, position: number) => void;
  removed: (index: number) => void;
} {
  const [known, setKnown] = useState<number[]>([]);
  const base = Math.max(-1, ...known) + 1;
  const numbers = Array.from({ length: count }, (_, i) => (i < known.length ? known[i] : base + i - known.length));
  return {
    keys: numbers.map((n) => `row-${n}`),
    moved: (from, position) => setKnown(moveItem(numbers, from, position)),
    removed: (index) => setKnown(numbers.filter((_, i) => i !== index)),
  };
}
