/**
 * Shared Playwright helper for the specifications that open every screen a module registers.
 *
 * `scripts/check_route_specs.py` fails a registered screen (a module route, an administration section or an organisation
 * resource section) that no specification opens. A section is a menu entry of a settings page, so it is opened by its
 * address and recognised by the highlighted menu entry; `expectScreenOpens` does both and fails on a server error or an
 * uncaught page error while the screen loads, which a screen that renders nothing would otherwise hide.
 */
import { expect, type Page, type Response } from "@playwright/test";

/** The text with every regular-expression metacharacter escaped. */
function escaped(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/**
 * Opens a menu-addressed screen and checks that it is the one shown.
 *
 * Passes when the address is kept (not redirected to another section), the menu entry named `label` is the current page,
 * and no API call answered with an error status and no uncaught error was raised while the screen loaded.
 *
 * @param page The page to navigate.
 * @param address The screen's address, for example `/orgs/<id>/admin/decision-types`.
 * @param label The menu entry's visible name, as the module registers it.
 */
export async function expectScreenOpens(page: Page, address: string, label: string): Promise<void> {
  const failures: string[] = [];
  const onResponse = (response: Response) => {
    if (response.url().includes("/api/") && response.status() >= 400) {
      failures.push(`${response.status()} ${response.request().method()} ${response.url()}`);
    }
  };
  const onError = (error: Error) => failures.push(`page error: ${error.message}`);
  page.on("response", onResponse);
  page.on("pageerror", onError);
  try {
    await page.goto(address);
    await expect(page).toHaveURL(new RegExp(`${escaped(address)}(\\?.*)?$`));
    await expect(
      page.locator('a[aria-current="page"]').filter({ hasText: new RegExp(`^\\s*${escaped(label)}\\s*$`) }),
    ).toBeVisible();
    // Late requests of the screen's panels count too; the load is over when the network is quiet.
    await page.waitForLoadState("networkidle");
  } catch (error) {
    // A screen that never shows is usually one whose data call failed, so the failed calls are part of the report.
    if (failures.length > 0) throw new Error(`${(error as Error).message}\nAPI errors while loading ${address}:\n${failures.join("\n")}`);
    throw error;
  } finally {
    page.off("response", onResponse);
    page.off("pageerror", onError);
  }
  expect(failures, `${address} loaded with errors`).toEqual([]);
}
