import { type APIRequestContext, expect, test } from "@playwright/test";

import {
  addDefinition, apiHeaders, deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD, SERVER_ADMIN_LOGIN,
} from "../../e2e-workflows/helpers";

/**
 * Workflow types: a project adds a type of its own and hides an organisation default on Workflow settings; a workflow is
 * created with a type chosen in the form (the field is required where the rule says so on create), listed with its type in a
 * column, filtered by it and shown with it on its page; and a rule that needs a type before submission names what stops a
 * workflow with none, in the flow check.
 * Each test builds its own organisation through the API and deletes it afterwards, so it runs alone, repeated or in any order.
 */
const API = "http://localhost:8000/api/v1";

interface World {
  email: string;
  organizationId: string;
  projectId: string;
  headers: Record<string, string>;
  base: string;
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
  const org = await post<{ id: string }>(request, admin, "/orgs", { name: `E2E Workflow Types ${suffix}` });
  deleteOrgOnCleanup({ id: org.id });
  const email = `e2e-workflow-types-${suffix}@example.com`;
  await post(request, admin, `/orgs/${org.id}/users`, {
    email, display_name: "E2E Workflow Type Admin", password: PASSWORD, role: "org_admin",
  });
  const headers = await apiHeaders(request, email);
  const enabled = await request.put(`${API}/orgs/${org.id}/modules/workflow_capture`, { headers, data: { enabled: true } });
  expect(enabled.ok()).toBeTruthy();
  const project = await post<{ id: string }>(request, headers, "/projects", {
    organization_id: org.id, name: `Workflow types project ${suffix}`, summary: "",
  });
  return {
    email, organizationId: org.id, projectId: project.id, headers, base: `/projects/${project.id}/modules/workflow_capture`,
  };
}

/** The id of the project's type called `name`, as the form offers it. */
async function typeId(request: APIRequestContext, world: World, name: string): Promise<string> {
  const listed = await (await request.get(`${API}${world.base}/workflow-types`, { headers: world.headers })).json() as { id: string; name: string }[];
  return listed.find((type) => type.name === name)!.id;
}

