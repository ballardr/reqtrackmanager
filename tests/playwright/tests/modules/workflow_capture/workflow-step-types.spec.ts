import { type APIRequestContext, expect, type Page, test } from "@playwright/test";

import { apiHeaders, deleteOrgOnCleanup, ensureExpanded, installCleanupHook, loginAs, PASSWORD, SERVER_ADMIN_LOGIN } from "../../e2e-workflows/helpers";

/**
 * Workflow step types: the Type field lists the common types first, each with its symbol and meaning, and the rest under
 * More types; an Event takes a trigger (message or input, timer, condition) and the words it waits for, which the outline
 * shows in a column; a project chooses which types are common on Workflow Settings, and the BPMN Add step menu follows it.
 * Each test builds its own organisation through the API and deletes it afterwards, so it runs alone, repeated or in any order.
 */
const API = "http://localhost:8000/api/v1";

interface World {
  email: string;
  projectId: string;
  workflowId: string;
  headers: Record<string, string>;
  base: string;
}

async function post<T>(request: APIRequestContext, headers: Record<string, string>, path: string, data: unknown): Promise<T> {
  const response = await request.post(`${API}${path}`, { headers, data });
  expect(response.ok(), `POST ${path}: ${response.status()}`).toBeTruthy();
  return (response.status() === 204 ? undefined : await response.json()) as T;
}

/** An organisation with the module on, its administrator, a project and a workflow with one task and one event. */
async function buildWorld(request: APIRequestContext): Promise<World> {
  const suffix = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
  const admin = await apiHeaders(request, SERVER_ADMIN_LOGIN.email, SERVER_ADMIN_LOGIN.password);
  const org = await post<{ id: string }>(request, admin, "/orgs", { name: `E2E Step Types ${suffix}` });
  deleteOrgOnCleanup({ id: org.id });
  const email = `e2e-step-types-${suffix}@example.com`;
  await post(request, admin, `/orgs/${org.id}/users`, {
    email, display_name: "E2E Step Type Admin", password: PASSWORD, role: "org_admin",
  });
  const headers = await apiHeaders(request, email);
  const enabled = await request.put(`${API}/orgs/${org.id}/modules/workflow_capture`, { headers, data: { enabled: true } });
  expect(enabled.ok()).toBeTruthy();
  const project = await post<{ id: string }>(request, headers, "/projects", {
    organization_id: org.id, name: `Step types project ${suffix}`, summary: "",
  });
  const base = `/projects/${project.id}/modules/workflow_capture`;
  const workflow = await post<{ id: string }>(request, headers, `${base}/workflows`, {
    title: "Fulfil an order", default_failure_description: "Stop and tell the supervisor.",
  });
  const steps = `${base}/workflows/${workflow.id}/steps`;
  await post(request, headers, steps, { name: "Pack the parcel", step_type: "task" });
  await post(request, headers, steps, { name: "Wait for payment", step_type: "event" });
  return { email, projectId: project.id, workflowId: workflow.id, headers, base };
}

/** Opens a step's editor dialog from its row's menu in the outline. */
async function openStepEditor(page: Page, name: string) {
  await page.getByRole("table", { name: "Steps" }).getByRole("row").filter({ hasText: name })
    .getByRole("button", { name: /^Actions for / }).click();
  await page.getByRole("menuitem", { name: "Edit step" }).click();
  return page.getByRole("dialog", { name: /^Step/ });
}

const openOutline = (page: Page, world: World) => page.goto(`${world.base}/${world.workflowId}?tab=outline`);

