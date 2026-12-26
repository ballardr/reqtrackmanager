/**
 * Module: testing/tableGround
 *
 * The shared "does every table sit on its ground?" assertion (style guide "Pattern: table ground"), for Storybook (after
 * every story) and Playwright specs. It reads what the browser drew: a table, row or cell never paints the card surface
 * (the white of a card) unless the container behind it is that same surface, so a table placed straight on the page never
 * shows a white column, header or row. A fill that is not the card surface (a tint, a status colour, the page ground a
 * sticky column needs to stay opaque) is never reported.
 *
 * Self-contained (no imports, helpers inside the function) so Playwright can ship it with `page.evaluate`, like
 * `buttonChromeViolations`.
 */

/**
 * Finds the table parts that paint the card surface off a card under `root`.
 *
 * @param root Element to search; defaults to the whole document.
 * @returns One message per violation: the part, its text and the colour of what is behind it. Empty when every table sits on its ground.
 */
export function tableGroundViolations(root?: Element): string[] {
  const scope: ParentNode = root ?? document;
  const found: string[] = [];
  const opaque = (colour: string) => !/^rgba\(\s*\d+,\s*\d+,\s*\d+,\s*0\s*\)$|^transparent$/.test(colour);
  // The card surface as the browser resolves it in the current theme.
  const probe = document.createElement("div");
  probe.style.background = "var(--color-surface)";
  probe.style.display = "none";
  document.body.appendChild(probe);
  const surface = getComputedStyle(probe).backgroundColor;
  probe.remove();

  const groundOf = (el: Element): string => {
    for (let parent = el.parentElement; parent; parent = parent.parentElement) {
      const colour = getComputedStyle(parent).backgroundColor;
      if (opaque(colour)) return colour;
    }
    return getComputedStyle(document.body).backgroundColor;
  };
  const describe = (el: Element) => `${el.tagName.toLowerCase()}${el.getAttribute("role") ? `[role=${el.getAttribute("role")}]` : ""} "${(el.textContent ?? "").trim().slice(0, 30)}"`;

  const parts = "table, thead, tbody, tfoot, tr, th, td, [role='table'], [role='grid'], [role='treegrid'], [role='row'], [role='rowgroup'], [role='columnheader'], [role='rowheader'], [role='gridcell'], [role='cell']";
  scope.querySelectorAll<HTMLElement>(parts).forEach((part) => {
    const box = part.getBoundingClientRect();
    if (box.width === 0 && box.height === 0) return;
    if (part.closest("[data-table-ground-ok]")) return;
    const colour = getComputedStyle(part).backgroundColor;
    if (colour !== surface) return;
    const ground = groundOf(part);
    if (ground !== surface) found.push(`${describe(part)}: paints the card surface (${surface}) on a ground of ${ground}`);
  });
  return found;
}
