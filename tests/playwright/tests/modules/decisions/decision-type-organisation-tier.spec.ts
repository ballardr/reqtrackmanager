import { expect, type Page, test } from "@playwright/test";

import { deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD, selectOrgAdminGroup, selectProjectAdminGroup, setOrgModuleAvailability } from "../../e2e-workflows/helpers";

// Deletes this file's disposable org after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API_BASE_URL = "http://localhost:8000";

/** Type names render as editable `<input>` values (the `DefinitionList` rename field). */
function inputWithValue(page: Page, value: string) {
  return page.locator(`input.input[value="${value}"]:not([placeholder])`);
}

/**
 * Job to be done: an organisation administrator adds a Decision type once, every project of the organisation
 * offers it, a project administrator hides it in one project (existing Decisions keep it, a new Decision cannot
 * pick it, another project is unaffected) and "Add organisation defaults" brings it back. Uses a disposable
 * org, so it neither depends on nor changes shared seed data.
 */
test.describe("Decision Management: organisation Decision types", () => {
  test("adds an organisation type, hides it in one project and adds it back", async ({ page }) => {
    const suffix = Date.now();
    const adminEmail = `e2e-dec-types-admin-${suffix}@example.com`;
    const typeName = `Regulatory ${suffix}`;

    const serverAdminToken = (
      await (await page.request.post(`${API_BASE_URL}/api/v1/auth/login`, {
        data: { email: "admin@example.com", password: "ChangeMe123!" },
      })).json()
    ).access_token;
    const serverAdminHeaders = { Authorization: `Bearer ${serverAdminToken}` };
    const org = await (
      await page.request.post(`${API_BASE_URL}/api/v1/orgs`, { headers: serverAdminHeaders, data: { name: `E2E Decision Types Org ${suffix}` } })
    ).json();
    deleteOrgOnCleanup({ id: org.id });
    await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
      headers: serverAdminHeaders,
      data: { email: adminEmail, display_name: "E2E Decision Types Admin", password: PASSWORD, role: "org_admin" },
    });

    await loginAs(page, adminEmail, PASSWORD);
    const adminToken = await page.evaluate(() => localStorage.getItem("reqtrack_token"));
    const adminHeaders = { Authorization: `Bearer ${adminToken}` };
    const createProject = async (name: string) =>
      (await (await page.request.post(`${API_BASE_URL}/api/v1/projects`, {
        headers: adminHeaders, data: { organization_id: org.id, name, summary: "" },
      })).json()) as { id: string };
    const hidingProject = await createProject(`E2E Decision Types Project ${suffix}`);
    const otherProject = await createProject(`E2E Decision Types Other ${suffix}`);

    await page.goto("/orgs");
    await selectOrgAdminGroup(page, "Modules");
    await setOrgModuleAvailability(page, "Decision Management", "default_on");

    await test.step("the organisation administrator adds a type, seeded types are already listed", async () => {
      await selectOrgAdminGroup(page, "Decision types");
      await expect(inputWithValue(page, "Architecture")).toBeVisible();
      await page.getByRole("button", { name: "Add Decision type" }).click();
      const dialog = page.getByRole("dialog");
      await dialog.getByRole("textbox", { name: "Name" }).fill(typeName);
      await dialog.getByRole("button", { name: "Add", exact: true }).click();
      // The dialog closes once the type is stored; its own field holds the same name until then.
      await expect(dialog).toHaveCount(0);
      await expect(inputWithValue(page, typeName)).toBeVisible();
    });

    const typesOf = async (projectId: string) =>
      (await (await page.request.get(
        `${API_BASE_URL}/api/v1/projects/${projectId}/modules/decisions/decision-types`, { headers: adminHeaders },
      )).json()) as { id: string; name: string }[];

    const decisionTitle = `Existing decision ${suffix}`;
    await test.step("both projects offer it; a Decision uses it before it is hidden", async () => {
      const mine = (await typesOf(hidingProject.id)).find((t) => t.name === typeName);
      expect(mine).toBeTruthy();
      expect((await typesOf(otherProject.id)).map((t) => t.name)).toContain(typeName);
      const created = await page.request.post(`${API_BASE_URL}/api/v1/projects/${hidingProject.id}/modules/decisions`, {
        headers: adminHeaders,
        data: { title: decisionTitle, decision_statement: "Decided.", decision_type_id: mine!.id },
      });
      expect(created.ok(), await created.text()).toBeTruthy();
    });

    await test.step("hide it in one project: confirm, and it leaves the list", async () => {
      await page.goto(`/projects/${hidingProject.id}/admin`);
      await selectProjectAdminGroup(page, "Decision types");
      const row = inputWithValue(page, typeName).locator("xpath=ancestor::div[contains(@class,'definition-grid__row')][1]");
      await row.getByRole("button", { name: "Hide Decision type in this project" }).click();
      await page.getByRole("dialog", { name: `Hide "${typeName}" in this project?` }).getByRole("button", { name: "Hide" }).click();
      await expect(inputWithValue(page, typeName)).toHaveCount(0);
      await expect(page.getByRole("button", { name: "Add organisation defaults (1)" })).toBeVisible();
    });

    await test.step("a new Decision cannot pick it, the existing one keeps it, the other project is unaffected", async () => {
      await page.goto(`/projects/${hidingProject.id}/modules/decisions`);
      await expect(page.getByRole("row", { name: new RegExp(decisionTitle) }).getByText(typeName, { exact: true })).toBeVisible();
      expect((await typesOf(hidingProject.id)).map((t) => t.name)).not.toContain(typeName);
      expect((await typesOf(otherProject.id)).map((t) => t.name)).toContain(typeName);
    });

    await test.step("Add organisation defaults brings it back", async () => {
      await page.goto(`/projects/${hidingProject.id}/admin`);
      await selectProjectAdminGroup(page, "Decision types");
      await page.getByRole("button", { name: "Add organisation defaults (1)" }).click();
      const dialog = page.getByRole("dialog", { name: "Add organisation defaults" });
      await expect(dialog.getByRole("checkbox", { name: typeName })).toBeChecked();
      await dialog.getByRole("button", { name: "Add 1 default" }).click();
      await expect(inputWithValue(page, typeName)).toBeVisible();
      await expect(page.getByRole("button", { name: /Add organisation defaults/ })).toHaveCount(0);
    });
  });
});