test.describe("Workflow step types", () => {
  installCleanupHook();

  test("the Type field lists the common types with their meanings and keeps the rest under More types", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await openOutline(page, world);
    const editor = await openStepEditor(page, "Pack the parcel");

    await editor.getByRole("button", { name: "Type: Task" }).click();
    const list = page.getByRole("listbox", { name: "Step types" });
    await expect(list.getByRole("option")).toHaveCount(6);
    await expect(list.getByRole("option", { name: /^User task/ })).toContainText("form or screen");
    await expect(list.getByRole("option", { name: /^Manual task/ })).toHaveCount(0);

    await page.getByRole("button", { name: "More types" }).click();
    await expect(page.getByText("Gateways", { exact: true })).toBeVisible();
    await page.getByRole("option", { name: /^Manual task/ }).click();
    await expect(list).toBeHidden();
    await expect(editor.getByRole("button", { name: "Type: Manual task" })).toBeVisible();
  });

  test("the Type field is used from the keyboard", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await openOutline(page, world);
    const editor = await openStepEditor(page, "Pack the parcel");

    const field = editor.getByRole("button", { name: "Type: Task" });
    await field.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("option", { name: /^Task/ })).toBeFocused();
    await page.keyboard.press("ArrowDown");
    await expect(page.getByRole("option", { name: /^User task/ })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(editor.getByRole("button", { name: "Type: User task" })).toBeVisible();
  });

  test("an event takes a trigger and the words it waits for, shown in the outline and kept after a reload", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await openOutline(page, world);
    const outline = page.getByRole("table", { name: "Steps" });
    await expect(outline.getByRole("columnheader", { name: "Waits for" })).toBeHidden();

    const editor = await openStepEditor(page, "Wait for payment");
    await expect(editor.getByRole("textbox", { name: /^Waits for/ })).toHaveCount(0);
    await editor.getByRole("combobox", { name: "Trigger" }).selectOption("timer");
    await editor.getByRole("textbox", { name: /^Waits for/ }).fill("3 days");
    await editor.getByRole("textbox", { name: /^Waits for/ }).press("Enter");
    await page.keyboard.press("Escape");

    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });
    await expect(outline.getByRole("columnheader", { name: "Waits for" })).toBeVisible();
    await expect(outline.getByText("Timer: 3 days")).toBeVisible();

    await page.reload();
    await expect(page.getByRole("table", { name: "Steps" }).getByText("Timer: 3 days")).toBeVisible();
    const stored = await (await request.get(`${API}${world.base}/workflows/${world.workflowId}`, { headers: world.headers })).json() as {
      content: { steps: { name: string; trigger: string; trigger_detail: string }[] };
    };
    expect(stored.content.steps.find((s) => s.name === "Wait for payment")).toMatchObject({ trigger: "timer", trigger_detail: "3 days" });
  });

  test("changing an event to another type removes its trigger", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await openOutline(page, world);
    const editor = await openStepEditor(page, "Wait for payment");
    await editor.getByRole("combobox", { name: "Trigger" }).selectOption("message");
    await editor.getByRole("button", { name: "Type: Event" }).click();
    await page.getByRole("option", { name: /^Task/ }).click();
    await expect(editor.getByRole("combobox", { name: "Trigger" })).toHaveCount(0);
    await expect(editor.getByRole("textbox", { name: /^Waits for/ })).toHaveCount(0);
  });

  test("a project chooses its common types on Workflow Settings and the Add step menu follows", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/admin/workflow-capture-settings`);

    await ensureExpanded(page, "Common step types");
    const group = page.getByRole("table", { name: "Common step types" });
    await expect(group.getByRole("checkbox", { name: "Task is a common type", exact: true })).toBeChecked();
    await expect(group.getByRole("checkbox", { name: "Manual task is a common type" })).not.toBeChecked();
    // The list is stored first and the box follows the stored value, so a click and then an assertion.
    await group.getByRole("checkbox", { name: "Manual task is a common type" }).click();
    await expect(page.getByText("Common step types saved.")).toBeVisible();
    await expect(group.getByRole("checkbox", { name: "Manual task is a common type" })).toBeChecked();
    await expect(page.getByRole("button", { name: "Use inherited value" })).toBeVisible();

    await page.goto(`${world.base}/${world.workflowId}?tab=bpmn`);
    await page.getByRole("button", { name: "Add step" }).click();
    await expect(page.getByRole("menuitem", { name: "Manual task", exact: true })).toBeVisible();
    await page.keyboard.press("Escape");

    await page.goto(`${world.base}/${world.workflowId}?tab=outline`);
    const editor = await openStepEditor(page, "Pack the parcel");
    await editor.getByRole("button", { name: "Type: Task" }).click();
    await expect(page.getByRole("listbox", { name: "Step types" }).getByRole("option", { name: /^Manual task/ })).toBeVisible();
  });

  test("the last common type cannot be turned off", async ({ page, request }) => {
    const world = await buildWorld(request);
    const only = await request.put(`${API}${world.base}/step-type-settings`, { headers: world.headers, data: { common_step_types: ["task"] } });
    expect(only.ok(), `PUT step-type-settings: ${only.status()}`).toBeTruthy();
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/admin/workflow-capture-settings`);
    await ensureExpanded(page, "Common step types");
    await expect(page.getByRole("checkbox", { name: "Task is a common type", exact: true })).toBeDisabled();
  });
});
