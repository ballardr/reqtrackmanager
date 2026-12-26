import { expect, type Page, test } from "@playwright/test";

import {
  listRecordType,
  deleteOrgOnCleanup, expectCurrentStep, installCleanupHook, loginAs, PASSWORD, promoteTo, selectOrgAdminGroup,
  selectProjectAdminGroup,
} from "./e2e-workflows/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API_BASE_URL = "http://localhost:8000";

/**
 * Job to be done: e2e coverage of lifecycle states as configuration. A project administrator turns an optional state
 * off and a record moves past it in one Promote; the organisation requires the state, which locks the project's row;
 * an exempt project may turn it off again; an approval state (Decision Approved) stays behind its approval dialog.
 *
 * Uses a disposable org, admin and project created through the API, with Context & Strategy and Decision Management
 * enabled for the organisation.
 */
/** A disposable organisation with its administrator, signed in, and a project in it; `label` keeps the names of tests that run at once apart. */
async function createOrgAndProject(page: Page, label: string) {
  const suffix = Date.now();
  const adminEmail = `e2e-lifecycle-admin-${label}-${suffix}@example.com`;
  const projectName = `E2E Lifecycle Project ${label} ${suffix}`;

  const serverAdminToken = (await (await page.request.post(`${API_BASE_URL}/api/v1/auth/login`, {
    data: { email: "admin@example.com", password: "ChangeMe123!" },
  })).json()).access_token;
  const serverAdminHeaders = { Authorization: `Bearer ${serverAdminToken}` };
  const org = await (await page.request.post(`${API_BASE_URL}/api/v1/orgs`, {
    headers: serverAdminHeaders, data: { name: `E2E Lifecycle Org ${label} ${suffix}` },
  })).json();
  deleteOrgOnCleanup({ id: org.id });
  await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
    headers: serverAdminHeaders,
    data: { email: adminEmail, display_name: "E2E Lifecycle Admin", password: PASSWORD, role: "org_admin" },
  });

  await loginAs(page, adminEmail, PASSWORD);
  const adminToken = await page.evaluate(() => localStorage.getItem("reqtrack_token"));
  const headers = { Authorization: `Bearer ${adminToken}` };
  for (const key of ["context_strategy", "decisions"]) {
    const enabled = await page.request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/${key}`, { headers, data: { enabled: true } });
    expect(enabled.ok()).toBeTruthy();
  }
  const project = await (await page.request.post(`${API_BASE_URL}/api/v1/projects`, {
    headers, data: { organization_id: org.id, name: projectName, summary: "" },
  })).json();
  return { suffix, org, project, projectName, headers };
}

test.describe("Lifecycles: project configuration and organisation requirement", () => {
  test("a project turns optional states off and a record moves past them in one Promote", async ({ page }) => {
    const { suffix, project, headers } = await createOrgAndProject(page, "config");
    const questionText = `Which export format ${suffix}`;
    const decisionTitle = `Use Postgres ${suffix}`;

    const question = await (await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/modules/context_strategy/open-questions`, {
      headers, data: { question: questionText, context: "Reports are slow to produce.", priority: "medium" },
    })).json();
    const decisionTypes = await (await page.request.get(`${API_BASE_URL}/api/v1/projects/${project.id}/modules/decisions/decision-types`, { headers })).json();
    const decision = await (await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/modules/decisions`, {
      headers, data: { title: decisionTitle, decision_statement: "We will use PostgreSQL.", decision_type_id: decisionTypes[0].id },
    })).json();

    await test.step("a project administrator turns Investigating off, so Open promotes straight to Completed", async () => {
      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Lifecycles");
      // The skipping-steps group is drawn with the record types, so the first Add button is theirs.
      await expect(page.getByRole("region", { name: "Skipping steps" })).toBeVisible();
      await listRecordType(page, page.getByRole("button", { name: "Add record type" }).first(), "Open Question (Context & Strategy)");
      const investigating = page.getByRole("checkbox", { name: "Use Investigating" });
      await expect(investigating).toBeChecked();
      await investigating.click();
      await page.getByRole("button", { name: "Save lifecycle rules" }).first().click();
      await expect(page.getByText("The lifecycle settings were saved.")).toBeVisible();
      await expect(investigating).not.toBeChecked();

      await page.goto(`/projects/${project.id}/modules/context_strategy/open-questions/${question.id}`);
      await expect(page.getByRole("button", { name: "Next step: Completed" })).toBeVisible();
      await expect(page.getByRole("button", { name: "Next step: Investigating" })).toHaveCount(0);
      await promoteTo(page, "Completed");
      await page.getByRole("dialog", { name: "Complete this Open Question?" }).getByRole("button", { name: "Complete" }).click();
      await expectCurrentStep(page, "Completed");
    });

    await test.step("a Decision with its review step off still needs the approval dialog", async () => {
      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Lifecycles");
      await expect(page.getByRole("region", { name: "Skipping steps" })).toBeVisible();
      await listRecordType(page, page.getByRole("button", { name: "Add record type" }).first(), "Decision (Decision Management)");
      // Several types share these state names, so the row of the Decision type is addressed by its region.
      const row = page.getByRole("region", { name: /^Decision( \(.*\))?$/ });
      await row.getByRole("checkbox", { name: "Use Under review" }).click();
      await expect(row.getByRole("checkbox", { name: "Use Under review" })).not.toBeChecked();
      await page.getByRole("button", { name: "Save lifecycle rules" }).first().click();
      await expect(page.getByText("The lifecycle settings were saved.")).toBeVisible();

      await page.goto(`/projects/${project.id}/modules/decisions/${decision.id}`);
      await promoteTo(page, "Approved");
      await page.getByRole("dialog", { name: "Approve this Decision?" }).getByRole("button", { name: "Approve" }).click();
      await expectCurrentStep(page, "Approved");
    });
  });

  test("the organisation requires Investigating, which locks the project's row until an exemption lifts it", async ({ page }) => {
    const { org, project, projectName } = await createOrgAndProject(page, "requirement");

    await test.step("the organisation requires Investigating, which locks the project's row", async () => {
      await page.goto(`/orgs/${org.id}/admin`);
      await selectOrgAdminGroup(page, "Lifecycles");
      const add = page.getByRole("region", { name: "Rules", exact: true }).getByRole("button", { name: "Add record type" });
      await listRecordType(page, add, "Open Question (Context & Strategy)");
      await page.getByRole("checkbox", { name: "Require Investigating" }).click();
      await expect(page.getByRole("checkbox", { name: "Require Investigating" })).toBeChecked();
      await page.getByRole("button", { name: "Save lifecycle rules" }).first().click();
      await expect(page.getByText("The lifecycle settings were saved.")).toBeVisible();

      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Lifecycles");
      const triaged = page.getByRole("checkbox", { name: "Use Investigating" });
      await expect(triaged).toBeChecked();
      await expect(triaged).toBeDisabled();
      await expect(page.getByText("Required by the organisation")).toBeVisible();
    });

    await test.step("an exempt project may turn the required state off again", async () => {
      await page.goto(`/orgs/${org.id}/admin`);
      await selectOrgAdminGroup(page, "Lifecycles");
      const section = page.getByRole("table", { name: "Lifecycle rules by record type" }).getByRole("row", { name: /Open Question/ });
      await section.getByRole("button", { name: /^Actions for Open Question/ }).click();
      await page.getByRole("menuitem", { name: "Exempt a project" }).click();
      const dialog = page.getByRole("dialog");
      await dialog.getByRole("combobox", { name: /Project/ }).selectOption({ label: `${project.code} ${projectName}` });
      await dialog.getByRole("button", { name: "Exempt a project" }).click();
      await expect(section.getByText(projectName, { exact: false })).toBeVisible();

      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Lifecycles");
      await expect(page.getByText("Exempt from the organisation's requirement")).toBeVisible();
      await expect(page.getByRole("checkbox", { name: "Use Investigating" })).toBeEnabled();
    });

    await test.step("a type added with no rule is marked Not saved and is not kept after a reload", async () => {
      await page.goto(`/orgs/${org.id}/admin`);
      await selectOrgAdminGroup(page, "Lifecycles");
      const add = page.getByRole("region", { name: "Rules", exact: true }).getByRole("button", { name: "Add record type" });
      await listRecordType(page, add, "Decision (Decision Management)");
      const row = page.getByRole("table", { name: "Lifecycle rules by record type" }).getByRole("row", { name: /Decision/ });
      await expect(row.getByText("Not saved")).toBeVisible();
      const required = row.getByRole("checkbox", { name: /^Require / }).first();
      const save = page.getByRole("button", { name: "Save lifecycle rules" }).first();
      await required.click();
      await expect(required).toBeChecked();
      await save.click();
      await expect(row.getByText("Not saved")).toHaveCount(0);
      await required.click();
      await expect(required).not.toBeChecked();
      await save.click();
      await expect(row.getByText("Not saved")).toBeVisible();
      await page.reload();
      await selectOrgAdminGroup(page, "Lifecycles");
      await expect(page.getByRole("table", { name: "Lifecycle rules by record type" }).getByRole("row", { name: /Decision/ })).toHaveCount(0);
    });

    await test.step("removing the type's rule clears its requirement and exemptions and drops its row", async () => {
      await page.goto(`/orgs/${org.id}/admin`);
      await selectOrgAdminGroup(page, "Lifecycles");
      const table = page.getByRole("table", { name: "Lifecycle rules by record type" });
      await table.getByRole("button", { name: /^Actions for Open Question/ }).click();
      await page.getByRole("menuitem", { name: "Remove record type row" }).click();
      await expect(table.getByRole("row", { name: /Open Question/ })).toHaveCount(0);
      await page.reload();
      await selectOrgAdminGroup(page, "Lifecycles");
      await expect(page.getByRole("table", { name: "Lifecycle rules by record type" }).getByRole("row", { name: /Open Question/ })).toHaveCount(0);
    });
  });
});
