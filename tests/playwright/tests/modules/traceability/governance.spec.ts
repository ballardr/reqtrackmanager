import fs from "node:fs";

import { expect, test, type Page } from "@playwright/test";

import {
  installCleanupHook, listRecordType, loginAs, logout, openProjectGroupPage, PASSWORD, SERVER_ADMIN_LOGIN, selectOrgAdminGroup, selectProjectAdminGroup, selectServerManagementGroup, withFilters,
} from "../../e2e-workflows/helpers";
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

/** Gives a kind of policy its own row in the open Project policies section, through Add kind. */
async function addKind(page: Page, label: string) {
  await page.getByRole("button", { name: "Add kind" }).click();
  const dialog = page.getByRole("dialog", { name: "Add kind" });
  await dialog.getByRole("combobox", { name: /Kind of policy/ }).selectOption({ label });
  await dialog.getByRole("button", { name: "Add", exact: true }).click();
}

/** @returns The review schedules section of a profile's Lifecycle and review tab. */
const reviewSchedules = (page: Page) => page.getByRole("region", { name: "Review schedules", exact: true });

test.describe("Governance", () => {
  test("an organisation's Enforced profile and its review policy reach a project and the project reads them", async ({ page }) => {
    const { org, project } = await setUpOrg(page, "GovPolicy", false, MODULE_NAME);
    const profileName = `Regulated delivery ${Date.now()}`;

    await test.step("create an Enforced profile in the organisation's Profiles section", async () => {
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Profiles", "Governance");
      await expect(page.getByText("No governance profiles")).toBeVisible();
      await expect(page.getByRole("heading", { name: "Profiles", exact: true })).toBeVisible();
      await createProfile(page, profileName, "Enforced");
      await expect(page.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
      await expect(page.getByRole("heading", { name: "Profiles", exact: true })).toHaveCount(0);
    });

    await test.step("an empty Rules tab holds its controls in the heading row and offers no column chooser", async () => {
      await page.getByRole("tab", { name: "Rules", exact: true }).click();
      const section = page.getByRole("region", { name: "Traceability rules", exact: true });
      await expect(section.getByText("This profile holds no traceability rule.")).toBeVisible();
      const head = section.locator(".headed-section__head").first();
      await expect(head.getByRole("button", { name: "New rule", exact: true })).toBeVisible();
      await expect(head.getByRole("button", { name: "List actions" })).toBeVisible();
      await expect(section.getByRole("button", { name: "Choose columns" })).toHaveCount(0);
    });

    await test.step("give the profile a review interval for requirements", async () => {
      await page.getByRole("tab", { name: "Lifecycle and review" }).click();
      await listRecordType(page, reviewSchedules(page).getByRole("button", { name: "Add record type" }), "Requirement", "Edit review settings: Requirement");
      await reviewSchedules(page).getByRole("button", { name: "Actions for Requirement", exact: true }).click();
      await page.getByRole("menuitem", { name: "Edit review settings" }).click();
      const dialog = page.getByRole("dialog", { name: "Edit review settings: Requirement" });
      await dialog.getByLabel("Review interval (days)").fill("90");
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(reviewSchedules(page).getByRole("row", { name: /Requirement/ }).getByText("90")).toBeVisible();
    });

    await test.step("the profile lists the project it binds", async () => {
      await page.getByRole("tab", { name: "Overview" }).click();
      await expect(page.getByRole("row", { name: new RegExp(project.name) }).getByText("Enforced")).toBeVisible();
    });

    await test.step("the project sees the profile as Enforced, with its switch on and unavailable", async () => {
      await page.goto(projectAdminUrl(project.id));
      await selectProjectAdminGroup(page, "Profiles", "Governance");
      const row = page.getByRole("row", { name: new RegExp(profileName) });
      await expect(row.getByText("Enforced").first()).toBeVisible();
      const applies = row.getByRole("switch", { name: `${profileName} applies to this project` });
      await expect(applies).toHaveAttribute("aria-checked", "true");
      await expect(applies).toHaveAttribute("aria-disabled", "true");
      await applies.focus();
      await expect(page.getByRole("tooltip", { name: "Only an organisation administrator can exempt a project." })).toBeVisible();
    });

    await test.step("the project's review policy shows the interval", async () => {
      await selectProjectAdminGroup(page, "Review policy", "Governance");
      await expect(page.getByRole("heading", { name: "Review policy", level: 2 })).toBeVisible();
      const row = page.getByRole("row", { name: /Requirement/ });
      await expect(row.getByText("90")).toBeVisible();
    });
  });

  test("a person the approval policy names may only lock and unlock a stage on the project status page", async ({ page }) => {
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
    await page.goto(`/projects/${project.id}/stage-phases?view=stages`);
    const picker = page.getByRole("combobox", { name: `Status of ${stages[0].name}` });

    await test.step("only the move into the locked phase is offered, with no management controls", async () => {
      await expect(picker).toBeEnabled();
      await expect(picker.locator("option", { hasText: "Review (project management only)" })).toBeDisabled();
      await expect(page.getByRole("button", { name: /Set expected dates for/ })).toHaveCount(0);
      await expect(page.getByRole("link", { name: "Stage and status settings" })).toHaveCount(0);
    });

    await test.step("lock the stage, then complete it without being asked to complete requirements", async () => {
      await picker.selectOption({ label: "Approved" });
      await expect(picker.locator("option:checked")).toHaveText("Approved");
      await picker.selectOption({ label: "Completed" });
      await expect(picker.locator("option:checked")).toHaveText("Completed");
      await expect(page.getByRole("dialog")).toHaveCount(0);
    });
  });

  test("a project reserves approval of requirements to a group, which then alone is offered it", async ({ page }) => {
    test.setTimeout(90_000);
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "GovOnly", false, MODULE_NAME);
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}`;
    const post = async (url: string, data: object) => {
      const response = await page.request.post(url, { headers: adminHeaders, data });
      expect(response.ok(), await response.text()).toBeTruthy();
      const body = await response.text();
      return body ? JSON.parse(body) : null;
    };
    const approverEmail = `e2e-govonly-approver-${suffix}@example.com`;
    const approver = await post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
      email: approverEmail, display_name: "E2E Safety Approver", password: PASSWORD, role: "member",
    });
    await post(`${base}/roles`, { user_id: approver.user_id, role: "stakeholder" });
    const groupName = `Safety board ${suffix}`;
    const group = await post(`${API_BASE_URL}/api/v1/orgs/${org.id}/groups`, { name: groupName });
    await post(`${API_BASE_URL}/api/v1/orgs/${org.id}/groups/${group.id}/members`, { user_id: approver.user_id });
    const component = await post(`${base}/components`, { name: "Airframe", prefix: "AF" });
    const category = await post(`${base}/categories`, { name: "Function", prefix: "FN", component_id: component.id });
    const requirement = await post(`${base}/requirements`, {
      name: "Hold altitude", component_id: component.id, category_id: category.id,
    });

    await test.step("set the project's approval policy to only the group, warned of what it takes away", async () => {
      await page.goto(projectAdminUrl(project.id));
      await selectProjectAdminGroup(page, "Approval policy", "Governance");
      await listRecordType(page, page.getByRole("button", { name: "Add record type" }), "Requirement", "Approvers: Requirement");
      await page.getByRole("button", { name: "Actions for Requirement approvers" }).click();
      await page.getByRole("menuitem", { name: "Edit approvers" }).click();
      const dialog = page.getByRole("dialog", { name: "Approvers: Requirement" });
      await dialog.getByRole("combobox", { name: /Rule/ }).selectOption({ label: "Only these may approve" });
      await expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
      await dialog.getByRole("button", { name: "Approver groups", exact: true }).click();
      await page.getByRole("checkbox", { name: `Approver groups: ${groupName}` }).check();
      await page.keyboard.press("Escape");
      await expect(dialog.getByText(/loses that right/)).toBeVisible();
      await dialog.getByRole("button", { name: "Save" }).click();
      const row = page.getByRole("row", { name: /^Requirement/ });
      await expect(row.getByText("Only these may approve")).toBeVisible();
      await expect(row.getByText(groupName)).toBeVisible();
    });

    const requirementPage = `/projects/${project.id}/requirements/${requirement.id}`;
    await test.step("the project manager sees why approval is unavailable", async () => {
      await page.goto(requirementPage);
      await expect(page.getByRole("img", { name: new RegExp(`allows only these to approve: ${groupName}`) })).toBeVisible();
      await expect(page.getByRole("button", { name: "Next step: Approved" })).toHaveCount(0);
    });

    await test.step("the group's member, who manages nothing, approves it", async () => {
      await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
      await loginAs(page, approverEmail);
      await page.goto(requirementPage);
      await page.getByRole("button", { name: "Next step: Approved" }).click();
      await page.getByRole("button", { name: "Promote to Approved" }).click();
      const dialog = page.getByRole("dialog", { name: /^Approve this/ });
      await dialog.getByRole("button", { name: "Approve", exact: true }).click();
      await expect(page.getByRole("listitem").filter({ hasText: "Approved" }).first()).toHaveAttribute("aria-current", "step");
    });
  });

  test("a project lets a stakeholder approve requirements of one type only", async ({ page }) => {
    test.setTimeout(90_000);
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "GovType", false, MODULE_NAME);
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}`;
    const call = async (method: "get" | "post", url: string, data?: object) => {
      const response = await page.request[method](url, { headers: adminHeaders, data });
      expect(response.ok(), await response.text()).toBeTruthy();
      const body = await response.text();
      return body ? JSON.parse(body) : null;
    };
    const approverEmail = `e2e-govtype-approver-${suffix}@example.com`;
    const approver = await call("post", `${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
      email: approverEmail, display_name: "E2E Type Approver", password: PASSWORD, role: "member",
    });
    await call("post", `${base}/roles`, { user_id: approver.user_id, role: "stakeholder" });
    const component = await call("post", `${base}/components`, { name: "Airframe", prefix: "AF" });
    const category = await call("post", `${base}/categories`, { name: "Function", prefix: "FN", component_id: component.id });
    const types: { id: string; name: string }[] = await call("get", `${base}/requirement-types`);
    const typeId = (name: string) => types.find((t) => t.name === name)!.id;
    const make = (name: string, type: string) => call("post", `${base}/requirements`, {
      name, component_id: component.id, category_id: category.id, type_id: typeId(type),
    });
    const limited = await make("Hold altitude", "Business Requirement");
    const other = await make("Hold heading", "Project Requirement");

    await test.step("add approvers limited to the Business Requirement type", async () => {
      await page.goto(projectAdminUrl(project.id));
      await selectProjectAdminGroup(page, "Approval policy", "Governance");
      await listRecordType(page, page.getByRole("button", { name: "Add record type" }), "Requirement", "Approvers: Requirement");
      await page.getByRole("button", { name: "Actions for Requirement approvers" }).click();
      await page.getByRole("menuitem", { name: "Add approvers limited to one Requirement type" }).click();
      const dialog = page.getByRole("dialog", { name: "Approvers: Requirement" });
      await dialog.getByRole("combobox", { name: /Limited to/ }).selectOption({ label: "Business Requirement" });
      await dialog.getByRole("button", { name: "Approver roles", exact: true }).click();
      await page.getByRole("checkbox", { name: "Approver roles: Stakeholder" }).check();
      await page.keyboard.press("Escape");
      await dialog.getByRole("button", { name: "Save" }).click();
      const row = page.getByRole("row", { name: /Business Requirement/ });
      await expect(row.getByText("Limited to Business Requirement")).toBeVisible();
      await expect(row.getByText("Own")).toBeVisible();
    });

    await test.step("the project's requirement type cannot be renamed while the policy names it", async () => {
      const typeUrl = `${base}/requirement-types/${typeId("Business Requirement")}`;
      const refused = await page.request.put(typeUrl, { headers: adminHeaders, data: { name: "Renamed" } });
      expect(refused.status()).toBe(409);
    });

    await test.step("the stakeholder may approve a requirement of that type and not another", async () => {
      await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
      await loginAs(page, approverEmail);
      await page.goto(`/projects/${project.id}/requirements/${other.id}`);
      await expect(page.getByRole("heading", { name: /Hold heading/ })).toBeVisible();
      await expect(page.getByRole("button", { name: "Next step: Approved" })).toHaveCount(0);
      await page.goto(`/projects/${project.id}/requirements/${limited.id}`);
      await page.getByRole("button", { name: "Next step: Approved" }).click();
      await page.getByRole("button", { name: "Promote to Approved" }).click();
      const dialog = page.getByRole("dialog", { name: /^Approve this/ });
      await dialog.getByRole("button", { name: "Approve", exact: true }).click();
      await expect(page.getByRole("listitem").filter({ hasText: "Approved" }).first()).toHaveAttribute("aria-current", "step");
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

      await page.goto(`/projects/${project.id}/stage-phases?view=governance-health`);
      const results = page.getByRole("table", { name: "Baseline check results" });
      await expect(results.getByRole("row", { name: /Required fields/ })).toContainText("1 of 1");
      await expect(results.getByRole("row", { name: /Required approvals/ })).toContainText("0 of 1");
      await expect(page.getByText(`Status: Current. Run by E2E ${label} Admin`)).toBeVisible();
    });
  });

  test("a project's required field refuses a forward status change and names the field", async ({ page }) => {
    test.setTimeout(90_000);
    const { project, adminHeaders } = await setUpOrg(page, "GovMoves", false, MODULE_NAME);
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

    await test.step("the project requires a description before a record moves forward", async () => {
      await page.goto(projectAdminUrl(project.id));
      await selectProjectAdminGroup(page, "Baseline policy", "Governance");
      const policy = page.getByRole("region", { name: "Project policy" });
      await policy.getByRole("checkbox", { name: "Check forward status changes" }).check();
      await policy.getByRole("checkbox", { name: "Required fields" }).check();
      await policy.getByRole("button", { name: "Add required field" }).click();
      const dialog = page.getByRole("dialog", { name: "Add required field" });
      await dialog.getByLabel("Record type").selectOption({ label: "Requirement" });
      await dialog.getByRole("combobox", { name: "Field" }).selectOption({ label: "Description" });
      await dialog.getByRole("button", { name: "Add" }).click();
      await policy.getByRole("button", { name: "Save" }).click();
      await expect(page.getByText("Baseline policy saved.")).toBeVisible();
      const fields = page.getByRole("table", { name: "Required fields in force" });
      await expect(fields.getByRole("row", { name: /Description/ })).toContainText("status changes");
    });

    await test.step("approving a requirement with no description is refused, naming the field, and changes nothing", async () => {
      const refused = await page.request.post(`${base}/requirements/${requirement.id}/approve`, { headers: adminHeaders, data: {} });
      expect(refused.status()).toBe(409);
      const detail = (await refused.json()).detail;
      expect(detail.message).toContain("The status change was refused.");
      expect(detail.failures).toEqual([
        expect.objectContaining({ code: requirement.unique_code, message: "The field Description is required and is blank." }),
      ]);
      const current = await (await page.request.get(`${base}/requirements/${requirement.id}`, { headers: adminHeaders })).json();
      expect(current.status).toBe("draft");
    });
  });

  test("governance health is a tab of Project status and refreshes in a snapshot mode", async ({ page }) => {
    const { org, project, adminHeaders } = await setUpOrg(page, "GovHealth", false, MODULE_NAME);
    const healthTab = page.getByRole("tab", { name: "Governance health" });
    const stagesTab = page.getByRole("tab", { name: "Stages" });
    const entry = page.getByRole("link", { name: "Project status", exact: true });

    await test.step("with the stages unused the page is in the navigation and opens on health, which offers no refresh", async () => {
      await page.goto(`/projects/${project.id}`);
      await entry.hover();
      await expect(page.getByRole("tooltip")).toContainText("Governance health: Progress per record type");
      await entry.click();
      await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/stage-phases$`));
      await expect(page.getByRole("heading", { name: "Project status", level: 1 })).toBeVisible();
      await expect(healthTab).toHaveAttribute("aria-selected", "true");
      await expect(page.getByRole("heading", { name: "Categories", level: 2 })).toBeVisible();
      await expect(page.getByRole("button", { name: "Refresh now" })).toHaveCount(0);
    });

    await test.step("the Stages tab is still there and is kept in the address", async () => {
      await stagesTab.click();
      await expect(page).toHaveURL(/\?view=stages$/);
      await expect(page.getByRole("heading", { name: "Project stages" })).toBeVisible();
      await page.reload();
      await expect(stagesTab).toHaveAttribute("aria-selected", "true");
    });

    await test.step("once a second stage exists the page opens on Stages", async () => {
      const added = await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/stages`, { headers: adminHeaders, data: { name: "Delivery" } });
      expect(added.ok(), await added.text()).toBeTruthy();
      await page.goto(`/projects/${project.id}/stage-phases`);
      await expect(stagesTab).toHaveAttribute("aria-selected", "true");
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
      await page.goto(`/projects/${project.id}/stage-phases`);
      await healthTab.click();
      const refresh = page.getByRole("button", { name: "Refresh now" });
      await expect(refresh).toBeVisible();
      await refresh.click();
      await expect(page.getByText("Governance health refreshed.")).toBeVisible();
    });
  });

  test("a project's own terms name its record types on the Governance health tab", async ({ page }) => {
    const { project, adminHeaders } = await setUpOrg(page, "GovTerms", false, MODULE_NAME);
    const saved = await page.request.put(`${API_BASE_URL}/api/v1/projects/${project.id}/terminology`, {
      headers: adminHeaders, data: { terminology: { requirement: "Spec", change_request: "ECR", stage: "Phase" } },
    });
    expect(saved.ok(), await saved.text()).toBeTruthy();

    await page.goto(`/projects/${project.id}/stage-phases?view=governance-health`);
    const categories = page.getByRole("table", { name: "Progress by record category" });
    for (const name of ["Specs", "ECRs", "Project Phases"]) {
      await expect(categories.getByRole("cell", { name, exact: true })).toBeVisible();
    }
    await expect(categories.getByRole("cell", { name: "Requirements", exact: true })).toHaveCount(0);
    await expect(page.getByRole("tab", { name: "Phases", exact: true })).toBeVisible();
  });

  test("with Governance health off, Project status holds the stages alone and waits for them to be used", async ({ page }) => {
    const { project, adminHeaders } = await setUpOrg(page, "GovNoHealth", false, MODULE_NAME);
    const off = await page.request.put(
      `${API_BASE_URL}/api/v1/projects/${project.id}/modules/traceability/subcomponents/governance_health`,
      { headers: adminHeaders, data: { enabled: false } },
    );
    expect(off.ok(), await off.text()).toBeTruthy();
    const entry = page.getByRole("link", { name: "Project status", exact: true });

    await test.step("on its default stage the project has no Project status entry", async () => {
      await page.goto(`/projects/${project.id}`);
      await expect(page.getByRole("link", { name: "Traceability", exact: true })).toBeVisible();
      await expect(entry).toHaveCount(0);
    });

    await test.step("with a second stage the entry opens the stages with no tab strip", async () => {
      const added = await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/stages`, { headers: adminHeaders, data: { name: "Delivery" } });
      expect(added.ok(), await added.text()).toBeTruthy();
      await page.goto(`/projects/${project.id}`);
      await entry.click();
      await expect(page.getByRole("heading", { name: "Project stages" })).toBeVisible();
      await expect(page.getByRole("tablist")).toHaveCount(0);
    });
  });

  test("an organisation administrator with no role in the project is offered no Project status", async ({ page }) => {
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "GovOutsider", false, MODULE_NAME);
    const email = `e2e-govoutsider-second-${suffix}@example.com`;
    const created = await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
      headers: adminHeaders, data: { email, display_name: "E2E Second Administrator", password: PASSWORD, role: "org_admin" },
    });
    expect(created.ok(), await created.text()).toBeTruthy();
    await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
    await loginAs(page, email);

    const refused = page.waitForResponse((response) => response.url().endsWith(`/projects/${project.id}/stage-usage`));
    await page.goto(projectAdminUrl(project.id));
    expect((await refused).status()).toBe(403);
    await expect(page.getByRole("link", { name: "Project admin", exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "Project status", exact: true })).toHaveCount(0);
  });
});

