// module-ownership-ok: skipping lifecycle steps is a core mechanism; an Open Question is the sample record
import { expect, type Page, test } from "@playwright/test";

import {
  chooseRecordMenuAction, deleteOrgOnCleanup, expectCurrentStep, installCleanupAfterAll, loginAs, PASSWORD, recordActionNames,
  selectOrgAdminGroup, selectProjectAdminGroup,
} from "./e2e-workflows/helpers";

const API_BASE_URL = "http://localhost:8000";

/**
 * Job to be done: e2e coverage of skipping steps on one record. Skipping is off until a project administrator allows
 * it; a person then moves an Open Question from Open to Completed with a reason, and the history names the skipped
 * step; the organisation forbids skipping, which locks the project's switch and refuses the move, and an exemption
 * lifts the ban again.
 *
 * Uses a disposable org, admin and project created through the API, with Context & Strategy enabled.
 */
test.describe.serial("Lifecycles: skipping steps on one record", () => {
  // The scenario is one disposable organisation shared by its tests, each of which has its own time limit.
  installCleanupAfterAll();

  let page: Page;
  let suffix: number;
  let projectName: string;
  let org: { id: string };
  let project: { id: string; code: string };
  let first: { id: string };
  let second: { id: string };

  test.beforeAll(async ({ browser }) => {
    page = await (await browser.newContext()).newPage();
    suffix = Date.now();
    const adminEmail = `e2e-skip-admin-${suffix}@example.com`;
    projectName = `E2E Skip Project ${suffix}`;

    const serverAdminToken = (await (await page.request.post(`${API_BASE_URL}/api/v1/auth/login`, {
      data: { email: "admin@example.com", password: "ChangeMe123!" },
    })).json()).access_token;
    const serverAdminHeaders = { Authorization: `Bearer ${serverAdminToken}` };
    org = await (await page.request.post(`${API_BASE_URL}/api/v1/orgs`, {
      headers: serverAdminHeaders, data: { name: `E2E Skip Org ${suffix}` },
    })).json();
    deleteOrgOnCleanup({ id: org.id });
    await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
      headers: serverAdminHeaders,
      data: { email: adminEmail, display_name: "E2E Skip Admin", password: PASSWORD, role: "org_admin" },
    });

    await loginAs(page, adminEmail, PASSWORD);
    const adminToken = await page.evaluate(() => localStorage.getItem("reqtrack_token"));
    const headers = { Authorization: `Bearer ${adminToken}` };
    const enabled = await page.request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/context_strategy`, { headers, data: { enabled: true } });
    expect(enabled.ok()).toBeTruthy();
    project = await (await page.request.post(`${API_BASE_URL}/api/v1/projects`, {
      headers, data: { organization_id: org.id, name: projectName, summary: "" },
    })).json();
    const createQuestion = async (question: string) => (await (await page.request.post(
      `${API_BASE_URL}/api/v1/projects/${project.id}/modules/context_strategy/open-questions`, {
        headers, data: { question, context: "Reports are slow to produce.", priority: "medium" },
      },
    )).json());
    first = await createQuestion(`Which export format ${suffix}`);
    second = await createQuestion(`Which import format ${suffix}`);
  });

  test.afterAll(async () => {
    await page.context().close();
  });

  test("skipping steps is not offered while the project has not allowed it", async () => {
    await page.goto(`/projects/${project.id}/modules/context_strategy/open-questions/${first.id}`);
    await expect(page.getByRole("button", { name: "Next step: Investigating" })).toBeVisible();
    expect(await recordActionNames(page, "Open Question")).not.toContain("Skip steps…");
  });

  test("a project administrator allows skipping steps", async () => {
    await page.goto(`/projects/${project.id}/admin`);
    await selectProjectAdminGroup(page, "Lifecycles");
    const allow = page.getByRole("checkbox", { name: "Allow skipping steps" });
    await expect(allow).not.toBeChecked();
    await allow.click();
    await page.getByRole("button", { name: "Save lifecycle rules" }).first().click();
    await expect(page.getByText("The lifecycle settings were saved.")).toBeVisible();
    await expect(allow).toBeChecked();
  });

  test("a record skips Investigating with a reason, and the history names it", async () => {
    await page.goto(`/projects/${project.id}/modules/context_strategy/open-questions/${first.id}`);
    await chooseRecordMenuAction(page, "Skip steps…");
    const dialog = page.getByRole("dialog", { name: "Skip steps of this Open Question" });
    const target = dialog.getByRole("combobox", { name: /Move to/ });
    await expect(target.getByRole("option")).toHaveText(["Completed (skips Investigating)"]);
    await target.selectOption({ label: "Completed (skips Investigating)" });
    const save = dialog.getByRole("button", { name: "Skip steps" });
    await expect(save).toBeDisabled();
    await dialog.getByLabel(/Reason/).fill("Fixed in the hot patch");
    await save.click();
    await expectCurrentStep(page, "Completed");

    await page.goto(`/projects/${project.id}/history`);
    await expect(page.getByText("Skipped the step Investigating").first()).toBeVisible();
    await expect(page.getByText("Fixed in the hot patch").first()).toBeVisible();
  });

  test("the organisation forbids skipping, which locks the project's switch and refuses the move", async () => {
    await page.goto(`/orgs/${org.id}/admin`);
    await selectOrgAdminGroup(page, "Lifecycles");
    const ban = page.getByRole("checkbox", { name: "Do not allow skipping steps" });
    await ban.click();
    await expect(ban).toBeChecked();
    await page.getByRole("button", { name: "Save lifecycle rules" }).first().click();
    await expect(page.getByText("The lifecycle settings were saved.")).toBeVisible();

    await page.goto(`/projects/${project.id}/admin`);
    await selectProjectAdminGroup(page, "Lifecycles");
    await expect(page.getByRole("checkbox", { name: "Allow skipping steps" })).toBeDisabled();
    await expect(page.getByText("Not allowed by the organisation")).toBeVisible();

    await page.goto(`/projects/${project.id}/modules/context_strategy/open-questions/${second.id}`);
    await expect(page.getByRole("button", { name: "Next step: Investigating" })).toBeVisible();
    expect(await recordActionNames(page, "Open Question")).not.toContain("Skip steps…");
  });

  test("an exempt project may skip steps again", async () => {
    await page.goto(`/orgs/${org.id}/admin`);
    await selectOrgAdminGroup(page, "Lifecycles");
    const section = page.getByRole("table", { name: "Lifecycle rules by record type" }).getByRole("row", { name: /All record types/ });
    await section.getByRole("button", { name: "Actions for All record types" }).click();
    await page.getByRole("menuitem", { name: "Exempt a project" }).click();
    const dialog = page.getByRole("dialog", { name: "Exempt a project from the ban on skipping steps" });
    await dialog.getByRole("combobox", { name: /Project/ }).selectOption({ label: `${project.code} ${projectName}` });
    await dialog.getByRole("button", { name: "Exempt a project" }).click();
    await expect(section.getByText(projectName, { exact: false })).toBeVisible();

    await page.goto(`/projects/${project.id}/admin`);
    await selectProjectAdminGroup(page, "Lifecycles");
    await expect(page.getByText("Exempt from the organisation's ban on skipping steps")).toBeVisible();
    await expect(page.getByRole("checkbox", { name: "Allow skipping steps" })).toBeEnabled();

    await page.goto(`/projects/${project.id}/modules/context_strategy/open-questions/${second.id}`);
    await chooseRecordMenuAction(page, "Skip steps…");
    const skip = page.getByRole("dialog", { name: "Skip steps of this Open Question" });
    await skip.getByRole("combobox", { name: /Move to/ }).selectOption({ label: "Completed (skips Investigating)" });
    await skip.getByLabel(/Reason/).fill("Urgent customer request");
    await skip.getByRole("button", { name: "Skip steps" }).click();
    await expectCurrentStep(page, "Completed");
  });
});
