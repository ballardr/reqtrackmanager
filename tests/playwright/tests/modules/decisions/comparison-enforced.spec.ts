import { expect, test } from "@playwright/test";

import { installCleanupHook, promoteTo } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Jobs to be done: an administrator makes an evaluation criterion a rule for every comparison of a type, and a person who compares
 * options cannot leave it out, sees why, and is asked for one that was enforced later before the comparison is concluded.
 */
test("a criterion enforced on a type is locked in its comparisons and asked for before the conclusion", async ({ page }) => {
  // The type is edited twice and the comparison read after each, so the budget covers several screens.
  test.setTimeout(60_000);
  const { org, project, adminHeaders } = await setUpOrg(page, "CmpEnforced", false, "Decision Management");
  const typeName = "Regulated purchase";
  const created = await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/decisions/comparison-types`, {
    headers: adminHeaders, data: { name: typeName },
  });
  expect(created.ok(), await created.text()).toBeTruthy();
  const comparisons = `/projects/${project.id}/modules/decisions/comparisons`;
  const template = page.getByRole("dialog", { name: `Template of ${typeName}` });
  const openTemplate = async () => {
    await page.goto(`/orgs/${org.id}/admin/comparison-types`);
    await page.getByRole("button", { name: `Edit template of ${typeName}` }).click();
  };
  const saveTemplate = async () => {
    await template.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Template updated.")).toBeVisible();
  };

  await test.step("the administrator enforces a criterion", async () => {
    await openTemplate();
    await template.getByRole("radio", { name: "A template", exact: true }).check();
    const first = template.getByRole("region", { name: "Criterion 1" });
    await first.getByLabel("Name").fill("Data location");
    await first.getByLabel("Type", { exact: true }).selectOption({ label: "Pass or Fail" });
    await first.getByRole("checkbox", { name: "Every comparison of this type has it" }).check();
    await saveTemplate();
  });

  await test.step("a comparison created without the template has it", async () => {
    await page.goto(comparisons);
    await page.getByRole("button", { name: "New comparison" }).first().click();
    const form = page.getByRole("dialog", { name: "New comparison" });
    await form.getByRole("textbox", { name: "Title" }).fill("Which archive?");
    await form.getByRole("combobox", { name: "Comparison type" }).selectOption({ label: typeName });
    await form.getByRole("checkbox", { name: "Start with the type's template" }).uncheck();
    await expect(form.getByText("The comparison starts with the enforced criteria only: Data location.")).toBeVisible();
    await form.getByRole("button", { name: "Save", exact: true }).click();
    await page.getByRole("row", { name: /Which archive\?/ }).getByRole("link").first().click();
    await expect(page.getByRole("table", { name: "Evaluation matrix" })).toContainText("Data location");
  });

  await test.step("it cannot be deleted and its fixed settings say why", async () => {
    await expect(page.getByRole("button", { name: `Enforced by ${typeName}` })).toBeVisible();
    await page.getByRole("button", { name: "Actions for Data location" }).click();
    await expect(page.getByRole("menuitem", { name: /^Delete…/ })).toBeDisabled();
    await page.getByRole("menuitem", { name: "Edit…" }).click();
    const dialog = page.getByRole("dialog", { name: "Edit Data location" });
    await expect(dialog.getByLabel("Name", { exact: true })).toBeDisabled();
    await expect(dialog.getByRole("checkbox", { name: "Every option has to meet it" })).toBeDisabled();
    await expect(dialog.getByText(`Enforced by ${typeName}`).first()).toBeVisible();
    await dialog.getByRole("textbox", { name: "Description" }).fill("Where the archive is stored.");
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Criterion updated.")).toBeVisible();
  });

  const address = page.url().split("?")[0];
  await test.step("the administrator enforces another one later", async () => {
    await openTemplate();
    await template.getByRole("button", { name: "Add criterion" }).click();
    const second = template.getByRole("region", { name: "Criterion 2" });
    await second.getByLabel("Name").fill("Exit terms");
    await second.getByRole("checkbox", { name: "Every comparison of this type has it" }).check();
    await saveTemplate();
  });

  await test.step("the conclusion waits until a person applies it", async () => {
    await page.goto(address);
    await expect(page.getByRole("status", { name: "Enforced criteria" })).toContainText("Exit terms");
    await expect(page.getByRole("table", { name: "Evaluation matrix" })).not.toContainText("Exit terms");
    await promoteTo(page, "In progress");
    await promoteTo(page, "Concluded");
    const dialog = page.getByRole("dialog", { name: /^Conclude/ });
    const conclude = dialog.getByRole("button", { name: "Conclude", exact: true });
    await expect(dialog.getByText(/"Exit terms" .* is missing/)).toBeVisible();
    await expect(conclude).toBeDisabled();
    await dialog.getByRole("button", { name: "Apply enforced criteria" }).click();
    await expect(page.getByText("1 criterion added.")).toBeVisible();
    await expect(dialog.getByText(/"Exit terms" .* is missing/)).toHaveCount(0);
    await conclude.click();
    await expect(page.getByText("Comparison concluded as version 1.")).toBeVisible();
    await expect(page.getByRole("status", { name: "Enforced criteria" })).toHaveCount(0);
  });
});
