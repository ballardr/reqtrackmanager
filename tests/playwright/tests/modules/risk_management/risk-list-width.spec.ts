import { expect, test } from "@playwright/test";

import { chooseColumn } from "../../columnChooser";
import { installCleanupHook } from "../../e2e-workflows/helpers";
import { createRisk, setUpOrg } from "./helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/** The floor of a list's name column, 16rem. */
const NAME_FLOOR_PX = 256;

/**
 * Job to be done: the Risks register is read by its titles, so the title keeps a readable width on an ordinary desktop
 * window whatever the other columns need, and the combined Rating column is there for a person who wants it.
 */
test.describe("Risks register: readable titles", () => {
  test("the title keeps its width at 1440 and 1920 pixels, and Rating is an optional column", async ({ page }) => {
    const { suffix, project, adminHeaders } = await setUpOrg(page, "RiskWidth");
    const title = `Loss of the primary supply feed during commissioning delays the integration campaign ${suffix}`;
    await createRisk(page, project.id, adminHeaders, { title });
    const heading = page.getByRole("columnheader", { name: /^Title/ });

    for (const width of [1440, 1920]) {
      await test.step(`${width} pixels`, async () => {
        await page.setViewportSize({ width, height: 900 });
        await page.goto(`/projects/${project.id}/modules/risk_management/risks`);
        await expect(page.getByText(title)).toBeVisible();
        expect((await heading.boundingBox())!.width).toBeGreaterThanOrEqual(NAME_FLOOR_PX);
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        expect(overflow).toBeLessThanOrEqual(0);
      });
    }

    await test.step("Rating is off until the person chooses it", async () => {
      const rating = page.getByRole("columnheader", { name: /^Rating/ });
      await expect(rating).toHaveCount(0);
      await chooseColumn(page, "Rating");
      await expect(rating).toBeVisible();
      expect((await heading.boundingBox())!.width).toBeGreaterThanOrEqual(NAME_FLOOR_PX);
    });
  });
});
