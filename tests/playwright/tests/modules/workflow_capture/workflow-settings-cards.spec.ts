import { type APIRequestContext, expect, test } from "@playwright/test";

import { addDefinition, apiHeaders, deleteOrgOnCleanup, ensureExpanded, installCleanupHook, loginAs, PASSWORD, SERVER_ADMIN_LOGIN } from "../../e2e-workflows/helpers";

/**
 * Workflow settings (Project and Organisation administration): five cards whose headings close, the most used first (Workflow
 * types open, the rest closed), remembered per person; the type list with its Add control in the card's heading and Source and
 * Enabled as headed columns; and the common step types as one table grouped by category.
 * Each test builds its own organisation through the API and deletes it afterwards, so it runs alone, repeated or in any order.
 */
const API = "http://localhost:8000/api/v1";
const CARDS = ["Workflow types", "Workflow type", "Common step types", "Review", "Approval"];

interface World {
  email: string;
  organizationId: string;
  projectId: string;
}

async function post<T>(request: APIRequestContext, headers: Record<string, string>, path: string, data: unknown): Promise<T> {
  const response = await request.post(`${API}${path}`, { headers, data });
  expect(response.ok(), `POST ${path}: ${response.status()}`).toBeTruthy();
  return (response.status() === 204 ? undefined : await response.json()) as T;
}

/** An organisation with the module on, its administrator and a project. */
async function buildWorld(request: APIRequestContext): Promise<World> {
  const suffix = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
  const admin = await apiHeaders(request, SERVER_ADMIN_LOGIN.email, SERVER_ADMIN_LOGIN.password);
  const org = await post<{ id: string }>(request, admin, "/orgs", { name: `E2E Settings Cards ${suffix}` });
  deleteOrgOnCleanup({ id: org.id });
  const email = `e2e-settings-cards-${suffix}@example.com`;
  await post(request, admin, `/orgs/${org.id}/users`, {
    email, display_name: "E2E Settings Cards Admin", password: PASSWORD, role: "org_admin",
  });
  const headers = await apiHeaders(request, email);
  const enabled = await request.put(`${API}/orgs/${org.id}/modules/workflow_capture`, { headers, data: { enabled: true } });
  expect(enabled.ok()).toBeTruthy();
  const project = await post<{ id: string }>(request, headers, "/projects", {
    organization_id: org.id, name: `Settings cards project ${suffix}`, summary: "",
  });
  return { email, organizationId: org.id, projectId: project.id };
}

test.describe("Workflow settings cards", () => {
  installCleanupHook();

  for (const scope of ["project", "organisation"] as const) {
    test(`the ${scope} page lists the cards most used first, with Workflow types open and the rest closed`, async ({ page, request }) => {
      const world = await buildWorld(request);
      await loginAs(page, world.email);
      await page.goto(scope === "project"
        ? `/projects/${world.projectId}/admin/workflow-capture-settings`
        : `/orgs/${world.organizationId}/admin/workflow-capture-settings`);

      const bars = page.getByRole("button", { name: / section$/ });
      await expect(bars).toHaveCount(CARDS.length);
      await expect(bars).toHaveText(CARDS);
      await expect(page.getByRole("button", { name: "Workflow types section" })).toHaveAttribute("aria-expanded", "true");
      for (const closed of CARDS.slice(1)) {
        await expect(page.getByRole("button", { name: `${closed} section` })).toHaveAttribute("aria-expanded", "false");
      }
      await expect(page.getByRole("combobox", { name: "Changes during review" })).toHaveCount(0);

      await test.step("a card the person opens or closes stays so after a reload", async () => {
        await ensureExpanded(page, "Review");
        await expect(page.getByRole("checkbox", { name: "Projects cannot change the review guard" }).or(page.getByRole("combobox", { name: "Changes during review" }))).toBeVisible();
        await page.getByRole("button", { name: "Workflow types section" }).click();
        await expect(page.getByRole("button", { name: "Workflow types section" })).toHaveAttribute("aria-expanded", "false");
        await page.reload();
        await expect(page.getByRole("button", { name: "Review section" })).toHaveAttribute("aria-expanded", "true");
        await expect(page.getByRole("button", { name: "Workflow types section" })).toHaveAttribute("aria-expanded", "false");
      });
    });
  }

  test("the type list has its Add control in the card heading and Source and Enabled as headed columns", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/admin/workflow-capture-settings`);

    const card = page.locator(".card").filter({ has: page.getByRole("button", { name: "Workflow types section" }) });
    await expect(card.getByRole("textbox", { name: "Project Workflow type name" })).toHaveCount(3);
    for (const heading of ["Name", "Definition", "Source", "Enabled"]) {
      await expect(card.locator(".definition-grid__head", { hasText: heading })).toBeVisible();
    }
    await expect(card.getByRole("button", { name: "Help: Workflow types" })).toBeVisible();
    // The Add control is on the heading's row, level with the title, not above the table.
    const title = await card.getByRole("button", { name: "Workflow types section" }).boundingBox();
    const add = await card.getByRole("button", { name: "Add project-only Workflow type" }).boundingBox();
    expect(Math.abs((add!.y + add!.height / 2) - (title!.y + title!.height / 2))).toBeLessThan(20);
    await expect(card.getByText("Org default").first()).toBeVisible();

    await addDefinition(page, "Add project-only Workflow type", { Name: "Field operation" });
    await expect(page.getByText(/Workflow type created\./)).toBeVisible();
    await expect(card.getByText("Project only")).toBeVisible();
    await card.getByRole("switch", { name: "Enabled: Field operation" }).click();
    await expect(card.getByRole("switch", { name: "Enabled: Field operation" })).toHaveAttribute("aria-checked", "false");
  });

  test("the common step types are one table grouped by category, with the meaning beside each type", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/admin/workflow-capture-settings`);
    await ensureExpanded(page, "Common step types");

    const table = page.getByRole("table", { name: "Common step types" });
    await expect(table.locator(".directory-table-group")).toHaveText(["Activities", "Events", "Gateways", "Data and notes"]);
    await expect(table.getByRole("columnheader", { name: /^Common/ })).toBeVisible();
    const task = table.getByRole("row").filter({ has: page.getByRole("checkbox", { name: "Task is a common type", exact: true }) });
    await expect(task).toContainText("Task");
    await expect(task.locator(".cell-text").nth(1)).not.toHaveText("");
    expect(await table.evaluate((element) => element.parentElement!.scrollWidth <= element.parentElement!.clientWidth)).toBe(true);

    await table.getByRole("checkbox", { name: "Manual task is a common type" }).click();
    await expect(page.getByText("Common step types saved.")).toBeVisible();
    await expect(table.getByRole("checkbox", { name: "Manual task is a common type" })).toBeChecked();
    await expect(page.getByRole("button", { name: "Use inherited value" })).toBeVisible();
  });
});
