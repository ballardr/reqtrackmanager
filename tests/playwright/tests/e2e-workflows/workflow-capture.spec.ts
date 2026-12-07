import { type APIRequestContext, expect, test } from "@playwright/test";

import {
  apiHeaders, deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD, recordCodeText, SERVER_ADMIN_LOGIN,
} from "./helpers";

/**
 * Workflow Capture: a project's workflows are listed, opened, given an attachment and added from a file; a step's address
 * opens its workflow with the step marked; the organisation's own workflows are listed on Org Resources and open there.
 * With approval required a workflow is submitted and approved; a revision of an active one keeps the active version in use
 * until it is discarded; a kept version restores deleted steps.
 * Each test builds its own organisation through the API and deletes it afterwards, so it runs alone, repeated or in any
 * order.
 */
const API = "http://localhost:8000/api/v1";

interface World {
  email: string;
  organizationId: string;
  projectId: string;
  workflowId: string;
  stepId: string;
  orgWorkflowId: string;
}

async function post<T>(request: APIRequestContext, headers: Record<string, string>, path: string, data: unknown): Promise<T> {
  const response = await request.post(`${API}${path}`, { headers, data });
  expect(response.ok(), `POST ${path}: ${response.status()}`).toBeTruthy();
  return (response.status() === 204 ? undefined : await response.json()) as T;
}

/** An organisation with the module on, its administrator, a project workflow with two steps and an organisation one. */
async function buildWorld(request: APIRequestContext): Promise<World> {
  const suffix = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
  const admin = await apiHeaders(request, SERVER_ADMIN_LOGIN.email, SERVER_ADMIN_LOGIN.password);
  const org = await post<{ id: string }>(request, admin, "/orgs", { name: `E2E Workflows ${suffix}` });
  deleteOrgOnCleanup({ id: org.id });
  const email = `e2e-workflows-${suffix}@example.com`;
  await post(request, admin, `/orgs/${org.id}/users`, {
    email, display_name: "E2E Workflow Admin", password: PASSWORD, role: "org_admin",
  });
  const headers = await apiHeaders(request, email);
  const enabled = await request.put(`${API}/orgs/${org.id}/modules/workflow_capture`, { headers, data: { enabled: true } });
  expect(enabled.ok()).toBeTruthy();
  const project = await post<{ id: string }>(request, headers, "/projects", {
    organization_id: org.id, name: `Workflow project ${suffix}`, summary: "",
  });

  const base = `/projects/${project.id}/modules/workflow_capture`;
  const workflow = await post<{ id: string }>(request, headers, `${base}/workflows`, {
    title: "Inspect a turbine", purpose: "Record the condition of the blades.",
  });
  const diagram = await post<{ id: string }>(request, headers, `${base}/workflows/${workflow.id}/diagrams`, { name: "Outline" });
  const steps = `${base}/workflows/${workflow.id}/diagrams/${diagram.id}/steps`;
  await post(request, headers, steps, { name: "Plan the flight", step_type: "user_task" });
  const second = await post<{ id: string }>(request, headers, steps, { name: "Fly the pattern", step_type: "manual_task" });
  const shared = await post<{ id: string }>(request, headers, `/orgs/${org.id}/modules/workflow_capture/workflows`, {
    title: "Report an occurrence",
  });
  return {
    email, organizationId: org.id, projectId: project.id, workflowId: workflow.id, stepId: second.id,
    orgWorkflowId: shared.id,
  };
}

