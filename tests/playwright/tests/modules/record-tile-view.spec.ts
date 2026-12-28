import { expect, test } from "@playwright/test";

import { installCleanupHook } from "../e2e-workflows/helpers";
import { setUpOrg } from "./stakeholders/helpers";

// Deletes this file's disposable organisation after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API = "http://localhost:8000/api/v1";

/**
 * Job to be done: a person who scans a record list as tiles switches the view once and finds it the same way next time,
 * keeps their selection and still opens a record; a wide window is used in full and no code is broken over two lines.
 *
 * Builds its own organisation with a project of two elements in System Architecture.
 */
test("a record list is shown as tiles, remembers the choice and fills a wide window", async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 1000 });
  const { project, adminHeaders } = await setUpOrg(page, "TileView", false, "System Architecture");
  const base = `${API}/projects/${project.id}/modules/architecture`;
  const types: { id: string }[] = await (await page.request.get(`${base}/element-types`, { headers: adminHeaders })).json();
  for (const name of ["Flight controller", "Ground station with a long name that needs more than one line of the title"]) {
    const made = await page.request.post(`${base}/elements`, { headers: adminHeaders, data: { name, element_type_id: types[0].id } });
    expect(made.ok()).toBeTruthy();
  }
  const address = `/projects/${project.id}/modules/architecture?tab=elements`;
  const table = page.getByRole("table", { name: "Elements" });
  const tiles = page.getByRole("group", { name: "Elements" });

  await test.step("the table is the default, wider than the former 1200px limit, with each code on one line", async () => {
    await page.goto(address);
    await expect(table.getByRole("cell", { name: "Flight controller", exact: true })).toBeVisible();
    // The table fills what the filter panel (240px), the gap and the page's own margins leave of the main column.
    const main = (await page.getByRole("main").boundingBox())!;
    const box = (await table.boundingBox())!;
    expect(main.width - box.width).toBeLessThan(340);
    expect(main.width).toBeGreaterThan(1300);
    const lines = await table.getByRole("link", { name: /ELM-\d+$/ }).evaluateAll((links) => links.map((link) => link.getClientRects().length));
    expect(lines).toEqual([1, 1]);
  });

  await test.step("a selection made in the table holds in the tiles", async () => {
    await table.getByRole("checkbox", { name: "Select ELM-001" }).check();
    await page.getByRole("button", { name: "Tile view" }).click();
    await expect(table).toHaveCount(0);
    await expect(tiles.getByRole("checkbox", { name: "Select ELM-001" })).toBeChecked();
    await expect(tiles.getByRole("checkbox", { name: "Select ELM-002" })).not.toBeChecked();
    await expect(page.getByText("1 selected")).toBeVisible();
  });

  await test.step("the choice is remembered on this page", async () => {
    // The preference is saved a moment after the click; the reload must read the stored one.
    await expect.poll(async () => JSON.stringify(await (await page.request.get(`${API}/auth/me`, { headers: adminHeaders })).json()))
      .toContain('"view_mode:architecture.elements":"tiles"');
    await page.reload();
    await expect(tiles.getByRole("link", { name: "Flight controller" })).toBeVisible();
  });

  await test.step("tiles stay inside a phone-width window and open the record", async () => {
    await page.setViewportSize({ width: 375, height: 800 });
    await expect(tiles).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
    await tiles.getByRole("link", { name: "Flight controller" }).click();
    await expect(page.getByRole("heading", { name: /Flight controller/ })).toBeVisible();
  });
});