test.describe("Required groups", () => {
  test("a profile puts an organisation group and a group of its own into a project, which cannot change their roles", async ({ page }) => {
    test.setTimeout(90_000);
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "GovGroups", false, MODULE_NAME);
    const orgGroupName = `Safety ${suffix}`;
    const profileName = `Assured delivery ${suffix}`;
    const group = await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/groups`, {
      headers: adminHeaders, data: { name: orgGroupName },
    });
    expect(group.ok(), await group.text()).toBeTruthy();
    const memberName = `Safety engineer ${suffix}`;
    const member = await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
      headers: adminHeaders,
      data: { email: `e2e-safety-${suffix}@example.com`, display_name: memberName, password: "Password123!", role: "member" },
    });
    expect(member.ok(), await member.text()).toBeTruthy();
    const joined = await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/groups/${(await group.json()).id}/members`, {
      headers: adminHeaders, data: { user_id: (await member.json()).user_id },
    });
    expect(joined.ok(), await joined.text()).toBeTruthy();

    const accessDialog = page.getByRole("dialog", { name: "Project access changes" });
    const requiredGroups = page.getByRole("table", { name: "Required groups" });

    await test.step("require a group the profile defines, seeing the access it gives before it is saved", async () => {
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Profiles", "Governance");
      await createProfile(page, profileName, "Enforced");
      await page.getByRole("tab", { name: "Required setup" }).click();
      await page.getByRole("button", { name: "Add required group" }).click();
      const dialog = page.getByRole("dialog", { name: "Add required group" });
      await dialog.getByLabel("Group type").selectOption({ label: "New project group" });
      await dialog.getByLabel("Group name").fill("Safety team");
      await dialog.getByRole("button", { name: "Roles", exact: true }).click();
      await page.getByRole("checkbox", { name: "Roles: Member", exact: true }).check();
      await page.keyboard.press("Escape");
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(accessDialog.getByText("New project group: Safety team")).toBeVisible();
      await accessDialog.getByRole("button", { name: "Apply change" }).click();
      await expect(requiredGroups.getByText("Safety team")).toBeVisible();
    });

    await test.step("require an existing organisation group", async () => {
      await page.getByRole("button", { name: "Add required group" }).click();
      const dialog = page.getByRole("dialog", { name: "Add required group" });
      await dialog.getByRole("combobox", { name: "Organisation group" }).fill(orgGroupName);
      await page.getByRole("option", { name: new RegExp(orgGroupName) }).click();
      await dialog.getByRole("button", { name: "Roles", exact: true }).click();
      await page.getByRole("checkbox", { name: "Roles: Stakeholder", exact: true }).check();
      await page.keyboard.press("Escape");
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(accessDialog.getByText(`${orgGroupName} gains Stakeholder`)).toBeVisible();
      await accessDialog.getByRole("button", { name: "Apply change" }).click();
      await expect(requiredGroups.getByText(orgGroupName)).toBeVisible();
    });

    await test.step("the project holds both groups, there by policy, and cannot delete or change them", async () => {
      await page.goto(`${projectAdminUrl(project.id)}/groups`);
      const row = page.getByRole("row", { name: /Safety team/ });
      await expect(row.getByText("Required", { exact: true })).toHaveCount(0);
      await row.getByText("By policy", { exact: true }).hover();
      await expect(page.getByRole("tooltip")).toContainText(`Required by ${profileName}.`);
      await expect(row.getByRole("button", { name: "Safety team's roles" })).toHaveCount(0);
      const panel = await openProjectGroupPage(page, "Safety team");
      await expect(panel.getByText("By policy", { exact: true })).toBeVisible();
      await expect(panel.getByRole("button", { name: /Delete group/ })).toHaveCount(0);

      await page.goto(`${projectAdminUrl(project.id)}/members`);
      const groupRow = page.getByRole("button", { name: `${orgGroupName}'s roles` }).locator("xpath=ancestor::tr[1]");
      await expect(groupRow.getByText("By policy", { exact: true })).toBeVisible();
      await expect(groupRow.getByText("Required", { exact: true })).toHaveCount(0);
      await expect(groupRow.getByRole("button", { name: `Actions for ${orgGroupName}` })).toHaveCount(0);
      const personRow = page.getByRole("button", { name: `${memberName}'s roles` }).locator("xpath=ancestor::tr[1]");
      await personRow.getByText("By policy", { exact: true }).hover();
      await expect(page.getByRole("tooltip")).toContainText(`Via group '${orgGroupName}' (Stakeholder), required by ${profileName}`);
    });

    await test.step("removing a requirement withdraws its role and leaves the defined group to the project", async () => {
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Profiles", "Governance");
      await page.getByRole("row", { name: new RegExp(profileName) }).getByText(profileName).click();
      await page.getByRole("tab", { name: "Required setup" }).click();
      await page.getByRole("button", { name: "Actions for Safety team" }).click();
      await page.getByRole("menuitem", { name: "Remove requirement" }).click();
      await page.getByRole("dialog", { name: "Remove requirement" }).getByRole("button", { name: "Remove requirement" }).click();
      await expect(accessDialog.getByText("Safety team loses Member")).toBeVisible();
      await accessDialog.getByRole("button", { name: "Apply change" }).click();
      await expect(requiredGroups.getByText("Safety team")).toHaveCount(0);
      await page.goto(`${projectAdminUrl(project.id)}/groups`);
      const row = page.getByRole("row", { name: /Safety team/ });
      await expect(row.getByText("Direct", { exact: true })).toBeVisible();
      await expect(row.getByText("By policy", { exact: true })).toHaveCount(0);
    });
  });
});

