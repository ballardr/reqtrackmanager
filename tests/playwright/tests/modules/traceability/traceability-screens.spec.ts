import { expect, type Page, test } from "@playwright/test";

import {
  expectCurrentStep, installCleanupHook, promoteTo, selectOrgAdminGroup, selectProjectAdminGroup,
} from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg, statusBadge } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: a traceability manager says what a requirement must link to, sees what does not, and waives one with
 * an approved exception; a matrix and the coverage figures show the same links.
 *
 * Each test builds its own disposable org (see `../stakeholders/helpers.ts`), so none depends on seeded state or on
 * another test having run.
 */

const MODULE_NAME = "Traceability & Governance";

type Headers = { Authorization: string };

async function send(page: Page, headers: Headers, method: "post" | "get", path: string, data?: unknown) {
  const response = await page.request[method](`${API_BASE_URL}/api/v1${path}`, { headers, data });
  expect(response.status(), await response.text()).toBeLessThan(300);
  return response.status() === 204 ? null : response.json();
}

/** Two requirements: one with a linked action, one with no link at all. */
async function seedRequirements(page: Page, headers: Headers, projectId: string) {
  const project = `/projects/${projectId}`;
  const component = await send(page, headers, "post", `${project}/components`, { name: "Software", prefix: "SW" });
  const category = await send(page, headers, "post", `${project}/categories`, { name: "Performance", prefix: "PERF", component_id: component.id });
  const requirement = (name: string) =>
    send(page, headers, "post", `${project}/requirements`, { name, component_id: component.id, category_id: category.id });
  const linked = await requirement("Linked timing");
  const lonely = await requirement("Lonely timing");
  const actionTypes: { id: string }[] = await send(page, headers, "get", `${project}/action-types`);
  await send(page, headers, "post", `${project}/requirements/${linked.id}/actions/create-and-link`, {
    title: "Bench test", action_type_id: actionTypes[0].id,
  });
  return { linked, lonely };
}

