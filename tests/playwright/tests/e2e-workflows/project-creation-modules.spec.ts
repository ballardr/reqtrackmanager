import { expect, test, type Page } from "@playwright/test";

import { deleteOrgOnCleanup, installCleanupHook, loginAs, logout, PASSWORD, PERSONAS } from "./helpers";

/**
 * Job to be done: a person creating a project chooses the modules it starts with, in a second step of the New project
 * dialog, instead of switching them on afterwards in project administration. The step starts from the organisation's
 * defaults, can be skipped with Create on the Details step, and each choice is checked again by the server.
 *
 * One disposable organisation with its own administrator, with Risk Management available to projects but off by default,
 * deleted after each test.
 */
test.describe("project creation: modules step", () => {
  installCleanupHook();

  const api = "http://localhost:8000/api/v1";
  const switchLabel = "Enable Risk Management for this project";

  async function disposableOrganisation(page: Page) {
    await loginAs(page, PERSONAS.serverAdmin.email);
    const token = await page.evaluate(() => localStorage.getItem("reqtrack_token"));
    const serverHeaders = { Authorization: `Bearer ${token}` };
    const suffix = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
    const created = await (
      await page.request.post(`${api}/orgs`, { headers: serverHeaders, data: { name: `E2E Creation Modules ${suffix}` } })
    ).json();
    deleteOrgOnCleanup({ id: created.id });
    // The organisation's own administrator, so the shared server administrator persona never joins it (other specs count
    // that persona's organisations).
    const email = `e2e-creation-modules-${suffix}@example.com`;
    const user = await page.request.post(`${api}/orgs/${created.id}/users`, {
      headers: serverHeaders, data: { email, display_name: "Creation Modules Admin", password: PASSWORD, role: "org_admin" },
    });
    expect(user.status()).toBe(201);
    await logout(page);
    await loginAs(page, email);
    const adminToken = await page.evaluate(() => localStorage.getItem("reqtrack_token"));
    const enabled = await page.request.put(`${api}/orgs/${created.id}/modules/risk_management`, {
      headers: { Authorization: `Bearer ${adminToken}` }, data: { enabled: true, default_project_enabled: false },
    });
    expect(enabled.status()).toBe(200);
  }

  async function openNewProject(page: Page, name: string) {
    await page.goto("/projects");
    await page.getByRole("button", { name: "New project" }).click();
    const dialog = page.getByRole("dialog", { name: "New project" });
    await dialog.getByLabel("Name", { exact: true }).fill(name);
    return dialog;
  }

  async function projectIdOf(page: Page) {
    await page.waitForURL(/\/projects\/[0-9a-f-]{36}/);
    return page.url().match(/\/projects\/([0-9a-f-]{36})/)![1];
  }

  test("a module switched on in the Modules step is on in the new project", async ({ page }) => {
    await disposableOrganisation(page);
    const dialog = await openNewProject(page, "E2E Modules Chosen");

    await dialog.getByRole("button", { name: "Next" }).click();
    await expect(dialog.getByRole("heading", { name: "Modules" })).toBeVisible();
    const risk = dialog.getByRole("switch", { name: switchLabel });
    await expect(risk).not.toBeChecked();
    await risk.click();
    await expect(risk).toBeChecked();

    // Back keeps the details already typed, and Next keeps the choice.
    await dialog.getByRole("button", { name: "Back" }).click();
    await expect(dialog.getByLabel("Name", { exact: true })).toHaveValue("E2E Modules Chosen");
    await dialog.getByRole("button", { name: "Next" }).click();
    await expect(dialog.getByRole("switch", { name: switchLabel })).toBeChecked();

    await dialog.getByRole("button", { name: "Create" }).click();
    const projectId = await projectIdOf(page);

    await page.goto(`/projects/${projectId}/admin/modules`);
    await expect(page.getByRole("switch", { name: switchLabel })).toBeChecked();
  });

  test("Create on the Details step keeps the organisation's defaults", async ({ page }) => {
    await disposableOrganisation(page);
    const dialog = await openNewProject(page, "E2E Modules Defaults");

    await expect(dialog.getByRole("button", { name: "Next" })).toBeVisible();
    await dialog.getByRole("button", { name: "Create", exact: true }).click();
    const projectId = await projectIdOf(page);

    await page.goto(`/projects/${projectId}/admin/modules`);
    await expect(page.getByRole("switch", { name: switchLabel })).not.toBeChecked();
  });
});
