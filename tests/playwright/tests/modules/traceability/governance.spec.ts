import { expect, test } from "@playwright/test";

import { installCleanupHook, loginAs, PASSWORD, selectOrgAdminGroup, selectProjectAdminGroup } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: Playwright e2e coverage of the Governance screens (`frontend/src/modules/traceability/`) against a real
 * backend: an organisation creates governance profiles and gives them policy, a project sees the profiles that reach it,
 * chooses for an opt-in profile and reads the policy that applies with its source, adds a baseline check of its own
 * and sees which record fails it, and the project's governance health is reachable from its navigation and kept in the
 * mode the project chooses.
 *
 * Each test builds its own disposable org (see `../stakeholders/helpers.ts`), so none depends on seeded state or on
 * another test having run.
 */

const MODULE_NAME = "Traceability & Governance";
const orgAdminUrl = (orgId: string) => `/orgs/${orgId}/admin`;
const projectAdminUrl = (projectId: string) => `/projects/${projectId}/admin`;

/** Creates a profile through the Profiles section's New profile dialog and returns once its page is open. */
async function createProfile(page: import("@playwright/test").Page, name: string, mode: "Enforced" | "Default" | "Opt-in") {
  await page.getByRole("button", { name: "New profile" }).click();
  const dialog = page.getByRole("dialog", { name: "New profile" });
  await dialog.getByLabel("Name").fill(name);
  await dialog.getByLabel("Mode").selectOption({ label: mode });
  await dialog.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("heading", { name })).toBeVisible();
}

