/**
 * Module: testing/fieldWidths
 *
 * The shared "is a short field stretched across the page?" assertion (style guide "Pattern: field width"): reads the
 * rendered width of the single-line controls under an element and returns the ones wider than a value can need, for
 * Storybook play functions and Playwright specs. Self-contained (no imports, helpers inside the function) so Playwright
 * can ship it with `page.evaluate`, like `buttonHeights`.
 *
 * Rules:
 * - a `<select>`, or an `<input>` that is not a checkbox, radio, file, colour or range, is wider than `MAX_FIELD_PX`;
 * - an ancestor with `data-field-wide-ok` opts out, with a reason, for a field whose content is long by nature (a URL, a
 *   path, a search box); a text area is never checked, because a long text field spans the row.
 */

/** The widest a single-line field may be: 30rem at the root size of 16px. */
export const MAX_FIELD_PX = 480;

/**
 * Lists the single-line fields under `root` wider than `MAX_FIELD_PX`.
 *
 * @param root Element to search; defaults to the whole document.
 * @returns One line per offending field, naming its accessible name and width; empty when every field is a sensible width.
 */
export function fieldWidthViolations(root?: Element): string[] {
  const scope: ParentNode = root ?? document;
  const skipped = new Set(["checkbox", "radio", "file", "color", "range", "hidden", "button", "submit", "image"]);
  const violations: string[] = [];
  scope.querySelectorAll<HTMLElement>("select, input").forEach((field) => {
    if (field instanceof HTMLInputElement && skipped.has(field.type)) return;
    if (field.closest("[data-field-wide-ok]")) return;
    const rect = field.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    if (rect.width > 480) {
      const name = field.getAttribute("aria-label") ?? field.id ?? field.tagName.toLowerCase();
      violations.push(`${field.tagName.toLowerCase()} "${name}" is ${Math.round(rect.width)}px wide (at most 480px)`);
    }
  });
  return violations;
}
