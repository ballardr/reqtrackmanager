import { expect, test } from "@playwright/test";

import { deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD, selectProjectAdminGroup } from "./helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const apiBaseUrl = "http://localhost:8000";

/**
 * Job to be done: a person who gives a record a name it cannot have is told which field is wrong and why, in a sentence,
 * and corrects it without typing the form again.
 *
 * Covers: a name longer than its limit refused in the New action type dialog, the dialog staying open
 * with what was typed, and the corrected name being stored without the spaces around it.
 *
 * The test builds its own organisation, so it does not depend on state left by another test.
 */
test("a name that is too long is refused with a sentence and can be corrected in the same dialog", async ({ page, request }) => {
  const suffix = `${Date.now()}${Math.floor(Math.random() * 1000)}`;
  const adminEmail = `e2e-names-${suffix}@example.com`;
  const signIn = async (email: string, password: string) => {
    const response = await request.post(`${apiBaseUrl}/api/v1/auth/login`, { data: { email, password } });
    return { Authorization: `Bearer ${(await response.json()).access_token}` };
  };
  const serverHeaders = await signIn("admin@example.com", "ChangeMe123!");
  const org = await (await request.post(`${apiBaseUrl}/api/v1/orgs`, { headers: serverHeaders, data: { name: `Names ${suffix}` } })).json();
  deleteOrgOnCleanup({ id: org.id });
  await request.post(`${apiBaseUrl}/api/v1/orgs/${org.id}/users`, {
    headers: serverHeaders, data: { email: adminEmail, display_name: "E2E Names Admin", password: PASSWORD, role: "org_admin" },
  });
  const headers = await signIn(adminEmail, PASSWORD);
  const project = await (
    await request.post(`${apiBaseUrl}/api/v1/projects`, { headers, data: { organization_id: org.id, name: "Names Project", summary: "" } })
  ).json();

  await loginAs(page, adminEmail);
  await page.goto(`/projects/${project.id}/admin`);
  await selectProjectAdminGroup(page, "Fields & actions");
  await page.getByRole("button", { name: "New action type", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "New action type", exact: true });
  const name = dialog.getByLabel("Name", { exact: true });
  const add = dialog.getByRole("button", { name: "Add", exact: true });

  await name.fill("x".repeat(101));
  await add.click();
  await expect(page.getByText("Name can have at most 100 characters.").first()).toBeVisible();
  await expect(page.getByText("string_too_long")).toHaveCount(0);
  await expect(name).toHaveValue("x".repeat(101));

  await name.fill("  Walkthrough  ");
  await add.click();
  await expect(dialog).toHaveCount(0);
  const types = await (await request.get(`${apiBaseUrl}/api/v1/projects/${project.id}/action-types`, { headers })).json();
  expect(types.map((t: { name: string }) => t.name)).toContain("Walkthrough");
});
