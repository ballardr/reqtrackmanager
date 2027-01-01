import { expect, test } from "@playwright/test";

import { chooseRecordAction, installCleanupHook } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Jobs to be done: an administrator sets the criteria a type of comparison starts with, decides what a concluded comparison
 * counts as and which roles are linked, and an organisation that uses only one part of Decision Management sees only that part.
 *
 * Each test builds its own disposable organisation (see `../stakeholders/helpers.ts`), so none depends on seeded state.
 */
test.describe("Decisions: options comparison administration", () => {
  test("an organisation template reaches the project, and a comparison can replace it there", async ({ page }) => {
    // The template is edited at both levels and used twice, so the budget covers four screens.
    test.setTimeout(60_000);
    const { org, project, adminHeaders } = await setUpOrg(page, "CmpTemplate", false, "Decision Management");
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}/modules/decisions`;
    const typeName = "Exit plan";
    const created = await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/decisions/comparison-types`, {
      headers: adminHeaders, data: { name: typeName },
    });
    expect(created.ok(), await created.text()).toBeTruthy();

    await test.step("the organisation's template is written", async () => {
      await page.goto(`/orgs/${org.id}/admin/comparison-types`);
      await page.getByRole("button", { name: `Edit template of ${typeName}` }).click();
      const dialog = page.getByRole("dialog", { name: `Template of ${typeName}` });
      await dialog.getByRole("radio", { name: "A template", exact: true }).check();
      await dialog.getByRole("region", { name: "Criterion 1" }).getByLabel("Name").fill("Notice period");
      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByText("Template updated.")).toBeVisible();
    });

    const types = await (await page.request.get(`${base}/comparison-types`, { headers: adminHeaders })).json();
    const typeId = types.find((t: { name: string }) => t.name === typeName).id;
    const made = await page.request.post(`${base}/comparisons`, { headers: adminHeaders, data: { title: "Which exit?", comparison_type_id: typeId } });
    expect(made.ok(), await made.text()).toBeTruthy();
    const comparison = await made.json();

    await test.step("a comparison starts with it and saves its own criteria as the project's template", async () => {
      const added = await page.request.post(`${base}/comparisons/${comparison.id}/criteria`, { headers: adminHeaders, data: { label: "Data return" } });
      expect(added.ok(), await added.text()).toBeTruthy();
      await page.goto(`/projects/${project.id}/modules/decisions/comparisons/${comparison.id}`);
      await expect(page.getByRole("table", { name: "Evaluation criteria" })).toContainText("Notice period");
      await chooseRecordAction(page, "Comparison", "Save as type template…");
      await page.getByRole("dialog", { name: "Save as the type's template?" }).getByRole("button", { name: "Save as template" }).click();
      await expect(page.getByText("The type's template was replaced.")).toBeVisible();
    });

    await test.step("the project's screen shows it and returns to the organisation's", async () => {
      await page.goto(`/projects/${project.id}/admin/comparison-types`);
      await page.getByRole("button", { name: `Edit template of ${typeName}` }).click();
      const dialog = page.getByRole("dialog", { name: `Template of ${typeName}` });
      await expect(dialog.getByRole("radio", { name: "A template of this project" })).toBeChecked();
      await expect(dialog.getByRole("region", { name: "Criterion 2" }).getByLabel("Name")).toHaveValue("Data return");
      await dialog.getByRole("radio", { name: /^The organisation's template/ }).check();
      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByText("Template updated.")).toBeVisible();
      await page.getByRole("button", { name: `Edit template of ${typeName}` }).click();
      await expect(dialog.getByRole("radio", { name: /^The organisation's template/ })).toBeChecked();
    });
  });

  test("the project follows the organisation's settings until it chooses its own", async ({ page }) => {
    const { org, project } = await setUpOrg(page, "CmpSettings", false, "Decision Management");
    const counts = page.getByRole("checkbox", { name: "A concluded comparison counts as approved" });
    const save = page.getByRole("button", { name: "Save options comparison settings" });
    const saved = page.getByText("Options comparison settings saved.");

    await page.goto(`/orgs/${org.id}/admin/comparison-settings`);
    const organisationValue = await counts.isChecked();
    await counts.click();
    await save.click();
    await expect(saved).toBeVisible();

    await page.goto(`/projects/${project.id}/admin/comparison-settings`);
    await expect(counts).toBeChecked({ checked: !organisationValue });
    await counts.click();
    await save.click();
    await expect(saved).toBeVisible();
    await page.reload();
    await expect(counts).toBeChecked({ checked: organisationValue });
    await page.getByRole("button", { name: "Use inherited value" }).click();
    await expect(counts).toBeChecked({ checked: !organisationValue });

    const link = page.getByRole("checkbox", { name: /Decision/ });
    await expect(link).toBeChecked();
    const stored = page.waitForResponse((r) => r.url().includes("/module-role-links/") && r.request().method() === "PUT");
    await link.click();
    expect((await stored).ok()).toBeTruthy();
    await page.reload();
    await expect(link).not.toBeChecked();
  });

  test("with options comparisons switched off, their navigation, settings and creation are not offered", async ({ page }) => {
    const { org, project, adminHeaders } = await setUpOrg(page, "CmpOff", false, "Decision Management");
    await page.goto(`/projects/${project.id}/modules/decisions`);
    await expect(page.getByRole("tab", { name: "Options comparisons" })).toBeVisible();

    const off = await page.request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/decisions/subcomponents/options_comparison`, {
      headers: adminHeaders, data: { enabled: false },
    });
    expect(off.ok(), await off.text()).toBeTruthy();
    await page.goto(`/projects/${project.id}/modules/decisions`);
    await expect(page.getByRole("button", { name: "New decision" }).first()).toBeVisible();
    await expect(page.getByRole("tab", { name: "Options comparisons" })).toHaveCount(0);
    for (const admin of [`/projects/${project.id}/admin`, `/orgs/${org.id}/admin`]) {
      await page.goto(admin);
      await expect(page.getByRole("link", { name: "Decision types" })).toBeVisible();
      await expect(page.getByRole("link", { name: "Comparison types" })).toHaveCount(0);
      await expect(page.getByRole("link", { name: "Options comparison settings" })).toHaveCount(0);
    }
  });

  test("with Decisions switched off, options comparisons remain and offer no Decision", async ({ page }) => {
    const { org, project, adminHeaders } = await setUpOrg(page, "CmpOnly", false, "Decision Management");
    const off = await page.request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/decisions/subcomponents/decision`, {
      headers: adminHeaders, data: { enabled: false },
    });
    expect(off.ok(), await off.text()).toBeTruthy();
    await page.goto(`/projects/${project.id}`);
    await page.getByRole("navigation").getByRole("link", { name: "Options comparisons", exact: true }).click();
    await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/modules/decisions/comparisons$`));
    await expect(page.getByRole("button", { name: "New comparison" }).first()).toBeVisible();

    const base = `${API_BASE_URL}/api/v1/projects/${project.id}/modules/decisions`;
    const [type] = await (await page.request.get(`${base}/comparison-types`, { headers: adminHeaders })).json();
    const made = await (await page.request.post(`${base}/comparisons`, {
      headers: adminHeaders, data: { title: "Which host?", comparison_type_id: type.id },
    })).json();
    for (const action of ["start", "conclude"]) {
      const now = await (await page.request.get(`${base}/comparisons/${made.id}`, { headers: adminHeaders })).json();
      const moved = await page.request.post(`${base}/comparisons/${made.id}/${action}`, { headers: adminHeaders, data: { row_version: now.row_version } });
      expect(moved.ok(), await moved.text()).toBeTruthy();
    }
    await page.goto(`/projects/${project.id}/modules/decisions/comparisons/${made.id}`);
    await page.getByRole("button", { name: "Comparison actions" }).click();
    await expect(page.getByRole("menuitem", { name: "Reopen…" })).toBeVisible();
    await expect(page.getByRole("menuitem", { name: "Create Decision…" })).toHaveCount(0);
  });
});
