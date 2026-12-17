import type { Page } from "@playwright/test";

/**
 * Opens every folded axis block in a scoring editor's Levels section. Each axis block is folded until opened
 * (`ScoringAxisLevels`), so a spec that reads or edits a level opens the blocks first. Safe to call when none are folded.
 */
export async function expandScoringLevels(page: Page): Promise<void> {
  // The editor shows a spinner until the scheme has loaded, so wait for its Levels block first.
  await page.getByRole("heading", { name: "Levels", exact: true }).waitFor();
  const levels = page.locator("section").filter({ has: page.getByRole("heading", { name: "Levels", exact: true }) }).last();
  const folded = levels.locator("[role=button][aria-expanded=false]");
  while ((await folded.count()) > 0) await folded.first().click();
}
