import { expect, test } from "@playwright/test";

import { installCleanupHook, selectOrgAdminGroup } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: e2e coverage of governance profiles that set and lock project settings
 * (`frontend/src/modules/traceability/`). An Enforced profile requires the project's Stage term to be "Horizon" with the
 * action Apply and lock: the value reaches the project, the project's editing screen shows the field unavailable with the
 * profile as the reason, and the server refuses a change made through the API.
 *
 * Each test builds its own disposable org, so none depends on seeded state or on another test having run.
 */

const MODULE_NAME = "Traceability & Governance";

test.describe("Configuration settings", () => {
  test("an Enforced profile applies and locks a project setting", async ({ page }) => {
    test.setTimeout(120_000);
    const { org, project, adminHeaders } = await setUpOrg(page, "ConfigSet", false, MODULE_NAME);
    const profileName = `House rules ${Date.now()}`;

    await test.step("the profile requires the Stage term and locks it", async () => {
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
      await page.getByRole("menuitem", { name: "Require a setting value" }).click();
      const dialog = page.getByRole("dialog", { name: "Require a setting value" });
      await dialog.getByRole("combobox", { name: /^Setting/ }).selectOption({ label: "Terminology" });
      await dialog.getByRole("textbox", { name: "Stage" }).fill("Horizon");
      await dialog.getByRole("radio", { name: "Set and lock" }).check();
      await dialog.getByRole("button", { name: "Add" }).click();
      await page.getByRole("button", { name: "Save" }).click();
      await expect(page.getByText("Configuration requirements saved.")).toBeVisible();
      await expect(page.getByRole("list", { name: "Configuration requirements" }))
        .toContainText("Blocking · Set and lock · Stage: Horizon");
    });

    await test.step("the project holds the value and its field is unavailable with the reason", async () => {
      await page.goto(`/projects/${project.id}/admin/overview`);
      const stage = page.getByRole("textbox", { name: "Stage", exact: true });
      await expect(stage).toHaveValue("Horizon");
      await expect(stage).toBeDisabled();
      await expect(page.getByRole("note").filter({ hasText: profileName })).toContainText("which requires Stage: Horizon");
    });

    await test.step("a change through the API is refused and names the profile", async () => {
      const refused = await page.request.put(`${API_BASE_URL}/api/v1/projects/${project.id}/terminology`, {
        headers: adminHeaders, data: { terminology: { stage: "Step" } },
      });
      expect(refused.status(), await refused.text()).toBe(409);
      expect(await refused.text()).toContain(profileName);
    });
  });

  test("a setting that can only be checked offers no action choice", async ({ page }) => {
    const { org } = await setUpOrg(page, "ConfigCheckOnly", false, MODULE_NAME);
    await page.goto(`/orgs/${org.id}/admin`);
    await selectOrgAdminGroup(page, "Profiles", "Governance");
    await page.getByRole("button", { name: "New profile" }).click();
    const create = page.getByRole("dialog", { name: "New profile" });
    await create.getByLabel("Name").fill(`Check only ${Date.now()}`);
    await create.getByRole("button", { name: "Create" }).click();
    await page.getByRole("tab", { name: "Required setup" }).click();
    await page.getByRole("button", { name: "Add requirement" }).click();
    await page.getByRole("menuitem", { name: "Require a setting value" }).click();
    const dialog = page.getByRole("dialog", { name: "Require a setting value" });
    await dialog.getByRole("combobox", { name: /^Setting/ }).selectOption({ label: "AI approvals" });
    await dialog.getByRole("combobox", { name: /Required value/ }).selectOption({ index: 1 });
    await expect(dialog.getByRole("radiogroup", { name: "When a project does not hold the value" })).toHaveCount(0);
  });
});
