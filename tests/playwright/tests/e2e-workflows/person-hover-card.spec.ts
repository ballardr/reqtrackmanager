import { expect, test } from "@playwright/test";

import {
  apiHeaders,
  deleteOrgOnCleanup,
  installCleanupHook,
  loginAs,
  PASSWORD,
  selectOrgAdminGroup,
  selectProjectAdminGroup,
  SERVER_ADMIN_LOGIN,
} from "./helpers";

// Deletes this file's disposable organisation after each test.
installCleanupHook();

const apiBaseUrl = "http://localhost:8000";

/**
 * Job to be done: a person's name opens a card with their handle and email address on the organisation's Users list,
 * and with their project roles in the project's member table; it opens on hover and on keyboard focus, and Escape closes
 * it. Uses a disposable organisation created through the API.
 */
test("a person's name opens a card with the details the viewer may see", async ({ page }) => {
  const suffix = Date.now();
  const serverHeaders = await apiHeaders(page.request, SERVER_ADMIN_LOGIN.email, SERVER_ADMIN_LOGIN.password);
  const org = await (
    await page.request.post(`${apiBaseUrl}/api/v1/orgs`, { headers: serverHeaders, data: { name: `E2E Person Card Org ${suffix}` } })
  ).json();
  deleteOrgOnCleanup({ id: org.id });
  const adminEmail = `e2e-card-admin-${suffix}@example.com`;
  const memberEmail = `e2e-card-member-${suffix}@example.com`;
  const userIds: Record<string, string> = {};
  for (const [email, name, role] of [[adminEmail, "Ann Lee", "org_admin"], [memberEmail, "Bob Ray", "member"]] as const) {
    const created = await page.request.post(`${apiBaseUrl}/api/v1/orgs/${org.id}/users`, {
      headers: serverHeaders, data: { email, display_name: name, password: PASSWORD, role },
    });
    expect(created.status()).toBe(201);
    userIds[email] = (await created.json()).user_id;
  }
  const adminHeaders = await apiHeaders(page.request, adminEmail, PASSWORD);
  const project = await (
    await page.request.post(`${apiBaseUrl}/api/v1/projects`, {
      headers: adminHeaders, data: { organization_id: org.id, name: `E2E Card Project ${suffix}`, summary: "" },
    })
  ).json();
  const granted = await page.request.post(`${apiBaseUrl}/api/v1/projects/${project.id}/roles`, {
    headers: adminHeaders, data: { user_id: userIds[memberEmail], role: "stakeholder" },
  });
  expect(granted.status()).toBe(204);

  await loginAs(page, adminEmail, PASSWORD);

  await test.step("hovering a name on the organisation's Users list opens the card with handle and email", async () => {
    await page.goto("/orgs");
    await selectOrgAdminGroup(page, "Users");
    const users = page.getByRole("table").filter({ hasText: "Email" }).first();
    await users.getByText("Bob Ray", { exact: true }).hover();
    const card = page.getByRole("tooltip").filter({ hasText: "Handle" });
    await expect(card).toContainText("@rayb");
    await expect(card).toContainText(memberEmail);
    await expect(card).not.toContainText("Project roles");
  });

  await test.step("in a project the card adds the person's project roles, and Escape closes it", async () => {
    await page.goto(`/projects/${project.id}/admin`);
    await selectProjectAdminGroup(page, "Members");
    const members = page.getByRole("table", { name: "Members", exact: true });
    const name = members.locator(".person-trigger", { hasText: "Bob Ray" });
    await name.hover();
    const card = page.getByRole("tooltip").filter({ hasText: "Project roles" });
    await expect(card).toContainText("Stakeholder");
    await page.keyboard.press("Escape");
    await expect(card).toHaveCount(0);
  });

  await test.step("keyboard focus on a name opens the card too", async () => {
    const trigger = page.locator(".person-trigger", { hasText: "Bob Ray" }).first();
    await trigger.focus();
    await expect(page.getByRole("tooltip").filter({ hasText: "Project roles" })).toBeVisible();
    await trigger.blur();
    await expect(page.getByRole("tooltip").filter({ hasText: "Project roles" })).toHaveCount(0);
  });
});
