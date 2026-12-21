import { expect, test, type Page } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { openAddLinkDialog } from "../linksPanel";
import { selectOptionContaining } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: a Future State is a Strategy of the type "Future state". A person creates a Strategy of each type, changes a
 * record's type without changing its code, hides a type in one project and shows it again, follows the address a Future State
 * page had before the merge, and links a Future state to a Requirement.
 *
 * Builds one disposable organisation per test with Context & Strategy on (see `../stakeholders/helpers.ts`), so it depends on no
 * seeded state.
 */
/** The editable name field of a Strategy type row in a type list. */
const typeNameInput = (page: Page, value: string) => page.locator(`input.input[value="${value}"]:not([placeholder])`);
const strategiesPath = (projectId: string) => `/projects/${projectId}/modules/context_strategy/strategies`;

test.describe("Context & Strategy: Strategy types", () => {
  test("creates a Strategy of each type and changes a record's type without changing its code", async ({ page }) => {
    test.setTimeout(120_000);
    const { suffix, project } = await setUpOrg(page, "StrTypes", false, "Context & Strategy");
    const strategyTitle = `Plan of action ${suffix}`;
    const futureStateTitle = `Certified platform ${suffix}`;

    await page.goto(strategiesPath(project.id));
    await test.step("a new Strategy takes the type Strategy", async () => {
      await page.getByRole("button", { name: "New Strategy" }).click();
      const dialog = page.getByRole("dialog", { name: "New Strategy (project)" });
      await expect(dialog.getByLabel("Type")).toHaveValue(/.+/);
      await expect(dialog.getByLabel("Type").locator("option:checked")).toHaveText("Strategy");
      await dialog.getByLabel("Strategy title").fill(strategyTitle);
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(page.getByRole("button", { name: strategyTitle })).toBeVisible();
    });

    await test.step("a Strategy of the type Future state is numbered with its own prefix and needs no objective", async () => {
      await page.getByRole("button", { name: "New Strategy" }).click();
      const dialog = page.getByRole("dialog", { name: "New Strategy (project)" });
      await dialog.getByLabel("Type").selectOption({ label: "Future state" });
      await dialog.getByLabel("Strategy title").fill(futureStateTitle);
      await dialog.getByLabel("Target date").fill("2027-06-30");
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(page.getByRole("button", { name: futureStateTitle })).toBeVisible();
    });

    await test.step("the list filters by type", async () => {
      await page.getByLabel("Type", { exact: true }).selectOption({ label: "Future state" });
      await expect(page).toHaveURL(/type=future_state/);
      await expect(page.getByRole("button", { name: futureStateTitle })).toBeVisible();
      await expect(page.getByRole("button", { name: strategyTitle })).toHaveCount(0);
      await page.getByLabel("Type", { exact: true }).selectOption({ label: "All types" });
    });

    await test.step("changing the type keeps the code and adds a version", async () => {
      await page.getByRole("button", { name: futureStateTitle }).click();
      await expect(page.getByRole("heading", { name: futureStateTitle })).toBeVisible();
      await expect(page.getByText(/FUT-001/).first()).toBeVisible();
      await page.getByRole("button", { name: "Edit" }).first().click();
      const dialog = page.getByRole("dialog", { name: `Edit ${futureStateTitle}` });
      await expect(dialog.getByLabel("Type").locator("option:checked")).toHaveText("Future state");
      await dialog.getByLabel("Type").selectOption({ label: "Strategy" });
      await dialog.getByLabel("Change note").fill("Reclassified");
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(dialog).not.toBeVisible();
      await expect(page.getByText(/FUT-001/).first()).toBeVisible();
      await expect(page.getByText(/Version 2/).first()).toBeVisible();
    });
  });

  test("hides a type in one project and shows it again", async ({ page }) => {
    test.setTimeout(120_000);
    const { project } = await setUpOrg(page, "StrHide", false, "Context & Strategy");

    await page.goto(`/projects/${project.id}/admin/context-strategy-strategy-types`);
    await expect(typeNameInput(page, "Future state")).toBeVisible();
    await page.getByRole("button", { name: "Hide Strategy type in this project" }).nth(1).click();
    await page.getByRole("dialog").getByRole("button", { name: "Hide" }).click();
    await expect(typeNameInput(page, "Future state")).toHaveCount(0);

    await page.goto(strategiesPath(project.id));
    await page.getByRole("button", { name: "New Strategy" }).click();
    const dialog = page.getByRole("dialog", { name: "New Strategy (project)" });
    await expect(dialog.getByLabel("Type").locator("option", { hasText: "Strategy" })).toHaveCount(1);
    await expect(dialog.getByLabel("Type").locator("option", { hasText: "Future state" })).toHaveCount(0);
    await dialog.getByRole("button", { name: "Close" }).click();

    await page.goto(`/projects/${project.id}/admin/context-strategy-strategy-types`);
    await page.getByRole("button", { name: /Add organisation defaults/ }).click();
    await page.getByRole("dialog", { name: "Add organisation defaults" }).getByRole("button", { name: /Add/ }).last().click();
    await expect(typeNameInput(page, "Future state")).toBeVisible();
  });

  test("the addresses a Future State page had before the merge open the Strategy", async ({ page }) => {
    test.setTimeout(120_000);
    const { suffix, project, adminHeaders } = await setUpOrg(page, "StrOld", false, "Context & Strategy");
    const api = `${API_BASE_URL}/api/v1/projects/${project.id}/modules/context_strategy`;
    const types = await (await page.request.get(`${api}/strategy-types`, { headers: adminHeaders })).json();
    const created = await page.request.post(`${api}/strategies`, {
      headers: adminHeaders,
      data: { title: `Old address ${suffix}`, strategy_type_id: types.find((t: { name: string }) => t.name === "Future state").id },
    });
    expect(created.ok(), await created.text()).toBeTruthy();
    const strategy = await created.json();

    await page.goto(`/projects/${project.id}/modules/context_strategy/future-states`);
    await expect(page).toHaveURL(new RegExp(`${strategiesPath(project.id)}\\?type=future_state$`));
    await expect(page.getByRole("button", { name: `Old address ${suffix}` })).toBeVisible();

    await page.goto(`/projects/${project.id}/modules/context_strategy/future-states/${strategy.id}`);
    await expect(page).toHaveURL(new RegExp(`${strategiesPath(project.id)}/${strategy.id}$`));
    await expect(page.getByRole("heading", { name: `Old address ${suffix}` })).toBeVisible();

    const gone = await page.request.get(`${api}/future-states`, { headers: adminHeaders });
    expect(gone.status()).toBe(404);
  });

  test("links a Future state to a Requirement", async ({ page }) => {
    test.setTimeout(120_000);
    const { suffix, project, adminHeaders } = await setUpOrg(page, "StrLink", false, "Context & Strategy");
    const api = `${API_BASE_URL}/api/v1/projects/${project.id}`;
    const post = async (path: string, data: object) => {
      const resp = await page.request.post(`${api}${path}`, { headers: adminHeaders, data });
      expect(resp.ok(), `${path}: ${await resp.text()}`).toBeTruthy();
      return resp.json();
    };
    const component = await post("/components", { name: "Software", prefix: "SW" });
    const category = await post("/categories", { name: "Performance", prefix: "PERF", component_id: component.id });
    const requirement = await post("/requirements", { name: `Report in 30 seconds ${suffix}`, component_id: component.id, category_id: category.id });
    const types = await (await page.request.get(`${api}/modules/context_strategy/strategy-types`, { headers: adminHeaders })).json();
    const futureState = await post("/modules/context_strategy/strategies", {
      title: `Self-service ${suffix}`, strategy_type_id: types.find((t: { name: string }) => t.name === "Future state").id,
    });

    await page.goto(`${strategiesPath(project.id)}/${futureState.id}`);
    const links = page.getByRole("region", { name: "Links", exact: true });
    await openAddLinkDialog(page, links);
    const dialog = page.getByRole("dialog", { name: "Add a link" });
    await dialog.getByLabel("Link to").selectOption({ label: "Requirement" });
    const record = dialog.getByLabel("Record");
    await selectOptionContaining(record, `Report in 30 seconds ${suffix}`);
    await dialog.getByRole("button", { name: "Add link" }).click();
    await expect(dialog).not.toBeVisible();
    await expect(links.getByRole("link", { name: new RegExp(`Report in 30 seconds ${suffix}`) })).toBeVisible();
    expect(requirement.unique_code).toBeTruthy();
  });
});
