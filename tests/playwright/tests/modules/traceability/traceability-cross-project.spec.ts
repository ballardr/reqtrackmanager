import { expect, type Page, test } from "@playwright/test";

import { installCleanupHook, loginAs, PASSWORD, selectOrgAdminGroup } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: an organisation decides what traceability status screens count across nested projects. A requirement of
 * a child project that links to a requirement of its parent meets a rule limited to parent projects, and the choice in
 * Organisation Administration is saved and kept. A person who may open only the child project is told that links are left out.
 *
 * Each test builds its own disposable org (see `../stakeholders/helpers.ts`), so none depends on seeded state or on
 * another test having run.
 */

const MODULE_NAME = "Traceability & Governance";

type Headers = { Authorization: string };

async function send(page: Page, headers: Headers, method: "post" | "put" | "get", path: string, data?: unknown) {
  const response = await page.request[method](`${API_BASE_URL}/api/v1${path}`, { headers, data });
  expect(response.status(), await response.text()).toBeLessThan(300);
  return response.status() === 204 ? null : response.json();
}

/** A requirement in a project, in a component and category created for it. */
async function requirement(page: Page, headers: Headers, projectId: string, name: string) {
  const component = await send(page, headers, "post", `/projects/${projectId}/components`, { name: "Software", prefix: "SW" });
  const category = await send(page, headers, "post", `/projects/${projectId}/categories`, {
    name: "Performance", prefix: "PERF", component_id: component.id,
  });
  return send(page, headers, "post", `/projects/${projectId}/requirements`, {
    name, component_id: component.id, category_id: category.id,
  });
}

/** Links a requirement of `child` to one of `project` and gives `child` a rule that asks for such a link. */
async function linkToTheParent(page: Page, headers: Headers, org: { id: string }, project: { id: string }, child: { id: string }) {
  const above = await requirement(page, headers, project.id, "Programme timing");
  const below = await requirement(page, headers, child.id, "Subsystem timing");
  const linkTypes: { id: string; forward_name: string }[] = await send(page, headers, "get", `/orgs/${org.id}/link-types`);
  const derives = linkTypes.find((t) => t.forward_name === "Derives from")!;
  await send(page, headers, "post", `/projects/${child.id}/artefacts/requirement/${below.id}/links`, {
    link_type_id: derives.id, direction: "outgoing", other_type: "requirement", other_id: above.id,
    other_project_id: project.id,
  });
  await send(page, headers, "post", `/projects/${child.id}/modules/traceability/rules`, {
    name: "Derived from the programme", source_type: "requirement", level: "warning",
    requires: { op: "link", targets: [{ artefact_type: "requirement" }], projects: ["parent_project"] },
  });
  return below;
}

test.describe("Cross-project traceability", () => {
  test("a child requirement meets a rule through its parent, and the organisation chooses what screens count", async ({ page }) => {
    const { org, project, child, adminHeaders: headers } = await setUpOrg(page, "CrossTrace", true, MODULE_NAME);

    await test.step("link the child's requirement to the parent's and require such a link", async () => {
      const below = await linkToTheParent(page, headers, org, project, child);
      const status = await send(page, headers, "get", `/projects/${child.id}/modules/traceability/status/requirement/${below.id}`);
      expect([status.status, status.cross_project_counting]).toEqual(["complete", "viewer"]);
    });

    await test.step("count every parent and child project in the organisation's setting", async () => {
      await page.goto(`/orgs/${org.id}/admin`);
      await selectOrgAdminGroup(page, "Cross-project traceability", "Governance");
      const field = page.getByLabel("Links counted on status screens");
      await expect(field).toHaveValue("viewer");
      await field.selectOption({ label: "Every parent and child project" });
      await page.getByRole("button", { name: "Save" }).click();
      await expect(page.getByText("The cross-project setting is saved.")).toBeVisible();
    });

    await test.step("the choice is kept", async () => {
      await page.reload();
      await expect(page.getByLabel("Links counted on status screens")).toHaveValue("everyone");
    });
  });

  test("a person who cannot open the parent project is told that links are not counted, not how many or where", async ({ page }) => {
    const { org, project, child, adminHeaders: headers, suffix } = await setUpOrg(page, "CrossTraceHidden", true, MODULE_NAME);
    await linkToTheParent(page, headers, org, project, child);
    const email = `e2e-child-only-${suffix}@example.com`;
    const member = await send(page, headers, "post", `/orgs/${org.id}/users`, { email, display_name: "E2E Child Only", password: PASSWORD, role: "member" });
    await send(page, headers, "post", `/projects/${child.id}/roles`, { user_id: member.user_id, role: "stakeholder" });
    const withheld = page.getByText(/Some links to records in parent or child projects are not counted/);
    const coverage = `/projects/${child.id}/modules/traceability/overview?view=coverage&type=requirement`;

    // The administrator can open both projects, so nothing is left out.
    await page.goto(coverage);
    await expect(page.getByRole("table", { name: "Record status" }).getByText("Complete", { exact: true })).toBeVisible();
    await expect(withheld).toHaveCount(0);

    await loginAs(page, email, PASSWORD);
    await page.goto(coverage);
    await expect(page.getByRole("table", { name: "Record status" }).getByText("Incomplete", { exact: true })).toBeVisible();
    await expect(withheld.first()).toBeVisible();
    for (const text of await withheld.allInnerTexts()) expect(text).not.toMatch(/\d/);
    await expect(page.getByText("Programme timing")).toHaveCount(0);
  });
});
