import { type APIRequestContext, expect, type Page, test } from "@playwright/test";

import { openAddLinkDialog } from "../modules/linksPanel";
import { reportDownloadButton } from "../reportDownload";
import {
  apiHeaders, deleteOrgOnCleanup, expectCurrentStep, installCleanupHook, loginAs, logout, PASSWORD, recordCodeText,
  SERVER_ADMIN_LOGIN,
} from "./helpers";

/**
 * Workflow Capture: a workflow is created from the list, from Org Resources and from another record's Links panel; its
 * outline of steps, lanes and connections is written, reordered, linked and deleted on its page; a project's workflows are listed, opened, given an attachment and added from a file; a step's address
 * opens its workflow with the step marked; the organisation's own workflows are listed on Org Resources and open there.
 * With approval required a workflow is submitted and approved; a revision of an active one keeps the active version in use
 * until it is discarded; a kept version restores deleted steps.
 * A BPMN diagram is drawn in the editor, saved and read back into the outline; removing the element of a linked step asks
 * what becomes of the step; a save over a newer version offers a reload.
 * A BPMN file with pools is imported and downloaded as BPMN, SVG and PNG; a pool and lanes are added, resized and saved; a
 * written outline is converted to BPMN with its codes kept.
 * A service blueprint is filled in from the keyboard, saved automatically and downloaded as SVG and PNG. With Auto-save
 * off, changes are kept as a draft in the browser, survive a reload and are removed by signing out.
 * A workflow in review can be changed and stays in review; with the review guard it says it was changed.
 * The flow check names what stops an activation, which succeeds once a default failure mode is recorded; a project's
 * diagram rule marks an active workflow it refuses.
 * A call activity calls a diagram of another workflow, which names its caller, leads back to it and cannot be deleted
 * while called. A project's workflow is published to the organisation after a preview, and published again into the same
 * copy.
 * A lane is given a Persona as its actor: the link shows on both records with the lane's name, drawings write the actor
 * as the workflow's "Lane labels" setting says, and removing the actor removes the link.
 * A proposal is derived from a workflow, linked to a Pain Point from the related-records panel only on request, compared
 * with its source, and adopted as the current workflow with and without archiving the workflow it replaces.
 * The Reports page runs "Current vs proposed workflow" for a workflow: its matrix shows a scored Pain Point's score, the
 * proposal step that records addressing it, and says "No addressing link recorded" for a Pain Point no proposal links.
 * The Links panel of a workflow with more links than fit the window offers a search that narrows them; a workflow with a
 * few links offers none.
 * Each test builds its own organisation through the API and deletes it afterwards, so it runs alone, repeated or in any
 * order.
 */
const API = "http://localhost:8000/api/v1";

/** A name that ends in a record's code, with or without the project code the viewer's settings add to it. */
const named = (prefix: string, code: string) => new RegExp(`^${prefix} (\\S+-)?${code}$`);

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
    // Lets the tests of other behaviour activate the workflow, whose outline holds activities.
    default_failure_description: "Stop the inspection and tell the site lead.",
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

/** Turns the viewer's Auto-save off, for a test of what the Save button does. */
async function saveManually(request: APIRequestContext, email: string): Promise<void> {
  const response = await request.patch(`${API}/auth/me/preferences`, {
    headers: await apiHeaders(request, email), data: { ui_preferences: { "editor-autosave": false } },
  });
  expect(response.ok(), `PATCH preferences: ${response.status()}`).toBeTruthy();
}

/** A new service blueprint called "Visit" on the world's workflow: its editor's address and its address in the API. */
async function addBlueprint(request: APIRequestContext, world: World) {
  const headers = await apiHeaders(request, world.email);
  const base = `/projects/${world.projectId}/modules/workflow_capture`;
  const diagram = await post<{ id: string }>(request, headers, `${base}/workflows/${world.workflowId}/diagrams`, {
    name: "Visit", kind: "service_blueprint",
  });
  return {
    headers,
    path: `${base}/${world.workflowId}/blueprints/${diagram.id}`,
    api: `${API}${base}/workflows/${world.workflowId}/diagrams/${diagram.id}/blueprint`,
  };
}

