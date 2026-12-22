import { expect, test } from "@playwright/test";

import { chooseRecordAction, installCleanupHook, selectOrgAdminGroup, selectProjectAdminGroup } from "./e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "./modules/stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: e2e coverage of the stale record policy. An organisation administrator sets inactivity thresholds for
 * Requirements in Lifecycles; the project's Lifecycles group lists them as in force with the Organisation as their source;
 * a shorter project threshold takes over and names the project; a draft requirement then offers Still needed in its actions
 * menu, which is recorded; and removing the thresholds turns the policy off again.
 *
 * Uses a disposable org, admin and project created through the API.
 */
test.describe("Stale record policy", () => {
  test("thresholds are set, resolved with their source, and a draft is confirmed as still needed", async ({ page }) => {
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "Stale");
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}`;
    const component = await (await page.request.post(`${base}/components`, { headers: adminHeaders, data: { name: "Software", prefix: "SW" } })).json();
    const category = await (await page.request.post(`${base}/categories`, {
      headers: adminHeaders, data: { name: "Performance", prefix: "PERF", component_id: component.id },
    })).json();
    const draft = await (await page.request.post(`${base}/requirements`, {
      headers: adminHeaders, data: { name: `Idle draft ${suffix}`, component_id: component.id, category_id: category.id },
    })).json();

    await test.step("the organisation sets a threshold for Requirements", async () => {
      await page.goto(`/orgs/${org.id}/admin`);
      await selectOrgAdminGroup(page, "Lifecycles");
      await page.getByRole("button", { name: "Add threshold" }).click();
      const dialog = page.getByRole("dialog", { name: "Add threshold" });
      await dialog.getByLabel("Record type").selectOption({ label: "Requirement" });
      await dialog.getByLabel("Remind after (days)").fill("14");
      await dialog.getByLabel("Abandon after (days)").fill("60");
      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      const table = page.getByRole("table", { name: "Inactivity thresholds by record type" });
      await expect(table.getByText("Requirement")).toBeVisible();
      await expect(table.getByText("60")).toBeVisible();
    });

    await test.step("the project lists it as in force with the Organisation as its source", async () => {
      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Lifecycles");
      const inForce = page.getByRole("table", { name: "Inactivity thresholds in force by record type" });
      await expect(inForce.getByRole("row", { name: /Requirement/ })).toContainText("Organisation");
    });

    await test.step("a shorter project threshold takes over and names the project", async () => {
      await page.getByRole("button", { name: "Add threshold" }).click();
      const dialog = page.getByRole("dialog", { name: "Add threshold" });
      await dialog.getByLabel("Record type").selectOption({ label: "Requirement" });
      await dialog.getByLabel("Remind after (days)").fill("7");
      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      const inForce = page.getByRole("table", { name: "Inactivity thresholds in force by record type" });
      await expect(inForce.getByRole("row", { name: /Requirement/ })).toContainText("Project");
      await expect(inForce.getByRole("row", { name: /Requirement/ })).toContainText("7");
    });

    await test.step("a draft requirement offers Still needed, which is recorded", async () => {
      await page.goto(`/projects/${project.id}/requirements/${draft.id}`);
      await chooseRecordAction(page, "Requirement", "Still needed");
      await expect(page.getByText("Recorded as still needed.")).toBeVisible();
    });

    await test.step("removing the project threshold returns to the organisation's", async () => {
      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Lifecycles");
      await page.getByRole("button", { name: "Actions for Requirement inactivity threshold" }).click();
      await page.getByRole("menuitem", { name: "Edit threshold" }).waitFor();
      await page.getByRole("menuitem", { name: "Remove threshold" }).click();
      await page.getByRole("dialog", { name: "Remove threshold" }).getByRole("button", { name: "Remove threshold" }).click();
      const inForce = page.getByRole("table", { name: "Inactivity thresholds in force by record type" });
      await expect(inForce.getByRole("row", { name: /Requirement/ })).toContainText("Organisation");
    });
  });

  test("without a threshold a draft offers no Still needed", async ({ page }) => {
    const { suffix, project, adminHeaders } = await setUpOrg(page, "StaleOff");
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}`;
    const component = await (await page.request.post(`${base}/components`, { headers: adminHeaders, data: { name: "Software", prefix: "SW" } })).json();
    const category = await (await page.request.post(`${base}/categories`, {
      headers: adminHeaders, data: { name: "Performance", prefix: "PERF", component_id: component.id },
    })).json();
    const draft = await (await page.request.post(`${base}/requirements`, {
      headers: adminHeaders, data: { name: `Quiet draft ${suffix}`, component_id: component.id, category_id: category.id },
    })).json();
    await page.goto(`/projects/${project.id}/requirements/${draft.id}`);
    await page.getByRole("button", { name: "Requirement actions" }).click();
    const menu = page.getByRole("menu", { name: "Requirement actions" });
    await expect(menu.getByRole("menuitem", { name: "Abandon", exact: true })).toBeVisible();
    await expect(menu.getByRole("menuitem", { name: "Still needed", exact: true })).toHaveCount(0);
  });
});