test.describe("Governance", () => {
  test("an organisation's Enforced profile and its review policy reach a project and the project reads them", async ({ page }) => {
    const { org, project } = await setUpOrg(page, "GovPolicy", false, MODULE_NAME);
    const profileName = `Regulated delivery ${Date.now()}`;

    await test.step("create an Enforced profile in the organisation's Profiles section", async () => {
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Profiles", "Governance");
      await expect(page.getByText("No governance profiles")).toBeVisible();
      await createProfile(page, profileName, "Enforced");
      await expect(page.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
    });

    await test.step("give the profile a review interval for requirements", async () => {
      await page.getByRole("tab", { name: "Review" }).click();
      await page.getByRole("button", { name: "Actions for Requirement" }).click();
      await page.getByRole("menuitem", { name: "Edit review settings" }).click();
      const dialog = page.getByRole("dialog", { name: "Edit review settings: Requirement" });
      await dialog.getByLabel("Review interval (days)").fill("90");
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(page.getByRole("row", { name: /Requirement/ }).getByText("90")).toBeVisible();
    });

    await test.step("the profile lists the project it binds", async () => {
      await page.getByRole("tab", { name: "Overview" }).click();
      await expect(page.getByRole("row", { name: new RegExp(project.name) }).getByText("Enforced")).toBeVisible();
    });

    await test.step("the project sees the profile as Enforced with no choice to make", async () => {
      await page.goto(projectAdminUrl(project.id));
      await selectProjectAdminGroup(page, "Profiles", "Governance");
      const row = page.getByRole("row", { name: new RegExp(profileName) });
      await expect(row.getByText("Enforced").first()).toBeVisible();
      await expect(row.getByText("Not a choice")).toBeVisible();
    });

    await test.step("the project's review policy shows the interval", async () => {
      await selectProjectAdminGroup(page, "Review policy", "Governance");
      await expect(page.getByRole("heading", { name: "Review policy", level: 2 })).toBeVisible();
      const row = page.getByRole("row", { name: /Requirement/ });
      await expect(row.getByText("90")).toBeVisible();
    });
  });

  test("a person the approval policy names may only lock and unlock a stage on the delivery status page", async ({ page }) => {
    test.setTimeout(90_000);
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "GovLock", false, MODULE_NAME);
    const approverEmail = `e2e-govlock-approver-${suffix}@example.com`;
    const created = await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
      headers: adminHeaders, data: { email: approverEmail, display_name: "E2E Lock Approver", password: PASSWORD, role: "member" },
    });
    expect(created.ok(), await created.text()).toBeTruthy();
    const approverId: string = (await created.json()).user_id;
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}`;
    expect((await page.request.post(`${base}/roles`, { headers: adminHeaders, data: { user_id: approverId, role: "stakeholder" } })).ok()).toBeTruthy();
    const policy = await page.request.put(`${base}/modules/traceability/approval-policies/requirement`, {
      headers: adminHeaders, data: { roles: [{ kind: "project", key: "stakeholder" }] },
    });
    expect(policy.ok(), await policy.text()).toBeTruthy();
    let stages: { name: string }[] = await (await page.request.get(`${base}/stages`, { headers: adminHeaders })).json();
    if (stages.length === 0) {
      expect((await page.request.post(`${base}/stages`, { headers: adminHeaders, data: { name: "Delivery" } })).ok()).toBeTruthy();
      stages = await (await page.request.get(`${base}/stages`, { headers: adminHeaders })).json();
    }

    await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
    await loginAs(page, approverEmail);
    await page.goto(`/projects/${project.id}/stage-phases`);
    const picker = page.getByRole("combobox", { name: `Phase of ${stages[0].name}` });

    await test.step("only the move into the locked phase is offered, with no management controls", async () => {
      await expect(picker).toBeEnabled();
      await expect(picker.locator("option", { hasText: "Review (project management only)" })).toBeDisabled();
      await expect(page.getByRole("button", { name: /Set expected dates for/ })).toHaveCount(0);
      await expect(page.getByRole("link", { name: "Stage and phase settings" })).toHaveCount(0);
    });

    await test.step("lock the stage, then complete it without being asked to complete requirements", async () => {
      await picker.selectOption({ label: "Approved" });
      await expect(picker.locator("option:checked")).toHaveText("Approved");
      await picker.selectOption({ label: "Completed" });
      await expect(picker.locator("option:checked")).toHaveText("Completed");
      await expect(page.getByRole("dialog")).toHaveCount(0);
    });
  });

  test("a project opts in to an Opt-in profile and opts out of a Default profile", async ({ page }) => {
    const { org, project } = await setUpOrg(page, "GovChoice", false, MODULE_NAME);
    const optIn = `Opt-in profile ${Date.now()}`;
    const byDefault = `Default profile ${Date.now()}`;

    await page.goto(orgAdminUrl(org.id));
    await selectOrgAdminGroup(page, "Profiles", "Governance");
    await createProfile(page, optIn, "Opt-in");
    await page.getByRole("link", { name: "Profiles" }).or(page.getByRole("button", { name: "Profiles" })).first().click();
    await createProfile(page, byDefault, "Default");

    // The chevron beside the profile name switches to another profile without returning to the list.
    await page.getByRole("button", { name: "Switch profile" }).click();
    await page.getByRole("link", { name: optIn }).click();
    await expect(page.getByRole("heading", { name: optIn })).toBeVisible();

    await page.goto(projectAdminUrl(project.id));
    await selectProjectAdminGroup(page, "Profiles", "Governance");

    const optInSwitch = page.getByRole("switch", { name: `${optIn} applies to this project` });
    const defaultSwitch = page.getByRole("switch", { name: `${byDefault} applies to this project` });
    await expect(optInSwitch).not.toBeChecked();
    await expect(defaultSwitch).toBeChecked();

    await optInSwitch.click();
    await expect(page.getByText(`The choice for ${optIn} is saved.`)).toBeVisible();
    await defaultSwitch.click();
    await expect(page.getByText(`The choice for ${byDefault} is saved.`)).toBeVisible();

    await page.reload();
    await expect(page.getByRole("switch", { name: `${optIn} applies to this project` })).toBeChecked();
    await expect(page.getByRole("switch", { name: `${byDefault} applies to this project` })).not.toBeChecked();
  });

  test("a profile's checks and the project's own refuse a record that health and the preview name", async ({ page }) => {
    test.setTimeout(90_000);
    const label = "GovChecks";
    const { org, project, adminHeaders } = await setUpOrg(page, label, false, MODULE_NAME);
    const profileName = `Checked delivery ${Date.now()}`;
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}`;
    const send = async (url: string, method: "post" | "put", data: unknown) => {
      const response = await page.request[method](url, { headers: adminHeaders, data });
      expect(response.ok(), await response.text()).toBeTruthy();
      return response.json();
    };
    const component = await send(`${base}/components`, "post", { name: "Airframe", prefix: "AF" });
    const category = await send(`${base}/categories`, "post", { name: "Function", prefix: "FN", component_id: component.id });
    const requirement = await send(`${base}/requirements`, "post", {
      name: "Show the registration number", component_id: component.id, category_id: category.id,
    });
    await send(`${base}/stages`, "post", { name: "Preliminary Design" });
    const profiles = `${API_BASE_URL}/api/v1/orgs/${org.id}/modules/traceability/profiles`;
    const profile = await send(profiles, "post", { name: profileName, mode: "enforced", target_kind: "all_projects" });
    await send(`${profiles}/${profile.id}/baseline`, "put", {
      applies_to_stage: true, applies_to_manual: false, checks: ["traceability:required_approvals"], required_fields: [],
    });

    await test.step("the project requires a field of its own beside the profile's check", async () => {
      await page.goto(projectAdminUrl(project.id));
      await selectProjectAdminGroup(page, "Baseline policy", "Governance");
      const policy = page.getByRole("region", { name: "Project policy" });
      await policy.getByRole("checkbox", { name: "Required fields" }).check();
      await policy.getByRole("button", { name: "Add required field" }).click();
      const dialog = page.getByRole("dialog", { name: "Add required field" });
      await dialog.getByLabel("Record type").selectOption({ label: "Requirement" });
      await dialog.getByRole("combobox", { name: "Field" }).selectOption({ label: "Description" });
      await dialog.getByRole("button", { name: "Add" }).click();
      await policy.getByRole("button", { name: "Save" }).click();
      await expect(page.getByText("Baseline policy saved.")).toBeVisible();
      const checks = page.getByRole("table", { name: "Baseline checks in force" });
      await expect(checks.getByRole("row", { name: /Required approvals/ })).toContainText(profileName);
      await expect(checks.getByRole("row", { name: /Required fields/ })).toContainText("This project");
    });

    await test.step("the preview names the requirement with no description", async () => {
      const preview = page.getByRole("region", { name: "Preview a baseline" });
      await preview.getByRole("combobox", { name: "Stage" }).selectOption({ label: "Preliminary Design" });
      await preview.getByRole("button", { name: "Run preview" }).click();
      const failures = page.getByRole("table", { name: "Baseline check failures" });
      await expect(failures.getByRole("row", { name: new RegExp(requirement.unique_code) })).toContainText("Description is required");
    });

    await test.step("with a check runner, health shows each check's result without a refresh", async () => {
      await selectProjectAdminGroup(page, "Health", "Governance");
      await page.getByLabel("Mode").selectOption({ label: "Snapshot on change" });
      await page.getByRole("combobox", { name: "Baseline check runner" }).fill(`E2E ${label} Admin`);
      await page.getByRole("option", { name: new RegExp(`E2E ${label} Admin`) }).click();
      await page.getByRole("button", { name: "Save" }).click();
      await expect(page.getByText("The governance health settings are saved.")).toBeVisible();

      await page.goto(`/projects/${project.id}/modules/traceability/health`);
      const results = page.getByRole("table", { name: "Baseline check results" });
      await expect(results.getByRole("row", { name: /Required fields/ })).toContainText("1 of 1");
      await expect(results.getByRole("row", { name: /Required approvals/ })).toContainText("0 of 1");
      await expect(page.getByText(`Status: Current. Run by E2E ${label} Admin`)).toBeVisible();
    });
  });

  test("the project's governance health is in its navigation and refreshes in a snapshot mode", async ({ page }) => {
    const { org, project, adminHeaders } = await setUpOrg(page, "GovHealth", false, MODULE_NAME);

    await test.step("on demand: the page is reachable from the navigation and offers no refresh", async () => {
      await page.goto(`/projects/${project.id}`);
      await page.getByRole("link", { name: "Governance Health", exact: true }).click();
      await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/modules/traceability/health$`));
      await expect(page.getByRole("heading", { name: "Governance Health", level: 1 })).toBeVisible();
      await expect(page.getByRole("heading", { name: "Categories", level: 2 })).toBeVisible();
      await expect(page.getByRole("button", { name: "Refresh now" })).toHaveCount(0);
    });

    await test.step("the organisation default is changed in its Health section", async () => {
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Health", "Governance");
      await page.getByLabel("Default mode").selectOption({ label: "Snapshot on change" });
      await page.getByRole("button", { name: "Save" }).click();
      await expect(page.getByText("The governance health default is saved.")).toBeVisible();
      const saved = await page.request.get(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/traceability/health-defaults`, { headers: adminHeaders });
      expect((await saved.json()).mode).toBe("snapshot_on_change");
    });

    await test.step("a snapshot mode stores figures and Refresh now recomputes them", async () => {
      await page.goto(`/projects/${project.id}/modules/traceability/health`);
      const refresh = page.getByRole("button", { name: "Refresh now" });
      await expect(refresh).toBeVisible();
      await refresh.click();
      await expect(page.getByText("Governance health refreshed.")).toBeVisible();
    });
  });
});