test.describe("Enforced profiles keep the module on", () => {
  test("a project cannot switch it off, and the organisation and the server are warned before they do", async ({ page, context }) => {
    test.setTimeout(120_000);
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "GovHold", false, MODULE_NAME);
    const profileName = `Held delivery ${suffix}`;
    const profiles = `${API_BASE_URL}/api/v1/orgs/${org.id}/modules/traceability/profiles`;
    const projectModule = `${API_BASE_URL}/api/v1/projects/${project.id}/modules/traceability`;
    const moduleSwitch = page.getByRole("switch", { name: `Enable ${MODULE_NAME} for this project` });
    const created = await page.request.post(profiles, {
      headers: adminHeaders, data: { name: profileName, mode: "enforced", target_kind: "all_projects" },
    });
    expect(created.ok(), await created.text()).toBeTruthy();
    const profile = await created.json();

    await test.step("the project's switch is on, locked and says which profile keeps it on", async () => {
      await page.goto(projectAdminUrl(project.id));
      await selectProjectAdminGroup(page, "Modules");
      await expect(moduleSwitch).toBeChecked();
      await expect(page.getByText("Kept on by 1 Enforced governance profile").first()).toBeVisible();
      const reason = page.getByRole("tooltip");
      await moduleSwitch.hover();
      await expect(reason).toContainText(profileName);
      await expect(reason).toContainText("An organisation administrator can change it.");
      await page.mouse.move(0, 0);
      await expect(reason).toHaveCount(0);
      await moduleSwitch.focus();
      await expect(reason).toContainText(profileName);
      await page.keyboard.press("Space");
      await expect(moduleSwitch).toBeChecked();
      const refused = await page.request.put(`${projectModule}/enablement`, { headers: adminHeaders, data: { enabled: false } });
      expect(refused.status()).toBe(409);
    });

    await test.step("the organisation is warned, can see the projects using the module and can cancel", async () => {
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Modules");
      const availability = page.getByRole("combobox", { name: `${MODULE_NAME} availability` });
      await availability.selectOption({ label: "Off" });
      const dialog = page.getByRole("dialog", { name: `Switch off ${MODULE_NAME}?` });
      await expect(dialog).toContainText(profileName);
      await expect(dialog).toContainText("1 project uses it.");
      const opened = context.waitForEvent("page");
      await dialog.getByRole("link", { name: "Show 1 project (opens in a new tab)" }).click();
      const list = await opened;
      await expect(list.getByRole("combobox", { name: "Module in use" })).toHaveValue("traceability");
      await expect(list.getByText(project.name).first()).toBeVisible();
      await list.close();
      await dialog.getByRole("button", { name: "Cancel" }).click();
      await expect(availability).toHaveValue("default_on");
    });

    await test.step("a server administrator outside the organisation is told only that it uses the module", async () => {
      await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
      await loginAs(page, SERVER_ADMIN_LOGIN.email, SERVER_ADMIN_LOGIN.password);
      await page.goto("/server/management");
      await selectServerManagementGroup(page, "Modules");
      await page.getByRole("combobox", { name: /^Organi[sz]ation$/ }).selectOption(org.id);
      const entitled = page.getByRole("switch", { name: `${MODULE_NAME} available` });
      await entitled.click();
      const dialog = page.getByRole("dialog", { name: "Module in use" });
      await expect(dialog).toContainText(`has active use of ${MODULE_NAME}.`);
      await expect(dialog.getByRole("link")).toHaveCount(0);
      await dialog.getByRole("button", { name: "Cancel" }).click();
      await expect(entitled).toBeChecked();
    });

    await test.step("once the profile stops being Enforced the project may switch the module off", async () => {
      const changed = await page.request.patch(`${profiles}/${profile.id}`, { headers: adminHeaders, data: { mode: "default" } });
      expect(changed.ok(), await changed.text()).toBeTruthy();
      const off = await page.request.put(`${projectModule}/enablement`, { headers: adminHeaders, data: { enabled: false } });
      expect(off.ok(), await off.text()).toBeTruthy();
    });
  });
});

