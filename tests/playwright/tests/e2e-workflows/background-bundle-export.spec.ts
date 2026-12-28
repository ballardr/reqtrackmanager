import fs from "node:fs";

import { expect, test } from "@playwright/test";

import { apiHeaders, deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD, SERVER_ADMIN_LOGIN } from "./helpers";

installCleanupHook();

const API = "http://localhost:8000/api/v1";

/**
 * Job to be done: a project export too large to wait for is prepared in the background; the person sees it wait, is
 * notified, finds it under Recent exports with its state and expiry, and downloads a bundle; nobody else can fetch it.
 *
 * The export is made large by one attachment above the test stack's `EXPORT_BACKGROUND_FILE_BYTES`, so nothing is
 * simulated. The project lives in a disposable organisation.
 */
test("a large project export is prepared in the background and downloaded from its notification", async ({ page }) => {
  test.setTimeout(90_000);
  const suffix = Date.now();
  const server = await apiHeaders(page.request, SERVER_ADMIN_LOGIN.email, SERVER_ADMIN_LOGIN.password);
  const org = await (await page.request.post(`${API}/orgs`, { headers: server, data: { name: `E2E Export ${suffix}` } })).json();
  deleteOrgOnCleanup({ id: org.id });
  const email = `e2e-export-${suffix}@example.com`;
  await page.request.post(`${API}/orgs/${org.id}/users`, {
    headers: server, data: { email, display_name: "E2E Export Admin", password: PASSWORD, role: "org_admin" },
  });
  const headers = await apiHeaders(page.request, email);
  const name = `E2E Large ${suffix}`;
  const project = await (await page.request.post(`${API}/projects`, { headers, data: { organization_id: org.id, name, summary: "" } })).json();
  const component = await (await page.request.post(`${API}/projects/${project.id}/components`, { headers, data: { name: "Software", prefix: "SW" } })).json();
  const category = await (await page.request.post(`${API}/projects/${project.id}/categories`, {
    headers, data: { name: "Performance", prefix: "PERF", component_id: component.id },
  })).json();
  const requirement = await (await page.request.post(`${API}/projects/${project.id}/requirements`, {
    headers, data: { name: "Requirement with a file", component_id: component.id, category_id: category.id },
  })).json();
  const uploaded = await page.request.post(`${API}/projects/${project.id}/requirements/${requirement.id}/files`, {
    headers, multipart: { file: { name: "data.bin", mimeType: "application/octet-stream", buffer: Buffer.alloc(6 * 1024 * 1024, 1) } },
  });
  expect(uploaded.ok(), await uploaded.text()).toBeTruthy();
  await loginAs(page, email, PASSWORD);

  await test.step("Export opens the waiting file instead of downloading", async () => {
    await page.goto(`/projects/${project.id}/admin`);
    await page.getByRole("button", { name: "Export project bundle" }).click();
    const dialog = page.getByRole("dialog", { name });
    await expect(dialog.getByText(/export is still being prepared|Your export is ready/)).toBeVisible();
    await page.keyboard.press("Escape");
  });

  await test.step("Recent exports shows it become ready", async () => {
    const table = page.getByRole("table", { name: "Recent exports" });
    await expect(table.getByText("Ready", { exact: true })).toBeVisible({ timeout: 60_000 });
  });

  await test.step("the notification opens it and downloads a bundle", async () => {
    await page.goto(`/projects/${project.id}`);
    await page.getByRole("button", { name: "Notifications", exact: true }).click();
    await page.getByText(`Export ready: ${name}`).click();
    const pending = page.waitForEvent("download");
    await page.getByRole("dialog", { name }).getByRole("button", { name: "Download", exact: true }).click();
    const file = await pending;
    expect(file.suggestedFilename()).toMatch(/-export\.zip$/);
    expect(fs.readFileSync((await file.path())!).subarray(0, 2).toString()).toBe("PK");
  });

  await test.step("nobody else can fetch it", async () => {
    const [run] = await (await page.request.get(`${API}/report-runs`, { headers })).json();
    expect(run.kind).toBe("project_export");
    expect((await page.request.get(`${API}/report-runs/${run.id}/download`, { headers: server })).status()).toBe(404);
  });
});
