import { expect, type Page, test } from "@playwright/test";

import {
  expectCurrentStep, installCleanupHook, promoteTo, selectOrgAdminGroup, selectProjectAdminGroup, withFilters,
} from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg, statusBadge } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: a traceability manager says what a requirement must link to, from a built-in template or from empty,
 * sees what does not, and waives one with an approved exception; a matrix and the coverage figures show the same links.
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

/** Opens a built-in template of a rule or matrix in its editor, from the New control's second choice. */
async function chooseTemplate(page: Page, kind: "rule" | "matrix", template: string) {
  await page.getByRole("button", { name: `More ways to add a ${kind}` }).click();
  await page.getByRole("menuitem", { name: `New ${kind} from template` }).click();
  const chooser = page.getByRole("dialog", { name: `New ${kind} from template` });
  await chooser.getByRole("combobox", { name: "Template" }).selectOption({ label: template });
  await chooser.getByRole("button", { name: "Continue" }).click();
}

test.describe("Traceability screens", () => {
  test("a rule, its status, an approved exception, a matrix and coverage", async ({ page }) => {
    test.setTimeout(180_000);
    const { project, adminHeaders } = await setUpOrg(page, "TraceScreens", false, MODULE_NAME);
    const { lonely } = await seedRequirements(page, adminHeaders, project.id);
    const requirementUrl = `/projects/${project.id}/requirements/${lonely.id}`;

    await test.step("a rule is started from a template in Project Administration", async () => {
      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Traceability rules", "Governance");
      await chooseTemplate(page, "rule", "Requirement has a verifying action");
      const dialog = page.getByRole("dialog", { name: "New rule" });
      await expect(dialog.getByRole("textbox", { name: "Name" })).toHaveValue("Requirement has a verifying action");
      await dialog.getByRole("textbox", { name: "Name" }).fill("Requirements are tested");
      await dialog.getByRole("radio", { name: "Warning" }).check();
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
      await expectCurrentStep(page, "Under review");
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
      await expect(page.getByRole("region", { name: "Matrices" })).toHaveCount(0);
      await page.getByRole("button", { name: "Actions for Requirement", exact: true }).click();
      await page.getByRole("menuitem", { name: "Show record status" }).click();
      const records = page.getByRole("table", { name: "Record status" });
      await expect(records.getByRole("row", { name: /Lonely timing/ }).getByText("Excepted")).toBeVisible();
    });

    await test.step("the Matrices tab shows how far each matrix reaches", async () => {
      await page.getByRole("tab", { name: "Matrices" }).click();
      const row = page.getByRole("table", { name: "Traceability matrices" }).getByRole("row", { name: /Requirement tests/ });
      await expect(row).toContainText(/: \d+ of \d+ \(\d+%\)/);
    });

    await test.step("record types are searched and narrowed to a gap, and the address keeps both", async () => {
      await page.goto(`/projects/${project.id}/modules/traceability/overview`);
      const types = page.getByRole("table", { name: "Coverage by record type" });
      const section = page.getByRole("region", { name: "Record types" });
      const requirementRow = types.getByRole("row", { name: /^Requirement/ });
      await expect(requirementRow).toBeVisible();
      const everyType = await types.getByRole("row").count();
      await withFilters(page, () => page.getByLabel("Coverage gap", { exact: true }).selectOption({ label: "No rules apply" }));
      await expect(requirementRow).toHaveCount(0);
      await withFilters(page, () => page.getByLabel("Coverage gap", { exact: true }).selectOption({ label: "All record types" }));
      await section.getByPlaceholder("Search by record type").fill("requirement");
      await expect(requirementRow).toBeVisible();
      await expect.poll(() => types.getByRole("row").count()).toBeLessThan(everyType);
      await expect(page).toHaveURL(/type_search=requirement/);
      await page.reload();
      await expect(section.getByPlaceholder("Search by record type")).toHaveValue("requirement");
      await expect(requirementRow).toBeVisible();
    });

    await test.step("the Rules tab shows a rule's results and leads to the status of its records", async () => {
      await page.getByRole("tab", { name: "Rules" }).click();
      const rules = page.getByRole("table", { name: "Rules in effect" });
      await rules.getByRole("button", { name: "Actions for Requirements are tested" }).click();
      await page.getByRole("menuitem", { name: "Show results" }).click();
      const results = page.getByRole("dialog", { name: "Results: Requirements are tested" });
      await expect(results).toBeVisible();
      await results.getByRole("button", { name: "Close" }).click();
      await rules.getByRole("button", { name: "Actions for Requirements are tested" }).click();
      await page.getByRole("menuitem", { name: "Show record status" }).click();
      await expect(page.getByRole("tab", { name: "Coverage" })).toHaveAttribute("aria-selected", "true");
      await expect(page.getByRole("table", { name: "Record status" })).toBeInViewport();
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

      // The profile's Overview lists what it sets, with a shortcut that opens the rule builder.
      await page.getByRole("button", { name: "Add a rule for a record type" }).click();
      await expect(page.getByRole("tab", { name: "Rules" })).toHaveAttribute("aria-selected", "true");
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

    await test.step("a rule and a matrix from templates take the organisation's own types", async () => {
      await page.getByRole("tab", { name: "Rules" }).click();
      // The default requirement types are matched by name, so the template needs no further choice.
      await chooseTemplate(page, "rule", "Project requirement derives from a Stakeholder requirement");
      const rule = page.getByRole("dialog", { name: "New rule" });
      await expect(rule.getByRole("combobox", { name: "Sub-type" })).toHaveValue("Project Requirement");
      await rule.getByRole("button", { name: "Create" }).click();
      await expect(
        page.getByRole("table", { name: "Profile rules" }).getByText("Project Requirement derives from Stakeholder Requirement"),
      ).toBeVisible();

      await page.getByRole("tab", { name: "Matrices" }).click();
      await chooseTemplate(page, "matrix", "Business to Stakeholder to Project requirements");
      await page.getByRole("dialog", { name: "New matrix" }).getByRole("button", { name: "Create" }).click();
      await expect(
        page.getByRole("table", { name: "Profile matrices" })
          .getByText("Business Requirement to Stakeholder Requirement to Project Requirement"),
      ).toBeVisible();
    });

    await test.step("the project sees both, and the hierarchy the rule describes", async () => {
      await page.goto(`/projects/${project.id}/modules/traceability/overview?view=matrices`);
      await expect(page.getByRole("table", { name: "Traceability matrices" }).getByText("Safety tests")).toBeVisible();
      await page.getByRole("button", { name: "List actions" }).click();
      await page.getByRole("menuitem", { name: "Generate from a template" }).click();
      const chooser = page.getByRole("dialog", { name: "Unsaved matrix from template" });
      await chooser.getByRole("combobox", { name: "Template" }).selectOption({ label: "Requirements to verifying actions" });
      await chooser.getByRole("button", { name: "Continue" }).click();
      await page.getByRole("dialog", { name: "Unsaved matrix" }).getByRole("button", { name: "Generate" }).click();
      await expect(page.getByRole("region", { name: "Unsaved matrix" })).toBeVisible();
      await page.getByRole("tab", { name: "Rules" }).click();
      await page.getByRole("button", { name: "Tree", exact: true }).click();
      await expect(page).toHaveURL(/rules_view=tree/);
      await expect(page.getByRole("region", { name: "Rules in effect" }).getByText("Action", { exact: true })).toBeVisible();
      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Traceability rules", "Governance");
      const rules = page.getByRole("table", { name: "Traceability rules" });
      for (const name of ["Safety requirements are tested", "Project Requirement derives from Stakeholder Requirement"]) {
        await expect(rules.getByRole("row", { name: new RegExp(name) }).getByText("Profile: Safety")).toBeVisible();
      }
    });
  });
});