/** Downloads one format from a diagram editor's Export menu. */
async function exportFile(page: Page, format: string) {
  await page.getByRole("button", { name: "Export", exact: true }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("menuitem", { name: `Export ${format}` }).click();
  const file = await download;
  const chunks: Buffer[] = [];
  for await (const chunk of await file.createReadStream()) chunks.push(chunk as Buffer);
  return { name: file.suggestedFilename(), content: Buffer.concat(chunks) };
}

/** A BPMN file with two pools, a lane, a message flow and no layout, as a tool that records only the process writes it. */
const BPMN_FILE = `<?xml version="1.0" encoding="UTF-8"?>
<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" id="Definitions_1" targetNamespace="http://example.com">
  <collaboration id="Collaboration_1">
    <participant id="Shop" name="Shop" processRef="Process_shop"/>
    <participant id="Supplier" name="Supplier"/>
    <messageFlow id="Message_1" sourceRef="Send" targetRef="Supplier"/>
  </collaboration>
  <process id="Process_shop">
    <laneSet id="Lanes_1"><lane id="Buyer" name="Buyer"><flowNodeRef>Start</flowNodeRef><flowNodeRef>Send</flowNodeRef></lane></laneSet>
    <startEvent id="Start" name="Stock low"/>
    <sendTask id="Send" name="Send the order"/>
    <sequenceFlow id="Flow_1" sourceRef="Start" targetRef="Send"/>
  </process>
</definitions>`;

interface Found { id: string; row_version: number; unique_code: string }

/** Moves a workflow to a state through the API, as its author. */
async function moveTo(request: APIRequestContext, world: World, workflowId: string, to: string): Promise<void> {
  const headers = await apiHeaders(request, world.email);
  const base = `${API}/projects/${world.projectId}/modules/workflow_capture/workflows/${workflowId}`;
  const found = await (await request.get(base, { headers })).json() as Found;
  const moved = await request.post(`${base}/transition`, { headers, data: { to, row_version: found.row_version, comment: "" } });
  expect(moved.ok(), `POST transition: ${moved.status()}`).toBeTruthy();
}

/** The Pain Points linked to a workflow or its steps, as the API lists them. */
async function linkedPainPoints(request: APIRequestContext, world: World, workflowId: string): Promise<string[]> {
  const headers = await apiHeaders(request, world.email);
  const response = await request.get(
    `${API}/projects/${world.projectId}/modules/workflow_capture/workflows/${workflowId}/linked-records?record_type=pain_point`,
    { headers },
  );
  expect(response.ok(), `GET linked-records: ${response.status()}`).toBeTruthy();
  return ((await response.json()).records as { title: string }[]).map((record) => record.title);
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
    const panel = page.getByRole("dialog", { name: named("Step", "STP-002") });
    await expect(panel.getByRole("heading", { name: "Fly the pattern" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();
    const row = page.getByRole("table", { name: "Steps of Outline" }).getByRole("row").filter({ hasText: "Fly the pattern" });
    await expect(row.getByText("Selected step")).toBeVisible();
  });

  test("creates a workflow from the list, saved and activated or as a draft", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture`);
    const table = page.getByRole("table", { name: "Workflows" });

    await page.getByRole("button", { name: "New workflow" }).click();
    const form = page.getByRole("dialog", { name: "New workflow" });
    await form.getByRole("textbox", { name: "Workflow title" }).fill("Order spare blades");
    await form.getByRole("combobox", { name: "Perspective" }).selectOption("proposed");
    await form.getByRole("combobox", { name: "Derived from" }).selectOption(world.workflowId);
    await form.getByRole("button", { name: "Save and activate" }).click();

    await expect(page.getByText(/Workflow .*WFL-002 created/)).toBeVisible();
    const row = table.getByRole("row").filter({ hasText: "Order spare blades" });
    await expect(row.getByText("Active")).toBeVisible();
    await row.getByRole("link").first().click();
    await expect(page.locator(".record-header h1")).toContainText("Order spare blades");
    await expect(page.getByRole("link", { name: /Inspect a turbine/ })).toBeVisible();
  });

  test("writes an outline on the workflow's page: lanes, steps, their order and connections", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture`);
    await page.getByRole("button", { name: "New workflow" }).click();
    const create = page.getByRole("dialog", { name: "New workflow" });
    await create.getByRole("textbox", { name: "Workflow title" }).fill("Repair a blade");
    await create.getByRole("button", { name: "Save", exact: true }).click();
    await page.getByRole("table", { name: "Workflows" }).getByRole("row").filter({ hasText: "Repair a blade" })
      .getByRole("link").first().click();
    await page.getByRole("button", { name: "Start the outline" }).click();

    await page.getByRole("button", { name: "New lane" }).click();
    const lane = page.getByRole("dialog", { name: "New lane" });
    await lane.getByRole("textbox", { name: "Lane name" }).fill("Technician");
    await lane.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("list", { name: "Lanes of Outline" })).toContainText("Technician");

    const addStep = async (name: string) => {
      await page.getByRole("button", { name: "New step" }).click();
      const dialog = page.getByRole("dialog", { name: "New step" });
      await dialog.getByRole("textbox", { name: "Step name" }).fill(name);
      await dialog.getByRole("combobox", { name: "Lane" }).selectOption({ label: "Technician" });
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(dialog).toBeHidden();
    };
    await addStep("Sand the surface");
    await addStep("Inspect the damage");
    const outline = page.getByRole("table", { name: "Steps of Outline" });
    const names = outline.locator("tbody tr");
    await expect(names.first()).toContainText("Sand the surface");

    await outline.getByRole("row").filter({ hasText: "Inspect the damage" }).getByRole("button", { name: /^Actions for (\S+-)?STP-\d+$/ }).click();
    await page.getByRole("menuitem", { name: "Move up" }).click();
    await expect(names.first()).toContainText("Inspect the damage");

    await outline.getByRole("row").filter({ hasText: "Inspect the damage" }).getByRole("button", { name: /^Actions for (\S+-)?STP-\d+$/ }).click();
    await page.getByRole("menuitem", { name: "Connect from this step" }).click();
    const connection = page.getByRole("dialog", { name: "New connection" });
    const target = connection.getByRole("combobox", { name: "To step" });
    const option = target.locator("option", { hasText: "Sand the surface" });
    await target.selectOption((await option.getAttribute("value")) as string);
    await connection.getByRole("textbox", { name: "Label" }).fill("Repairable");
    await connection.getByRole("button", { name: "Save" }).click();
    const connections = page.getByRole("list", { name: "Connections of Outline" });
    await expect(connections).toContainText("Repairable");

    await page.reload();
    await expect(names.first()).toContainText("Inspect the damage");
    await expect(connections).toContainText("Repairable");
  });

  test("links a step from its panel and removes the link when the step is deleted", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}`);
    const outline = page.getByRole("table", { name: "Steps of Outline" });
    await outline.getByRole("row").filter({ hasText: "Fly the pattern" }).getByRole("button", { name: /STP-002$/ }).first().click();

    const panel = page.getByRole("dialog", { name: named("Step", "STP-002") });
    await openAddLinkDialog(page, panel);
    const picker = page.getByRole("dialog", { name: "Add a link" });
    await picker.getByLabel("Link to").selectOption({ label: "Workflow" });
    const option = picker.getByRole("option", { name: /Inspect a turbine/ });
    await expect(option).toHaveCount(1);
    await picker.getByLabel("Record").selectOption((await option.getAttribute("value")) as string);
    await picker.getByRole("button", { name: "Add link" }).click();
    await expect(page.getByText("Link added.")).toBeVisible();

    await panel.getByRole("textbox", { name: "Add a comment" }).fill("Wind above the limit stops the flight.");
    await panel.getByRole("button", { name: "Add comment" }).click();
    await expect(panel.getByText("Wind above the limit stops the flight.")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();

    await outline.getByRole("row").filter({ hasText: "Fly the pattern" }).getByRole("button", { name: named("Actions for", "STP-002") }).click();
    await page.getByRole("menuitem", { name: "Delete step" }).click();
    await page.getByRole("dialog", { name: "Delete this step?" }).getByRole("button", { name: "Delete step" }).click();
    const again = page.getByRole("dialog", { name: "Delete this step?" });
    await expect(again).toContainText(/These steps have links or comments: (\S+-)?STP-002/);
    await again.getByRole("button", { name: "Delete and remove links" }).click();
    await expect(page.getByText("Step deleted.")).toBeVisible();
    await expect(outline.getByText("Fly the pattern")).toBeHidden();
  });

  test("edits a draft workflow's details and deletes it", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}`);

    await page.locator(".record-header").getByRole("button", { name: /^Edit/ }).click();
    const form = page.getByRole("dialog", { name: named("Edit", "WFL-001") });
    await form.getByRole("textbox", { name: "Workflow title" }).fill("Inspect a turbine tower");
    await form.getByRole("button", { name: "Save" }).click();
    await expect(page.locator(".record-header h1")).toContainText("Inspect a turbine tower");

    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Delete workflow" }).click();
    await page.getByRole("dialog", { name: "Delete this workflow?" }).getByRole("button", { name: "Delete workflow" }).click();
    await expect(page.getByText("Workflow deleted.")).toBeVisible();
    await expect(page).toHaveURL(new RegExp(`/projects/${world.projectId}/modules/workflow_capture$`));
    await expect(page.getByText("No workflows recorded for this project yet.")).toBeVisible();
  });

  test("creates a workflow from a requirement's Links panel and links the two", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const api = `/projects/${world.projectId}`;
    const component = await post<{ id: string }>(request, headers, `${api}/components`, { name: "Software", prefix: "SW" });
    const category = await post<{ id: string }>(request, headers, `${api}/categories`, {
      name: "Performance", prefix: "PERF", component_id: component.id,
    });
    const requirement = await post<{ id: string }>(request, headers, `${api}/requirements`, {
      name: "Report within a day", component_id: component.id, category_id: category.id,
    });
    await loginAs(page, world.email);
    await page.goto(`${api}/requirements/${requirement.id}`);

    const links = page.getByRole("region", { name: "Links", exact: true });
    const addLink = links.getByRole("button", { name: "Add link" });
    await expect(addLink).toHaveAttribute("aria-haspopup", "menu");
    await addLink.click();
    await page.getByRole("menuitem", { name: "Create a new record" }).click();
    const choose = page.getByRole("dialog", { name: "Create and link a new record" });
    await choose.getByLabel("Record type").selectOption({ label: "Workflow" });
    await choose.getByRole("button", { name: "Next" }).click();

    const form = page.getByRole("dialog", { name: "New workflow" });
    await form.getByRole("textbox", { name: "Workflow title" }).fill("Send the daily report");
    await form.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Workflow created and linked.")).toBeVisible();
    await expect(links.getByRole("link", { name: /Send the daily report/ })).toBeVisible();
  });

  test("requires approval where a project chooses it, from submission to approval", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/orgs/${world.organizationId}/admin/workflow-capture-settings`);
    await expect(page.getByRole("checkbox", { name: "Require approval" })).not.toBeChecked();

    await page.goto(`/projects/${world.projectId}/admin/workflow-capture-settings`);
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

  test("draws a BPMN diagram, saves it and lists its steps in the outline", async ({ page, request }) => {
    const world = await buildWorld(request);
    await saveManually(request, world.email);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}`);
    await page.getByRole("region", { name: "Steps", exact: true }).getByRole("button", { name: "List actions" }).click();
    await page.getByRole("dialog", { name: "List actions" }).getByRole("menuitem", { name: "New diagram" }).click();
    const create = page.getByRole("dialog", { name: "New diagram" });
    await create.getByRole("textbox", { name: "Diagram name" }).fill("Process");
    await create.getByRole("combobox", { name: "Kind" }).selectOption("bpmn");
    await create.getByRole("button", { name: "Save" }).click();
    await page.getByRole("link", { name: "Open diagram" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Process" })).toBeVisible();

    const nodes = page.locator(".react-flow__node");
    const selection = page.getByRole("region", { name: "Selection of Process" });
    const add = async (group: string, type: string) => {
      await page.getByRole("button", { name: "Add element" }).click();
      const parent = page.getByRole("menuitem", { name: group, exact: true });
      await expect(parent).toBeVisible();
      if ((await parent.getAttribute("aria-expanded")) !== "true") await parent.click();
      await page.getByRole("menuitem", { name: type, exact: true }).click();
    };
    const optionValue = async (select: string, label: RegExp) => {
      const option = selection.getByRole("combobox", { name: select }).locator("option").filter({ hasText: label });
      return (await option.getAttribute("value")) as string;
    };
    await add("Events", "Start event");
    await add("Activities", "User task");
    await selection.getByRole("textbox", { name: "Name" }).fill("Approve the order");
    await selection.getByRole("textbox", { name: "Name" }).press("Enter");
    await add("Events", "End event");
    await expect(nodes).toHaveCount(3);

    const connect = async (from: RegExp, to: RegExp) => {
      await selection.getByRole("combobox", { name: "Selected" }).selectOption(await optionValue("Selected", from));
      await selection.getByRole("combobox", { name: "Connect to" }).selectOption(await optionValue("Connect to", to));
    };
    await connect(/^Start event \(Start event\)/, /^Approve the order/);
    await connect(/^Approve the order \(User task\)/, /^End event/);
    await expect(page.locator(".react-flow__edge")).toHaveCount(2);

    // The keyboard moves a chosen element on the canvas, and Undo takes the move back.
    const task = nodes.filter({ hasText: "Approve the order" });
    await task.click();
    const before = await task.getAttribute("style");
    await page.keyboard.press("ArrowDown");
    await expect.poll(() => task.getAttribute("style")).not.toBe(before);

    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Diagram saved.")).toBeVisible();
    await expect(page.getByText("Unsaved changes", { exact: true })).toBeHidden();

    await page.reload();
    await expect(nodes).toHaveCount(3);
    await expect(page.locator(".react-flow__edge")).toHaveCount(2);
    await expect(nodes.filter({ hasText: "Approve the order" })).toBeVisible();

    await page.getByRole("link", { name: /WFL-001$/ }).click();
    const outline = page.getByRole("table", { name: "Steps of Process" });
    await expect(outline.getByText("Approve the order")).toBeVisible();
    await expect(page.getByRole("list", { name: "Connections of Process" })).toContainText("Approve the order");
  });

  test("asks about a linked step removed from a drawing, and offers a reload over a newer save", async ({ page, request }) => {
    const world = await buildWorld(request);
    await saveManually(request, world.email);
    await loginAs(page, world.email);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    const diagram = await post<{ id: string }>(request, headers, `${base}/workflows/${world.workflowId}/diagrams`, {
      name: "Process", kind: "bpmn",
    });
    const step = await post<{ id: string }>(
      request, headers, `${base}/workflows/${world.workflowId}/diagrams/${diagram.id}/steps`,
      { name: "Check the stock", step_type: "task" },
    );
    await post(
      request, headers, `/projects/${world.projectId}/artefacts/workflow_step/${step.id}/comments`, { body: "Count twice." },
    );

    await page.goto(`${base}/${world.workflowId}/diagrams/${diagram.id}`);
    const selection = page.getByRole("region", { name: "Selection of Process" });
    await page.locator(".react-flow__node").filter({ hasText: "Check the stock" }).click();
    await selection.getByRole("button", { name: "Remove from diagram" }).click();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    const ask = page.getByRole("dialog", { name: "Steps with links or comments" });
    await expect(ask.getByRole("combobox", { name: "Those steps" })).toHaveValue("keep");
    await ask.getByRole("button", { name: "Save diagram" }).click();
    await expect(page.getByText("Diagram saved.")).toBeVisible();

    const unplaced = page.getByRole("list", { name: "Steps not on the diagram" });
    await unplaced.getByRole("button", { name: /^Place / }).click();
    await expect(page.locator(".react-flow__node").filter({ hasText: "Check the stock" })).toBeVisible();

    // The step is renamed elsewhere, which changes the drawing the page holds.
    const current = await (await request.get(`${API}${base}/steps/${step.id}`, { headers })).json();
    const renamed = await request.put(`${API}${base}/steps/${step.id}`, {
      headers, data: { row_version: current.row_version, name: "Count the stock" },
    });
    expect(renamed.ok(), `PUT step: ${renamed.status()}`).toBeTruthy();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page.getByRole("button", { name: "Reload diagram" }).click();
    await expect(unplaced.getByText("Count the stock")).toBeVisible();
    await expect(page.getByText("Unsaved changes", { exact: true })).toBeHidden();
  });

  test("imports a BPMN file and downloads the diagram as BPMN, SVG and PNG", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}`);
    await page.getByRole("region", { name: "Steps", exact: true }).getByRole("button", { name: "List actions" }).click();
    await page.getByRole("dialog", { name: "List actions" }).getByRole("menuitem", { name: "Import BPMN file" }).click();
    const dialog = page.getByRole("dialog", { name: "Import BPMN file" });
    await dialog.getByLabel(/^File/).setInputFiles({
      name: "Ordering.bpmn", mimeType: "application/xml", buffer: Buffer.from(BPMN_FILE),
    });
    await expect(dialog.getByRole("textbox", { name: "Diagram name" })).toHaveValue("Ordering");
    await dialog.getByRole("button", { name: "Import" }).click();
    await expect(page.getByText("Diagram imported.")).toBeVisible();
    await expect(page.getByRole("table", { name: "Steps of Ordering" }).getByText("Send the order")).toBeVisible();
    await expect(page.getByRole("list", { name: "Lanes of Ordering" })).toContainText("Buyer");

    await page.getByRole("region", { name: "Ordering" }).getByRole("link", { name: "Open diagram" }).click();
    // Two pools, one lane and two steps, laid out although the file gave no places.
    await expect(page.locator(".react-flow__node")).toHaveCount(5);
    await expect(page.locator(".react-flow__edge")).toHaveCount(2);

    const bpmn = await exportFile(page, "BPMN file");
    expect(bpmn.name).toMatch(/Ordering\.bpmn$/);
    expect(bpmn.content.toString()).toContain("BPMNShape");
    const svg = await exportFile(page, "SVG picture");
    expect(svg.content.toString()).toContain("Send the");
    const png = await exportFile(page, "PNG picture");
    expect(png.name).toMatch(/Ordering\.png$/);
    expect(png.content.subarray(1, 4).toString()).toBe("PNG");
  });

  test("adds a pool and lanes to a drawing, resizes the pool and saves them", async ({ page, request }) => {
    const world = await buildWorld(request);
    await saveManually(request, world.email);
    await loginAs(page, world.email);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    const diagram = await post<{ id: string }>(request, headers, `${base}/workflows/${world.workflowId}/diagrams`, {
      name: "Process", kind: "bpmn",
    });
    await post(
      request, headers, `${base}/workflows/${world.workflowId}/diagrams/${diagram.id}/steps`,
      { name: "Check the stock", step_type: "task" },
    );
    await page.goto(`${base}/${world.workflowId}/diagrams/${diagram.id}`);
    const selection = page.getByRole("region", { name: "Selection of Process" });
    const nodes = page.locator(".react-flow__node");
    await expect(nodes).toHaveCount(1);
    await page.getByRole("button", { name: "Add element" }).click();
    await page.getByRole("menuitem", { name: "Pools and lanes", exact: true }).click();
    await page.getByRole("menuitem", { name: "Pool", exact: true }).click();
    await selection.getByRole("textbox", { name: "Name" }).fill("Warehouse");
    await selection.getByRole("textbox", { name: "Name" }).press("Enter");
    await selection.getByRole("button", { name: "Add lane" }).click();
    await expect(nodes).toHaveCount(3);

    // The pool is resized by dragging a corner of the chosen pool.
    const selected = selection.getByRole("combobox", { name: "Selected" });
    const poolValue = await selected.locator("option").filter({ hasText: /^Warehouse \(Pool\)/ }).getAttribute("value");
    await selected.selectOption(poolValue as string);
    const pool = nodes.filter({ has: page.locator(".graph-node-title-rule") });
    // A pool is wider than the opening view, so the whole drawing is brought into view first.
    await page.locator(".react-flow__controls-fitview").click();
    await expect.poll(async () => {
      const box = (await pool.boundingBox())!;
      const view = (await page.locator(".react-flow").boundingBox())!;
      return box.x + box.width <= view.x + view.width;
    }).toBe(true);
    const before = (await pool.boundingBox())!;
    const handle = pool.locator(".react-flow__resize-control.handle.bottom.right");
    const grip = (await handle.boundingBox())!;
    await page.mouse.move(grip.x + grip.width / 2, grip.y + grip.height / 2);
    await page.mouse.down();
    await page.mouse.move(grip.x + 120, grip.y + 60, { steps: 8 });
    await page.mouse.up();
    await expect.poll(async () => (await pool.boundingBox())!.width).toBeGreaterThan(before.width + 40);

    await page.getByRole("button", { name: "Arrange" }).click();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Diagram saved.")).toBeVisible();
    await page.reload();
    await expect(nodes).toHaveCount(3);
    await page.getByRole("link", { name: /WFL-001$/ }).click();
    await expect(page.getByRole("list", { name: "Lanes of Process" })).toContainText("Warehouse");
    await expect(page.getByRole("table", { name: "Steps of Process" }).getByText("Check the stock")).toBeVisible();
  });

  test("converts a written outline to a BPMN diagram, keeping its steps", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}`);
    await page.getByRole("button", { name: "Diagram actions for Outline" }).click();
    await page.getByRole("menuitem", { name: "Convert to BPMN" }).click();
    await page.getByRole("dialog", { name: "Convert to BPMN" }).getByRole("button", { name: "Convert" }).click();
    await expect(page.getByText("Diagram converted to BPMN.")).toBeVisible();
    const outline = page.getByRole("table", { name: "Steps of Outline" });
    await expect(outline.getByText(recordCodeText("STP-002"))).toBeVisible();
    await expect(outline.getByText("Not on the diagram")).toHaveCount(0);
    await page.getByRole("region", { name: "Outline" }).getByRole("link", { name: "Open diagram" }).click();
    await expect(page.locator(".react-flow__node")).toHaveCount(2);
    await expect(page.locator(".react-flow__node").filter({ hasText: "Fly the pattern" })).toBeVisible();
  });

  test("fills in a service blueprint from the keyboard, saves it automatically and downloads it", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const { path } = await addBlueprint(request, world);
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1, name: "Visit" })).toBeVisible();
    await expect(page.getByText("Line of visibility")).toBeVisible();

    const selection = page.getByRole("region", { name: "Selection of Visit" });
    const status = page.getByRole("status", { name: "Save status" });
    const add = async (what: string) => {
      await page.getByRole("button", { name: "Add", exact: true }).click();
      await page.getByRole("menuitem", { name: what, exact: true }).click();
    };
    await add("Stage");
    await selection.getByRole("textbox", { name: "Name" }).fill("Pay");
    await selection.getByRole("textbox", { name: "Name" }).press("Enter");
    await selection.getByRole("combobox", { name: "Selected" }).selectOption({ label: "Stage: Stage 1" });
    await add("Step");
    await selection.getByRole("textbox", { name: "Name" }).fill("Pick up the order");
    await selection.getByRole("textbox", { name: "Name" }).press("Enter");

    const step = (place: string) => page.getByRole("button", { name: new RegExp(`Pick up the order, ${place}`) });
    await step("Physical evidence lane, Stage 1 stage").focus();
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("ArrowRight");
    await expect(step("Customer actions lane, Pay stage")).toBeFocused();
    // An automatic save follows once editing pauses.
    await expect(status).toHaveText(/^Saved /, { timeout: 15_000 });
    await expect(page.getByText("Unsaved changes", { exact: true })).toBeHidden();
    await expect(step("Customer actions lane, Pay stage")).toBeFocused();

    await page.reload();
    await expect(step("Customer actions lane, Pay stage")).toBeVisible();
    const svg = await exportFile(page, "SVG picture");
    expect(svg.name).toMatch(/Visit\.svg$/);
    expect(svg.content.toString()).toContain("Line of visibility");
    expect(svg.content.toString()).toContain("Pick up the");
    const png = await exportFile(page, "PNG picture");
    expect(png.content.subarray(1, 4).toString()).toBe("PNG");

    await page.getByRole("link", { name: /WFL-001$/ }).click();
    await expect(page.getByRole("table", { name: "Steps of Visit" }).getByText("Pick up the order")).toBeVisible();
  });

  test("keeps changes in the browser with Auto-save off, until Save or sign out", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const { headers, path, api } = await addBlueprint(request, world);
    await page.goto(path);
    const autosave = page.getByRole("switch", { name: "Auto-save" });
    await expect(autosave).toBeChecked();
    const stored = page.waitForResponse((r) => r.url().includes("/auth/me/preferences") && r.ok());
    await autosave.click();
    await stored;

    await page.getByRole("button", { name: "Add", exact: true }).click();
    await page.getByRole("menuitem", { name: "Stage", exact: true }).click();
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText("Unsaved changes kept in this browser");
    await page.reload();
    await expect(page.getByRole("button", { name: "Stage Stage 2" })).toBeVisible();
    await expect(page.getByText("Unsaved changes", { exact: true })).toBeVisible();
    const before = await (await request.get(api, { headers })).json();
    expect(before.diagram.stages).toHaveLength(1);

    const drafts = () => page.evaluate(() => Object.keys(localStorage).filter((key) => key.startsWith("reqtrack.editorDraft.")).length);
    expect(await drafts()).toBe(1);
    await logout(page);
    await expect.poll(drafts).toBe(0);
  });

  test("changes a workflow during its review, which stays in review and says so where guarded", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/admin/workflow-capture-settings`);
    await page.getByRole("combobox", { name: "Approval of workflows" }).selectOption("required");
    await expect(page.getByTestId("workflow-approval-effective")).toContainText("Approval required, from this project");
    await page.getByRole("combobox", { name: "Changes during review" }).selectOption("guarded");
    await expect(page.getByTestId("workflow-review-effective")).toContainText("Guarded, from this project");

    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}`);
    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Promote to In review" }).click();
    await page.getByRole("dialog", { name: "Submit this workflow for review?" }).getByRole("button", { name: "Submit" }).click();
    await expect(page.getByText("Workflow submitted for review.")).toBeVisible();
    await expect(page.getByText("Changed since submission", { exact: true })).toBeHidden();

    await page.getByRole("button", { name: named("Actions for", "STP-002") }).click();
    await page.getByRole("menuitem", { name: "Edit step" }).click();
    const form = page.getByRole("dialog", { name: named("Edit", "STP-002") });
    await form.getByRole("textbox", { name: "Step name" }).fill("Fly the new pattern");
    await form.getByRole("button", { name: "Save", exact: true }).click();
    await expect(form).toBeHidden();
    await expect(page.getByText("Changed since submission", { exact: true })).toBeVisible();
    await expectCurrentStep(page, "In review");
  });

  test("stops an activation until the flow check passes", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    const detail = await (await request.get(`${API}${base}/workflows/${world.workflowId}`, { headers })).json();
    const cleared = await request.put(`${API}${base}/workflows/${world.workflowId}`, {
      headers, data: { row_version: detail.row_version, default_failure_description: "" },
    });
    expect(cleared.ok(), `PUT workflow: ${cleared.status()}`).toBeTruthy();
    await page.goto(`${base}/${world.workflowId}`);

    const check = page.getByRole("region", { name: "Flow check" });
    await check.getByRole("button", { name: "Check workflow" }).click();
    const problems = check.getByRole("list", { name: "Problems found" });
    await expect(problems.getByRole("listitem")).toHaveCount(2);
    await problems.getByRole("button", { name: /^Open (\S+-)?STP-002$/ }).click();
    const panel = page.getByRole("dialog", { name: named("Step", "STP-002") });
    await expect(panel.getByRole("heading", { name: "Fly the pattern" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();

    const activate = async () => {
      await page.getByRole("button", { name: "Workflow actions" }).click();
      await page.getByRole("menuitem", { name: "Promote to Active" }).click();
      await page.getByRole("dialog", { name: "Activate this workflow?" }).getByRole("button", { name: "Activate" }).click();
    };
    await activate();
    await expect(problems).toContainText("has no failure path");
    await expect(page.getByRole("list", { name: /Lifecycle/ }).locator('[aria-current="step"]')).toContainText("Draft");

    await page.locator(".record-header").getByRole("button", { name: /^Edit/ }).click();
    const form = page.getByRole("dialog", { name: named("Edit", "WFL-001") });
    await form.getByRole("textbox", { name: "Default failure mode" }).fill("Stop and tell the site lead.");
    await form.getByRole("combobox", { name: "Failure handled by" }).selectOption(world.stepId);
    await form.getByRole("button", { name: "Save" }).click();
    await expect(form).toBeHidden();
    await expect(page.getByText("Failure handled by", { exact: true })).toBeVisible();

    await check.getByRole("button", { name: "Check workflow" }).click();
    await expect(check.getByText("No problems found.")).toBeVisible();
    await activate();
    await expect(page.getByText("Workflow activated.")).toBeVisible();
  });

  test("marks an active workflow that the project's diagram rule refuses", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    const empty = await post<{ id: string }>(request, headers, `${base}/workflows`, { title: "Nothing drawn", activate: true });
    await page.goto(`${base}/${empty.id}`);
    await expect(page.locator(".record-header h1")).toContainText("Nothing drawn");
    await expect(page.getByRole("region", { name: "Flow check" })).toContainText("0 errors, 1 warning.");
    await expect(page.getByText("No longer valid")).toBeHidden();

    await page.goto(`/projects/${world.projectId}/admin/workflow-capture-settings`);
    await page.getByRole("combobox", { name: "Diagrams needed to activate" }).selectOption("diagram_required");
    await expect(page.getByTestId("workflow-content-effective")).toContainText("A diagram with steps required, from this project");

    await page.goto(`${base}/${empty.id}`);
    await expect(page.locator(".record-header").getByText("No longer valid")).toBeVisible();
    await expect(page.getByRole("region", { name: "Flow check" })).toContainText("The workflow has no diagram.");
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

  test("creates an organisation workflow on Org Resources and writes its first step", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/orgs/${world.organizationId}/resources/workflows`);

    await page.getByRole("button", { name: "New workflow" }).click();
    const form = page.getByRole("dialog", { name: "New organisation workflow" });
    await form.getByRole("textbox", { name: "Workflow title" }).fill("Raise a purchase order");
    await form.getByRole("button", { name: "Save", exact: true }).click();
    const row = page.getByRole("table", { name: "Organisation workflows" }).getByRole("row")
      .filter({ hasText: "Raise a purchase order" });
    await row.getByRole("link").first().click();

    await page.getByRole("button", { name: "Start the outline" }).click();
    await page.getByRole("button", { name: "New step" }).click();
    const step = page.getByRole("dialog", { name: "New step" });
    await step.getByRole("textbox", { name: "Step name" }).fill("Choose the supplier");
    await step.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("table", { name: "Steps of Outline" })).toContainText("Choose the supplier");
  });

  test("calls a diagram of another workflow, which names its caller and leads back", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    const checks = await post<{ id: string }>(request, headers, `${base}/workflows`, { title: "Check the aircraft" });
    const diagram = await post<{ id: string }>(request, headers, `${base}/workflows/${checks.id}/diagrams`, {
      name: "Before flight",
    });
    await post(request, headers, `${base}/workflows/${checks.id}/diagrams/${diagram.id}/steps`, {
      name: "Inspect the rotors", step_type: "manual_task",
    });
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}`);

    await page.getByRole("button", { name: "New step" }).click();
    const form = page.getByRole("dialog", { name: "New step" });
    await form.getByRole("textbox", { name: "Step name" }).fill("Run the checks");
    await form.getByLabel("Type", { exact: true }).selectOption({ label: "Call activity" });
    const calls = form.getByLabel("Calls", { exact: true });
    const option = calls.getByRole("option", { name: /Check the aircraft · Before flight/ });
    await expect(option).toHaveCount(1);
    await calls.selectOption((await option.getAttribute("value")) as string);
    await form.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("Step added.")).toBeVisible();

    const outline = page.getByRole("table", { name: "Steps of Outline" });
    await outline.getByRole("link", { name: /Check the aircraft · Before flight/ }).click();
    await expect(page.getByRole("heading", { level: 1, name: /Check the aircraft/ })).toBeVisible();
    await expect(page.getByRole("list", { name: "Callers of Before flight" })).toContainText("Run the checks");

    await page.getByRole("button", { name: "Diagram actions for Before flight" }).click();
    await page.getByRole("menuitem", { name: "Delete diagram" }).click();
    await page.getByRole("dialog", { name: "Delete this diagram?" }).getByRole("button", { name: "Delete diagram" }).click();
    await expect(page.getByText(/1 step calls a diagram this would remove/)).toBeVisible();

    await page.getByRole("link", { name: /^Return to .*Inspect a turbine/ }).click();
    await expect(page.getByRole("heading", { level: 1, name: /Inspect a turbine/ })).toBeVisible();
  });

  test("publishes a project workflow to the organisation, then again into the same copy", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const address = `/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}`;
    await page.goto(address);

    const publish = async () => {
      await page.getByRole("button", { name: "Workflow actions" }).click();
      await page.getByRole("menuitem", { name: "Publish to organisation" }).click();
      const dialog = page.getByRole("dialog", { name: /^Publish / });
      await expect(dialog).toContainText("Everyone in the organisation who can open Workflow Capture");
      await expect(dialog).toContainText("2 steps");
      return dialog;
    };
    const first = await publish();
    await expect(first).toContainText("A new organisation workflow is created as a draft");
    await first.getByRole("button", { name: "Publish", exact: true }).click();
    await expect(page.getByText("Published to the organisation as a draft.")).toBeVisible();

    const copy = page.getByRole("link", { name: /WFL-002 Inspect a turbine/ });
    await copy.click();
    await expect(page.getByRole("heading", { level: 1, name: /Inspect a turbine/ })).toBeVisible();
    await expect(page.getByText("Published from", { exact: true })).toBeVisible();
    // Versions are shown on the organisation's own page of the copy.
    const copyId = new URL(page.url()).pathname.split("/").pop();
    await page.goto(`/orgs/${world.organizationId}/modules/workflow_capture/workflows/${copyId}`);
    await expect(page.getByRole("table", { name: "Versions" })).toContainText("Published from a project");

    await page.goto(address);
    const second = await publish();
    await expect(second.getByLabel("Publish as")).toHaveValue("update");
    await second.getByRole("button", { name: "Publish", exact: true }).click();
    await expect(page.getByText("Published to the organisation as a draft.")).toBeVisible();
    await expect(page.getByRole("link", { name: /WFL-002 Inspect a turbine/ })).toHaveCount(1);
  });

  test("names a lane's actor, which links the two records and is written on the drawing", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const enabled = await request.put(`${API}/orgs/${world.organizationId}/modules/stakeholders`, {
      headers, data: { enabled: true },
    });
    expect(enabled.ok()).toBeTruthy();
    const persona = await post<{ id: string }>(
      request, headers, `/projects/${world.projectId}/modules/stakeholders/personas`, { name: "Field pilot" },
    );
    const { path } = await addBlueprint(request, world);
    await loginAs(page, world.email);
    const address = `/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}`;
    await page.goto(address);

    await page.locator(".record-header").getByRole("button", { name: /^Edit/ }).click();
    const form = page.getByRole("dialog", { name: named("Edit", "WFL-001") });
    await form.getByRole("combobox", { name: "Lane labels" }).selectOption("name_and_actor");
    await form.getByRole("button", { name: "Save" }).click();
    await expect(form).toBeHidden();

    const outline = page.getByRole("region", { name: "Outline", exact: true });
    await outline.getByRole("button", { name: "New lane" }).click();
    const lane = page.getByRole("dialog", { name: "New lane" });
    await lane.getByRole("textbox", { name: "Lane name" }).fill("Technician");
    await lane.getByRole("combobox", { name: "Actor" }).selectOption(`persona:${persona.id}`);
    await lane.getByRole("button", { name: "Save" }).click();
    const lanes = page.getByRole("list", { name: "Lanes of Outline" });
    await lanes.getByRole("link", { name: /Persona: .*PER-001 Field pilot/ }).click();

    await expect(page.getByRole("heading", { level: 1, name: /Field pilot/ })).toBeVisible();
    await expect(page.getByRole("link", { name: /WFL-001 Inspect a turbine/ })).toBeVisible();
    await expect(page.getByText("Lane: Technician")).toBeVisible();

    // The blueprint's own lane: chosen beside the grid, saved at once, written on the screen and in the download.
    await page.goto(path);
    const selection = page.getByRole("region", { name: "Selection of Visit" });
    await selection.getByRole("combobox", { name: "Selected" }).selectOption({ label: "Lane: Customer actions" });
    await selection.getByRole("combobox", { name: "Actor" }).selectOption(`persona:${persona.id}`);
    await expect(page.getByText("Actor saved.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Lane Customer actions (Field pilot)" })).toBeVisible();
    const svg = await exportFile(page, "SVG picture");
    expect(svg.content.toString()).toContain("pilot)");

    await selection.getByRole("combobox", { name: "Actor" }).selectOption("");
    await expect(page.getByText("Actor removed.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Lane Customer actions", exact: true })).toBeVisible();
  });
  test("derives a proposal, links a Pain Point from the related records only on request, and compares the two", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const enabled = await request.put(`${API}/orgs/${world.organizationId}/modules/context_strategy`, {
      headers, data: { enabled: true },
    });
    expect(enabled.ok()).toBeTruthy();
    const context = `/projects/${world.projectId}/modules/context_strategy`;
    const types = await (await request.get(`${API}${context}/pain-point-types`, { headers })).json() as { id: string }[];
    const pain = await post<{ id: string }>(request, headers, `${context}/pain-points`, {
      pain_point_type_id: types[0].id, title: "Reports arrive late",
    });
    const linkTypes = await (await request.get(`${API}/orgs/${world.organizationId}/link-types`, { headers })).json() as
      { id: string; forward_name: string }[];
    await post(request, headers, `/projects/${world.projectId}/artefacts/pain_point/${pain.id}/links`, {
      link_type_id: linkTypes.find((type) => type.forward_name === "Occurs at")?.id, direction: "outgoing",
      other_type: "workflow_step", other_id: world.stepId,
    });
    await moveTo(request, world, world.workflowId, "active");
    await loginAs(page, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    await page.goto(`${base}/${world.workflowId}`);

    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Derive proposal" }).click();
    const derive = page.getByRole("dialog", { name: /^Derive a proposal from / });
    await derive.getByRole("button", { name: "Derive", exact: true }).click();

    await expect(page.getByText(/^Proposal (\S+-)?WFL-002 created as a draft\.$/)).toBeVisible();
    await expect(page.getByRole("heading", { level: 1, name: /Inspect a turbine \(proposed\)/ })).toBeVisible();
    await expect(page.locator(".record-header").getByText("Proposed", { exact: true })).toBeVisible();
    await expect(page.getByText("Derived from", { exact: true })).toBeVisible();
    const proposalId = new URL(page.url()).pathname.split("/").pop() as string;
    expect(await linkedPainPoints(request, world, proposalId)).toEqual([]);

    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Related records" }).click();
    const panel = page.getByRole("dialog", { name: /^Related records of / });
    const row = panel.getByRole("listitem").filter({ hasText: "Reports arrive late" });
    await expect(row).toContainText("Occurs at");
    // Opening the panel wrote nothing.
    expect(await linkedPainPoints(request, world, proposalId)).toEqual([]);

    await row.getByRole("button", { name: /^Actions for / }).click();
    await page.getByRole("menuitem", { name: "Link to proposal" }).click();
    await expect(row).toContainText("Addressed by the proposal");
    await expect.poll(() => linkedPainPoints(request, world, proposalId)).toEqual(["Reports arrive late"]);
    await row.getByRole("button", { name: /^Actions for / }).count().then((count) => expect(count).toBe(0));
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();

    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Compare with current" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Compare workflows" })).toBeVisible();
    const current = page.getByRole("group", { name: /^Current: / });
    const proposal = page.getByRole("group", { name: /^Proposal: / });
    await expect(current).toContainText("Inspect a turbine");
    await expect(proposal).toContainText("Inspect a turbine (proposed)");
    await expect(current.getByRole("list", { name: "Linked Pain Points" })).toContainText("Reports arrive late");
    await expect(proposal.getByRole("list", { name: "Linked Pain Points" })).toContainText("Reports arrive late");
    await expect(proposal.getByRole("list", { name: "Steps of Outline" })).toContainText("Fly the pattern");
  });

  test("adopts a proposal as the current workflow, leaving the previous one unless it is archived with it", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    await moveTo(request, world, world.workflowId, "active");
    const derive = async (title: string) => {
      const made = await post<{ id: string }>(request, headers, `${base}/workflows/derive`, {
        source_workflow_id: world.workflowId, title,
      });
      await moveTo(request, world, made.id, "active");
      return made.id;
    };
    const first = await derive("Inspect with a drone");
    const second = await derive("Inspect with a robot");
    const statusOf = async (id: string) => {
      const found = await (await request.get(`${API}${base}/workflows/${id}`, { headers })).json() as
        { status: string; perspective: string; adopted_at: string | null };
      return [found.status, found.perspective, found.adopted_at !== null];
    };
    await loginAs(page, world.email);

    const adopt = async (id: string, archive: boolean) => {
      await page.goto(`${base}/${id}`);
      await page.getByRole("button", { name: "Workflow actions" }).click();
      await page.getByRole("menuitem", { name: "Adopt as current" }).click();
      const dialog = page.getByRole("dialog", { name: /^Adopt .* as the current workflow$/ });
      const box = dialog.getByRole("checkbox", { name: /^Archive .* with this change$/ });
      await expect(box).not.toBeChecked();
      if (archive) await box.check();
      await dialog.getByRole("button", { name: "Adopt", exact: true }).click();
      await expect(page.getByText("Adopted as the current workflow.")).toBeVisible();
      await expect(page.getByText("Adopted", { exact: true })).toBeVisible();
    };

    await adopt(first, false);
    expect(await statusOf(first)).toEqual(["active", "current", true]);
    expect(await statusOf(world.workflowId)).toEqual(["active", "current", false]);

    await adopt(second, true);
    expect(await statusOf(second)).toEqual(["active", "current", true]);
    expect(await statusOf(world.workflowId)).toEqual(["archived", "current", false]);
  });
  test("offers a search in the Links panel only when its links run past the window", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const enabled = await request.put(`${API}/orgs/${world.organizationId}/modules/context_strategy`, {
      headers, data: { enabled: true },
    });
    expect(enabled.ok()).toBeTruthy();
    const context = `/projects/${world.projectId}/modules/context_strategy`;
    const types = await (await request.get(`${API}${context}/pain-point-types`, { headers })).json() as { id: string }[];
    const linkTypes = await (await request.get(`${API}/orgs/${world.organizationId}/link-types`, { headers })).json() as
      { id: string; forward_name: string }[];
    const occursAt = linkTypes.find((type) => type.forward_name === "Occurs at")?.id;
    const link = async (title: string) => {
      const pain = await post<{ id: string }>(request, headers, `${context}/pain-points`, {
        pain_point_type_id: types[0].id, title,
      });
      await post(request, headers, `/projects/${world.projectId}/artefacts/pain_point/${pain.id}/links`, {
        link_type_id: occursAt, direction: "outgoing", other_type: "workflow", other_id: world.workflowId,
      });
    };
    await loginAs(page, world.email);
    const address = `/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}`;

    await link("Reports arrive late");
    await page.goto(address);
    const links = page.getByRole("region", { name: "Links", exact: true });
    await expect(links.getByRole("link", { name: /Reports arrive late/ })).toBeVisible();
    await expect(links.getByRole("textbox", { name: "Search links" })).toHaveCount(0);

    for (let index = 1; index <= 24; index += 1) await link(`Queue ${String(index).padStart(2, "0")} backs up`);
    await page.goto(address);
    const search = links.getByRole("textbox", { name: "Search links" });
    await search.fill("Queue 17");
    await expect(links.getByRole("link", { name: /Queue 17 backs up/ })).toBeVisible();
    await expect(links.getByRole("link", { name: /Queue 18 backs up/ })).toHaveCount(0);
    await expect(links.getByRole("link", { name: /Reports arrive late/ })).toHaveCount(0);
    await search.fill("nothing like this");
    await expect(links.getByText("No links match the search.")).toBeVisible();
    await search.fill("");
    await expect(links.getByRole("link", { name: /Reports arrive late/ })).toBeVisible();
  });

  test("runs Current vs proposed workflow from the Reports page, stating only what links record", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const enabled = await request.put(`${API}/orgs/${world.organizationId}/modules/context_strategy`, {
      headers, data: { enabled: true },
    });
    expect(enabled.ok()).toBeTruthy();
    const context = `/projects/${world.projectId}/modules/context_strategy`;
    const types = await (await request.get(`${API}${context}/pain-point-types`, { headers })).json() as { id: string }[];
    const linkTypes = await (await request.get(`${API}/orgs/${world.organizationId}/link-types`, { headers })).json() as
      { id: string; forward_name: string }[];
    const occursAt = linkTypes.find((type) => type.forward_name === "Occurs at")?.id;
    const painPoint = async (title: string, other: { type: string; id: string }) => {
      const made = await post<{ id: string }>(request, headers, `${context}/pain-points`, {
        pain_point_type_id: types[0].id, title,
      });
      await post(request, headers, `/projects/${world.projectId}/artefacts/pain_point/${made.id}/links`, {
        link_type_id: occursAt, direction: "outgoing", other_type: other.type, other_id: other.id,
      });
      return made;
    };
    const addressed = await painPoint("Reports arrive late", { type: "workflow_step", id: world.stepId });
    await painPoint("Pictures are lost", { type: "workflow", id: world.workflowId });

    // A score makes the matrix show its Score column.
    const scheme = await (await request.get(`${API}/projects/${world.projectId}/scoring-schemes/pain_point`, { headers })).json() as
      { axes: { key: string; levels: { id: string }[] }[] };
    const levels = Object.fromEntries(scheme.axes
      .filter((axis) => ["severity", "frequency", "confidence"].includes(axis.key))
      .map((axis) => [axis.key, axis.levels[axis.levels.length - 1].id]));
    const scored = await request.put(`${API}${context}/pain-points/${addressed.id}/scores`, {
      headers, data: { scores: [{ target_id: null, levels }] },
    });
    expect(scored.ok(), `PUT scores: ${scored.status()}`).toBeTruthy();

    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    const proposal = await post<{ id: string; unique_code: string }>(request, headers, `${base}/workflows/derive`, {
      source_workflow_id: world.workflowId,
    });
    const proposalSteps = await (await request.get(`${API}${base}/workflows/${proposal.id}`, { headers })).json() as
      { diagrams: { steps: { id: string; name: string }[] }[] };
    const fly = proposalSteps.diagrams[0].steps.find((step) => step.name === "Fly the pattern");
    await post(request, headers, `${base}/workflows/${proposal.id}/addresses`, {
      record_type: "pain_point", record_id: addressed.id, step_id: fly?.id ?? null,
    });
    const current = await (await request.get(`${API}${base}/workflows/${world.workflowId}`, { headers })).json() as
      { unique_code: string };

    await loginAs(page, world.email);
    const catalogue = page.waitForResponse((r) => r.url().includes("/report-catalogue") && r.request().method() === "GET");
    await page.goto(`/projects/${world.projectId}?reports=choose&report=current-vs-proposed-workflow`);
    await catalogue;
    const dialog = page.getByRole("dialog", { name: "Reports" });
    await dialog.getByLabel("Current workflow").fill(current.unique_code);

    const matrix = page.getByRole("region", { name: "Pain points and the proposals that record addressing them" });
    await expect(matrix.getByRole("columnheader", { name: "Score" })).toBeVisible();
    const late = matrix.getByRole("row").filter({ hasText: "Reports arrive late" });
    await expect(late).toContainText(/\(/);
    await expect(late).toContainText(/STP-\d+/);
    const lost = matrix.getByRole("row").filter({ hasText: "Pictures are lost" });
    await expect(lost).toContainText("Whole workflow");
    await expect(lost).toContainText("No addressing link recorded");
    await expect(reportDownloadButton(dialog)).toBeVisible();
  });
});