test.describe("Traceability screens", () => {
  test("a rule, its status, an approved exception, a matrix and coverage", async ({ page }) => {
    test.setTimeout(180_000);
    const { project, adminHeaders } = await setUpOrg(page, "TraceScreens", false, MODULE_NAME);
    const { lonely } = await seedRequirements(page, adminHeaders, project.id);
    const requirementUrl = `/projects/${project.id}/requirements/${lonely.id}`;

    await test.step("a rule is built from a preset in Project Administration", async () => {
      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Traceability rules", "Governance");
      await page.getByRole("button", { name: "New rule" }).click();
      const dialog = page.getByRole("dialog", { name: "New rule" });
      await dialog.getByRole("textbox", { name: "Name" }).fill("Requirements are tested");
      await dialog.getByRole("combobox", { name: "Level" }).selectOption({ label: "Warning" });
      await dialog.getByRole("combobox", { name: "Record type", exact: true }).selectOption({ label: "Requirement" });
      await dialog.getByRole("combobox", { name: "Start from" }).selectOption({ label: "Type linking required" });
      await dialog.getByRole("combobox", { name: "Linked record type" }).selectOption({ label: "Action" });
      await expect(dialog.getByRole("combobox", { name: "Link direction" })).toHaveValue("incoming");
      await dialog.getByRole("button", { name: "Use this preset" }).click();
      await dialog.getByRole("button", { name: "Create" }).click();
      await expect(page.getByText("Rule created.")).toBeVisible();
      await expect(page.getByRole("table", { name: "Traceability rules" }).getByText("Requirements are tested")).toBeVisible();
    });

    await test.step("the requirements list shows each record's status and narrows to orphans", async () => {
      await page.goto(`/projects/${project.id}/requirements`);
      await page.getByRole("button", { name: "List view" }).click();
      await expect(page.getByRole("columnheader", { name: "Traceability" })).toBeVisible();
      await expect(page.getByRole("row", { name: /Lonely timing/ }).getByText("Incomplete", { exact: true })).toBeVisible();
      await expect(page.getByRole("row", { name: /Linked timing/ }).getByText("Complete", { exact: true })).toBeVisible();
      await page.getByRole("checkbox", { name: "Orphans only" }).check();
      await expect(page.getByRole("row", { name: /Linked timing/ })).toHaveCount(0);
      await expect(page.getByRole("row", { name: /Lonely timing/ })).toBeVisible();
      await expect(page).toHaveURL(/record_filter=orphans/);
    });

    await test.step("the record says it is an orphan and does not meet the rule", async () => {
      await page.goto(requirementUrl);
      await expect(statusBadge(page, "Orphan")).toBeVisible();
      const card = page.getByRole("region", { name: "Traceability", exact: true });
      await expect(card.getByRole("region", { name: "Requirements are tested" }).getByRole("img", { name: "Not met" })).toBeVisible();
    });

    await test.step("an exception is requested from the record and approved", async () => {
      await page.getByRole("region", { name: "Exceptions" }).getByRole("button", { name: "New exception" }).click();
      const dialog = page.getByRole("dialog", { name: "Request an exception" });
      await dialog.getByRole("combobox", { name: "Rule" }).selectOption({ label: "Requirements are tested (Not met)" });
      await dialog.getByRole("textbox", { name: "Reason" }).fill("Tested during the flight programme.");
      await dialog.getByRole("button", { name: "Request", exact: true }).click();
      await page.getByRole("region", { name: "Exceptions" }).getByRole("link", { name: /Exception to Requirements are tested/ }).click();
      await expectCurrentStep(page, "Requested");
      await promoteTo(page, "Approved");
      const approve = page.getByRole("dialog", { name: "Approve this exception?" });
      await approve.getByRole("textbox", { name: "Comment" }).fill("Accepted for this release.");
      await approve.getByRole("button", { name: "Approve", exact: true }).click();
      await expectCurrentStep(page, "Approved");
      await page.goto(requirementUrl);
      await expect(page.getByRole("region", { name: "Traceability", exact: true }).getByText("Excepted").first()).toBeVisible();
    });

    await test.step("a new exception can also start from the exception list", async () => {
      await page.goto(`/projects/${project.id}/modules/traceability/overview?view=exceptions`);
      await page.getByRole("button", { name: "New exception" }).click();
      const dialog = page.getByRole("dialog", { name: "Request an exception" });
      await dialog.getByRole("combobox", { name: "Record type" }).selectOption({ label: "Requirement" });
      await expect(dialog.getByRole("combobox", { name: "Record", exact: true })).toBeEnabled();
    });

    await test.step("a saved matrix shows the missing link", async () => {
      await page.goto(`/projects/${project.id}`);
      await page.getByRole("link", { name: "Traceability", exact: true }).click();
      await page.getByRole("tab", { name: "Matrices" }).click();
      await page.getByRole("button", { name: "New matrix" }).click();
      const dialog = page.getByRole("dialog", { name: "New matrix" });
      await dialog.getByRole("textbox", { name: "Name" }).fill("Requirement tests");
      await dialog.getByRole("combobox", { name: "First column" }).selectOption({ label: "Requirement" });
      await dialog.getByRole("button", { name: "Column 2: record types" }).click();
      await page.getByRole("checkbox", { name: "Action", exact: true }).check();
      await page.keyboard.press("Escape");
      await dialog.getByRole("button", { name: "Create" }).click();
      await expect(page.getByText("Matrix created.")).toBeVisible();
      const table = page.getByRole("table", { name: "Traceability matrix" });
      await expect(table.getByText("Missing link")).toBeVisible();
      const download = page.waitForEvent("download");
      await page.getByRole("button", { name: "Matrix actions" }).click();
      await page.getByRole("menuitem", { name: "CSV" }).click();
      expect((await download).suggestedFilename()).toBe("Requirement tests.csv");
    });

    await test.step("coverage counts the exception apart and opens the record status", async () => {
      await page.getByRole("tab", { name: "Coverage" }).click();
      const types = page.getByRole("table", { name: "Coverage by record type" });
      await expect(types.getByRole("row", { name: /^Requirement/ })).toBeVisible();
      // Matrix reach is read on its own and arrives in its own section.
      await expect(page.getByRole("table", { name: "Coverage by matrix" })).toBeVisible();
      await page.getByRole("button", { name: "Actions for Requirement", exact: true }).click();
      await page.getByRole("menuitem", { name: "Show record status" }).click();
      const records = page.getByRole("table", { name: "Record status" });
      await expect(records.getByRole("row", { name: /Lonely timing/ }).getByText("Excepted")).toBeVisible();
      await page.getByRole("button", { name: "Actions for Requirements are tested" }).click();
      await page.getByRole("menuitem", { name: "Show results" }).click();
      await expect(page.getByRole("dialog", { name: "Results: Requirements are tested" })).toBeVisible();
    });
  });

  test("a governance profile holds rules and matrices, and the rules draw a hierarchy", async ({ page }) => {
    test.setTimeout(120_000);
    const { project } = await setUpOrg(page, "TraceProfile", false, MODULE_NAME);

    await test.step("an Enforced profile gets a rule and a matrix", async () => {
      await selectOrgAdminGroup(page, "Profiles", "Governance");
      await page.getByRole("button", { name: "New profile" }).click();
      const dialog = page.getByRole("dialog", { name: "New profile" });
      await dialog.getByRole("textbox", { name: "Name" }).fill("Safety");
      await dialog.getByRole("combobox", { name: "Mode" }).selectOption({ label: "Enforced" });
      await dialog.getByRole("button", { name: "Create" }).click();

      await page.getByRole("tab", { name: "Rules" }).click();
      await page.getByRole("button", { name: "New rule" }).click();
      const rule = page.getByRole("dialog", { name: "New rule" });
      await rule.getByRole("textbox", { name: "Name" }).fill("Safety requirements are tested");
      await rule.getByRole("combobox", { name: "Record type", exact: true }).selectOption({ label: "Requirement" });
      await rule.getByRole("button", { name: "Requires: add link requirement" }).click();
      await rule.getByRole("button", { name: "Requires 1: record types" }).click();
      await page.getByRole("checkbox", { name: "Action", exact: true }).check();
      await page.keyboard.press("Escape");
      await rule.getByRole("button", { name: "Create" }).click();
      await expect(page.getByRole("table", { name: "Profile rules" }).getByText("Safety requirements are tested")).toBeVisible();

      await page.getByRole("tab", { name: "Matrices" }).click();
      await page.getByRole("button", { name: "New matrix" }).click();
      const matrix = page.getByRole("dialog", { name: "New matrix" });
      await matrix.getByRole("textbox", { name: "Name" }).fill("Safety tests");
      await matrix.getByRole("combobox", { name: "First column" }).selectOption({ label: "Requirement" });
      await matrix.getByRole("button", { name: "Column 2: record types" }).click();
      await page.getByRole("checkbox", { name: "Action", exact: true }).check();
      await page.keyboard.press("Escape");
      await matrix.getByRole("button", { name: "Create" }).click();
      await expect(page.getByRole("table", { name: "Profile matrices" }).getByText("Safety tests")).toBeVisible();
    });

    await test.step("the project sees both, and the hierarchy the rule describes", async () => {
      await page.goto(`/projects/${project.id}/modules/traceability/overview?view=matrices`);
      await expect(page.getByRole("table", { name: "Traceability matrices" }).getByText("Safety tests")).toBeVisible();
      await page.getByRole("tab", { name: "Hierarchy" }).click();
      await expect(page.getByRole("region", { name: "Rule hierarchy" }).getByText("Action", { exact: true })).toBeVisible();
      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Traceability rules", "Governance");
      await expect(page.getByRole("table", { name: "Traceability rules" }).getByText("Profile: Safety")).toBeVisible();
    });
  });
});
