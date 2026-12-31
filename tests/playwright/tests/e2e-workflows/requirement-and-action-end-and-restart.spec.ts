import { expect, test } from "@playwright/test";

import {
  abandonRecord, chooseRecordAction, expectCurrentStep, loginAs, openProject, openRequirementByName, PERSONAS, PROJECT_NAMES,
  recordActionNames, withdrawRecord,
} from "./helpers";

/**
 * The restart counterpart to `requirement-end-confirm.spec.ts`. Covers the end-then-return round trip for a requirement
 * and an action: a requirement is abandoned and restarted as the same draft; an action is withdrawn (read-only, listed
 * only through "Include ended") and reinstated.
 *
 * Creates its own throwaway requirement and action rather than reusing seeded data: a spec that ends a record must own a
 * fixture nobody else touches.
 */
test.describe("requirement and action end and return", () => {
  test("abandoning a requirement, then restarting it, returns it to a draft", async ({ page }) => {
    const name = `E2E Restart Requirement ${Date.now()}`;

    await loginAs(page, PERSONAS.orgAdminAlphaBeta.email);
    await openProject(page, PROJECT_NAMES.alpha1);
    await page.getByRole("link", { name: "Requirements", exact: true }).click();

    await test.step("create a throwaway requirement", async () => {
      await page.getByRole("button", { name: "New requirement" }).click();
      await page.getByPlaceholder("Name", { exact: true }).fill(name);
      await page.getByRole("button", { name: "Create", exact: true }).click();
      await page.getByPlaceholder("Search by name or ID").fill(name);
      await expect(page.getByText(name)).toBeVisible();
    });

    await test.step("abandon it: the detail page offers Restart, not Abandon", async () => {
      await openRequirementByName(page, name);
      await abandonRecord(page, "Requirement", "Not needed");
      await expectCurrentStep(page, "Abandoned");
      await expect.poll(() => recordActionNames(page, "Requirement")).toContain("Restart");
      await expect.poll(() => recordActionNames(page, "Requirement")).not.toContain("Abandon");
    });

    await test.step("restarting returns the same requirement to Draft", async () => {
      await chooseRecordAction(page, "Requirement", "Restart");
      const dialog = page.getByRole("dialog", { name: "Restart this requirement?" });
      await dialog.getByLabel("Comment").fill("Needed after all.");
      await dialog.getByRole("button", { name: "Restart", exact: true }).click();
      await expectCurrentStep(page, "Draft");
      await expect.poll(() => recordActionNames(page, "Requirement")).toContain("Abandon");
    });

    await test.step("it is in the default requirements list again", async () => {
      await page.getByRole("link", { name: "Requirements", exact: true }).click();
      await expect(page.getByLabel("Include ended")).not.toBeChecked();
      await page.getByPlaceholder("Search by name or ID").fill(name);
      await expect(page.getByText(name)).toBeVisible();
    });
  });

  test("withdrawing an action, then reinstating it, returns it to the active list", async ({ page }) => {
    const title = `E2E Reinstate Action ${Date.now()}`;

    await loginAs(page, PERSONAS.orgAdminAlphaBeta.email);
    await openProject(page, PROJECT_NAMES.alpha1);
    await page.getByRole("link", { name: "Actions", exact: true }).click();

    await test.step("create a throwaway action", async () => {
      await page.getByRole("button", { name: "New action" }).click();
      await page.getByLabel("Title").fill(title);
      await page.getByRole("button", { name: "Create", exact: true }).click();
      await expect(page.getByText(/Action( \S+-\d+)? created/)).toBeVisible();
      await expect(page.getByRole("link", { name: title })).toBeVisible();
    });

    await test.step("withdraw it: the detail page goes read-only in place", async () => {
      await page.getByRole("link", { name: title }).click();
      await withdrawRecord(page, "Action", "Retired");
      await expectCurrentStep(page, "Withdrawn");
      await expect(page.getByLabel("Title")).toBeDisabled();
      await expect.poll(() => recordActionNames(page, "Action")).toContain("Reinstate");
    });

    await test.step("it leaves the default Actions list but is reachable through Include ended", async () => {
      await page.getByRole("link", { name: "Actions", exact: true }).click();
      await expect(page.getByRole("link", { name: title })).not.toBeVisible();
      await page.getByLabel("Include ended").check();
      await expect(page.locator("tr", { hasText: title }).getByText("Withdrawn", { exact: true })).toBeVisible();
      await page.getByRole("link", { name: title }).click();
    });

    await test.step("reinstating makes the fields editable again", async () => {
      await chooseRecordAction(page, "Action", "Reinstate");
      const dialog = page.getByRole("dialog", { name: "Reinstate this action?" });
      await dialog.getByLabel("Comment").fill("Still needed.");
      await dialog.getByRole("button", { name: "Reinstate", exact: true }).click();
      await expect(page.getByLabel("Title")).toBeEnabled();
      await expect.poll(() => recordActionNames(page, "Action")).toContain("Withdraw");
    });
  });
});