test.describe("Authority over required groups and the organisation audit log", () => {
  test("a governance holder is refused access they may not grant, and the change is read in the audit log", async ({ page }) => {
    test.setTimeout(120_000);
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "GovAuthority", false, MODULE_NAME);
    const profileName = `Guarded delivery ${suffix}`;
    const delegateEmail = `e2e-delegate-${suffix}@example.com`;
    const auditorEmail = `e2e-auditor-${suffix}@example.com`;
    const orgApi = `${API_BASE_URL}/api/v1/orgs/${org.id}`;

    const post = async (path: string, data: unknown) => {
      const response = await page.request.post(`${orgApi}${path}`, { headers: adminHeaders, data });
      expect(response.ok(), await response.text()).toBeTruthy();
      return response.status() === 204 ? null : response.json();
    };
    const addMember = (email: string, displayName: string) =>
      post("/users", { email, display_name: displayName, password: PASSWORD, role: "member" });

    await test.step("a governance holder, an auditor and a profile reaching one project", async () => {
      const delegate = await addMember(delegateEmail, "E2E Governance Holder");
      await post(`/users/${delegate.user_id}/module-roles`, { module_key: "traceability", role_key: "governance_org_manager" });
      const auditor = await addMember(auditorEmail, "E2E Auditor");
      const role = await post("/custom-roles", {
        name: `Auditor ${suffix}`, description: "", scope: "org", permissions: ["view_org_audit_log"],
      });
      await post(`/custom-roles/${role.id}/users/${auditor.user_id}`, {});
      await post("/modules/traceability/profiles", {
        name: profileName, mode: "enforced", target_kind: "selected_projects",
        targets: [{ project_id: project.id, include_children: false }],
      });
    });

    await test.step("the organisation administrator switches the check on", async () => {
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Required groups", "Governance");
      await page.getByRole("switch", { name: "Require the right to grant a group's roles" }).click();
      await page.getByRole("button", { name: "Save" }).click();
      await expect(page.getByText("The required group setting is saved.")).toBeVisible();
    });

    await test.step("the governance holder cannot require a group with a role they may not grant", async () => {
      await logout(page);
      await loginAs(page, delegateEmail, PASSWORD);
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Profiles", "Governance");
      await page.getByRole("row", { name: new RegExp(profileName) }).getByText(profileName).click();
      await page.getByRole("tab", { name: "Required setup" }).click();
      await page.getByRole("button", { name: "Add required group" }).click();
      const dialog = page.getByRole("dialog", { name: "Add required group" });
      await dialog.getByLabel("Group type").selectOption({ label: "New project group" });
      await dialog.getByLabel("Group name").fill("Reviewers");
      await dialog.getByRole("button", { name: "Roles", exact: true }).click();
      await page.getByRole("checkbox", { name: "Roles: Project Manager", exact: true }).check();
      await page.keyboard.press("Escape");
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(dialog.getByText(`Project Manager in ${project.name}`)).toBeVisible();
      await dialog.getByRole("button", { name: "Close" }).click();
      // The form holds typed values, so closing it asks before discarding them.
      const discard = page.getByRole("button", { name: "Discard changes" });
      if (await discard.isVisible()) await discard.click();
      await expect(dialog).toBeHidden();
    });

    await test.step("an auditor with no administrator role reads the change with its values and exports it", async () => {
      await logout(page);
      await loginAs(page, auditorEmail, PASSWORD);
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Audit log");
      const table = page.getByRole("table", { name: "Organisation audit log" });
      const row = table.getByRole("row", { name: /Governance grant authority/ });
      await expect(row).toBeVisible();
      await row.getByRole("button").first().click();
      const event = page.getByRole("dialog", { name: "Audit event" });
      await expect(event.getByRole("region", { name: "Before" })).toContainText("No");
      await expect(event.getByRole("region", { name: "After" })).toContainText("Yes");
      await page.keyboard.press("Escape");
      await page.getByRole("button", { name: "List actions" }).click();
      const download = page.waitForEvent("download");
      await page.getByRole("menuitem", { name: /CSV/ }).click();
      expect((await download).suggestedFilename()).toBe("organisation-audit-log-export.csv");
      await page.reload();
      await expect(table.getByRole("row", { name: /Audit log exported/i })).toBeVisible();
    });
  });
});

