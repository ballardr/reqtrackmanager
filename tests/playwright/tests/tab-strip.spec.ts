import { expect, test } from "@playwright/test";

import { installCleanupHook, selectOrgAdminGroup } from "./e2e-workflows/helpers";
import { setUpOrg } from "./modules/stakeholders/helpers";

/**
 * Job to be done: a person reaches every tab of a page that has more tabs than fit, on one line. A governance profile's
 * page has seven tabs; at tablet and phone widths the strip scrolls sideways, draws an arrow at each edge with tabs beyond
 * it, keeps the selected tab in view and never widens the page (docs/ux-style-guide.md, "Pattern: Tabs").
 *
 * Builds its own disposable organisation and profile.
 */
installCleanupHook();

const MODULE_NAME = "Traceability & Governance";

test("a governance profile's tabs stay on one line and scroll to the last", async ({ page }) => {
  const { org } = await setUpOrg(page, "TabStrip", false, MODULE_NAME);
  const name = `Tabs ${Date.now()}`;
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto(`/orgs/${org.id}/admin`);
  await selectOrgAdminGroup(page, "Profiles", "Governance");
  await page.getByRole("button", { name: "New profile" }).click();
  const dialog = page.getByRole("dialog", { name: "New profile" });
  await dialog.getByLabel("Name").fill(name);
  await dialog.getByLabel("Mode").selectOption({ label: "Default" });
  await dialog.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("heading", { name })).toBeVisible();

  const tabs = page.getByRole("tab");
  const earlier = page.getByRole("button", { name: "Show earlier tabs" });
  const later = page.getByRole("button", { name: "Show later tabs" });
  const last = page.getByRole("tab", { name: "Required setup" });
  const oneLine = async () => new Set(await tabs.evaluateAll((all) => all.map((tab) => Math.round(tab.getBoundingClientRect().top)))).size;
  const pageOverflow = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

  for (const width of [700, 390]) {
    await page.setViewportSize({ width, height: 800 });
    await page.getByRole("tab", { name: "Overview" }).click();
    await expect(later).toBeVisible();
    await expect(earlier).toHaveCount(0);
    expect(await oneLine()).toBe(1);
    expect(await pageOverflow()).toBeLessThanOrEqual(0);

    // The arrows alone reach the far end.
    await expect(async () => {
      if (await later.isVisible()) await later.click();
      await expect(later).toHaveCount(0, { timeout: 1000 });
    }).toPass();
    await expect(earlier).toBeVisible();
    await expect(last).toBeInViewport({ ratio: 1 });
    await last.click();
    await expect(last).toHaveAttribute("aria-selected", "true");
  }

  // A tab named by the address is brought into view on load.
  await page.reload();
  await expect(last).toHaveAttribute("aria-selected", "true");
  await expect(last).toBeInViewport({ ratio: 1 });
  await expect(earlier).toBeVisible();
});
