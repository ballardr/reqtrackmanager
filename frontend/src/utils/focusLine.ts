/**
 * Module: utils/focusLine
 *
 * Puts the caret of a text box at the start of a line, for a list of problems whose rows jump to the line they name.
 */
import { offsetOfLine } from "./reportLayoutText";

/**
 * Puts the caret at the start of a line of the text and gives the box the focus.
 *
 * @param element The text box.
 * @param text The text it holds.
 * @param line The 1-based line.
 */
export function focusLine(element: HTMLTextAreaElement | null, text: string, line: number): void {
  if (!element) return;
  const at = offsetOfLine(text, line);
  element.focus();
  element.setSelectionRange(at, at);
}
