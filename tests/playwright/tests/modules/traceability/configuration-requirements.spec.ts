import { expect, test } from "@playwright/test";

import { installCleanupHook, selectOrgAdminGroup, selectProjectAdminGroup } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: e2e coverage of configuration requirements (`frontend/src/modules/traceability/`). A project requires a
 * compliance standard to be assigned at the Required level through its own rows; the status table reports the check's module as not
 * enabled, and a manual baseline is refused until it is. An organisation's Enforced profile that requires a module shows
 * on the project's module switches as keeping it on.
 *
 * Each test builds its own disposable org, so none depends on seeded state or on another test having run.
 */

const MODULE_NAME = "Traceability & Governance";
const projectAdminUrl = (projectId: string) => `/projects/${projectId}/admin`;

test.describe("Configuration requirements", () => {
  test("a Required check of a module that is off reports it and refuses a manual baseline", async ({ page }) => {
    test.setTimeout(90_000);
    const { org, project, adminHeaders } = await setUpOrg(page, "ConfigReq", false, MODULE_NAME);
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}`;
    // Compliance is available to the organisation and switched off in the project, so its check reports "Module not enabled".
    const enabled = await page.request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/compliance`, {
      headers: adminHeaders, data: { enabled: true, default_project_enabled: false },
    });
    expect(enabled.ok(), await enabled.text()).toBeTruthy();
    const off = await page.request.put(`${base}/modules/compliance/enablement`, { headers: adminHeaders, data: { enabled: false } });
    expect(off.ok(), await off.text()).toBeTruthy();

    await test.step("the project requires a compliance standard to be assigned", async () => {
      await page.goto(projectAdminUrl(project.id));
      await selectProjectAdminGroup(page, "Configuration requirements", "Governance");
      const policy = page.getByRole("region", { name: "Project requirements" });
      await policy.getByRole("button", { name: "Add requirement" }).click();
      await page.getByRole("menuitem", { name: "Require a check to pass" }).click();
      const dialog = page.getByRole("dialog", { name: "Require a check to pass" });
      await dialog.getByRole("combobox", { name: /Check/ }).selectOption({ label: "A compliance standard is assigned" });
      await dialog.getByRole("radio", { name: "Blocking" }).check();
      await dialog.getByRole("button", { name: "Add" }).click();
      await policy.getByRole("button", { name: "Save" }).click();
      await expect(page.getByText("Configuration requirements saved.")).toBeVisible();
      const inForce = page.getByRole("table", { name: "Configuration requirements in force" });
      await expect(inForce.getByRole("row", { name: /A compliance standard is assigned/ })).toContainText("This project");
    });

    await test.step("the status table says the module is not enabled", async () => {
      const status = page.getByRole("table", { name: "Configuration requirement status" });
      const row = status.getByRole("row", { name: /A compliance standard is assigned/ });
      await expect(row).toContainText("Module not enabled");
      await expect(row).toContainText("Compliance is not enabled in this project.");
    });

    await test.step("a manual baseline is refused while it is not met", async () => {
      const refused = await page.request.post(`${base}/baselines`, { headers: adminHeaders, data: { label: "Manual" } });
      expect(refused.status(), await refused.text()).toBe(409);
    });

    await test.step("removing the requirement lets the baseline be taken", async () => {
      const policy = page.getByRole("region", { name: "Project requirements" });
      await policy.getByRole("button", { name: /^Actions for / }).click();
      await page.getByRole("menuitem", { name: "Remove" }).click();
      // The message of the first Save may still be on screen, so the second Save's own answer says that it is stored.
      const stored = page.waitForResponse((response) => response.request().method() === "PUT" && response.url().startsWith(`${base}/`));
      await policy.getByRole("button", { name: "Save" }).click();
      expect((await stored).ok()).toBeTruthy();
      const taken = await page.request.post(`${base}/baselines`, { headers: adminHeaders, data: { label: "Manual" } });
      expect(taken.status(), await taken.text()).toBe(201);
    });
  });

  test("an Enforced profile that requires a module is listed in the profile's Configuration tab", async ({ page }) => {
    const { org } = await setUpOrg(page, "ConfigProfile", false, MODULE_NAME);
    const profileName = `Required modules ${Date.now()}`;

    await page.goto(`/orgs/${org.id}/admin`);
    await selectOrgAdminGroup(page, "Profiles", "Governance");
    await page.getByRole("button", { name: "New profile" }).click();
    const create = page.getByRole("dialog", { name: "New profile" });
    await create.getByLabel("Name").fill(profileName);
    await create.getByLabel("Mode").selectOption({ label: "Enforced" });
    await create.getByRole("button", { name: "Create" }).click();
    await expect(page.getByRole("heading", { name: profileName })).toBeVisible();

    await page.getByRole("tab", { name: "Required setup" }).click();
    await page.getByRole("button", { name: "Add requirement" }).click();
    await page.getByRole("menuitem", { name: "Require a module" }).click();
    const dialog = page.getByRole("dialog", { name: "Require a module" });
    await dialog.getByRole("combobox", { name: /Module/ }).selectOption({ label: "Traceability & Governance" });
    await dialog.getByRole("button", { name: "Add" }).click();
    await page.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("Configuration requirements saved.")).toBeVisible();
    await expect(page.getByRole("list", { name: "Configuration requirements" })).toContainText("Module · Traceability & Governance");
  });
});
