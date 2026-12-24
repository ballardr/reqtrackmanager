import { expect, test } from "@playwright/test";

import { buttonChromeViolations } from "../../../frontend/src/testing/buttonChrome";
import { loginAs } from "./e2e-workflows/helpers";

/**
 * Job to be done: a person finds the header's controls without an outline competing with the page. The header and the
 * navigation rail draw their controls with no border at rest and a tint on hover, at phone and desktop widths and in both
 * themes, and no icon-only button carries a chevron (docs/ux-style-guide.md, "Pattern: button chrome").
 *
 * Read-only: it signs in as the seeded server administrator and changes nothing.
 */

const TRANSPARENT = "rgba(0, 0, 0, 0)";

for (const colorScheme of ["light", "dark"] as const) {
  for (const width of [1280, 390]) {
    test(`header controls are quiet (${colorScheme}, ${width}px)`, async ({ page }) => {
      await page.emulateMedia({ colorScheme });
      await page.setViewportSize({ width, height: 800 });
      await loginAs(page, "admin@example.com", "ChangeMe123!");
      await page.goto("/projects");
      const signOut = page.getByRole("button", { name: "Sign out" });
      await expect(signOut).toBeVisible();

      expect(await page.evaluate(buttonChromeViolations, undefined)).toEqual([]);

      for (const name of ["Sign out", "Notifications"]) {
        const control = page.locator("header.app-header").getByRole("button", { name });
        await expect(control).toHaveCSS("border-top-color", TRANSPARENT);
        await expect(control).toHaveCSS("background-color", TRANSPARENT);
      }

      await signOut.hover();
      await expect(signOut).not.toHaveCSS("background-color", TRANSPARENT);
    });
  }
}

test("the rail's collapse toggle is a shadowed disc, not an outline", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await loginAs(page, "admin@example.com", "ChangeMe123!");
  await page.goto("/projects");
  const toggle = page.getByRole("button", { name: "Collapse navigation" });
  await expect(toggle).toBeVisible();
  await expect(toggle).toHaveCSS("border-top-color", TRANSPARENT);
  await expect(toggle).not.toHaveCSS("box-shadow", "none");
});
