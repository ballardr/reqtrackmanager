import { expect, type Page, test } from "@playwright/test";

import { loginAs } from "./e2e-workflows/helpers";

/**
 * Job to be done: a person on a phone reaches every control of the top bar (search, notifications, help, preferences,
 * sign out). The bar has a fixed height, so a control that wraps in it is cut off or off the screen.
 *
 * Read-only: it signs in as the seeded server administrator and changes nothing.
 */

/** The top bar's controls that stick out of the bar or past the window's edge. */
function controlsOutsideHeader(page: Page): Promise<string[]> {
  return page.locator("header.app-header").evaluate((header) => {
    const bar = header.getBoundingClientRect();
    return [...header.querySelectorAll<HTMLElement>("a, button, input")]
      .filter((control) => control.offsetParent !== null)
      .filter((control) => {
        const box = control.getBoundingClientRect();
        return box.top < bar.top - 0.5 || box.bottom > bar.bottom + 0.5 || box.left < -0.5 || box.right > window.innerWidth + 0.5;
      })
      .map((control) => control.getAttribute("aria-label") ?? control.textContent ?? control.tagName);
  });
}

test("every top bar control stays on screen at phone widths", async ({ page }) => {
  await loginAs(page, "admin@example.com", "ChangeMe123!");
  for (const width of [320, 390, 560]) {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/projects");
    await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
    await expect(page.getByRole("link", { name: /— Preferences$/ })).toBeVisible();
    await expect.poll(() => controlsOutsideHeader(page)).toEqual([]);
  }
});
