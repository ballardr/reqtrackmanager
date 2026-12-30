/**
 * Module: testing/rowAlignment
 *
 * The shared "does a table row read on one line?" assertion: the content of every cell of a row stands level with the
 * middle of the row, whatever kind of content it is (text, a badge, a switch, a button).
 *
 * Design notes: the words themselves and the controls are measured, not the boxes around them, because a box around inline
 * content can be centred while what it holds sits higher. A row with a cell of more than one line is measured the same way.
 */

/** How far a cell's content may stand from the middle of its row, in pixels. */
export const LEVEL_TOLERANCE_PX = 1.5;

/** The box around what a cell shows: its words and its controls; `null` for an empty cell. */
function contentBox(cell: Element): { top: number; bottom: number } | null {
  const boxes: DOMRect[] = [...cell.querySelectorAll("button, .badge, svg, input")].map((el) => el.getBoundingClientRect());
  const words = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
  while (words.nextNode()) {
    const text = words.currentNode;
    if (!text.textContent?.trim() || text.parentElement?.closest(".sr-only, .badge")) continue;
    const range = document.createRange();
    range.selectNodeContents(text);
    boxes.push(...range.getClientRects());
  }
  const shown = boxes.filter((box) => box.width > 1 && box.height > 1);
  if (shown.length === 0) return null;
  return { top: Math.min(...shown.map((box) => box.top)), bottom: Math.max(...shown.map((box) => box.bottom)) };
}

/**
 * @param root The element that holds the tables.
 * @returns One message per cell whose content is off the middle of its row; empty when every row is level.
 */
export function rowAlignmentViolations(root: Element): string[] {
  return [...root.querySelectorAll("tbody tr")].flatMap((row) => {
    const box = row.getBoundingClientRect();
    const middle = (box.top + box.bottom) / 2;
    return [...row.children].flatMap((cell, i) => {
      const content = contentBox(cell);
      if (!content) return [];
      const off = (content.top + content.bottom) / 2 - middle;
      return Math.abs(off) <= LEVEL_TOLERANCE_PX ? [] : [`cell ${i + 1} ("${(cell.textContent ?? "").trim().slice(0, 30)}") stands ${off.toFixed(1)}px from the middle of its row`];
    });
  });
}
