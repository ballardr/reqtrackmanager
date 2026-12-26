import { expect, test, type Page } from "@playwright/test";

import { installCleanupHook, selectOrgAdminGroup, selectProjectAdminGroup } from "../../e2e-workflows/helpers";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: Playwright e2e coverage of how the governance configuration screens are arranged: each page or dialog
 * holds headed groups (`HeadedSection`), related fields share a row, and a table's cells name their column on a phone.
 *
 * Each test builds its own disposable org, so none depends on seeded state or on another test having run.
 */

const MODULE_NAME = "Traceability & Governance";

/** @returns The headed group (region) with the given heading, within `scope`. */
const group = (scope: Page | ReturnType<Page["getByRole"]>, name: string) => scope.getByRole("region", { name, exact: true });

test.describe("Governance configuration layout", () => {
  test("a profile's tabs are arranged in headed groups with related fields on one row", async ({ page }) => {
    test.setTimeout(120_000);
    const { org } = await setUpOrg(page, "GovLayout", false, MODULE_NAME);

    await test.step("create an Enforced profile", async () => {
      await page.goto(`/orgs/${org.id}/admin`);
      await selectOrgAdminGroup(page, "Profiles", "Governance");
      await page.getByRole("button", { name: "New profile" }).click();
      const dialog = page.getByRole("dialog", { name: "New profile" });
      await dialog.getByLabel("Name").fill("Layout profile");
      await dialog.getByLabel("Mode").selectOption({ label: "Enforced" });
      await dialog.getByRole("button", { name: "Create" }).click();
      await expect(page.getByRole("heading", { name: "Layout profile" })).toBeVisible();
    });

    await expect(page.getByRole("tab")).toHaveText(["Overview", "Rules", "Matrices", "Approval", "Lifecycle and review", "Baseline", "Required setup"]);

    await test.step("Overview has Details, Reach, Exemptions and Effect on projects, with Name and Mode side by side", async () => {
      for (const name of ["Details", "Reach", "Exemptions", "Effect on projects"]) await expect(group(page, name)).toBeVisible();
      const details = group(page, "Details");
      const nameBox = await details.getByRole("textbox", { name: "Name" }).boundingBox();
      const modeBox = await details.getByRole("combobox", { name: "Mode" }).boundingBox();
      expect(Math.abs(nameBox!.y - modeBox!.y)).toBeLessThan(4);
      await expect(group(page, "Exemptions").getByRole("button", { name: "Add exemption" })).toBeVisible();
    });

    await test.step("Lifecycle has Required states, Skipping steps and Required stage workflow", async () => {
      await page.getByRole("tab", { name: "Lifecycle and review" }).click();
      for (const name of ["Lifecycle", "Review schedules", "Link review"]) await expect(group(page, name)).toBeVisible();
      for (const name of ["Required states", "Skipping steps", "Required stage workflow"]) await expect(group(page, name)).toBeVisible();
    });

    await test.step("Baseline has its groups, and Required fields appears with its Add button once that check is on", async () => {
      await page.getByRole("tab", { name: "Baseline" }).click();
      for (const name of ["When the checks run", "Checks"]) await expect(group(page, name)).toBeVisible();
      await expect(group(page, "Required fields")).toHaveCount(0);
      await group(page, "Checks").getByRole("checkbox", { name: "Required fields" }).check();
      await expect(group(page, "Required fields").getByRole("button", { name: "Add required field" })).toBeVisible();
    });

    await test.step("Required setup holds Required groups as one group whose Add button is in its heading row", async () => {
      await page.getByRole("tab", { name: "Required setup" }).click();
      await expect(group(page, "Required groups").getByRole("button", { name: "Add required group" })).toBeVisible();
    });
  });

  test("the rule dialog groups its fields and a project's table names its columns on a phone", async ({ page }) => {
    test.setTimeout(120_000);
    const { org, project } = await setUpOrg(page, "GovLayoutB", false, MODULE_NAME);

    await test.step("the organisation has one profile so the project's Profiles table has a row", async () => {
      await page.goto(`/orgs/${org.id}/admin`);
      await selectOrgAdminGroup(page, "Profiles", "Governance");
      await page.getByRole("button", { name: "New profile" }).click();
      const dialog = page.getByRole("dialog", { name: "New profile" });
      await dialog.getByLabel("Name").fill("Phone layout profile");
      await dialog.getByRole("button", { name: "Create" }).click();
      await expect(page.getByRole("heading", { name: "Phone layout profile" })).toBeVisible();
    });

    await test.step("the New rule dialog asks in the order a rule is thought of", async () => {
      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Traceability rules", "Governance");
      await page.getByRole("button", { name: /New rule/ }).first().click();
      const dialog = page.getByRole("dialog", { name: "New rule" });
      for (const name of ["1. Which records", "Only some of them", "2. What each one must have", "3. If one does not", "4. Name"]) await expect(group(dialog, name)).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(dialog).toHaveCount(0);
    });

    await test.step("on a phone each cell after the first names its column", async () => {
      await page.setViewportSize({ width: 390, height: 844 });
      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Profiles", "Governance");
      const cell = page.locator('td[data-label="Effect on this project"]').first();
      await expect(cell).toBeVisible();
      const caption = await cell.evaluate((el) => getComputedStyle(el, "::before").content);
      expect(caption).toContain("Effect on this project");
    });
  });
});
