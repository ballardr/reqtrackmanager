import { expect, test } from "@playwright/test";

import { apiHeaders, deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD, selectProjectAdminGroup, SERVER_ADMIN_LOGIN } from "./helpers";

// Deletes this file's disposable organisation after each test.
installCleanupHook();

const apiBaseUrl = "http://localhost:8000";

/**
 * Job to be done: a project manager looking for where project groups are created finds the way from the Members tab,
 * whether through the tab's actions menu or the Add member dialog, and the whole-list conversion of inherited access is a
 * row of that menu rather than a button beside the table. Uses a disposable organisation created through the API.
 */
test("the Members tab leads to the Groups tab from its menu and from a search that matches nothing", async ({ page }) => {
  const suffix = Date.now();
  const serverHeaders = await apiHeaders(page.request, SERVER_ADMIN_LOGIN.email, SERVER_ADMIN_LOGIN.password);
  const org = await (
    await page.request.post(`${apiBaseUrl}/api/v1/orgs`, { headers: serverHeaders, data: { name: `E2E Members Menu Org ${suffix}` } })
  ).json();
  deleteOrgOnCleanup({ id: org.id });
  const adminEmail = `e2e-members-menu-${suffix}@example.com`;
  const created = await page.request.post(`${apiBaseUrl}/api/v1/orgs/${org.id}/users`, {
    headers: serverHeaders, data: { email: adminEmail, display_name: "Mia Hart", password: PASSWORD, role: "org_admin" },
  });
  expect(created.status()).toBe(201);
  const adminHeaders = await apiHeaders(page.request, adminEmail, PASSWORD);
  const project = await (
    await page.request.post(`${apiBaseUrl}/api/v1/projects`, {
      headers: adminHeaders, data: { organization_id: org.id, name: `E2E Members Menu Project ${suffix}`, summary: "" },
    })
  ).json();

  await loginAs(page, adminEmail, PASSWORD);
  await page.goto(`/projects/${project.id}/admin`);

  await test.step("the role visibility setting is on the Settings tab, not the Members tab", async () => {
    await expect(page.getByRole("heading", { name: "Who can see members' roles" })).toBeVisible();
    await selectProjectAdminGroup(page, "Members");
    await expect(page.getByRole("button", { name: "Add member" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Who can see members' roles" })).toHaveCount(0);
  });

  await test.step("the conversion is a menu row that asks before it acts; declining changes nothing", async () => {
    await expect(page.getByRole("button", { name: "Convert all inherited access to direct roles" })).toHaveCount(0);
    await page.getByRole("button", { name: "List actions" }).click();
    await page.getByRole("menuitem", { name: "Convert all inherited access to direct roles" }).click();
    const confirm = page.getByRole("dialog", { name: "Convert inherited access to direct roles?" });
    await expect(confirm).toBeVisible();
    await confirm.getByRole("button", { name: "Cancel" }).click();
    await expect(confirm).toHaveCount(0);
  });

  await test.step("Manage groups opens the Groups tab", async () => {
    await page.getByRole("button", { name: "List actions" }).click();
    await page.getByRole("menuitem", { name: "Manage groups" }).click();
    await expect(page).toHaveURL(/\/admin\/groups$/);
    await expect(page.getByRole("button", { name: "New group" })).toBeVisible();
  });

  await test.step("a search that matches nothing names where groups are created, and the link goes there", async () => {
    await selectProjectAdminGroup(page, "Members");
    await page.getByRole("button", { name: "Add member" }).click();
    const dialog = page.getByRole("dialog", { name: "Add member" });
    await dialog.getByPlaceholder("Type a name to add, or an email to invite…").fill("Zzzz Nobody");
    await expect(dialog.getByText(/No person or group matches/)).toBeVisible();
    await dialog.getByRole("link", { name: "Project administration, Groups" }).click();
    await expect(dialog).toHaveCount(0);
    await expect(page).toHaveURL(/\/admin\/groups$/);
    await expect(page.getByRole("button", { name: "New group" })).toBeVisible();
  });
});