test.describe("Project policy control", () => {
  test("an organisation stops projects defining traceability rules, then exempts one", async ({ page }) => {
    test.setTimeout(90_000);
    const { org, project, adminHeaders } = await setUpOrg(page, "GovDefine", false, MODULE_NAME);
    const created = await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/modules/traceability/rules`, {
      headers: adminHeaders,
      data: {
        name: "Requirements trace to a requirement", source_type: "requirement", level: "informational",
        requires: { op: "link", targets: [{ artefact_type: "requirement" }] },
      },
    });
    expect(created.ok(), await created.text()).toBeTruthy();

    const openPolicies = async () => {
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Project policies", "Governance");
      await expect(page.getByRole("table", { name: "Kinds of project policy" })).toBeVisible();
    };
    const openRules = async () => {
      await page.goto(projectAdminUrl(project.id));
      await selectProjectAdminGroup(page, "Traceability rules", "Governance");
      await expect(page.getByRole("table", { name: "Traceability rules" })).toBeVisible();
    };

    await test.step("disallow traceability rules, after seeing which project is affected", async () => {
      await openPolicies();
      const kinds = page.getByRole("table", { name: "Kinds of project policy" }).locator("tbody tr");
      await expect(kinds).toHaveCount(1);
      await addKind(page, "Traceability rules");
      await expect(kinds).toHaveCount(2);
      await page.getByRole("checkbox", { name: "Allow projects to define their own traceability rules" }).uncheck();
      await page.getByRole("button", { name: "Save", exact: true }).click();
      const dialog = page.getByRole("dialog", { name: "What this change does" });
      await expect(dialog.getByText(project.name)).toBeVisible();
      await expect(dialog.getByText("Traceability rules: its own stop applying")).toBeVisible();
      await dialog.getByRole("button", { name: "Save change" }).click();
      await expect(page.getByText("The project policy control is saved.")).toBeVisible();
    });

    await test.step("the project keeps its rule, not in effect, and is offered no new one", async () => {
      await openRules();
      await expect(page.getByText(/does not allow this project to define its own traceability rules/)).toBeVisible();
      await expect(page.getByText("Not in effect", { exact: true })).toBeVisible();
      await expect(page.getByRole("button", { name: "New rule" })).toHaveCount(0);
    });

    await test.step("exempt the project, and its rule applies again", async () => {
      await openPolicies();
      await page.getByRole("button", { name: "Add exemption" }).click();
      const dialog = page.getByRole("dialog", { name: "Add exemption" });
      await dialog.getByRole("combobox", { name: "Project" }).selectOption(project.id);
      await dialog.getByRole("checkbox", { name: "Traceability rules" }).check();
      await dialog.getByRole("textbox", { name: "Reason" }).fill("Keeps its own rules.");
      await dialog.getByRole("button", { name: "Add exemption" }).click();
      await page.getByRole("button", { name: "Save", exact: true }).click();
      await page.getByRole("dialog", { name: "What this change does" }).getByRole("button", { name: "Save change" }).click();
      await expect(page.getByText("The project policy control is saved.")).toBeVisible();
      await openRules();
      await expect(page.getByText("Not in effect", { exact: true })).toHaveCount(0);
      await expect(page.getByRole("button", { name: "New rule" })).toBeVisible();
    });
  });
});

test.describe("Project policy control: all kinds and exempt projects", () => {
  test("the All kinds row reaches every kind without a row of its own", async ({ page }) => {
    const { org, project } = await setUpOrg(page, "GovAllKinds", false, MODULE_NAME);
    const allKinds = page.getByRole("checkbox", { name: "Allow projects to define their own all kinds" });

    await test.step("keep one kind allowed and stop every other", async () => {
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Project policies", "Governance");
      await addKind(page, "Traceability rules");
      await allKinds.uncheck();
      await page.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByText("The project policy control is saved.")).toBeVisible();
    });

    await test.step("both rows are kept after a reload", async () => {
      await page.reload();
      await expect(allKinds).not.toBeChecked();
      await expect(page.getByRole("checkbox", { name: "Allow projects to define their own traceability rules" })).toBeChecked();
    });

    await test.step("the project may add a rule and may not own a profile", async () => {
      await page.goto(projectAdminUrl(project.id));
      await selectProjectAdminGroup(page, "Traceability rules", "Governance");
      await expect(page.getByRole("button", { name: "New rule", exact: true })).toBeVisible();
      await selectProjectAdminGroup(page, "Own profiles", "Governance");
      await expect(page.getByText(/does not let this project define profiles/)).toBeVisible();
    });
  });

  test("exempt projects are searched by name or code, filtered, and kept in the address", async ({ page }) => {
    const { org, project, child, adminHeaders } = await setUpOrg(page, "GovExempt", true, MODULE_NAME);
    const url = `${API_BASE_URL}/api/v1/orgs/${org.id}/modules/traceability/definition-control`;
    const exempt = (projectId: string, allows: boolean, kind: string, reason: string) =>
      ({ project_id: projectId, allows, include_children: false, inherit: false, kinds: [kind], reason });
    const current = await (await page.request.get(url, { headers: adminHeaders })).json();
    const saved = await page.request.put(url, {
      headers: adminHeaders,
      data: {
        general: { allowed: current.general.allowed, inherit: current.general.inherit }, settings: [],
        exemptions: [exempt(project.id, true, "approval", "Safety case."), exempt(child!.id, false, "review", "Pilot.")],
      },
    });
    expect(saved.ok(), await saved.text()).toBeTruthy();

    await page.goto(orgAdminUrl(org.id));
    await selectOrgAdminGroup(page, "Project policies", "Governance");
    const rows = page.getByRole("table", { name: "Exempt projects" }).locator("tbody tr");
    const search = page.getByRole("textbox", { name: "Search by project, code or reason" });
    await expect(rows).toHaveCount(2);

    await search.fill(child!.code);
    await expect(rows).toHaveCount(1);
    await expect(rows).toContainText(child!.name);
    await page.reload();
    await expect(search).toHaveValue(child!.code);
    await expect(rows).toHaveCount(1);
    await search.fill("");
    await expect(rows).toHaveCount(2);

    await withFilters(page, async () => {
      // Focus as a click would, so that Escape closes the popover and not the tooltip of the first field's help.
      const kind = page.getByRole("combobox", { name: "Kind", exact: true });
      await kind.focus();
      await kind.selectOption({ label: "Approval policy" });
    });
    await expect(rows).toHaveCount(1);
    await expect(rows).toContainText("Safety case.");
  });
});

test.describe("Project-owned profiles", () => {
  test("a project defines a profile that reaches its nested project, then the organisation stops it", async ({ page }) => {
    test.setTimeout(120_000);
    const { org, project, child } = await setUpOrg(page, "GovOwn", true, MODULE_NAME);
    const profileName = `Programme review ${Date.now()}`;

    const openOwnProfiles = async () => {
      await page.goto(projectAdminUrl(project.id));
      await selectProjectAdminGroup(page, "Own profiles", "Governance");
    };

    await test.step("the project creates a profile of its own", async () => {
      await openOwnProfiles();
      await expect(page.getByText("owns no governance profile")).toBeVisible();
      await expect(page.getByRole("heading", { name: "Own profiles", exact: true })).toBeVisible();
      await createProfile(page, profileName, "Enforced");
      await expect(page.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
      await page.getByRole("button", { name: "Own profiles" }).click();
      await expect(page.getByRole("table", { name: "Profiles this project owns" }).getByText(profileName)).toBeVisible();
    });

    await test.step("the nested project sees it as defined by the project, and cannot opt out of it", async () => {
      await page.goto(projectAdminUrl(child!.id));
      await selectProjectAdminGroup(page, "Profiles", "Governance");
      const table = page.getByRole("table", { name: "Governance profiles that reach this project" });
      const row = table.getByRole("row", { name: new RegExp(profileName) });
      await expect(row.getByText(project.name)).toBeVisible();
      const applies = row.getByRole("switch", { name: `${profileName} applies to this project` });
      await expect(applies).toHaveAttribute("aria-checked", "true");
      await expect(applies).toHaveAttribute("aria-disabled", "true");
      await applies.focus();
      await expect(page.getByRole("tooltip", { name: "Only an organisation administrator can exempt a project." })).toBeVisible();
    });

    await test.step("the organisation stops projects defining profiles, after seeing what stops applying", async () => {
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Project policies", "Governance");
      await addKind(page, "Governance profiles");
      await page.getByRole("checkbox", { name: "Allow projects to define their own governance profiles" }).uncheck();
      await page.getByRole("button", { name: "Save", exact: true }).click();
      const dialog = page.getByRole("dialog", { name: "What this change does" });
      await expect(dialog.getByText(child!.name)).toBeVisible();
      await dialog.getByRole("button", { name: "Save change" }).click();
      await expect(page.getByText("The project policy control is saved.")).toBeVisible();
    });

    await test.step("the project keeps the profile, not in effect, and is offered no new one", async () => {
      await openOwnProfiles();
      await expect(page.getByText(/does not let this project define profiles/)).toBeVisible();
      await expect(page.getByRole("button", { name: "New profile" })).toHaveCount(0);
      await expect(page.getByRole("table", { name: "Profiles this project owns" }).getByText(profileName)).toBeVisible();
    });
  });
});

test.describe("Policy files", () => {
  test("an organisation exports a profile to a file and imports it again after deleting it", async ({ page }) => {
    test.setTimeout(120_000);
    const { org } = await setUpOrg(page, "GovFile", false, MODULE_NAME);
    const profileName = `Exported review ${Date.now()}`;
    let saved = "";

    await test.step("create a profile that holds a review policy", async () => {
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Profiles", "Governance");
      await createProfile(page, profileName, "Default");
      await page.getByRole("tab", { name: "Lifecycle and review" }).click();
      await listRecordType(page, reviewSchedules(page).getByRole("button", { name: "Add record type" }), "Requirement", "Edit review settings: Requirement");
      await reviewSchedules(page).getByRole("button", { name: "Actions for Requirement", exact: true }).click();
      await page.getByRole("menuitem", { name: "Edit review settings" }).click();
      const dialog = page.getByRole("dialog", { name: "Edit review settings: Requirement" });
      await dialog.getByLabel("Review interval (days)").fill("45");
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(reviewSchedules(page).getByRole("row", { name: /Requirement/ }).getByText("45")).toBeVisible();
      await page.getByRole("button", { name: "Profiles" }).first().click();
    });

    await test.step("export the profile from the list actions menu", async () => {
      await page.getByRole("button", { name: "List actions", exact: true }).click();
      await page.getByRole("menuitem", { name: "Export policies…" }).click();
      const dialog = page.getByRole("dialog", { name: "Export policies" });
      await expect(dialog.getByRole("checkbox", { name: profileName })).toBeChecked();
      const downloaded = page.waitForEvent("download");
      await dialog.getByRole("button", { name: "Export", exact: true }).click();
      const download = await downloaded;
      const path = await download.path();
      saved = fs.readFileSync(path, "utf-8");
      expect(JSON.parse(saved).profiles[0].name).toBe(profileName);
      await expect(page.getByText("The policy file was exported.")).toBeVisible();
    });

    await test.step("delete the profile", async () => {
      await page.getByRole("button", { name: `Actions for ${profileName}` }).click();
      await page.getByRole("menuitem", { name: "Delete profile" }).click();
      await page.getByRole("dialog", { name: "Delete profile" }).getByRole("button", { name: "Delete profile" }).click();
      await expect(page.getByText("No governance profiles")).toBeVisible();
    });

    await test.step("preview the file and see the new profile and its review row", async () => {
      await page.getByRole("button", { name: "List actions", exact: true }).click();
      await page.getByRole("menuitem", { name: "Import policies…" }).click();
      const dialog = page.getByRole("dialog", { name: "Import policies" });
      await expect(dialog.getByRole("button", { name: "Import", exact: true })).toBeDisabled();
      await dialog.getByLabel("Policy file").setInputFiles({ name: "policies.json", mimeType: "application/json", buffer: Buffer.from(saved) });
      await expect(dialog.getByText("Review policy").first()).toBeVisible();
      await expect(dialog.getByText("interval_days: 45")).toBeVisible();
      await dialog.getByRole("button", { name: "Import", exact: true }).click();
    });

    await test.step("the profile is back with its review interval", async () => {
      await expect(page.getByText(/The policy file was imported: 1 new/)).toBeVisible();
      await expect(page.getByRole("table", { name: "Governance profiles" }).getByText(profileName)).toBeVisible();
    });

    await test.step("importing the same file again has nothing to change", async () => {
      await page.getByRole("button", { name: "List actions", exact: true }).click();
      await page.getByRole("menuitem", { name: "Import policies…" }).click();
      const dialog = page.getByRole("dialog", { name: "Import policies" });
      await dialog.getByLabel("Policy file").setInputFiles({ name: "policies.json", mimeType: "application/json", buffer: Buffer.from(saved) });
      await expect(dialog.getByText("Nothing in this file would change anything here.")).toBeVisible();
      await expect(dialog.getByRole("button", { name: "Import", exact: true })).toBeDisabled();
    });
  });
});

test.describe("Policy export rows and summary", () => {
  test("a profile's Review tab and a project's Review policy export their own kind, and the summary downloads as CSV", async ({ page }) => {
    test.setTimeout(180_000);
    const { org, project } = await setUpOrg(page, "GovRows", false, MODULE_NAME);
    const profileName = `Summarised review ${Date.now()}`;

    await test.step("create a profile that holds a review policy", async () => {
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Profiles", "Governance");
      await createProfile(page, profileName, "Default");
      await page.getByRole("tab", { name: "Lifecycle and review" }).click();
      await listRecordType(page, reviewSchedules(page).getByRole("button", { name: "Add record type" }), "Requirement", "Edit review settings: Requirement");
      await reviewSchedules(page).getByRole("button", { name: "Actions for Requirement", exact: true }).click();
      await page.getByRole("menuitem", { name: "Edit review settings" }).click();
      const dialog = page.getByRole("dialog", { name: "Edit review settings: Requirement" });
      await dialog.getByLabel("Review interval (days)").fill("45");
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(reviewSchedules(page).getByRole("row", { name: /Requirement/ }).getByText("45")).toBeVisible();
    });

    await test.step("the review schedules export the review rows of this profile alone", async () => {
      await reviewSchedules(page).getByRole("button", { name: "List actions", exact: true }).click();
      const downloaded = page.waitForEvent("download");
      await page.getByRole("menuitem", { name: "Export review policy" }).click();
      const file = JSON.parse(fs.readFileSync(await (await downloaded).path(), "utf-8"));
      expect(file.format).toBe("reqtrack-governance-policies");
      expect(file.profiles.map((p: { name: string }) => p.name)).toEqual([profileName]);
      expect(Object.keys(file.profiles[0].policies)).toEqual(["traceability:review"]);
      expect(file.profiles[0].policies["traceability:review"]).toContainEqual(expect.objectContaining({ interval_days: 45 }));
      await expect(page.getByText("Exported the review policy to a policy file.")).toBeVisible();
    });

    await test.step("the Profiles list downloads the readable summary as CSV", async () => {
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Profiles", "Governance");
      await page.getByRole("button", { name: "List actions", exact: true }).click();
      await page.getByRole("menuitem", { name: "Export policy summary…" }).click();
      const dialog = page.getByRole("dialog", { name: "Policy summary" });
      await dialog.getByRole("radio", { name: "CSV" }).check();
      const downloaded = page.waitForEvent("download");
      await dialog.getByRole("button", { name: "Download" }).click();
      const text = fs.readFileSync(await (await downloaded).path(), "utf-8");
      expect(text).toContain("Profile");
      expect(text).toContain(profileName);
      expect(text).toContain("45");
    });

    await test.step("a project's Review policy exports the review rows in effect for it", async () => {
      await page.goto(projectAdminUrl(project.id));
      await selectProjectAdminGroup(page, "Review policy", "Governance");
      await page.getByRole("table", { name: "Review policy by record type" }).waitFor();
      await page.getByRole("button", { name: "List actions", exact: true }).click();
      const downloaded = page.waitForEvent("download");
      await page.getByRole("menuitem", { name: "Export review policy" }).click();
      const file = JSON.parse(fs.readFileSync(await (await downloaded).path(), "utf-8"));
      expect(file.source.scope).toBe("in_effect");
      expect(file.profiles.map((p: { name: string }) => p.name)).toContain(profileName);
    });
  });
});

test.describe("Setup files", () => {
  test("an organisation exports its setup, imports it back with Merge, and confirms a Replace before it removes a profile", async ({ page }) => {
    test.setTimeout(150_000);
    const { org } = await setUpOrg(page, "GovSetup", false, MODULE_NAME);
    const profileName = `Setup profile ${Date.now()}`;
    const otherName = `Extra profile ${Date.now()}`;
    let saved = "";

    await test.step("create a profile that holds a review policy", async () => {
      await page.goto(orgAdminUrl(org.id));
      await selectOrgAdminGroup(page, "Profiles", "Governance");
      await createProfile(page, profileName, "Default");
      await page.getByRole("tab", { name: "Lifecycle and review" }).click();
      await listRecordType(page, reviewSchedules(page).getByRole("button", { name: "Add record type" }), "Requirement", "Edit review settings: Requirement");
      await reviewSchedules(page).getByRole("button", { name: "Actions for Requirement", exact: true }).click();
      await page.getByRole("menuitem", { name: "Edit review settings" }).click();
      const dialog = page.getByRole("dialog", { name: "Edit review settings: Requirement" });
      await dialog.getByLabel("Review interval (days)").fill("45");
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(reviewSchedules(page).getByRole("row", { name: /Requirement/ }).getByText("45")).toBeVisible();
      await page.getByRole("button", { name: "Profiles" }).first().click();
    });

    await test.step("export the setup from the list actions menu", async () => {
      await page.getByRole("button", { name: "List actions", exact: true }).click();
      await page.getByRole("menuitem", { name: "Export setup…" }).click();
      const dialog = page.getByRole("dialog", { name: "Export setup" });
      await expect(dialog.getByRole("checkbox", { name: "Governance policy" })).toBeChecked();
      const downloaded = page.waitForEvent("download");
      await dialog.getByRole("button", { name: "Export", exact: true }).click();
      const download = await downloaded;
      expect(download.suggestedFilename()).toMatch(/^setup-organisation-\d{4}-\d{2}-\d{2}\.json$/);
      saved = fs.readFileSync(await download.path(), "utf-8");
      const file = JSON.parse(saved);
      expect(file.format).toBe("reqtrack-module-setup");
      expect(file.sections["traceability:policy"].profiles[0].name).toBe(profileName);
      await expect(page.getByText("The setup file was exported.")).toBeVisible();
    });

    await test.step("delete the profile and merge the file back", async () => {
      await page.getByRole("button", { name: `Actions for ${profileName}` }).click();
      await page.getByRole("menuitem", { name: "Delete profile" }).click();
      await page.getByRole("dialog", { name: "Delete profile" }).getByRole("button", { name: "Delete profile" }).click();
      await expect(page.getByText("No governance profiles")).toBeVisible();

      await page.getByRole("button", { name: "List actions", exact: true }).click();
      await page.getByRole("menuitem", { name: "Import setup…" }).click();
      const dialog = page.getByRole("dialog", { name: "Import setup" });
      await expect(dialog.getByRole("button", { name: "Import", exact: true })).toBeDisabled();
      await dialog.getByLabel("Setup file").setInputFiles({ name: "setup.json", mimeType: "application/json", buffer: Buffer.from(saved) });
      await expect(dialog.getByRole("checkbox", { name: "Governance policy" })).toBeChecked();
      await expect(dialog.getByText("interval_days: 45")).toBeVisible();
      await dialog.getByRole("button", { name: "Import", exact: true }).click();
      await expect(page.getByText(/The setup file was imported/)).toBeVisible();
      await expect(page.getByRole("table", { name: "Governance profiles" }).getByText(profileName)).toBeVisible();
    });

    await test.step("Replace previews the removal and asks before it imports", async () => {
      await createProfile(page, otherName, "Default");
      await page.getByRole("button", { name: "Profiles" }).first().click();
      await page.getByRole("button", { name: "List actions", exact: true }).click();
      await page.getByRole("menuitem", { name: "Import setup…" }).click();
      const dialog = page.getByRole("dialog", { name: "Import setup" });
      await dialog.getByLabel("Setup file").setInputFiles({ name: "setup.json", mimeType: "application/json", buffer: Buffer.from(saved) });
      await dialog.getByLabel("Import mode").selectOption({ label: "Replace" });
      await expect(dialog.getByText("Removed").first()).toBeVisible();
      await dialog.getByRole("button", { name: "Import", exact: true }).click();

      const confirm = page.getByRole("dialog", { name: "Replace setup" });
      await expect(confirm.getByText(/This import removes \d+ settings?\./)).toBeVisible();
      await confirm.getByRole("button", { name: "Cancel" }).click();
      await expect(confirm).toHaveCount(0);
      await dialog.getByRole("button", { name: "Import", exact: true }).click();
      await page.getByRole("dialog", { name: "Replace setup" }).getByRole("button", { name: "Replace and import" }).click();

      await expect(page.getByText(/The setup file was imported/)).toBeVisible();
      const table = page.getByRole("table", { name: "Governance profiles" });
      await expect(table.getByText(profileName)).toBeVisible();
      await expect(table.getByText(otherName)).toHaveCount(0);
    });
  });

  test("a project exports its setup from the Profiles section", async ({ page }) => {
    test.setTimeout(90_000);
    const { project } = await setUpOrg(page, "GovSetupProject", false, MODULE_NAME);

    await page.goto(projectAdminUrl(project.id));
    await selectProjectAdminGroup(page, "Profiles", "Governance");
    await page.getByRole("button", { name: "List actions", exact: true }).click();
    await page.getByRole("menuitem", { name: "Export setup…" }).click();
    const dialog = page.getByRole("dialog", { name: "Export setup" });
    await expect(dialog.getByRole("checkbox").first()).toBeVisible();
    const downloaded = page.waitForEvent("download");
    await dialog.getByRole("button", { name: "Export", exact: true }).click();
    const download = await downloaded;
    expect(download.suggestedFilename()).toContain(`setup-project-${project.code}-`);
    const file = JSON.parse(fs.readFileSync(await download.path(), "utf-8"));
    expect(file.source.level).toBe("project");
    expect(file.module).toBe("traceability");
  });
});
