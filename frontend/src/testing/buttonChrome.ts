/**
 * Module: testing/buttonChrome
 *
 * The shared "does every control follow the button chrome rule?" assertion (style guide "Pattern: button chrome"),
 * for Storybook (after every story) and Playwright specs. It reads what the browser drew, so a stylesheet rule that
 * restores an outline in a region is found even when the markup looks right:
 * - a control in the application header or the navigation rail has no visible border (it is `btn-quiet`, or
 *   `btn-floating`, which draws a shadow); the panels a header control opens are page content and are not read;
 * - an icon-only button (`btn-icon`) holds no chevron.
 *
 * Self-contained (no imports, helpers inside the function) so Playwright can ship it with `page.evaluate`, like
 * `roundButtonGeometry`.
 */

/**
 * Finds the controls that break the chrome rule under `root`.
 *
 * @param root Element to search; defaults to the whole document.
 * @returns One message per violation: the control's accessible name and what is wrong. Empty when every control follows the rule.
 */
export function buttonChromeViolations(root?: Element): string[] {
  const scope: ParentNode = root ?? document;
  const found: string[] = [];
  const nameOf = (el: Element) => el.getAttribute("aria-label") ?? el.textContent?.trim().slice(0, 40) ?? "(unnamed)";
  const visible = (el: Element) => {
    const box = el.getBoundingClientRect();
    return box.width > 0 || box.height > 0;
  };

  // Application chrome: a header or rail control has no outline at rest.
  scope.querySelectorAll<HTMLElement>(".app-header .btn, .nav-rail .btn, .nav-rail-toggle-wrapper .btn").forEach((control) => {
    if (!visible(control) || control.closest(".notification-dropdown, .search-dropdown, [role='dialog']")) return;
    if (control.closest("[data-chrome-ok]")) return;
    const style = getComputedStyle(control);
    const drawn = style.borderTopStyle !== "none" && parseFloat(style.borderTopWidth) > 0;
    const transparent = /^rgba\(\s*\d+,\s*\d+,\s*\d+,\s*0\s*\)$|^transparent$/.test(style.borderTopColor);
    if (drawn && !transparent) found.push(`${nameOf(control)}: outlined (${style.borderTopWidth} ${style.borderTopColor}) in application chrome`);
  });

  // A chevron means "a choice opens", which an icon-only button names with its picture instead.
  scope.querySelectorAll<HTMLElement>(".btn-icon").forEach((control) => {
    if (!visible(control) || control.closest("[data-chevron-ok]")) return;
    if (control.querySelector("svg.lucide-chevron-down, svg.lucide-chevron-up")) {
      found.push(`${nameOf(control)}: a chevron inside an icon-only button`);
    }
  });
  return found;
}
