import { expect, test, type Page } from "@playwright/test";

import { deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD } from "../../e2e-workflows/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API = "http://localhost:8000/api/v1";

/** Creates a disposable organisation with an administrator, switches Decision Management on and returns a project and a draft decision. */
async function setUpDecision(page: Page, label: string) {
  const suffix = Date.now();
  const adminEmail = `e2e-dmc-${label}-admin-${suffix}@example.com`;
  const serverToken = (
    await (await page.request.post(`${API}/auth/login`, { data: { email: "admin@example.com", password: "ChangeMe123!" } })).json()
  ).access_token;
  const serverHeaders = { Authorization: `Bearer ${serverToken}` };
  const org = await (await page.request.post(`${API}/orgs`, { headers: serverHeaders, data: { name: `E2E Comments ${label} Org ${suffix}` } })).json();
  deleteOrgOnCleanup({ id: org.id });
  await page.request.post(`${API}/orgs/${org.id}/users`, {
    headers: serverHeaders, data: { email: adminEmail, display_name: `E2E ${label} Admin`, password: PASSWORD, role: "org_admin" },
  });
  await loginAs(page, adminEmail, PASSWORD);
  const adminToken = await page.evaluate(() => localStorage.getItem("reqtrack_token"));
  const adminHeaders = { Authorization: `Bearer ${adminToken}` };
  expect((await page.request.put(`${API}/orgs/${org.id}/modules/decisions`, { headers: adminHeaders, data: { enabled: true } })).ok()).toBeTruthy();
  const project = await (
    await page.request.post(`${API}/projects`, { headers: adminHeaders, data: { organization_id: org.id, name: `E2E Comments ${label} ${suffix}`, summary: "" } })
  ).json();
  const types = await (await page.request.get(`${API}/projects/${project.id}/modules/decisions/decision-types`, { headers: adminHeaders })).json();
  const decision = await (
    await page.request.post(`${API}/projects/${project.id}/modules/decisions`, {
      headers: adminHeaders,
      data: { title: "Pick the message bus", decision_statement: "Use one bus.", decision_type_id: types[0].id },
    })
  ).json();
  return { project, decision, adminHeaders };
}

/**
 * Job to be done: a Decision's discussion is the shared comment system. A comment takes attached files, a person can like
 * it (and take the like back), and its author (or a manager) can delete it with its files after confirming.
 *
 * Uses a disposable organisation with an administrator and Decision Management switched on, set up through the API.
 */
test.describe("Decision Management: comments", () => {
  test("a comment is posted with a file, then deleted after a confirmation", async ({ page }) => {
    const { project, decision, adminHeaders } = await setUpDecision(page, "delete");
    await page.goto(`/projects/${project.id}/modules/decisions/${decision.id}`);

    await test.step("a comment with an attached file appears in the thread", async () => {
      await page.getByRole("textbox", { name: "Add a comment" }).fill("Please review the bus options.");
      await page.getByRole("region", { name: "Comments" }).getByLabel("Attach a file").setInputFiles({
        name: "options.txt", mimeType: "text/plain", buffer: Buffer.from("option list"),
      });
      await page.getByRole("button", { name: "Add comment", exact: true }).click();
      const row = page.locator(".comment-row", { hasText: "Please review the bus options." });
      await expect(row).toBeVisible();
      await expect(row.getByText("options.txt")).toBeVisible();
    });

    await test.step("a like is counted once and can be taken back", async () => {
      const row = page.locator(".comment-row", { hasText: "Please review the bus options." });
      const like = row.getByRole("button", { name: "Like this comment" });
      await like.click();
      await expect(like).toHaveAttribute("aria-pressed", "true");
      await expect(like).toContainText("1");
      await like.click();
      await expect(like).toHaveAttribute("aria-pressed", "false");
      await expect(like).not.toContainText("1");
    });

    await test.step("Delete asks first; cancelling keeps the comment", async () => {
      const row = page.locator(".comment-row", { hasText: "Please review the bus options." });
      await row.getByRole("button", { name: "Delete comment", exact: true }).click();
      const dialog = page.getByRole("dialog", { name: "Delete comment" });
      await dialog.getByRole("button", { name: "Cancel" }).click();
      await expect(row).toBeVisible();
    });

    await test.step("confirming deletes the comment and its file", async () => {
      const row = page.locator(".comment-row", { hasText: "Please review the bus options." });
      await row.getByRole("button", { name: "Delete comment", exact: true }).click();
      await page.getByRole("dialog", { name: "Delete comment" }).getByRole("button", { name: "Delete comment" }).click();
      await expect(page.getByText("Please review the bus options.")).toHaveCount(0);
      const stored = await (await page.request.get(`${API}/projects/${project.id}/modules/decisions/${decision.id}/comments`, { headers: adminHeaders })).json();
      expect(stored).toEqual([]);
    });
  });
});