test.describe("Workflow types", () => {
  installCleanupHook();

  test("a project adds a type of its own and hides an organisation default", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/admin/workflow-capture-settings`);

    await test.step("the three seeded types are listed", async () => {
      const names = page.getByRole("textbox", { name: "Project Workflow type name" });
      await expect(names.first()).toBeVisible();
      await expect(names).toHaveCount(3);
      await expect(page.getByRole("textbox", { name: "Project Workflow type definition" }).first()).not.toHaveValue("");
    });

    await test.step("the project adds its own type", async () => {
      await addDefinition(page, "Add project-only Workflow type", { Name: "Field operation" });
      await expect(page.getByText(/Workflow type created\./)).toBeVisible();
      await expect(page.getByRole("textbox", { name: "Project Workflow type name" })).toHaveCount(4);
    });

    await test.step("hiding an organisation default removes it from this project only", async () => {
      await page.getByRole("button", { name: "Hide Workflow type in this project" }).first().click();
      await page.getByRole("dialog").getByRole("button", { name: /Hide/ }).click();
      await expect(page.getByText(/Workflow type hidden in this project\./)).toBeVisible();
      const offered = await (await request.get(`${API}${world.base}/workflow-types`, { headers: world.headers })).json() as { name: string }[];
      expect(offered.map((type) => type.name)).toContain("Field operation");
      expect(offered).toHaveLength(3);
    });
  });

  test("an organisation administrator renames and switches off an organisation type", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/orgs/${world.organizationId}/admin/workflow-capture-settings`);
    const orgBase = `${API}/orgs/${world.organizationId}/modules/workflow_capture/workflow-types`;
    const names = async () => (await (await request.get(orgBase, { headers: world.headers })).json() as { name: string; is_active: boolean }[]);

    await test.step("the seeded types are listed with their Active switches", async () => {
      await expect(page.getByRole("textbox", { name: "Workflow type name" }).first()).toBeVisible();
      await expect(page.getByRole("switch", { name: "Active: User interaction" })).toBeChecked();
    });

    await test.step("switching a type off is stored", async () => {
      await page.getByRole("switch", { name: "Active: User interaction" }).click();
      await expect(page.getByRole("switch", { name: "Active: User interaction" })).not.toBeChecked();
      await expect.poll(async () => (await names()).find((type) => type.name === "User interaction")?.is_active).toBe(false);
    });

    await test.step("renaming a type is stored", async () => {
      const name = page.getByRole("textbox", { name: "Workflow type name" }).first();
      await expect(name).toHaveValue("Data flow");
      await name.fill("Data movement");
      await page.getByRole("button", { name: "Rename" }).click();
      await expect.poll(async () => (await names()).map((type) => type.name)).toContain("Data movement");
    });
  });

  test("a workflow is created with a type, listed with it, filtered by it and shown with it on its page", async ({ page, request }) => {
    const world = await buildWorld(request);
    await post(request, world.headers, `${world.base}/workflows`, { title: "Untyped workflow" });
    await loginAs(page, world.email);
    await page.goto(world.base);

    await page.getByRole("button", { name: "New workflow" }).click();
    const form = page.getByRole("dialog", { name: "New workflow" });
    await form.getByRole("textbox", { name: "Workflow title" }).fill("Move the sensor data");
    await expect(form.getByRole("combobox", { name: "Workflow type" }).locator("option")).toHaveText(
      ["Select…", "Data flow", "User interaction", "People and systems"],
    );
    await form.getByRole("combobox", { name: "Workflow type" }).selectOption({ label: "Data flow" });
    await form.getByRole("button", { name: "Save", exact: true }).click();
    await expect(form).toBeHidden();

    const table = page.getByRole("table", { name: "Workflows" });
    await expect(table.getByRole("row").filter({ hasText: "Move the sensor data" })).toContainText("Data flow");
    await expect(table.getByRole("row").filter({ hasText: "Untyped workflow" })).toContainText("None");

    await page.locator('button[aria-haspopup="true"][aria-label="Type"]').click();
    await page.getByRole("checkbox", { name: "Data flow" }).check();
    await expect(table.getByRole("row").filter({ hasText: "Untyped workflow" })).toHaveCount(0);
    await expect(table.getByRole("row").filter({ hasText: "Move the sensor data" })).toHaveCount(1);
    await page.keyboard.press("Escape");

    await table.getByRole("link", { name: /WFL-002/ }).click();
    await expect(page.locator(".record-header")).toContainText("Type: Data flow");
    await page.getByRole("tab", { name: "Details" }).click();
    await expect(page.getByText("How data moves between systems")).toBeVisible();
  });

  test("a rule that needs a type when a workflow is created marks the field and refuses a workflow with none", async ({ page, request }) => {
    const world = await buildWorld(request);
    const rule = await request.put(`${API}${world.base}/type-settings`, { headers: world.headers, data: { type_rule: "required_on_create" } });
    expect(rule.ok(), `PUT type-settings: ${rule.status()}`).toBeTruthy();
    await loginAs(page, world.email);
    await page.goto(world.base);

    await page.getByRole("button", { name: "New workflow" }).click();
    const form = page.getByRole("dialog", { name: "New workflow" });
    await expect(form.getByRole("combobox", { name: "Workflow type" })).toHaveAttribute("aria-required", "true");
    await form.getByRole("textbox", { name: "Workflow title" }).fill("Needs a type");
    await form.getByRole("button", { name: "Save", exact: true }).click();
    await expect(form.getByText(/type is required/i)).toBeVisible();

    await form.getByRole("combobox", { name: "Workflow type" }).selectOption({ label: "User interaction" });
    await form.getByRole("button", { name: "Save", exact: true }).click();
    await expect(form).toBeHidden();
    await expect(page.getByRole("table", { name: "Workflows" }).getByRole("row").filter({ hasText: "Needs a type" })).toContainText("User interaction");
  });

  test("a rule that needs a type before submission names what stops a workflow with none", async ({ page, request }) => {
    const world = await buildWorld(request);
    const rule = await request.put(`${API}${world.base}/type-settings`, { headers: world.headers, data: { type_rule: "required_to_approve" } });
    expect(rule.ok(), `PUT type-settings: ${rule.status()}`).toBeTruthy();
    const workflow = await post<{ id: string; row_version: number }>(request, world.headers, `${world.base}/workflows`, {
      title: "Check the pump", default_failure_description: "Stop the pump.",
    });
    await loginAs(page, world.email);
    await page.goto(`${world.base}/${workflow.id}`);

    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Promote to Under review" }).click();
    await page.getByRole("dialog", { name: "Submit this workflow for review?" }).getByRole("button", { name: "Submit" }).click();
    const problems = page.getByRole("group", { name: "Problems found" });
    await expect(problems).toContainText("The workflow has no type.");
    await page.keyboard.press("Escape");

    const current = await (await request.get(`${API}${world.base}/workflows/${workflow.id}`, { headers: world.headers })).json() as { row_version: number };
    const typed = await request.put(`${API}${world.base}/workflows/${workflow.id}`, {
      headers: world.headers,
      data: { row_version: current.row_version, workflow_type_id: await typeId(request, world, "Data flow") },
    });
    expect(typed.ok(), `PUT workflow: ${typed.status()}`).toBeTruthy();
    await page.reload();
    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Promote to Under review" }).click();
    await page.getByRole("dialog", { name: "Submit this workflow for review?" }).getByRole("button", { name: "Submit" }).click();
    await expect(page.getByText("Workflow submitted for review.")).toBeVisible();
  });
});
