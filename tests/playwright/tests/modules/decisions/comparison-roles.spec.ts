import { expect, test } from "@playwright/test";

import { installCleanupHook, PASSWORD } from "../../e2e-workflows/helpers";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API_BASE_URL = "http://localhost:8000";

/**
 * Jobs to be done: a project manager sees which comparison role a Decision role also gives a member, and what gives it;
 * an organisation that uses only one part of Decision Management is not offered the settings of the other.
 *
 * Each test builds its own disposable organisation (see `../stakeholders/helpers.ts`), so none depends on seeded state.
 */
test.describe("Decisions: comparison roles and the two parts", () => {
  test("a Decision Owner is shown as a Comparison Lead through Decision roles until the link is switched off", async ({ page }) => {
    const { org, project, adminHeaders } = await setUpOrg(page, "CmpRoles", false, "Decision Management");
    const name = `Owner ${org.id.slice(0, 8)}`;
    const user = await (await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
      headers: adminHeaders, data: { email: `cmp-owner-${org.id}@example.com`, display_name: name, password: PASSWORD, role: "member" },
    })).json();
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}`;
    const member = await page.request.post(`${base}/roles`, { headers: adminHeaders, data: { user_id: user.user_id ?? user.id, role: "member" } });
    expect(member.ok(), await member.text()).toBeTruthy();

    await page.goto(`/projects/${project.id}/admin/members`);
    const roles = page.getByRole("group", { name: `${name}'s roles` });
    const lead = roles.getByRole("checkbox", { name: /Comparison Lead/ });
    await page.getByRole("button", { name: `${name}'s roles` }).click();
    await expect(lead).not.toBeChecked();
    await roles.getByRole("checkbox", { name: `Grant Decision Owner to ${name}` }).click();

    await expect(roles.getByText("Comparison Lead (through Decision roles)")).toBeVisible();
    await expect(lead).toBeChecked();
    await expect(lead).toBeDisabled();

    const off = await page.request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/module-role-links/decisions/decision_roles`, {
      headers: adminHeaders, data: { enabled: false },
    });
    expect(off.ok(), await off.text()).toBeTruthy();
    await page.reload();
    await page.getByRole("button", { name: `${name}'s roles` }).click();
    await expect(roles.getByRole("checkbox", { name: `Revoke Decision Owner from ${name}` })).toBeChecked();
    await expect(lead).not.toBeChecked();
    await expect(lead).toBeEnabled();
  });

  test("with Decisions switched off, its navigation and settings are not offered", async ({ page }) => {
    const { org, project, adminHeaders } = await setUpOrg(page, "CmpParts", false, "Decision Management");
    await page.goto(`/projects/${project.id}/admin/decision-types`);
    await expect(page.getByRole("link", { name: "Decision types" })).toBeVisible();
    await expect(page.getByRole("navigation").getByRole("link", { name: "Decisions", exact: true })).toBeVisible();

    const off = await page.request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/decisions/subcomponents/decision`, {
      headers: adminHeaders, data: { enabled: false },
    });
    expect(off.ok(), await off.text()).toBeTruthy();

    await page.goto(`/projects/${project.id}/admin`);
    await expect(page.getByRole("link", { name: "Modules" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Decision types" })).toHaveCount(0);
    await expect(page.getByRole("navigation").getByRole("link", { name: "Decisions", exact: true })).toHaveCount(0);
    await page.goto(`/orgs/${org.id}/admin`);
    await expect(page.getByRole("link", { name: "Modules" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Decision types" })).toHaveCount(0);
  });
});
