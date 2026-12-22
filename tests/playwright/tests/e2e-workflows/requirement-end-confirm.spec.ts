import { expect, test } from "@playwright/test";

import {
  abandonRecord, chooseRecordAction, expectCurrentStep, loginAs, openProject, openRequirementByName, PERSONAS, PROJECT_NAMES,
} from "./helpers";

/**
 * Abandoning a requirement opens the shared Abandon dialog (style guide "Pattern: end states"). This proves both halves:
 * cancelling leaves the requirement untouched, confirming with a reason abandons it and leaves it reachable through the
 * list's "Include ended" filter.
 *
 * Creates its own throwaway requirement rather than reusing seeded data, since other specs depend on the seeded
 * requirements staying in force.
 */
test.describe("requirement end: Abandon dialog", () => {
  test("cancel leaves it a draft; confirm abandons it", async ({ page }) => {
    await loginAs(page, PERSONAS.orgAdminAlphaBeta.email);
    await page.goto("/projects");
    await openProject(page, PROJECT_NAMES.alpha1);
    await page.getByRole("link", { name: "Requirements", exact: true }).click();

    const name = `E2E Abandon Confirm ${Date.now()}`;
    await page.getByRole("button", { name: "New requirement" }).click();
    await page.getByPlaceholder("Name", { exact: true }).fill(name);
    await page.getByRole("button", { name: "Create", exact: true }).click();
    await openRequirementByName(page, name);

    await test.step("cancelling the dialog leaves the requirement in place", async () => {
      await chooseRecordAction(page, "Requirement", "Abandon");
      const dialog = page.getByRole("dialog", { name: "Abandon this requirement" });
      await expect(dialog).toBeVisible();
      await dialog.getByRole("button", { name: "Cancel" }).click();
      await expect(dialog).not.toBeVisible();
      await expectCurrentStep(page, "Draft");
    });

    await test.step("confirming with a reason abandons it", async () => {
      await abandonRecord(page, "Requirement", "Not needed", { note: "Superseded by the platform requirement." });
      await expectCurrentStep(page, "Abandoned");
      await expect(page.getByTestId("record-outcome")).toContainText("Abandoned (Not needed)");
    });

    await test.step("it leaves the default list and is reachable through Include ended", async () => {
      await page.getByRole("link", { name: "Requirements", exact: true }).click();
      await page.getByPlaceholder("Search by name or ID").fill(name);
      await expect(page.getByText(name)).not.toBeVisible();
      await page.getByLabel("Include ended").check();
      await expect(page.getByRole("link", { name })).toBeVisible();
    });
  });
});