test.describe("Workflow Capture", () => {
  installCleanupHook();

  test("lists a project's workflows and opens one with its outline and attachments", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}`);
    await page.getByRole("link", { name: "Workflows", exact: true }).first().click();

    const table = page.getByRole("table", { name: "Workflows" });
    await expect(table.getByText("Inspect a turbine")).toBeVisible();
    await table.getByRole("link", { name: recordCodeText("WFL-001") }).click();

    await expect(page.locator(".record-header h1")).toContainText("Inspect a turbine");
    const outline = page.getByRole("table", { name: "Steps of Outline" });
    await expect(outline.getByText("Plan the flight")).toBeVisible();
    await expect(outline.getByText("Manual task")).toBeVisible();

    const attachments = page.getByRole("region", { name: "Attachments" });
    await attachments.locator('input[type="file"]').setInputFiles({
      name: "workshop-notes.txt", mimeType: "text/plain", buffer: Buffer.from("Notes"),
    });
    await expect(attachments.getByText("workshop-notes.txt")).toBeVisible();

    await page.locator(".record-header").getByRole("link", { name: "Workflows" }).click();
    await expect(table.getByText("Inspect a turbine")).toBeVisible();
  });

  test("adds a workflow by importing a file into the list", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture`);
    const table = page.getByRole("table", { name: "Workflows" });
    await expect(table.getByText("Inspect a turbine")).toBeVisible();

    await page.getByRole("button", { name: "List actions" }).click();
    const chooser = page.waitForEvent("filechooser");
    await page.getByRole("dialog", { name: "List actions" }).getByRole("menuitem", { name: "Import from CSV" }).click();
    await (await chooser).setFiles({
      name: "workflows.csv", mimeType: "text/csv",
      buffer: Buffer.from("code,title,perspective\n,Inspect with automatic upload,Proposed\n"),
    });
    const dialog = page.getByRole("dialog", { name: /Import/ });
    await dialog.getByRole("button", { name: "Preview" }).click();
    await dialog.getByRole("button", { name: "Apply 1 change(s)" }).click();

    await expect(table.getByText("Inspect with automatic upload")).toBeVisible();
    await expect(table.getByRole("link", { name: recordCodeText("WFL-002") })).toBeVisible();
  });

  test("adds the first steps of a workflow by importing a file from its page", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const headers = await apiHeaders(request, world.email);
    const empty = await post<{ id: string; unique_code: string }>(
      request, headers, `/projects/${world.projectId}/modules/workflow_capture/workflows`, { title: "Nothing yet" },
    );
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/${empty.id}`);
    await expect(page.getByText("No steps recorded yet.", { exact: false })).toBeVisible();

    await page.getByRole("region", { name: "Steps", exact: true }).getByRole("button", { name: "List actions" }).click();
    const chooser = page.waitForEvent("filechooser");
    await page.getByRole("dialog", { name: "List actions" }).getByRole("menuitem", { name: "Import from CSV" }).click();
    await (await chooser).setFiles({
      name: "steps.csv", mimeType: "text/csv",
      buffer: Buffer.from(`code,name,workflow\n,Open the case,${empty.unique_code}\n`),
    });
    const dialog = page.getByRole("dialog", { name: /Import/ });
    await dialog.getByRole("button", { name: "Preview" }).click();
    await dialog.getByRole("button", { name: "Apply 1 change(s)" }).click();

    await expect(page.getByRole("table", { name: "Steps of Outline" }).getByText("Open the case")).toBeVisible();
  });

  test("opens the workflow of a step with the step marked", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/steps/${world.stepId}`);

    await expect(page).toHaveURL(new RegExp(`/modules/workflow_capture/${world.workflowId}\\?step=${world.stepId}$`));
    const row = page.getByRole("table", { name: "Steps of Outline" }).getByRole("row").filter({ hasText: "Fly the pattern" });
    await expect(row.getByText("Selected step")).toBeVisible();
  });

  test("requires approval where a project chooses it, from submission to approval", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/orgs/${world.organizationId}/admin/workflow-capture-approval`);
    await expect(page.getByRole("checkbox", { name: "Require approval" })).not.toBeChecked();

    await page.goto(`/projects/${world.projectId}/admin/workflow-capture-approval`);
    await page.getByRole("combobox", { name: "Approval of workflows" }).selectOption("required");
    await expect(page.getByTestId("workflow-approval-effective")).toContainText("Approval required, from this project");

    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}`);
    const promote = async (to: string, title: string, confirm: string) => {
      await page.getByRole("button", { name: "Workflow actions" }).click();
      await page.getByRole("menuitem", { name: `Promote to ${to}` }).click();
      await page.getByRole("dialog", { name: title }).getByRole("button", { name: confirm }).click();
    };
    await promote("In review", "Submit this workflow for review?", "Submit");
    await expect(page.getByText("Workflow submitted for review.")).toBeVisible();
    await promote("Active", "Approve this workflow?", "Approve");

    await expect(page.locator(".record-header").getByText("Self-approved")).toBeVisible();
    const versions = page.getByRole("table", { name: "Versions" });
    await expect(versions.getByText("Submitted for review")).toBeVisible();
    await expect(versions.getByText("Activated")).toBeVisible();
  });

  test("keeps the active version in use while a revision is written, until it is discarded", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    await page.goto(`${base}/${world.workflowId}`);
    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Promote to Active" }).click();
    await page.getByRole("dialog", { name: "Activate this workflow?" }).getByRole("button", { name: "Activate" }).click();
    await expect(page.getByText("Workflow activated.")).toBeVisible();

    const step = await (await request.get(`${API}${base}/steps/${world.stepId}`, { headers })).json();
    const renamed = await request.put(`${API}${base}/steps/${world.stepId}`, {
      headers, data: { row_version: step.row_version, name: "Fly the new pattern" },
    });
    expect(renamed.ok()).toBeTruthy();
    await page.reload();

    const outline = page.getByRole("table", { name: "Steps of Outline" });
    await expect(page.getByText("Revision pending")).toBeVisible();
    await expect(outline.getByText("Fly the new pattern")).toBeVisible();
    await page.getByRole("combobox", { name: "Content shown" }).selectOption("active");
    await expect(outline.getByText("Fly the pattern")).toBeVisible();

    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Discard revision" }).click();
    await page.getByRole("dialog", { name: "Discard this revision?" }).getByRole("button", { name: "Discard revision" }).click();
    await expect(page.getByText("Revision discarded.")).toBeVisible();
    await expect(page.getByText("Revision pending")).toBeHidden();
    await expect(outline.getByText("Fly the pattern")).toBeVisible();
  });

  test("restores a saved version, bringing back a deleted step with its code", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const headers = await apiHeaders(request, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}`);
    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Save version" }).click();
    const save = page.getByRole("dialog", { name: "Save a version?" });
    await save.getByRole("textbox", { name: "Note" }).fill("Both steps");
    await save.getByRole("button", { name: "Save version" }).click();
    const versions = page.getByRole("table", { name: "Versions" });
    await expect(versions.getByText("Both steps")).toBeVisible();

    const removed = await request.delete(`${API}/projects/${world.projectId}/modules/workflow_capture/steps/${world.stepId}`, { headers });
    expect(removed.ok()).toBeTruthy();
    await page.reload();
    const outline = page.getByRole("table", { name: "Steps of Outline" });
    await expect(outline.getByText("Plan the flight")).toBeVisible();
    await expect(outline.getByText("Fly the pattern")).toBeHidden();

    await versions.getByRole("button", { name: "Version 1 actions" }).click();
    await page.getByRole("menuitem", { name: "Restore" }).click();
    await page.getByRole("dialog", { name: "Restore version 1?" }).getByRole("button", { name: "Restore" }).click();

    const row = outline.getByRole("row").filter({ hasText: "Fly the pattern" });
    await expect(row.getByText(recordCodeText("STP-002"))).toBeVisible();
    await expect(versions.getByText("Before a restore")).toBeVisible();
  });

  test("lists the organisation's own workflows on Org Resources and opens one", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/orgs/${world.organizationId}/resources/workflows`);

    const table = page.getByRole("table", { name: "Organisation workflows" });
    await expect(table.getByText("Report an occurrence")).toBeVisible();
    await table.getByRole("row").filter({ hasText: "Report an occurrence" }).getByRole("link").first().click();

    await expect(page).toHaveURL(new RegExp(`/workflows/${world.orgWorkflowId}$`));
    await expect(page.locator(".record-header h1")).toContainText("Report an occurrence");
    await page.locator(".record-header").getByRole("link", { name: "Workflows" }).click();
    await expect(table).toBeVisible();
  });
});
