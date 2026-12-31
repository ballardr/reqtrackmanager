import { expect, test } from "@playwright/test";

import {
  apiHeaders,
  deleteOrgOnCleanup,
  installCleanupHook,
  loginAs,
  PASSWORD,
  selectOrgAdminGroup,
  SERVER_ADMIN_LOGIN,
} from "./helpers";

// Deletes this file's disposable organisation after each test.
installCleanupHook();

const apiBaseUrl = "http://localhost:8000";

/**
 * Job to be done: a project manager chooses whether everyone who can view the project sees its members' roles; a viewer
 * sees the roles only when the setting allows it (names, handles and roles, never an email address); an organisation
 * administrator can limit every project to project managers, which overrides the project's choice. Uses a disposable
 * organisation created through the API.
 */
test("the members' roles are visible to viewers only while the project and the organisation allow it", async ({ page }) => {
  const suffix = Date.now();
  const serverHeaders = await apiHeaders(page.request, SERVER_ADMIN_LOGIN.email, SERVER_ADMIN_LOGIN.password);
  const org = await (
    await page.request.post(`${apiBaseUrl}/api/v1/orgs`, { headers: serverHeaders, data: { name: `E2E Role Visibility Org ${suffix}` } })
  ).json();
  deleteOrgOnCleanup({ id: org.id });
  const adminEmail = `e2e-roles-admin-${suffix}@example.com`;
  const viewerEmail = `e2e-roles-viewer-${suffix}@example.com`;
  const userIds: Record<string, string> = {};
  for (const [email, name, role] of [[adminEmail, "Ann Lee", "org_admin"], [viewerEmail, "Bob Ray", "member"]] as const) {
    const created = await page.request.post(`${apiBaseUrl}/api/v1/orgs/${org.id}/users`, {
      headers: serverHeaders, data: { email, display_name: name, password: PASSWORD, role },
    });
    expect(created.status()).toBe(201);
    userIds[email] = (await created.json()).user_id;
  }
  const adminHeaders = await apiHeaders(page.request, adminEmail, PASSWORD);
  const project = await (
    await page.request.post(`${apiBaseUrl}/api/v1/projects`, {
      headers: adminHeaders, data: { organization_id: org.id, name: `E2E Roles Project ${suffix}`, summary: "" },
    })
  ).json();
  const granted = await page.request.post(`${apiBaseUrl}/api/v1/projects/${project.id}/roles`, {
    headers: adminHeaders, data: { user_id: userIds[viewerEmail], role: "member" },
  });
  expect(granted.status()).toBe(204);

  await test.step("by default a viewer sees only a statement that managers see the roles, and no member list", async () => {
    await loginAs(page, viewerEmail, PASSWORD);
    await page.goto(`/projects/${project.id}/admin`);
    await expect(page.getByText(/visible to project managers only/)).toBeVisible();
    await expect(page.getByRole("table", { name: "Project members and their roles" })).toHaveCount(0);
  });

  await test.step("a project manager opens the setting to every project member", async () => {
    await page.context().clearCookies();
    await loginAs(page, adminEmail, PASSWORD);
    await page.goto(`/projects/${project.id}/admin`);
    await expect(page.getByRole("heading", { name: "Who can see members' roles" })).toBeVisible();
    await page.getByRole("combobox", { name: /Members' roles are visible to/ }).selectOption("members");
    await page.getByRole("button", { name: "Save who can see members' roles" }).click();
    await expect(page.getByText("The setting was saved.")).toBeVisible();
  });

  await test.step("the viewer now sees names, handles and roles, and no email address", async () => {
    await page.context().clearCookies();
    await loginAs(page, viewerEmail, PASSWORD);
    await page.goto(`/projects/${project.id}/admin`);
    const members = page.getByRole("table", { name: "Project members and their roles" });
    await expect(members.getByText("Ann Lee")).toBeVisible();
    await expect(members.getByText("Project manager")).toBeVisible();
    await expect(members.getByText("Bob Ray")).toBeVisible();
    await expect(members.getByText(adminEmail)).toHaveCount(0);
    await expect(page.getByRole("columnheader", { name: "Email" })).toHaveCount(0);
  });

  await test.step("an organisation administrator limits every project to project managers", async () => {
    await page.context().clearCookies();
    await loginAs(page, adminEmail, PASSWORD);
    await page.goto("/orgs");
    await selectOrgAdminGroup(page, "Projects");
    await page.getByRole("switch", { name: /Limit every project to project managers/ }).click();
    await page.getByRole("button", { name: "Save who can see members' roles" }).click();
    await expect(page.getByText("The setting was saved.")).toBeVisible();
  });

  await test.step("the viewer is told again, whatever the project chose", async () => {
    await page.context().clearCookies();
    await loginAs(page, viewerEmail, PASSWORD);
    await page.goto(`/projects/${project.id}/admin`);
    await expect(page.getByText(/visible to project managers only/)).toBeVisible();
    await expect(page.getByRole("link", { name: "Project admin" })).toHaveCount(0);
  });
});
