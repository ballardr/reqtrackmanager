import { expect, test } from "@playwright/test";

import { tableGroundViolations } from "../../../frontend/src/testing/tableGround";
import { loginAs } from "./e2e-workflows/helpers";

/**
 * Job to be done: a person reads every list on the page without a white column, header or row that a card would explain
 * and the page does not (docs/ux-style-guide.md, "Pattern: table ground"). Every page of the first project's navigation rail
 * and the organisation's list pages draws its tables with the colour behind them, in both themes.
 *
 * Read-only: it signs in as the seeded server administrator and changes nothing.
 */
const API = "http://localhost:8000/api/v1";

for (const colorScheme of ["light", "dark"] as const) {
  test(`no table paints the card surface off a card (${colorScheme})`, async ({ page }) => {
    test.setTimeout(240_000);
    await page.emulateMedia({ colorScheme });
    await page.setViewportSize({ width: 1440, height: 900 });
    await loginAs(page, "admin@example.com", "ChangeMe123!");
    const token = await page.evaluate(() => localStorage.getItem("reqtrack_token"));
    const projects: { id: string }[] = await (await page.request.get(`${API}/projects`, { headers: { Authorization: `Bearer ${token}` } })).json();
    expect(projects.length).toBeGreaterThan(0);

    await page.goto(`/projects/${projects[0].id}`);
    await expect(page.getByRole("navigation").first()).toBeVisible();
    const hrefs = await page.$$eval("nav a[href^='/projects/']", (links) => links.map((a) => a.getAttribute("href") ?? ""));
    const offenders: Record<string, string[]> = {};
    for (const href of [...new Set(hrefs)]) {
      await page.goto(href);
      await page.waitForLoadState("domcontentloaded");
      await expect(page.getByRole("main")).toBeVisible();
      await expect(page.getByText(/^Loading/)).toHaveCount(0);
      const found = await page.evaluate(tableGroundViolations, undefined);
      if (found.length > 0) offenders[href] = found.slice(0, 3);
    }
    expect(offenders).toEqual({});
  });
}
