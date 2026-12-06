import { expect, test } from "@playwright/test";

import { loginAs, PERSONAS } from "./helpers";

/**
 * Job to be done: when the server cannot be reached a person sees one notice, not a growing column of them, and it goes
 * by itself once the server answers.
 *
 * Covers: one notice however many requests fail, no notice from the background notification poll, removal when the
 * server answers again (with a short "reachable again" notice), and removal of the notice on signing out.
 */
const UNREACHABLE = "The server could not be reached. Check the connection and try again.";
const API_AND_HEALTH = /^http:\/\/localhost:8000\/(api\/v1\/|health)/;
// Pages that load on arrival and do not handle a failed read themselves; the application's own notice announces them.
const PAGES_THAT_RAISE_FAILURES = ["Compliance Standards", "Projects", "Compliance Standards", "Projects"];

test.describe("server unreachable notice", () => {
  test("repeated failures show one notice, which goes when the server answers", async ({ page }) => {
    await loginAs(page, PERSONAS.orgAdminAlphaBeta.email);
    const notices = page.getByText(UNREACHABLE);

    await test.step("with the server unreachable, several pages failing to load show one notice", async () => {
      await page.route(API_AND_HEALTH, (route) => route.abort("connectionrefused"));
      for (const name of PAGES_THAT_RAISE_FAILURES) await page.getByRole("link", { name }).first().click();
      await expect(notices).toHaveCount(1);
      await expect(page.getByRole("button", { name: "Dismiss notification" })).toHaveCount(1);
      // It is still one when more requests fail well after the first.
      await page.waitForTimeout(3000);
      await page.getByRole("link", { name: "Compliance Standards" }).first().click();
      await expect(notices).toHaveCount(1);
    });

    await test.step("when the server answers the notice is replaced by a short one", async () => {
      await page.unroute(API_AND_HEALTH);
      await expect(page.getByText("The server is reachable again.")).toBeVisible({ timeout: 40_000 });
      await expect(notices).toHaveCount(0);
      await expect(page.getByText("The server is reachable again.")).toBeHidden({ timeout: 10_000 });
    });
  });

  test("signing out removes the notice and ends the watch", async ({ page }) => {
    await loginAs(page, PERSONAS.orgAdminAlphaBeta.email);
    await page.route(API_AND_HEALTH, (route) => route.abort("connectionrefused"));
    await page.getByRole("link", { name: "Compliance Standards" }).first().click();
    await expect(page.getByText(UNREACHABLE)).toHaveCount(1);
    // The server is back before the sign-in page loads, so only the previous session's notice could still be shown.
    await page.unroute(API_AND_HEALTH);
    await page.getByRole("button", { name: "Sign out" }).click();
    await page.waitForURL(/\/login$/);
    await expect(page.getByText(UNREACHABLE)).toHaveCount(0);
    // Past the first probe: the ended watch announces nothing.
    await page.waitForTimeout(3000);
    await expect(page.getByText("The server is reachable again.")).toHaveCount(0);
  });
});
