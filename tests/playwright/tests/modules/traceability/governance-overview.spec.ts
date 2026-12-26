import { expect, test } from "@playwright/test";

import { installCleanupHook, selectProjectAdminGroup } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: Playwright e2e coverage of the governance overview, the first page of a project's Governance group.
 * It lists every governance setting with where it comes from, whether a profile locks it and who can change it; a row
 * opens its setting, and a profile named on a row opens a read-only view of that profile for any project member.
 *
 * Builds its own disposable organisation and profile, so it depends on no seeded state.
 */

const MODULE_NAME = "Traceability & Governance";

test.describe("Governance overview", () => {
  test("lists each setting with its source, lock and changers, and opens a row and a profile", async ({ page }) => {
    test.setTimeout(120_000);
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "GovOverview", false, MODULE_NAME);
    const profileName = `Overview profile ${suffix}`;

    await test.step("an Enforced profile reaches the project and holds a baseline policy", async () => {
      const profiles = `${API_BASE_URL}/api/v1/orgs/${org.id}/modules/traceability/profiles`;
      const created = await page.request.post(profiles, {
        headers: adminHeaders, data: { name: profileName, mode: "enforced", target_kind: "all_projects" },
      });
      expect(created.ok(), await created.text()).toBeTruthy();
      const profile = await created.json();
      const baseline = await page.request.put(`${profiles}/${profile.id}/baseline`, {
        headers: adminHeaders,
        data: { applies_to_stage: true, applies_to_manual: false, checks: ["traceability:required_approvals"], required_fields: [] },
      });
      expect(baseline.ok(), await baseline.text()).toBeTruthy();
      const configuration = await page.request.put(`${profiles}/${profile.id}/configuration`, {
        headers: adminHeaders,
        data: {
          rows: [{ kind: "setting", key: "core:terminology", sub_component: null, level: "required", enforcement: "lock", value: { stage: "Horizon" } }],
        },
      });
      expect(configuration.ok(), await configuration.text()).toBeTruthy();
    });

    await test.step("the Governance group opens on the overview", async () => {
      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Governance overview", "Governance");
      await expect(page).toHaveURL(/\/admin\/governance\/governance-overview$/);
    });

    const table = page.getByRole("table", { name: "Governance settings of this project" });

    await test.step("each setting is a row naming its source", async () => {
      for (const name of ["Profiles", "Approval policy", "Baseline policy", "Health", "Traceability rules", "Lifecycles", "End reasons"]) {
        await expect(table.getByRole("row", { name: new RegExp(`^${name}`) })).toBeVisible();
      }
      await expect(table.getByRole("row", { name: /^Baseline policy/ })).toContainText(profileName);
    });

    await test.step("the locked settings table names the profile that locks them", async () => {
      const locked = page.getByRole("table", { name: "Project settings locked by a profile" });
      await expect(locked).toContainText(profileName);
    });

    await test.step("a profile named on a row opens its read-only view with the people who can change it", async () => {
      await table.getByRole("row", { name: /^Baseline policy/ }).getByRole("button", { name: `Open profile ${profileName}` }).click();
      const panel = page.getByRole("dialog", { name: profileName });
      await expect(panel.getByRole("table", { name: `Policy held by ${profileName}` })).toBeVisible();
      await expect(panel.getByRole("region", { name: "Who can change it", exact: true })).toContainText(`E2E GovOverview Admin`);
      await page.keyboard.press("Escape");
      await expect(panel).toHaveCount(0);
    });

    await test.step("the rule builder opens from the overview", async () => {
      await page.getByRole("link", { name: "Add a rule for a record type" }).click();
      await expect(page).toHaveURL(/\/admin\/governance\/traceability-rules$/);
      await expect(page.getByRole("dialog", { name: "New rule" })).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog")).toHaveCount(0);
      await selectProjectAdminGroup(page, "Governance overview", "Governance");
    });

    await test.step("a row opens its setting", async () => {
      await table.getByRole("row", { name: /^Approval policy/ }).getByRole("link", { name: "Approval policy" }).click();
      await expect(page).toHaveURL(/\/admin\/governance\/governance-approval$/);
    });

    await test.step("the End reasons row opens the project's lifecycle settings", async () => {
      await page.goBack();
      await table.getByRole("row", { name: /^End reasons/ }).getByRole("link", { name: "End reasons" }).click();
      await expect(page).toHaveURL(/\/admin\/fieldsActions$/);
    });
  });
});
