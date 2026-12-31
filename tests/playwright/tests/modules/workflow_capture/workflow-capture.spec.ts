import { type APIRequestContext, expect, type Locator, type Page, test } from "@playwright/test";

import { openAddLinkDialog } from "../linksPanel";
import {
  apiHeaders, deleteOrgOnCleanup, ensureExpanded, expectCurrentStep, installCleanupHook, loginAs, logout, PASSWORD, recordCodeText,
  SERVER_ADMIN_LOGIN, withdrawRecord,
} from "../../e2e-workflows/helpers";

/**
 * Workflow Capture: a workflow is created from the list, from Org Resources and from another record's Links panel; its
 * one set of steps is written in the Outline tab (lanes, steps with child steps, their order and connections), reordered,
 * linked and deleted on its page; a project's workflows are listed, opened, given an attachment and added from a file; a
 * step's address opens its workflow with the step marked; the organisation's own workflows are listed on Org Resources.
 * A workflow is submitted and approved, and no setting turns approval off; a workflow submitted by one person and approved by a
 * second shows no self-approval, lists both versions, and a revision of it shows the approved version read-only (no Save);
 * an Approved workflow is read-only with one action, Start revision, and the server refuses any other change; a revision keeps
 * the approved version in use until it is discarded; a kept version restores deleted steps; a list row opens its kept versions, drawn as a tree hanging from the row's chevron.
 * A step is moved by dragging its grip with a mouse (up, down, into a parent and out of one), by lifting it with the keyboard,
 * by holding it on a touch screen, or from the grip's menu; the order is kept after a reload, a drag near the window's edge
 * scrolls the page, a move saved after another session renamed the step keeps the rename, and the grip is unavailable while the outline is sorted by another column.
 * A row with no place to move to draws no grip: a one-step outline, a workflow's only pool and a lane alone in its pool have none, and one appears when a second pool or lane is added.
 * The outline starts with Code, Type and Calls hidden (and a pool or lane every step shares), brings a column back through
 * the chooser, shows a step's connections in a card on keyboard focus and changes them in a dialog of the step's menu.
 * The outline's Flow column draws the connections as a branch graph: the first data column and on at a fresh visit, a person's
 * choice to hide it kept, lines that meet from row to row, a failure dashed and a loop arriving with an arrowhead, highlighted on
 * hover, a line opening its connection's editor, and unavailable while the outline is sorted by another column. The Step column
 * beside it is thin, so the width goes to the name. A step shown with its child steps has its connection to the next step drawn
 * through them (thin lines in and out of the child steps); folding the step brings its direct line back.
 * The steps and the pools and lanes are tree rows: a plain chevron, a line from it to the last child, no child-count badge,
 * and pools that fold.
 * A step with child steps carries a peek control in the BPMN view and on the Service blueprint: hover or focus previews the child
 * flow, a press opens a list whose rows open a child step's editor (the BPMN list also drills into the sub-process).
 * The BPMN tab draws the steps and saves them with the other tabs; removing a linked step asks what becomes of it; a save
 * over a newer version offers a reload; pools and lanes are added, resized and moved by the saved positions; a BPMN file
 * is imported from either list and the view is downloaded as BPMN, SVG and PNG.
 * A step with no lane or stage in effect is drawn in the muted "No lane" row and "No stage" column, shown only while a step is in them, reached with the arrow keys and kept as a null lane and stage in the data.
 * The Service blueprint tab is filled in from the keyboard, saved automatically and downloaded as SVG and PNG. Its zoom
 * controls share the toolbar with Add and Export; the "Line names" setting puts the names of the lines in the header column,
 * at the right edge or nowhere, on the screen and in the picture; the words of a connection never meet a step or a line.
 * Both canvases are tall; the blueprint zooms with its controls, the keys and a pinch, and the BPMN canvas pans on a sideways swipe and zooms on
 * a pinch, without scrolling or zooming the page. Neither canvas has a panel beside it: a click or Enter opens the editor of
 * the step, connection, pool, lane or stage in a dialog centred on the screen, with Save, Close and an actions menu, whose
 * edits are stored by Save and which a person can move by its header or the arrow keys to see the diagram; Escape or Close
 * returns the focus to the element and a drag opens nothing; the Configuration tab holds the pools, lanes, areas, stages and views: the
 * short settings share a row, the failure mode is formatted text, each list is a table that stops at a bounded width, with the
 * kind, actor and area as columns and a lane's settings opened in place by its settings button (with the keyboard too),
 * each group has one Add control whose new row's name is selected for typing, and the standard areas are offered by the empty Areas and a row of the Areas menu; an area is one row (name, a line above and its label, no settings). A view the
 * workflow hides has no tab and keeps its data. With Auto-save off, changes are kept as a draft in the browser, survive a
 * reload and are removed by signing out.
 * The workflow page opens on Details and reopens on the tab last used; its versions are listed beside the title and a revision's
 * content is chosen there. A workflow under review can be changed and stays under review; with the review guard it says it was changed.
 * The flow check names what stops a submission, which succeeds once a default failure mode is recorded; a project's
 * content rule marks an approved workflow it refuses.
 * A call activity calls another workflow, which names its caller, leads back to it and cannot be deleted while called. A
 * project's workflow is published to the organisation after a preview, and published again into the same copy.
 * A lane is given a Persona as its actor: the link shows on both records with the lane's name, drawings write the actor
 * as the workflow's "Lane labels" setting says, and removing the actor removes the link.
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
    // Lets the tests of other behaviour approve the workflow, whose outline holds activities.
    default_failure_description: "Stop the inspection and tell the site lead.",
  });
  const steps = `${base}/workflows/${workflow.id}/steps`;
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

/** The standard areas, a stage and a step on the world's workflow, so its Service blueprint tab has a grid to work in. */
async function addBlueprintGrid(request: APIRequestContext, world: World) {
  const headers = await apiHeaders(request, world.email);
  const base = `/projects/${world.projectId}/modules/workflow_capture/workflows/${world.workflowId}`;
  await post(request, headers, `${base}/areas/standard`, {});
  await post(request, headers, `${base}/stages`, { name: "Arrive" });
  return { headers, api: `${API}${base}` };
}

/** Opens the workflow's page on one of its tabs. */
async function openTab(page: Page, world: World, tab: "details" | "outline" | "bpmn" | "blueprint" | "configuration", workflowId = world.workflowId) {
  await page.goto(`/projects/${world.projectId}/modules/workflow_capture/${workflowId}?tab=${tab}`);
}

/** Shows hidden columns of the outline through its column chooser, then closes the chooser. */
/** Opens the Advanced options section of a workflow dialog, which is closed until a person opens it. */
async function openAdvancedOptions(form: Locator): Promise<void> {
  const toggle = form.getByRole("button", { name: "Advanced options section" });
  if ((await toggle.getAttribute("aria-expanded")) !== "true") await toggle.click();
}

async function showOutlineColumns(page: Page, ...names: string[]) {
  await page.getByRole("button", { name: "Choose columns" }).click();
  for (const name of names) await page.getByRole("checkbox", { name, exact: true }).check();
  await page.keyboard.press("Escape");
}

/** Drags a grip to a point with a real mouse: press, a first move past the drag distance, a gradual move, release. */
async function dragGrip(page: Page, handle: Locator, x: number, y: number): Promise<void> {
  const box = (await handle.boundingBox())!;
  const startX = box.x + box.width / 2;
  const startY = box.y + box.height / 2;
  await page.mouse.move(startX, startY);
  await page.mouse.down();
  await page.mouse.move(startX + 8, startY + 8);
  await page.mouse.move(x, y, { steps: 10 });
  await page.mouse.up();
}

/** Downloads one format from a view's Export menu. */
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
  const read = async () => await (await request.get(base, { headers })).json() as Found & { allowed_next_statuses: string[] };
  let found = await read();
  // A draft is approved by way of Under review, which a project may turn off.
  if (to === "approved" && !found.allowed_next_statuses.includes("approved")) {
    const submitted = await request.post(`${base}/transition`, {
      headers, data: { to: "under_review", row_version: found.row_version, comment: "" },
    });
    expect(submitted.ok(), `POST transition: ${submitted.status()}`).toBeTruthy();
    found = await read();
  }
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

/** The id of the step called `name` on the world's workflow. */
async function childId(request: APIRequestContext, headers: Record<string, string>, world: { projectId: string; workflowId: string }, name: string): Promise<string> {
  const listed = await request.get(`${API}/projects/${world.projectId}/modules/workflow_capture/steps?workflow_id=${world.workflowId}`, { headers });
  const steps = await listed.json() as { id: string; name: string }[];
  return steps.find((s) => s.name === name)!.id;
}

/** Starts a revision of an Approved workflow, as the page's Start revision action does. */
async function startRevision(request: APIRequestContext, world: World, workflowId: string): Promise<void> {
  const headers = await apiHeaders(request, world.email);
  const base = `${API}/projects/${world.projectId}/modules/workflow_capture/workflows/${workflowId}`;
  const found = await (await request.get(base, { headers })).json() as Found;
  const started = await request.post(`${base}/start-revision`, { headers, data: { row_version: found.row_version } });
  expect(started.ok(), `POST start-revision: ${started.status()}`).toBeTruthy();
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
    const pageTabs = page.getByRole("tablist").filter({ has: page.getByRole("tab", { name: "Outline" }) });
    await expect(pageTabs.getByRole("tab")).toHaveText(["Details", "Outline", "BPMN", "Service blueprint", "Configuration"]);
    await expect(pageTabs.getByRole("tab", { name: "Details" })).toHaveAttribute("aria-selected", "true");
    await expect(page.getByRole("table", { name: "Steps" })).toBeHidden();
    await pageTabs.getByRole("tab", { name: "Outline" }).click();
    const outline = page.getByRole("table", { name: "Steps" });
    await expect(outline.getByText("Plan the flight")).toBeVisible();
    // Type, Code and Calls start hidden, and so do a pool and lane every step shares; the chooser brings a column back.
    await expect(outline.getByRole("columnheader", { name: "Type" })).toBeHidden();
    await expect(outline.getByRole("columnheader", { name: "Code" })).toBeHidden();
    await showOutlineColumns(page, "Type", "Code");
    await expect(outline.getByText("Manual task")).toBeVisible();
    await expect(outline.getByText(recordCodeText("STP-002"))).toBeVisible();

    const attachments = page.getByRole("region", { name: "Attachments" });
    await attachments.locator('input[type="file"]').setInputFiles({
      name: "workshop-notes.txt", mimeType: "text/plain", buffer: Buffer.from("Notes"),
    });
    await expect(attachments.getByText("workshop-notes.txt")).toBeVisible();

    await page.locator(".record-header").getByRole("link", { name: "Workflows" }).click();
    await expect(table.getByText("Inspect a turbine")).toBeVisible();

    // The page reopens on the tab last used for this workflow.
    await table.getByRole("link", { name: recordCodeText("WFL-001") }).click();
    await expect(pageTabs.getByRole("tab", { name: "Outline" })).toHaveAttribute("aria-selected", "true");
    await expect(outline.getByText("Plan the flight")).toBeVisible();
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
      buffer: Buffer.from("code,title\n,Inspect with automatic upload\n"),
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
    await openTab(page, world, "outline", empty.id);
    await expect(page.getByText("This workflow has no steps.")).toBeVisible();

    await page.getByRole("region", { name: /^Steps/ }).getByRole("button", { name: "List actions" }).click();
    const chooser = page.waitForEvent("filechooser");
    await page.getByRole("dialog", { name: "List actions" }).getByRole("menuitem", { name: "Import from CSV" }).click();
    await (await chooser).setFiles({
      name: "steps.csv", mimeType: "text/csv",
      buffer: Buffer.from(`code,name,workflow\n,Open the case,${empty.unique_code}\n`),
    });
    const dialog = page.getByRole("dialog", { name: /Import/ });
    await dialog.getByRole("button", { name: "Preview" }).click();
    await dialog.getByRole("button", { name: "Apply 1 change(s)" }).click();

    await expect(page.getByRole("table", { name: "Steps" }).getByText("Open the case")).toBeVisible();
  });

  test("opens the workflow of a step with the step marked", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/steps/${world.stepId}`);

    await expect(page).toHaveURL(new RegExp(`/modules/workflow_capture/${world.workflowId}\\?step=${world.stepId}$`));
    const panel = page.getByRole("dialog", { name: named("Step", "STP-002") });
    await expect(panel.getByRole("textbox", { name: "Name" })).toHaveValue("Fly the pattern");
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();
    const row = page.getByRole("table", { name: "Steps" }).getByRole("row").filter({ hasText: "Fly the pattern" });
    await expect(row.getByText("Selected step")).toBeVisible();
  });

  test("creates a workflow from the list as a draft, with no way to approve it on creation", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture`);
    const table = page.getByRole("table", { name: "Workflows" });

    await page.getByRole("button", { name: "New workflow" }).click();
    const form = page.getByRole("dialog", { name: "New workflow" });
    await form.getByRole("textbox", { name: "Workflow title" }).fill("Order spare blades");
    await expect(form.getByRole("button", { name: "Save and activate" })).toHaveCount(0);
    await form.getByRole("button", { name: "Save", exact: true }).click();

    await expect(page.getByText(/Workflow .*WFL-002 created/)).toBeVisible();
    const row = table.getByRole("row").filter({ hasText: "Order spare blades" });
    await expect(row.getByText("Draft")).toBeVisible();
    await row.getByRole("link").first().click();
    await expect(page.locator(".record-header h1")).toContainText("Order spare blades");
  });

  test("writes an outline on the workflow's page: lanes, steps, child steps, their order and connections", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const repair = await post<{ id: string }>(
      request, headers, `/projects/${world.projectId}/modules/workflow_capture/workflows`, { title: "Repair a blade" },
    );
    await loginAs(page, world.email);
    await openTab(page, world, "outline", repair.id);
    await expect(page.getByText("This workflow has no steps.")).toBeVisible();

    await page.getByRole("tab", { name: "Configuration" }).click();
    await page.getByRole("button", { name: "Add", exact: true }).click();
    await page.getByRole("menuitem", { name: "Lane" }).click();
    const laneName = page.getByRole("textbox", { name: "Lane name" });
    await laneName.fill("Technician");
    await laneName.press("Tab");
    await expect(laneName).toHaveValue("Technician");
    await page.getByRole("tab", { name: "Outline" }).click();

    const addStep = async (name: string, menuRow?: string) => {
      if (menuRow) {
        await outline.getByRole("row").filter({ hasText: menuRow }).getByRole("button", { name: /^Actions for / }).click();
        await page.getByRole("menuitem", { name: "Add child step" }).click();
      } else {
        await page.getByRole("button", { name: "New step" }).click();
      }
      const dialog = page.getByRole("dialog", { name: "New step" });
      await dialog.getByRole("textbox", { name: /^Name/ }).fill(name);
      await dialog.getByRole("textbox", { name: /^Name/ }).press("Tab");
      if (!menuRow) {
        await dialog.getByRole("combobox", { name: "Lane" }).click();
        await page.getByRole("option", { name: "Technician", exact: true }).click();
      }
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(dialog).toBeHidden();
    };
    const outline = page.getByRole("table", { name: "Steps" });
    await addStep("Sand the surface");
    await addStep("Inspect the damage");
    const names = outline.locator("tbody tr");
    await expect(names.first()).toContainText("Sand the surface");
    // Every step is in the one lane, so the Lane column starts hidden.
    await expect(outline.getByRole("columnheader", { name: "Lane" })).toBeHidden();
    await showOutlineColumns(page, "Lane");
    await expect(names.first()).toContainText("Technician");

    await addStep("Check the edge", "Sand the surface");
    const hide = outline.getByRole("button", { name: "Hide the 1 child step of Sand the surface" });
    await expect(hide).toBeVisible();
    // No child-count badge, and the fold control is a plain chevron.
    await expect(outline.getByText("1 child step", { exact: true })).toHaveCount(0);
    expect(await hide.evaluate((el) => getComputedStyle(el).borderTopStyle)).toBe("none");
    await hide.click();
    await expect(outline.getByText("Check the edge")).toBeHidden();
    await outline.getByRole("button", { name: "Show the 1 child step of Sand the surface" }).focus();
    await page.keyboard.press("Enter");
    await expect(outline.getByText("Check the edge")).toBeVisible();

    // A step moves through its grip's menu as well as by dragging it.
    await outline.getByRole("row").filter({ hasText: "Inspect the damage" }).getByRole("button", { name: /^Move \d+ Inspect the damage$/ }).click();
    await page.getByRole("menuitem", { name: "Move up" }).click();
    await expect(names.first()).toContainText("Inspect the damage");

    await outline.getByRole("row").filter({ hasText: "Inspect the damage" }).getByRole("button", { name: /^Actions for / }).click();
    await page.getByRole("menuitem", { name: "Edit step" }).click();
    const editor = page.getByRole("dialog", { name: /^Step/ });
    await editor.getByRole("button", { name: "Add a step this one goes to" }).click();
    const target = editor.getByRole("list", { name: /^Goes to/ }).getByRole("combobox", { name: /^Step/ });
    const option = target.locator("option", { hasText: "Sand the surface" });
    await target.selectOption((await option.getAttribute("value")) as string);
    const condition = editor.getByRole("list", { name: /^Goes to/ }).getByRole("textbox", { name: "Condition" });
    await condition.fill("Repairable");
    await condition.press("Enter");
    await page.keyboard.press("Escape");
    // A step's connections are in its card, opened by focusing the step, and changed in the step's editor.
    await outline.getByRole("button", { name: "Inspect the damage", exact: true }).focus();
    await expect(page.locator(".hover-card")).toContainText("Repairable – to – 2 Sand the surface");
    await page.keyboard.press("Escape");

    // The Step column follows the Flow column, is shown on a fresh visit, and holds the step's place in the outline.
    await expect(outline.getByRole("columnheader").nth(2)).toHaveText("Step");
    await expect(outline.locator('tbody tr td[data-label="Step"]')).toHaveText(["1", "2", "2.1"]);

    // Hovering a step opens its connections, incoming first, each as reason, direction and the other step; a row opens that step.
    await outline.getByRole("button", { name: "Sand the surface", exact: true }).hover();
    const card = page.locator(".hover-card");
    await expect(card).toContainText("Repairable – from – 1 Inspect the damage");
    const text = (await card.innerText()).replace(/\s+/g, " ");
    expect(text.indexOf("Incoming")).toBeLessThan(text.indexOf("Outgoing"));
    await expect(card.getByText("None")).toBeVisible();
    await card.getByRole("button", { name: /^Open Repairable – from – 1 Inspect the damage/ }).click();
    await expect(page.getByRole("dialog", { name: /^Step/ }).getByRole("textbox", { name: /^Name/ })).toHaveValue("Inspect the damage");
    await page.keyboard.press("Escape");

    // Auto-save stores the whole edit, so the outline is the same after a reload.
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });
    await page.reload();
    await expect(names.first()).toContainText("Inspect the damage");
    await expect(outline.getByText("Check the edge")).toBeVisible();
    await outline.getByRole("row").filter({ hasText: "Inspect the damage" }).getByRole("button", { name: /^Actions for / }).click();
    await page.getByRole("menuitem", { name: "Edit step" }).click();
    const reopened = page.getByRole("dialog", { name: /^Step/ });
    await expect(reopened.getByRole("textbox", { name: "Condition" })).toHaveValue("Repairable");
    await reopened.getByRole("button", { name: /^Remove the connection to .*Sand the surface$/ }).click();
    await expect(reopened.getByRole("textbox", { name: "Condition" })).toHaveCount(0);
  });

  test("adds a step in the outline without opening a panel, sending one create request, and the first step's place fields name no step above", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const repair = await post<{ id: string }>(
      request, headers, `/projects/${world.projectId}/modules/workflow_capture/workflows`, { title: "Repair a blade" },
    );
    await loginAs(page, world.email);
    await openTab(page, world, "outline", repair.id);
    await expect(page.getByText("This workflow has no steps.")).toBeVisible();

    const created: string[] = [];
    page.on("request", (sent) => {
      if (sent.method() === "POST" && /\/workflows\/[^/]+\/steps$/.test(new URL(sent.url()).pathname)) created.push(sent.url());
    });
    let panelOpened = false;
    await page.exposeFunction("noteStepPanel", () => { panelOpened = true; });
    await page.evaluate(() => {
      new MutationObserver(() => {
        if (document.querySelector('[role="dialog"][aria-label^="Step "]')) (window as unknown as { noteStepPanel: () => void }).noteStepPanel();
      }).observe(document.body, { childList: true, subtree: true });
    });

    const addStep = async (name: string): Promise<Locator> => {
      await page.getByRole("button", { name: "New step" }).click();
      const dialog = page.getByRole("dialog", { name: "New step" });
      await dialog.getByRole("textbox", { name: /^Name/ }).fill(name);
      await dialog.getByRole("textbox", { name: /^Name/ }).press("Tab");
      return dialog;
    };
    // The first step has no step above, so its empty place choices read as no place.
    const first = await addStep("Sand the surface");
    for (const [label, hint] of [["Pool", "No pool"], ["Lane", "No lane"], ["Stage", "No stage"]] as const) {
      await expect(first.getByRole("combobox", { name: label })).toHaveAttribute("placeholder", hint);
    }
    await first.getByRole("button", { name: "Save" }).click();
    await expect(first).toBeHidden();
    const second = await addStep("Inspect the damage");
    await expect(second.getByRole("combobox", { name: "Lane" })).toHaveAttribute("placeholder", /^Same as the step above/);
    await second.getByRole("button", { name: "Save" }).click();
    await expect(second).toBeHidden();

    // Storing the steps replaces their temporary ids; no panel opens on either before, during or after.
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });
    await expect(page.getByRole("table", { name: "Steps" }).locator("tbody tr")).toHaveCount(2);
    expect(panelOpened).toBe(false);
    await expect(page.getByRole("dialog", { name: /^Step/ })).toHaveCount(0);
    expect(created).toHaveLength(2);
  });

  test("moves a step by dragging its grip: up, into a parent, out of it, with the keyboard, kept after a reload", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const steps = `/projects/${world.projectId}/modules/workflow_capture/workflows/${world.workflowId}/steps`;
    for (const name of ["Land safely", "Report findings"]) await post(request, headers, steps, { name, step_type: "user_task" });
    await loginAs(page, world.email);
    await openTab(page, world, "outline");
    const outline = page.getByRole("table", { name: "Steps" });
    const order = () => outline.locator("tbody tr").evaluateAll((rows) => rows.map((row) => `${row.querySelector('td[data-label="Step"]')?.textContent} ${row.querySelector(".cell-text")?.textContent}`));
    const grip = (name: string) => outline.getByRole("button", { name: new RegExp(`^Move \\d+(\\.\\d+)* ${name}$`) });
    await expect.poll(order).toEqual(["1 Plan the flight", "2 Fly the pattern", "3 Land safely", "4 Report findings"]);
    const saved = () => expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });

    // Up: the last step is dragged above the first, and the move is confirmed with its new number.
    const top = (await outline.locator("tbody tr").first().boundingBox())!;
    const bodyLeft = (await outline.locator(".tree-row__body").first().boundingBox())!.x;
    await dragGrip(page, grip("Report findings"), bodyLeft + 2, top.y + 1);
    await expect.poll(order).toEqual(["1 Report findings", "2 Plan the flight", "3 Fly the pattern", "4 Land safely"]);
    await expect(page.getByText("Moved Report findings to step 1.")).toBeVisible();

    // Into a parent: dropped below Plan the flight and indented one level, a step becomes its first child.
    const plan = (await outline.getByRole("row").filter({ hasText: "Plan the flight" }).boundingBox())!;
    await dragGrip(page, grip("Land safely"), bodyLeft + 20, plan.y + plan.height);
    await expect.poll(order).toEqual(["1 Report findings", "2 Plan the flight", "2.1 Land safely", "3 Fly the pattern"]);
    await expect(outline.getByRole("button", { name: "Hide the 1 child step of Plan the flight" })).toBeVisible();

    // Out of it: dropped below its own row at the top level, the child follows its parent.
    const child = (await outline.getByRole("row").filter({ hasText: "Land safely" }).boundingBox())!;
    await dragGrip(page, grip("Land safely"), bodyLeft + 2, child.y + child.height);
    await expect.poll(order).toEqual(["1 Report findings", "2 Plan the flight", "3 Land safely", "4 Fly the pattern"]);

    // A step is lifted with Space, moved with the arrows (Right and Left change its parent) and dropped with Space.
    const live = page.locator("[data-reorder-live]");
    await grip("Fly the pattern").focus();
    await page.keyboard.press("Space");
    await expect(live).toHaveText(/^Picked up 4 Fly the pattern\./);
    await page.keyboard.press("ArrowUp");
    await expect(live).toHaveText(/^4 Fly the pattern would go /);
    await page.keyboard.press("Escape");
    await expect.poll(order).toEqual(["1 Report findings", "2 Plan the flight", "3 Land safely", "4 Fly the pattern"]);
    await grip("Fly the pattern").focus();
    await page.keyboard.press("Space");
    await expect(live).toHaveText(/^Picked up 4 Fly the pattern\./);
    await page.keyboard.press("ArrowUp");
    await expect(live).toHaveText(/would go (before|after|first|last|between)/);
    const afterUp = await live.textContent();
    await page.keyboard.press("ArrowRight");
    await expect(live).not.toHaveText(afterUp ?? "");
    await page.keyboard.press("Space");
    await expect.poll(order).toEqual(["1 Report findings", "2 Plan the flight", "2.1 Fly the pattern", "3 Land safely"]);
    await expect(live).toHaveText(/^Dropped 4 Fly the pattern first in 2 Plan the flight\.$/);

    // Kept: the whole edit is stored, so the outline is the same after a reload.
    await saved();
    await page.reload();
    await expect.poll(order).toEqual(["1 Report findings", "2 Plan the flight", "2.1 Fly the pattern", "3 Land safely"]);
  });

  test.describe("on a touch screen", () => {
    test.use({ hasTouch: true });

    test("lifts a step by holding its grip, and drags it", async ({ page, request }) => {
      const world = await buildWorld(request);
      await loginAs(page, world.email);
      await openTab(page, world, "outline");
      const outline = page.getByRole("table", { name: "Steps" });
      const grip = outline.getByRole("button", { name: /^Move 2 Fly the pattern$/ });
      const box = (await grip.boundingBox())!;
      const top = (await outline.locator("tbody tr").first().boundingBox())!;
      const bodyLeft = (await outline.locator(".tree-row__body").first().boundingBox())!.x;
      const touch = await page.context().newCDPSession(page);
      const at = (x: number, y: number) => ({ touchPoints: [{ x, y }] });
      const startX = box.x + box.width / 2;
      const startY = box.y + box.height / 2;
      await touch.send("Input.dispatchTouchEvent", { type: "touchStart", ...at(startX, startY) });
      // A press must rest before the row lifts, so a swipe scrolls the page instead.
      await new Promise((resolve) => { setTimeout(resolve, 400); });
      for (let step = 1; step <= 8; step += 1) {
        const x = startX + ((bodyLeft + 2 - startX) * step) / 8;
        const y = startY + ((top.y + 1 - startY) * step) / 8;
        await touch.send("Input.dispatchTouchEvent", { type: "touchMove", ...at(x, y) });
      }
      await expect(page.locator(".row-reorder__line")).toHaveCount(1);
      await touch.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
      await expect(outline.locator("tbody tr").first()).toContainText("Fly the pattern");
      await expect(page.getByText("Moved Fly the pattern to step 1.")).toBeVisible();
    });
  });

  test("keeps the grip unavailable while the outline is sorted by another column", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await openTab(page, world, "outline");
    const outline = page.getByRole("table", { name: "Steps" });
    await outline.getByRole("button", { name: "Name", exact: true }).click();
    const grip = outline.getByRole("button", { name: "Move 1 Plan the flight: Sort by Step, ascending, to move steps." });
    await expect(grip).toHaveAttribute("aria-disabled", "true");
    await grip.hover();
    await expect(page.getByText("Sort by Step, ascending, to move steps.").first()).toBeVisible();
    await grip.click({ force: true });
    await expect(page.getByRole("menu")).toHaveCount(0);
    await dragGrip(page, grip, 10, 10);
    await expect(page.locator(".row-reorder__line")).toHaveCount(0);
  });

  test("draws a grip only on a row that has a place to move to: none on a one-step outline, a workflow's only pool or its only lane", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture/workflows`;
    const made = await post<{ id: string }>(request, headers, base, { title: "One of everything" });
    await post(request, headers, `${base}/${made.id}/steps`, { name: "Only step", step_type: "user_task" });
    const pool = await post<{ id: string }>(request, headers, `${base}/${made.id}/lanes`, { name: "Crew", kind: "pool" });
    await post(request, headers, `${base}/${made.id}/lanes`, { name: "Rigger", kind: "lane", pool_id: pool.id });
    await loginAs(page, world.email);

    // A one-step outline has nowhere to move its step: no grip and no column for it.
    await openTab(page, world, "outline", made.id);
    const outline = page.getByRole("table", { name: "Steps" });
    await expect(outline.getByRole("cell", { name: "Only step" })).toBeVisible();
    await expect(outline.getByRole("button", { name: /^Move / })).toHaveCount(0);
    await expect(outline.locator(".row-reorder__grip")).toHaveCount(0);

    // One pool holding one lane: neither moves, so the table has no grip at all.
    await openTab(page, world, "configuration", made.id);
    const lanes = page.getByRole("table", { name: "Pools and lanes" });
    await expect(lanes.getByRole("textbox", { name: "Pool name" })).toHaveValue("Crew");
    await expect(lanes.getByRole("button", { name: /^Move / })).toHaveCount(0);

    // A second lane gives each lane a place to move; the pool, with no other pool, still has none.
    await post(request, headers, `${base}/${made.id}/lanes`, { name: "Pilot", kind: "lane", pool_id: pool.id });
    await openTab(page, world, "configuration", made.id);
    await expect(lanes.getByRole("button", { name: "Move Rigger" })).toBeVisible();
    await expect(lanes.getByRole("button", { name: "Move Pilot" })).toBeVisible();
    await expect(lanes.getByRole("button", { name: "Move Crew" })).toHaveCount(0);

    // Adding a second pool gives both pools a grip, and the rows keep lining up.
    await page.getByRole("button", { name: "Add", exact: true }).first().click();
    await page.getByRole("menuitem", { name: "Pool" }).click();
    await expect(lanes.getByRole("button", { name: "Move Crew" })).toBeVisible();
    await expect(lanes.locator(".row-reorder__grip")).toHaveCount(4);
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });

    // Removing the second pool takes the first pool's grip away again; the keyboard lift is gone with it.
    await lanes.getByRole("button", { name: /^Actions for pool Pool/ }).click();
    await page.getByRole("menuitem", { name: "Delete pool" }).click();
    await expect(lanes.getByRole("button", { name: "Move Crew" })).toHaveCount(0);
    await expect(lanes.getByRole("button", { name: "Move Rigger" })).toBeVisible();
  });

  test("scrolls the page while a step is dragged near its edge, and a move keeps another session's rename of the step", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    for (let n = 1; n <= 24; n += 1) await post(request, headers, `${base}/workflows/${world.workflowId}/steps`, { name: `Extra step ${n}`, step_type: "task" });
    await saveManually(request, world.email);
    await page.setViewportSize({ width: 1280, height: 900 });
    await loginAs(page, world.email);
    await openTab(page, world, "outline");
    const outline = page.getByRole("table", { name: "Steps" });
    await expect(outline.locator("tbody tr")).toHaveCount(26);
    const last = outline.getByRole("button", { name: /^Move 26 Extra step 24$/ });
    await last.scrollIntoViewIfNeeded();
    const before = await page.evaluate(() => window.scrollY);
    expect(before).toBeGreaterThan(0);
    const box = (await last.boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2 + 8, box.y + box.height / 2 + 8);
    await page.mouse.move(box.x + 40, 8, { steps: 10 });
    await expect.poll(() => page.evaluate(() => window.scrollY), { timeout: 10_000 }).toBeLessThan(before);
    await page.keyboard.press("Escape");
    await page.mouse.up();
    await expect(page.locator(".row-reorder__line")).toHaveCount(0);
    await expect(outline.locator("tbody tr").last()).toContainText("Extra step 24");

    // Another session renames the step; the move is saved without undoing the rename.
    const current = await (await request.get(`${API}${base}/steps/${world.stepId}`, { headers })).json();
    const renamed = await request.put(`${API}${base}/steps/${world.stepId}`, { headers, data: { row_version: current.row_version, name: "Fly the full pattern" } });
    expect(renamed.ok(), `PUT step: ${renamed.status()}`).toBeTruthy();
    await page.evaluate(() => window.scrollTo(0, 0));
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0);
    const third = (await outline.locator("tbody tr").nth(2).boundingBox())!;
    const bodyLeft = (await outline.locator(".tree-row__body").first().boundingBox())!.x;
    await dragGrip(page, outline.getByRole("button", { name: /^Move 2 Fly the pattern$/ }), bodyLeft + 2, third.y + third.height);
    await expect(outline.locator("tbody tr").nth(2)).toContainText("Fly the pattern");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });
    await page.reload();
    await expect(outline.locator("tbody tr").nth(2)).toContainText("Fly the full pattern");
  });

  test("links a step from its panel and removes the link when the step is deleted", async ({ page, request }) => {
    const world = await buildWorld(request);
    await saveManually(request, world.email);
    await loginAs(page, world.email);
    await openTab(page, world, "outline");
    const outline = page.getByRole("table", { name: "Steps" });
    await outline.getByRole("row").filter({ hasText: "Fly the pattern" }).getByRole("button", { name: "Fly the pattern", exact: true }).click();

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
    await expect(outline.getByText("Fly the pattern")).toBeHidden();

    // A step with links or comments is removed only after the person chooses what becomes of it.
    await page.getByRole("button", { name: "Save", exact: true }).click();
    const ask = page.getByRole("dialog", { name: "Steps with links or comments" });
    await expect(ask).toContainText(/(\S+-)?STP-002/);
    await ask.getByRole("combobox", { name: "Those steps" }).selectOption("delete");
    await ask.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Changes saved.")).toBeVisible();
    await page.reload();
    await expect(outline.getByText("Plan the flight")).toBeVisible();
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

  test("approves a workflow from submission to approval, with no setting that turns approval off", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/orgs/${world.organizationId}/admin/workflow-capture-settings`);
    await expect(page.getByRole("checkbox", { name: "Require approval" })).toHaveCount(0);
    await page.goto(`/projects/${world.projectId}/admin/workflow-capture-settings`);
    await expect(page.getByRole("combobox", { name: "Approval of workflows" })).toHaveCount(0);

    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}`);
    const promote = async (to: string, title: string, confirm: string) => {
      await page.getByRole("button", { name: "Workflow actions" }).click();
      await page.getByRole("menuitem", { name: `Promote to ${to}` }).click();
      await page.getByRole("dialog", { name: title }).getByRole("button", { name: confirm }).click();
    };
    await promote("Under review", "Submit this workflow for review?", "Submit");
    await expect(page.getByText("Workflow submitted for review.")).toBeVisible();
    await promote("Approved", "Approve this workflow?", "Approve");
    await expect(page.getByText("Workflow approved.")).toBeVisible();
    await expectCurrentStep(page, "Approved");

    await expect(page.locator(".record-header").getByText("Self-approved")).toBeVisible();
    await page.getByRole("button", { name: /^Version \d+, all versions$/ }).click();
    const versions = page.getByRole("dialog", { name: "Versions" });
    await expect(versions).toContainText("Submitted for review");
    await expect(versions).toContainText("Approved");
  });

  test("shows an approved workflow read-only, starts a revision from the notice and keeps the approved version in use until it is discarded", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    await moveTo(request, world, world.workflowId, "approved");

    // An Approved workflow is read-only: its page has one action, Start revision, and the server refuses any other change.
    await openTab(page, world, "outline");
    const notice = page.getByRole("note", { name: "Approved workflow" });
    await expect(notice).toContainText("approved and read-only");
    await expect(page.getByRole("button", { name: "New step" })).toHaveCount(0);
    const step = await (await request.get(`${API}${base}/steps/${world.stepId}`, { headers })).json();
    const refused = await request.put(`${API}${base}/steps/${world.stepId}`, {
      headers, data: { row_version: step.row_version, name: "Fly the new pattern" },
    });
    expect(refused.status()).toBe(409);
    expect(await refused.text()).toContain("Start a revision");

    await notice.getByRole("button", { name: "Start revision" }).click();
    await page.getByRole("dialog", { name: "Start a revision?" }).getByRole("button", { name: "Start revision" }).click();
    await expect(page.getByText("Revision started.")).toBeVisible();
    await expect(notice).toBeHidden();
    await expect(page.getByText("Draft revision", { exact: true })).toBeVisible();

    const renamed = await request.put(`${API}${base}/steps/${world.stepId}`, {
      headers, data: { row_version: step.row_version, name: "Fly the new pattern" },
    });
    expect(renamed.ok()).toBeTruthy();
    await page.reload();

    const outline = page.getByRole("table", { name: "Steps" });
    await expect(outline.getByText("Fly the new pattern")).toBeVisible();
    await page.getByRole("button", { name: /^Version \d+, all versions$/ }).click();
    await page.getByRole("dialog", { name: "Versions" }).getByRole("button", { name: /^Version 2/ }).click();
    await expect(outline.getByText("Fly the pattern")).toBeVisible();
    const shown = page.getByRole("note", { name: "Version shown" });
    await expect(shown).toContainText("Version 2 is the approved version in use and is read-only.");
    await expect(page).toHaveURL(/[?&]version=/);
    await expect(page.getByRole("button", { name: "Version 2, all versions" })).toHaveText("Version 2");
    await shown.getByRole("button", { name: "Return to current" }).click();
    await expect(shown).toBeHidden();
    await expect(outline.getByText("Fly the new pattern")).toBeVisible();
    await page.getByRole("button", { name: /^Version \d+, all versions$/ }).click();
    await page.getByRole("dialog", { name: "Versions" }).getByRole("button", { name: /^Version 2/ }).click();
    await expect(outline.getByText("Fly the pattern")).toBeVisible();

    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Discard revision" }).click();
    await page.getByRole("dialog", { name: "Discard this revision?" }).getByRole("button", { name: "Discard revision" }).click();
    await expect(page.getByText("Revision discarded.")).toBeVisible();
    await expect(page.getByText("Draft revision", { exact: true })).toBeHidden();
    await expect(outline.getByText("Fly the pattern")).toBeVisible();
  });

  test("lists a workflow with a pending revision as Approved with a Draft revision badge, and the Status filter follows it", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const list = `/projects/${world.projectId}/modules/workflow_capture`;
    await moveTo(request, world, world.workflowId, "approved");
    await startRevision(request, world, world.workflowId);

    await page.goto(list);
    const table = page.getByRole("table", { name: "Workflows" });
    const row = table.getByRole("row").filter({ hasText: "Inspect a turbine" });
    await expect(row.getByText("Approved", { exact: true })).toBeVisible();
    await expect(row.getByText("Draft revision", { exact: true })).toBeVisible();
    await expect(row.getByText("Draft", { exact: true })).toHaveCount(0);

    // The filter reads the status shown: Approved keeps the workflow and Draft does not.
    await page.goto(`${list}?status=approved`);
    await expect(table.getByRole("row").filter({ hasText: "Inspect a turbine" })).toHaveCount(1);
    await page.goto(`${list}?status=draft`);
    await expect(page.getByRole("table", { name: "Workflows" }).getByRole("row").filter({ hasText: "Inspect a turbine" })).toHaveCount(0);
  });

  test("opens a workflow's kept versions from its row in the list, with Steps hidden by default", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await moveTo(request, world, world.workflowId, "approved");
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture`);

    const table = page.getByRole("table", { name: "Workflows" });
    await expect(table.getByText("Inspect a turbine")).toBeVisible();
    await expect(table.getByRole("columnheader", { name: "Steps" })).toBeHidden();
    await expect(table.getByRole("columnheader", { name: /Perspective/ })).toHaveCount(0);

    // The row has a submitted and an approved version; they open under it, on request only.
    const toggle = table.getByRole("button", { name: /^Show the 2 kept versions of / });
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(table.getByRole("list", { name: /^Versions of / })).toHaveCount(0);
    await toggle.click();
    const versions = table.getByRole("list", { name: /^Versions of / });
    await expect(versions.getByRole("link")).toHaveCount(2);
    await expect(versions).toContainText("Submitted for review");
    await expect(versions).toContainText("Approved");

    // The versions hang from the chevron: one guide line per version, centred under it, the last ending at its own branch.
    const lines = versions.locator(".tree-row__line");
    await expect(lines).toHaveCount(2);
    const chevron = (await table.getByRole("button", { name: /^Hide the 2 kept versions of / }).boundingBox())!;
    const first = (await lines.nth(0).boundingBox())!;
    const last = (await lines.nth(1).boundingBox())!;
    const lastRow = (await versions.getByRole("link").nth(1).boundingBox())!;
    expect(Math.abs(first.x - (chevron.x + chevron.width / 2))).toBeLessThan(2);
    expect(Math.abs(last.x - first.x)).toBeLessThan(1);
    expect(Math.abs(first.y + first.height - last.y)).toBeLessThan(2);
    expect(Math.abs(last.y + last.height - (lastRow.y + lastRow.height / 2))).toBeLessThan(3);

    // A kept version opens the workflow at that version: read-only, with the way back to the current content.
    await versions.getByRole("link", { name: /^Version 1/ }).click();
    await expect(page).toHaveURL(/[?&]version=/);
    await expect(page.getByRole("note", { name: "Version shown" })).toContainText("Version 1 is a kept version and is read-only.");

    // Back in the list the row is closed again; the other version opens the same way, and the banner returns to the workflow.
    await page.goBack();
    await table.getByRole("button", { name: /^Show the 2 kept versions of / }).click();
    await table.getByRole("list", { name: /^Versions of / }).getByRole("link", { name: /^Version 2/ }).click();
    const shown = page.getByRole("note", { name: "Version shown" });
    await expect(shown).toContainText("Version 2");
    await shown.getByRole("button", { name: "Return to current" }).click();
    await expect(shown).toBeHidden();
    await expect(page).not.toHaveURL(/[?&]version=/);
    await expect(page.locator(".record-header h1")).toContainText("Inspect a turbine");
  });

  test("shows a workflow approved by a second person, a revision of it, and what the approved version locks", async ({ page, request }) => {
    const world = await buildWorld(request);
    const admin = await apiHeaders(request, world.email);
    const serverAdmin = await apiHeaders(request, SERVER_ADMIN_LOGIN.email, SERVER_ADMIN_LOGIN.password);
    const colleagueEmail = world.email.replace("e2e-workflows-", "e2e-approver-");
    const colleague = await post<{ user_id: string }>(request, serverAdmin, `/orgs/${world.organizationId}/users`, {
      email: colleagueEmail, display_name: "E2E Workflow Approver", password: PASSWORD, role: "member",
    });
    const project = `/projects/${world.projectId}`;
    await post(request, admin, `${project}/roles`, { user_id: colleague.user_id, role: "stakeholder" });
    await post(request, admin, `${project}/members/${colleague.user_id}/module-roles`, {
      module_key: "workflow_capture", role_key: "workflow_approver",
    });
    const base = `${project}/modules/workflow_capture`;
    const separate = await request.put(`${API}${project}/approval-separation/workflow`, {
      headers: admin, data: { separate_approver: true },
    });
    expect(separate.ok(), "PUT approval-separation").toBeTruthy();

    // The author submits; a second person approves, so the approval is not a self-approval.
    await moveTo(request, world, world.workflowId, "under_review");
    const approver = await apiHeaders(request, colleagueEmail);
    const submitted = await (await request.get(`${API}${base}/workflows/${world.workflowId}`, { headers: approver })).json() as Found;
    await post(request, approver, `${base}/workflows/${world.workflowId}/transition`, {
      to: "approved", row_version: submitted.row_version, comment: "Checked against the flight manual.",
    });

    await loginAs(page, world.email);
    await openTab(page, world, "details");
    await expectCurrentStep(page, "Approved");
    await expect(page.locator(".record-header").getByText("Self-approved")).toBeHidden();
    const save = page.getByRole("button", { name: "Save", exact: true });
    await expect(save).toBeHidden();
    await expect(page.getByRole("note", { name: "Approved workflow" })).toBeVisible();
    await page.getByRole("button", { name: /^Version \d+, all versions$/ }).click();
    const versions = page.getByRole("dialog", { name: "Versions" });
    await expect(versions).toContainText("Submitted for review");
    await expect(versions).toContainText("Approved by E2E Workflow Approver");
    await page.keyboard.press("Escape");

    // A revision is started on purpose; the approved version is then shown read-only beside it.
    await startRevision(request, world, world.workflowId);
    const step = await (await request.get(`${API}${base}/steps/${world.stepId}`, { headers: admin })).json();
    const renamed = await request.put(`${API}${base}/steps/${world.stepId}`, {
      headers: admin, data: { row_version: step.row_version, name: "Fly the new pattern" },
    });
    expect(renamed.ok()).toBeTruthy();
    await page.reload();
    await expect(page.getByText("Draft revision", { exact: true })).toBeVisible();
    await expect(save).toBeVisible();
    await page.getByRole("button", { name: /^Version \d+, all versions$/ }).click();
    await expect(page.getByRole("dialog", { name: "Versions" })).toContainText("Approved by E2E Workflow Approver");
    await page.getByRole("dialog", { name: "Versions" }).getByRole("button", { name: /^Version 2/ }).click();
    await expect(page.getByRole("note", { name: "Version shown" })).toContainText("Version 2 is the approved version in use");
    await expect(save).toBeHidden();
  });

  test("restores a saved version, bringing back a deleted step with its code", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const headers = await apiHeaders(request, world.email);
    await openTab(page, world, "outline");
    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Save version" }).click();
    const save = page.getByRole("dialog", { name: "Save a version?" });
    await save.getByRole("textbox", { name: "Note" }).fill("Both steps");
    await save.getByRole("button", { name: "Save version" }).click();
    const versions = page.getByRole("dialog", { name: "Versions" });
    await page.getByRole("button", { name: /^Version \d+, all versions$/ }).click();
    await versions.getByRole("button", { name: /^Version 1/ }).click();
    const shown = page.getByRole("note", { name: "Version shown" });
    await expect(shown).toContainText("Version 1 is a kept version and is read-only.");
    await expect(shown).toContainText("Both steps");
    await expect(page.getByRole("button", { name: "New step" })).toHaveCount(0);
    await shown.getByRole("button", { name: "Return to current" }).click();
    await expect(shown).toBeHidden();

    const removed = await request.delete(`${API}/projects/${world.projectId}/modules/workflow_capture/steps/${world.stepId}`, { headers });
    expect(removed.ok()).toBeTruthy();
    await page.reload();
    const outline = page.getByRole("table", { name: "Steps" });
    await expect(outline.getByText("Plan the flight")).toBeVisible();
    await expect(outline.getByText("Fly the pattern")).toBeHidden();

    await page.getByRole("button", { name: /^Version \d+, all versions$/ }).click();
    await versions.getByRole("button", { name: /^Version 1/ }).click();
    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Restore version as draft" }).click();
    await page.getByRole("dialog", { name: "Restore version 1?" }).getByRole("button", { name: "Restore" }).click();

    await showOutlineColumns(page, "Code");
    const row = outline.getByRole("row").filter({ hasText: "Fly the pattern" });
    await expect(row.getByText(recordCodeText("STP-002"))).toBeVisible();
    await page.getByRole("button", { name: /^Version \d+, all versions$/ }).click();
    await expect(versions).toContainText("Before a restore");
  });

  test("draws the BPMN view, saves it with the other tabs and lists its steps in the outline", async ({ page, request }) => {
    const world = await buildWorld(request);
    await saveManually(request, world.email);
    await loginAs(page, world.email);
    await openTab(page, world, "bpmn");

    const nodes = page.locator(".react-flow__node");
    await expect(nodes.filter({ hasText: "Fly the pattern" })).toBeVisible();
    const add = async (group: string, type: string) => {
      await page.getByRole("button", { name: "Add step" }).click();
      // A group of one type (Events) is a heading over its single row; a group of several is a parent row that opens.
      const item = page.getByRole("menuitem", { name: type, exact: true });
      const parent = page.getByRole("menuitem", { name: group, exact: true });
      await expect(parent.or(item)).toBeVisible();
      if (await parent.count()) {
        if ((await parent.getAttribute("aria-expanded")) !== "true") await parent.click();
      }
      await item.click();
    };
    await add("Events", "Event");
    // The form starts from the last step that does not end the flow, and says what the order makes of it.
    const form = page.getByRole("dialog", { name: "New step" });
    await expect(form.getByRole("list", { name: /^Comes from/ }).getByRole("combobox", { name: /^Step/ }).locator("option:checked")).toContainText("Fly the pattern");
    await form.getByRole("textbox", { name: /^Name/ }).fill("Land safely");
    await expect(form.getByRole("list", { name: "What will be created" })).toContainText(/From the order\s*On completion – from – \d+ Fly the pattern/);
    await form.getByRole("button", { name: "Save" }).click();
    await expect(form).toBeHidden();
    await expect(nodes.filter({ hasText: "Land safely" })).toBeVisible();
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Unsaved changes/);

    // The keyboard moves a chosen step on the canvas, once its editor is closed and the focus is back on the step.
    const task = nodes.filter({ hasText: "Fly the pattern" });
    await task.click();
    await expect(page.getByRole("dialog", { name: /^Edit step/ })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(task).toBeFocused();
    const before = await task.getAttribute("style");
    await page.keyboard.press("ArrowDown");
    await expect.poll(() => task.getAttribute("style")).not.toBe(before);

    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Changes saved.")).toBeVisible();
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /);

    await page.reload();
    await expect(nodes.filter({ hasText: "Land safely" })).toBeVisible();
    await page.getByRole("tab", { name: "Outline" }).click();
    const outline = page.getByRole("table", { name: "Steps" });
    await expect(outline.getByText("Land safely")).toBeVisible();
    await showOutlineColumns(page, "Type");
    await expect(outline.getByText("End event")).toBeVisible();
  });

  test("peeks at a step's child steps from the BPMN view and the Service blueprint: a preview on hover and focus, a list on a press, a row opens the step", async ({ page, request }) => {
    const world = await buildWorld(request);
    const { headers, api } = await addBlueprintGrid(request, world);
    const path = api.replace(API, "");
    const found = await (await request.get(api, { headers })).json() as { content: { areas: { id: string }[]; stages: { id: string }[] } };
    const lane = await post<{ id: string }>(request, headers, `${path}/lanes`, { name: "Customer actions", kind: "lane", area_id: found.content.areas[1].id });
    const parent = await post<{ id: string }>(request, headers, `${path}/steps`, {
      name: "Inspect the blades", step_type: "user_task", lane_id: lane.id, stage_id: found.content.stages[0].id,
    });
    for (const name of ["Check each blade", "Mark the damage"]) {
      await post(request, headers, `${path}/steps`, { name, step_type: "manual_task", parent_step_id: parent.id });
    }
    await loginAs(page, world.email);

    await openTab(page, world, "bpmn");
    const peek = page.getByRole("button", { name: /^Show 2 child steps of .*Inspect the blades$/ });
    const preview = page.getByRole("tooltip");
    const list = page.getByRole("dialog", { name: /^Child steps of .*Inspect the blades$/ });
    await expect(peek).toBeVisible();
    await peek.hover();
    await expect(preview.getByRole("img", { name: /Check each blade, Mark the damage$/ })).toBeVisible();
    await page.mouse.move(0, 0);
    await expect(preview).toBeHidden();
    // The keyboard previews the flow as hover does, and Enter opens the list, which replaces the preview.
    await peek.focus();
    await expect(preview).toBeVisible();
    await page.keyboard.press("Enter");
    await expect(list).toBeVisible();
    await expect(preview).toBeHidden();
    await expect(list.getByRole("img", { name: /Check each blade, Mark the damage$/ })).toBeVisible();
    await expect(list.getByRole("menuitem")).toHaveText([/Open sub-process/, /Check each blade/, /Mark the damage/]);
    // Escape closes the list and returns the focus to the trigger without bringing the preview back.
    await page.keyboard.press("Escape");
    await expect(list).toBeHidden();
    await expect(peek).toBeFocused();
    await expect(preview).toBeHidden();

    await peek.click();
    await list.getByRole("menuitem", { name: /Mark the damage/ }).click();
    await expect(page.getByRole("dialog", { name: /^Edit step: Mark the damage/ })).toBeVisible();
    await expect(page.getByRole("group", { name: "BPMN view" })).toBeVisible();
    await page.keyboard.press("Escape");

    // Zoomed out far enough the marker is not offered; zoomed back in it is, and it still opens the list.
    const zoomOut = page.getByRole("button", { name: "Zoom Out" });
    for (let clicks = 0; clicks < 20 && await peek.count() > 0; clicks += 1) {
      await zoomOut.click();
      await page.waitForTimeout(250);
    }
    await expect(peek).toHaveCount(0);
    const zoomIn = page.getByRole("button", { name: "Zoom In" });
    for (let clicks = 0; clicks < 20 && await peek.count() === 0; clicks += 1) {
      await zoomIn.click();
      await page.waitForTimeout(250);
    }
    await expect(peek).toBeVisible();
    await peek.click();
    await expect(list).toBeVisible();
    await page.keyboard.press("Escape");

    // Open sub-process drills into the parent as the toolbar does.
    await peek.click();
    await list.getByRole("menuitem", { name: "Open sub-process" }).click();
    await expect(page.getByRole("group", { name: /^BPMN view of .*Inspect the blades$/ })).toBeVisible();

    await openTab(page, world, "blueprint");
    const grid = page.getByRole("group", { name: "Service blueprint" });
    await grid.getByRole("button", { name: /^Show 2 child steps of / }).click();
    await expect(list).toBeVisible();
    await expect(list.getByRole("menuitem", { name: "Open sub-process" })).toHaveCount(0);
    await list.getByRole("menuitem", { name: /Check each blade/ }).click();
    await expect(page.getByRole("dialog", { name: /^Edit step: Check each blade/ })).toBeVisible();
  });

  test("draws an event as a start, an intermediate or an end event from its place and connections, and a flow role ends the flow in the middle of the outline", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture/workflows/${world.workflowId}`;
    const signal = await post<{ id: string }>(request, headers, `${base}/steps`, { name: "Signal received", step_type: "event" });
    await loginAs(page, world.email);
    await openTab(page, world, "outline");
    const outline = page.getByRole("table", { name: "Steps" });
    await showOutlineColumns(page, "Type");
    const kind = (name: string) => outline.getByRole("row").filter({ hasText: name }).locator('td[data-label="Type"]');

    // The last event ends the flow; moved to the front, the same step starts it.
    await expect(kind("Signal received")).toHaveText("End event");
    const moved = await request.put(`${API}/projects/${world.projectId}/modules/workflow_capture/steps/${signal.id}/move`, {
      headers, data: { parent_step_id: null, position: 0 },
    });
    expect(moved.ok()).toBeTruthy();
    await page.reload();
    await showOutlineColumns(page, "Type");
    await expect(kind("Signal received")).toHaveText("Start event");

    // A flow role ends the flow where the event stands, and a connection from it makes it an intermediate event again.
    const open = async () => {
      await outline.getByRole("row").filter({ hasText: "Signal received" }).getByRole("button", { name: /^Actions for / }).click();
      await page.getByRole("menuitem", { name: "Edit step" }).click();
      return page.getByRole("dialog", { name: /^Step/ });
    };
    const editor = await open();
    await expect(editor.getByRole("combobox", { name: "Flow role" })).toHaveValue("automatic");
    await editor.getByRole("combobox", { name: "Flow role" }).selectOption("end");
    await page.keyboard.press("Escape");
    await expect(kind("Signal received")).toHaveText("End event");
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });

    const connecting = await open();
    await connecting.getByRole("button", { name: "Add a step this one goes to" }).click();
    const target = connecting.getByRole("list", { name: /^Goes to/ }).getByRole("combobox", { name: /^Step/ });
    const option = target.locator("option", { hasText: "Plan the flight" });
    await target.selectOption((await option.getAttribute("value")) as string);
    await page.keyboard.press("Escape");
    await expect(kind("Signal received")).toHaveText("Intermediate event");
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });
    await page.reload();
    await showOutlineColumns(page, "Type");
    await expect(kind("Signal received")).toHaveText("Intermediate event");

  });

  test("offers one Event in the BPMN view, drawn as a start, intermediate or end event", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await openTab(page, world, "bpmn");
    await page.getByRole("button", { name: "Add step" }).click();
    await expect(page.getByRole("menuitem", { name: "Event", exact: true })).toBeVisible();
    await expect(page.getByRole("menuitem", { name: "Events", exact: true })).toHaveCount(0);
    await expect(page.getByRole("menuitem", { name: /^(Start|End|Intermediate) event$/ })).toHaveCount(0);
  });

  test("adds a step in the BPMN view from a chosen step with its connections, marks a step nothing connects and lists it in the flow check", async ({ page, request }) => {
    const world = await buildWorld(request);
    await saveManually(request, world.email);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture/workflows/${world.workflowId}`;
    await post(request, headers, `${base}/steps`, { name: "Report sent", step_type: "event", flow_role: "end" });
    await loginAs(page, world.email);
    await openTab(page, world, "bpmn");

    const nodes = page.locator(".react-flow__node");
    await expect(nodes.filter({ hasText: "Report sent" })).toBeVisible();
    const addTask = async () => {
      await page.getByRole("button", { name: "Add step" }).click();
      await page.getByRole("menuitem", { name: "Task", exact: true }).click();
    };

    // With the first step selected the new step comes from it and sits directly after it, ahead of the step that followed.
    await nodes.filter({ hasText: "Plan the flight" }).click();
    await page.keyboard.press("Escape");
    await addTask();
    const form = page.getByRole("dialog", { name: "New step" });
    const comesFrom = form.getByRole("list", { name: /^Comes from/ });
    await expect(comesFrom.getByRole("combobox", { name: /^Step/ }).locator("option:checked")).toContainText("Plan the flight");
    await form.getByRole("textbox", { name: /^Name/ }).fill("Check the weather");
    const plan = form.getByRole("list", { name: "What will be created" });
    await expect(plan).toContainText(/From the order\s*On completion – from – 1 Plan the flight/);
    await expect(plan).toContainText(/On completion – to – 3 Fly the pattern/);
    await form.getByRole("button", { name: "Save" }).click();
    await expect(nodes.filter({ hasText: "Check the weather" })).toBeVisible();

    // A step with no way in is said to be unconnected before it is added, drawn flagged and opened on its connections.
    await addTask();
    await comesFrom.getByRole("button", { name: /^Remove the connection from / }).click();
    await form.getByRole("textbox", { name: /^Name/ }).fill("Loose task");
    await expect(form).toContainText("The step is not connected: nothing leads to it and it leads to nothing.");
    await form.getByRole("button", { name: "Save" }).click();
    const loose = nodes.filter({ hasText: "Loose task" });
    await expect(loose.locator(".graph-node-flag")).toHaveText("Not connected");
    await expect(nodes.locator(".graph-node-flag")).toHaveCount(1);

    // The flow check lists the stored step as unreachable; connecting it clears the marker.
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /);
    await page.getByRole("button", { name: /^Flow check/ }).click();
    const problems = page.getByRole("group", { name: "Problems found" });
    await problems.getByRole("button", { name: "Check workflow" }).click();
    await expect(problems).toContainText("Loose task");
    await page.keyboard.press("Escape");
    await loose.click();
    const editor = page.getByRole("dialog", { name: /^Edit step/ });
    await editor.getByRole("button", { name: "Add a step this one comes from" }).click();
    const incoming = editor.getByRole("list", { name: /^Comes from/ }).getByRole("combobox", { name: /^Step/ });
    const option = incoming.locator("option", { hasText: "Check the weather" });
    await incoming.selectOption((await option.getAttribute("value")) as string);
    // The edit is staged until the dialog's Save stores it, so the marker stays until then.
    await expect(nodes.locator(".graph-node-flag")).toHaveCount(1);
    await editor.getByRole("button", { name: "Save" }).click();
    await expect(editor).toBeHidden();
    await expect(nodes.locator(".graph-node-flag")).toHaveCount(0);
  });

  test("asks about a linked step removed from the BPMN view, and offers a reload over a newer save", async ({ page, request }) => {
    const world = await buildWorld(request);
    await saveManually(request, world.email);
    await loginAs(page, world.email);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    const step = await post<{ id: string }>(
      request, headers, `${base}/workflows/${world.workflowId}/steps`, { name: "Check the stock", step_type: "task" },
    );
    await post(
      request, headers, `/projects/${world.projectId}/artefacts/workflow_step/${step.id}/comments`, { body: "Count twice." },
    );

    await openTab(page, world, "bpmn");
    await page.locator(".react-flow__node").filter({ hasText: "Check the stock" }).click();
    await page.getByRole("button", { name: "Actions for step Check the stock" }).click();
    await page.getByRole("menuitem", { name: "Delete step" }).click();
    await page.getByRole("dialog", { name: "Delete this step?" }).getByRole("button", { name: "Delete step" }).click();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    const ask = page.getByRole("dialog", { name: "Steps with links or comments" });
    await expect(ask.getByRole("combobox", { name: "Those steps" })).toHaveValue("keep");
    await ask.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Changes saved.")).toBeVisible();
    await expect(page.locator(".react-flow__node").filter({ hasText: "Check the stock" })).toBeVisible();

    // The step is renamed elsewhere, which changes the workflow the page holds.
    const current = await (await request.get(`${API}${base}/steps/${step.id}`, { headers })).json();
    const renamed = await request.put(`${API}${base}/steps/${step.id}`, {
      headers, data: { row_version: current.row_version, name: "Count the stock" },
    });
    expect(renamed.ok(), `PUT step: ${renamed.status()}`).toBeTruthy();
    await page.locator(".react-flow__node").filter({ hasText: "Check the stock" }).click();
    await page.getByRole("textbox", { name: "Name" }).fill("Count again");
    await page.getByRole("textbox", { name: "Name" }).press("Tab");
    await page.getByRole("dialog", { name: /^Edit step/ }).getByRole("button", { name: "Save", exact: true }).click();
    await page.getByRole("toolbar", { name: "Workflow content tools" }).getByRole("button", { name: "Save", exact: true }).click();
    await page.getByRole("button", { name: "Reload workflow" }).click();
    await expect(page.locator(".react-flow__node").filter({ hasText: "Count the stock" })).toBeVisible();
    await expect(page.getByText("Unsaved changes", { exact: true })).toBeHidden();
  });

  test("imports a BPMN file from the list and downloads the BPMN view as BPMN, SVG and PNG", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture`);
    await page.getByRole("button", { name: "List actions" }).click();
    await page.getByRole("dialog", { name: "List actions" }).getByRole("menuitem", { name: "Import BPMN file" }).click();
    const dialog = page.getByRole("dialog", { name: "Import BPMN file" });
    await dialog.getByLabel(/^File/).setInputFiles({
      name: "Ordering.bpmn", mimeType: "application/xml", buffer: Buffer.from(BPMN_FILE),
    });
    await expect(dialog.getByRole("textbox", { name: "Workflow title" })).toHaveValue("Shop");
    await dialog.getByRole("button", { name: "Import" }).click();
    await expect(page.locator(".record-header h1")).toContainText("Shop");

    await page.getByRole("tab", { name: "Outline" }).click();
    const outline = page.getByRole("table", { name: "Steps" });
    await expect(outline.getByText("Send the order")).toBeVisible();
    await showOutlineColumns(page, "Pool", "Lane");
    await expect(outline.getByRole("row").filter({ hasText: "Send the order" })).toContainText("Buyer");

    await page.getByRole("tab", { name: "BPMN" }).click();
    // Two pools, one lane and two steps, laid out although the file gave no places.
    await expect(page.locator(".react-flow__node").filter({ hasText: "Send the order" })).toBeVisible();
    await expect(page.locator(".react-flow__edge")).not.toHaveCount(0);

    const bpmn = await exportFile(page, "BPMN file");
    expect(bpmn.name).toMatch(/Shop\.bpmn$/);
    expect(bpmn.content.toString()).toContain("BPMNShape");
    const svg = await exportFile(page, "SVG picture");
    expect(svg.content.toString()).toContain("Send the");
    const png = await exportFile(page, "PNG picture");
    expect(png.name).toMatch(/Shop\.png$/);
    expect(png.content.subarray(1, 4).toString()).toBe("PNG");
  });

  test("draws an error boundary event small on the edge of its activity and follows the Boundary event symbol and position settings on the screen and in the picture", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture/workflows/${world.workflowId}`;
    const review = await post<{ id: string }>(request, headers, `${base}/steps`, { name: "Review the pictures after landing", step_type: "user_task" });
    await post(request, headers, `${base}/flows`, {
      source_step_id: review.id, target_step_id: world.stepId, flow_kind: "failure", label: "Pictures unusable",
    });
    await loginAs(page, world.email);
    await openTab(page, world, "bpmn");
    const host = page.locator(".react-flow__node").filter({ hasText: "Review the pictures" });
    const event = page.locator(".react-flow__node[data-id^='boundary:']");
    await expect(host).toBeVisible();
    await expect(event).toHaveAccessibleName(/^Error boundary event: Pictures unusable/);

    // The event is small beside its activity and centred on its edge (the shared drawing cases keep the step's text clear of it).
    const geometry = async () => {
      const [h, e] = [(await host.boundingBox())!, (await event.boundingBox())!];
      return { h, e };
    };
    const { h, e } = await geometry();
    expect(e.width).toBeLessThanOrEqual(h.height / 3 + 1);
    expect(Math.abs(e.y + e.height / 2 - (h.y + h.height))).toBeLessThan(3);

    // Changing the settings redraws the event wholly outside the box with a lightning bolt, in the picture as well.
    const downloaded = async () => (await exportFile(page, "SVG picture")).content.toString();
    const before = await downloaded();
    await openTab(page, world, "details");
    await page.locator(".record-header").getByRole("button", { name: /^Edit/ }).click();
    const form = page.getByRole("dialog", { name: named("Edit", "WFL-001") });
    await openAdvancedOptions(form);
    await form.getByRole("combobox", { name: "Boundary event symbol" }).selectOption("bolt");
    await form.getByRole("combobox", { name: "Boundary event position" }).selectOption("outside");
    await form.getByRole("button", { name: "Save" }).click();
    await expect(form).toBeHidden();
    await openTab(page, world, "bpmn");
    await expect(host).toBeVisible();
    await expect.poll(async () => {
      const { h: box, e: mark } = await geometry();
      return mark.y >= box.y + box.height - 1;
    }).toBe(true);
    const after = await downloaded();
    expect(after).not.toBe(before);
  });

  test("draws the connections as a Flow column: first and on at a fresh visit, a thin Step column, lines join across rows, a loop and a failure read apart, it follows the outline order", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture/workflows/${world.workflowId}`;
    const listed = await request.get(`${API}/projects/${world.projectId}/modules/workflow_capture/steps?workflow_id=${world.workflowId}`, { headers });
    const steps = await listed.json() as { id: string; name: string }[];
    const plan = steps.find((s) => s.name === "Plan the flight")!;
    const fly = steps.find((s) => s.name === "Fly the pattern")!;
    const review = await post<{ id: string }>(request, headers, `${base}/steps`, { name: "Review the pictures", step_type: "user_task" });
    const close = await post<{ id: string }>(request, headers, `${base}/steps`, { name: "Close the inspection", step_type: "event", flow_role: "end" });
    await post(request, headers, `${base}/flows`, { source_step_id: review.id, target_step_id: plan.id, flow_kind: "failure", label: "Pictures unusable" });
    await post(request, headers, `${base}/flows`, { source_step_id: fly.id, target_step_id: close.id, flow_kind: "sequence", label: "Skip review" });

    await loginAs(page, world.email);
    await openTab(page, world, "outline");
    const outline = page.getByRole("table", { name: "Steps" });
    // On at a fresh visit, as the first data column before the thin Step column, and kept hidden once a person hides it.
    await expect(outline.getByRole("columnheader", { name: /^Flow/ })).toBeVisible();
    await expect(outline.getByRole("columnheader").nth(1)).toHaveText(/^Flow/);
    await expect(outline.getByRole("columnheader").nth(2)).toHaveText("Step");
    await expect(page.locator(".flow-dot")).toHaveCount(4);
    const step = (await outline.getByRole("columnheader", { name: "Step" }).boundingBox())!;
    const name = (await outline.getByRole("columnheader", { name: /^Name/ }).boundingBox())!;
    expect(step.width).toBeLessThanOrEqual(80);
    expect(name.width).toBeGreaterThan(step.width * 2);
    const stored = page.waitForResponse((r) => r.url().includes("/auth/me/preferences") && r.request().method() === "PATCH");
    await page.getByRole("button", { name: "Choose columns" }).click();
    await page.getByRole("checkbox", { name: "Flow", exact: true }).uncheck();
    await page.keyboard.press("Escape");
    await stored;
    await expect(outline.getByRole("columnheader", { name: /^Flow/ })).toHaveCount(0);
    await expect(page.locator(".flow-cell")).toHaveCount(0);
    await page.reload();
    await expect(outline.getByRole("columnheader", { name: "Step" })).toBeVisible();
    await expect(outline.getByRole("columnheader", { name: /^Flow/ })).toHaveCount(0);
    const restored = page.waitForResponse((r) => r.url().includes("/auth/me/preferences") && r.request().method() === "PATCH");
    await showOutlineColumns(page, "Flow");
    await restored;
    await expect(outline.getByRole("columnheader", { name: /^Flow/ })).toBeVisible();
    await expect(page.locator(".flow-dot")).toHaveCount(4);
    await page.reload();
    await expect(page.locator(".flow-dot")).toHaveCount(4);

    // A step's piece of a line meets the next row's, and the dot is level with the step's name, in light and dark.
    for (const theme of ["light", "dark"]) {
      await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
      const rows = outline.locator("tbody tr");
      const down = await rows.nth(0).locator(".flow-line--down").boundingBox();
      const up = await rows.nth(1).locator(".flow-line--up").boundingBox();
      expect(Math.abs(down!.y + down!.height - up!.y)).toBeLessThanOrEqual(1.5);
      const dot = (await rows.nth(0).locator(".flow-dot").boundingBox())!;
      const name = (await rows.nth(0).locator(".tree-row__body").boundingBox())!;
      expect(Math.abs(dot.y + dot.height / 2 - (name.y + 12))).toBeLessThanOrEqual(8);
    }
    // The failure back to the first step is dashed and arrives with an arrowhead; the skip is a solid branch.
    expect(await page.locator('.flow-vertical.flow-piece--failure').first().evaluate((el) => getComputedStyle(el).borderLeftStyle)).toBe("dashed");
    expect(await page.locator('.flow-vertical.flow-piece--sequence').first().evaluate((el) => getComputedStyle(el).borderLeftStyle)).toBe("solid");
    await expect(outline.locator("tbody tr").first().locator(".flow-arrow--left")).toHaveCount(1);

    // Pointing at a step shades the rows its connections join.
    await outline.getByRole("button", { name: "Review the pictures", exact: true }).hover();
    await expect(page.locator(".flow-scope")).toHaveAttribute("data-flow-active", "true");
    await expect(page.locator("tr.flow-row--linked")).toHaveCount(2);
    // A line opens the editor of the step it leaves, which lists the connection.
    await page.mouse.move(0, 0);
    await page.locator(".flow-vertical[data-flow-edge]").first().click({ force: true });
    await expect(page.getByRole("dialog", { name: /^Step/ }).getByRole("group", { name: /^Goes to/ })).toBeVisible();
    await page.keyboard.press("Escape");

    // Sorted by another column the graph is unavailable; sorted by Step again it is back.
    await outline.getByRole("columnheader", { name: /^Name/ }).getByRole("button").click();
    await expect(page.locator(".flow-dot")).toHaveCount(0);
    await expect(outline.getByRole("columnheader", { name: /^Flow/ })).toBeVisible();
    await outline.getByRole("columnheader", { name: /^Step/ }).getByRole("button").click();
    await expect(page.locator(".flow-dot")).toHaveCount(4);
    // Its choice never reaches the outline's sort keys or export.
    expect(await page.locator("th", { hasText: /^Flow/ }).locator("button.th-sort").count()).toBe(0);
  });

  test("draws an expanded step's connection to its next step through its child steps, and folding it brings the direct line back", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture/workflows/${world.workflowId}`;
    const parent = await post<{ id: string }>(request, headers, `${base}/steps`, { name: "Survey the site", step_type: "task" });
    for (const name of ["Walk the fence", "Photograph the gate"]) {
      await post(request, headers, `${base}/steps`, { name, step_type: "task", parent_step_id: parent.id });
    }
    const next = await post<{ id: string }>(request, headers, `${base}/steps`, { name: "File the report", step_type: "task" });
    const connection = await post<{ id: string }>(request, headers, `${base}/flows`, {
      source_step_id: parent.id, target_step_id: next.id, flow_kind: "sequence", label: "Surveyed",
    });
    await loginAs(page, world.email);
    await openTab(page, world, "outline");
    const outline = page.getByRole("table", { name: "Steps" });
    const row = (name: string) => outline.getByRole("row").filter({ hasText: name });

    // Expanded: the parent's own line is not drawn; thin lines enter the first child step and leave the last for the next step.
    await expect(outline.locator(`[data-flow-edge="${connection.id}"]`)).toHaveCount(0);
    await expect(row("Walk the fence").locator(".flow-piece--through")).not.toHaveCount(0);
    await expect(row("Photograph the gate").locator(`.flow-line--down[data-flow-edge="${connection.id}@${await childId(request, headers, world, "Photograph the gate")}"]`)).toHaveCount(1);
    expect(await row("Photograph the gate").locator(".flow-line--down").evaluate((el) => getComputedStyle(el).borderLeftWidth)).toBe("1px");
    // The line is the parent's connection, so it opens the parent's editor.
    await row("Photograph the gate").locator(".flow-line--down").click({ force: true });
    await expect(page.getByRole("dialog", { name: /^Step/ }).getByRole("group", { name: /^Goes to/ })).toBeVisible();
    await page.keyboard.press("Escape");

    // Folded: the direct line is back, drawn at full width, and nothing runs through.
    await outline.getByRole("button", { name: "Hide the 2 child steps of Survey the site" }).click();
    await expect(outline.locator(".flow-piece--through")).toHaveCount(0);
    await expect(outline.locator(`.flow-line--down[data-flow-edge="${connection.id}"]`)).toHaveCount(1);
    await outline.getByRole("button", { name: "Show the 2 child steps of Survey the site" }).click();
    await expect(outline.locator(`[data-flow-edge="${connection.id}"]`)).toHaveCount(0);
  });

  test("draws the steps and the pools and lanes as trees: the line runs from the chevron to the last child, pools fold", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture/workflows/${world.workflowId}`;
    const pool = await post<{ id: string }>(request, headers, `${base}/lanes`, { name: "Crew", kind: "pool" });
    await post(request, headers, `${base}/lanes`, { name: "Pilot", kind: "lane", pool_id: pool.id });
    await post(request, headers, `${base}/lanes`, { name: "Analyst", kind: "lane", pool_id: pool.id });
    const parent = await post<{ id: string }>(request, headers, `${base}/steps`, { name: "Survey the site", step_type: "task" });
    for (const name of ["Walk the fence", "Photograph the gate"]) {
      await post(request, headers, `${base}/steps`, { name, step_type: "task", parent_step_id: parent.id });
    }
    await loginAs(page, world.email);
    await openTab(page, world, "outline");

    const centre = (box: { x: number; width: number }) => box.x + box.width / 2;
    const outline = page.getByRole("table", { name: "Steps" });
    const chevron = outline.getByRole("button", { name: "Hide the 2 child steps of Survey the site" });
    const stem = outline.locator(".tree-row__stem");
    const chevronBox = (await chevron.boundingBox())!;
    const stemBox = (await stem.boundingBox())!;
    // The line starts under the chevron, in line with its centre, and runs down through the rows of both children.
    expect(Math.abs(centre(stemBox) - centre(chevronBox))).toBeLessThan(2);
    expect(stemBox.y).toBeGreaterThan(chevronBox.y + chevronBox.height / 2);
    expect(stemBox.y).toBeLessThanOrEqual(chevronBox.y + chevronBox.height + 1);
    const last = (await outline.getByRole("row").filter({ hasText: "Photograph the gate" }).locator(".tree-row__line").boundingBox())!;
    const lastRow = (await outline.getByRole("row").filter({ hasText: "Photograph the gate" }).boundingBox())!;
    expect(Math.abs(centre(last) - centre(chevronBox))).toBeLessThan(2);
    expect(last.y + last.height).toBeLessThan(lastRow.y + lastRow.height - 4);
    await expect(outline.locator(".tree-row__line--end")).toHaveCount(1);

    // The same row draws the pools: a lane sits under its pool on the pool's line and the pool folds.
    await page.getByRole("tab", { name: "Configuration" }).click();
    const structure = page.getByRole("region", { name: /^Pools and lanes/ });
    const items = structure.getByRole("table", { name: "Pools and lanes" }).locator("tbody");
    await expect(items).toHaveCount(3);
    const poolToggle = structure.getByRole("button", { name: "Hide the 2 lanes of pool Crew" });
    const poolBox = (await poolToggle.boundingBox())!;
    const laneLine = (await items.nth(1).locator(".tree-row__line").boundingBox())!;
    expect(Math.abs(centre(laneLine) - centre(poolBox))).toBeLessThan(2);
    expect(await poolToggle.evaluate((el) => getComputedStyle(el).borderTopStyle)).toBe("none");
    await poolToggle.click();
    await expect(items).toHaveCount(1);
    await structure.getByRole("button", { name: "Show the 2 lanes of pool Crew" }).focus();
    await page.keyboard.press("Enter");
    await expect(items).toHaveCount(3);
  });

  test("moves shapes with a drag, keeps a shape and its connection together past a pool's edge and never pans from a shape", async ({ page, request }) => {
    const world = await buildWorld(request);
    await saveManually(request, world.email);
    await loginAs(page, world.email);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture/workflows/${world.workflowId}`;
    const pool = await post<{ id: string }>(request, headers, `${base}/lanes`, { name: "Team", kind: "pool" });
    const pilot = await post<{ id: string }>(request, headers, `${base}/lanes`, { name: "Pilot", kind: "lane", pool_id: pool.id });
    const analyst = await post<{ id: string }>(request, headers, `${base}/lanes`, { name: "Analyst", kind: "lane", pool_id: pool.id });
    const inLane = async (id: string, lane: string) => {
      const url = `${API}/projects/${world.projectId}/modules/workflow_capture/steps/${id}`;
      const current = await (await request.get(url, { headers })).json() as { row_version: number };
      expect((await request.put(url, { headers, data: { lane_id: lane, row_version: current.row_version } })).ok()).toBeTruthy();
    };
    await inLane(world.stepId, pilot.id);
    const review = await post<{ id: string }>(request, headers, `${base}/steps`, { name: "Review the pictures", step_type: "user_task", lane_id: analyst.id });
    await post(request, headers, `${base}/steps`, { name: "Report sent", step_type: "event", flow_role: "end" });
    await post(request, headers, `${base}/flows`, {
      source_step_id: review.id, target_step_id: world.stepId, flow_kind: "failure", label: "Pictures unusable",
    });
    await page.setViewportSize({ width: 1600, height: 1100 });
    await openTab(page, world, "bpmn");
    const nodes = page.locator(".react-flow__node");
    const viewport = page.locator(".react-flow__viewport");
    const end = nodes.filter({ hasText: "Report sent" });
    await expect(end).toBeVisible();

    const press = async (locator: Locator, dx: number, dy: number) => {
      const box = (await locator.boundingBox())!;
      const x = box.x + box.width / 2;
      const y = box.y + box.height / 2;
      await page.mouse.move(x, y);
      await page.mouse.down();
      await page.mouse.move(x + dx, y + dy, { steps: 12 });
      await page.mouse.up();
    };

    // A press on a boundary event or an automatic start or end event moves it and does not pan the canvas.
    const view = await viewport.getAttribute("style");
    const automatic = page.locator(".react-flow__node[data-id^='auto-']").first();
    const automaticBefore = (await automatic.boundingBox())!;
    await press(automatic, 40, 30);
    await press(page.locator(".react-flow__node[data-id^='boundary:']"), -30, 40);
    expect(await viewport.getAttribute("style")).toBe(view);
    await expect.poll(async () => Math.abs((await page.locator(".react-flow__node[data-id^='auto-']").first().boundingBox())!.x - automaticBefore.x)).toBeGreaterThan(5);

    // A boundary event dropped near another edge of its activity snaps to that edge.
    const host = nodes.filter({ hasText: "Review the" });
    const event = page.locator(".react-flow__node[data-id^='boundary:']");
    const hostBox = (await host.boundingBox())!;
    const eventBox = (await event.boundingBox())!;
    await press(event, hostBox.x + hostBox.width / 2 - (eventBox.x + eventBox.width / 2), hostBox.y - 4 - (eventBox.y + eventBox.height / 2));
    await expect.poll(async () => {
      const [h, e] = [(await host.boundingBox())!, (await event.boundingBox())!];
      return Math.abs(e.y + e.height / 2 - h.y);
    }).toBeLessThan(3);

    // A shape dragged past the right edge of its pool is kept there: the pool grows and the connection still ends at the shape.
    await press(end, 420, 0);
    const pools = nodes.filter({ hasText: "Team" });
    const shape = (await end.boundingBox())!;
    const frame = (await pools.first().boundingBox())!;
    expect(shape.x + shape.width).toBeLessThanOrEqual(frame.x + frame.width + 1);
    const reached = await page.locator(".react-flow__edge").evaluateAll((edges, target) => edges.some((edge) => {
      const path = edge.querySelector("path");
      if (!path) return false;
      const m = (path as SVGPathElement).getScreenCTM()!;
      const last = (path as SVGPathElement).getPointAtLength((path as SVGPathElement).getTotalLength());
      const x = last.x * m.a + last.y * m.c + m.e;
      const y = last.x * m.b + last.y * m.d + m.f;
      return x >= target.x - 4 && x <= target.x + target.width + 4 && y >= target.y - 4 && y <= target.y + target.height + 4;
    }), shape);
    expect(reached, "a connection ends at the moved shape").toBe(true);

    // The place is kept after a save and a reload, and a shape dragged into the other lane joins that lane.
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Changes saved.")).toBeVisible();
    await page.reload();
    await expect(end).toBeVisible();
    // The events keep their places: the boundary event is on the top edge of its activity.
    const [hostKept, eventKept] = [(await host.boundingBox())!, (await event.boundingBox())!];
    expect(Math.abs(eventKept.y + eventKept.height / 2 - hostKept.y)).toBeLessThan(3);
    const places = (await (await request.get(`${API}${base}`, { headers })).json() as { content: { drawing_places: Record<string, { side?: string }> } }).content.drawing_places;
    expect(Object.keys(places).some((key) => key.startsWith("auto-"))).toBe(true);
    expect(Object.entries(places).some(([key, place]) => key.startsWith("boundary:") && place.side === "top")).toBe(true);
    // The canvas fits itself again after a reload, so the place is compared as a share of the pool's width.
    const kept = (await end.boundingBox())!;
    const keptFrame = (await pools.first().boundingBox())!;
    expect(Math.abs((kept.x - keptFrame.x) / keptFrame.width - (shape.x - frame.x) / frame.width)).toBeLessThan(0.01);
    const reviewShape = nodes.filter({ hasText: "Review the" });
    // The canvas scale follows the window, so the drop is aimed at the middle of the lane and not a fixed distance away.
    const lane = (await page.locator(`.react-flow__node[data-id="${pilot.id}"]`).boundingBox())!;
    const from = (await reviewShape.boundingBox())!;
    await press(reviewShape, 0, lane.y + lane.height / 2 - (from.y + from.height / 2));
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Changes saved.")).toBeVisible();
    const stored = await (await request.get(`${API}${base}`, { headers })).json() as { content: { steps: { name: string; lane_name: string | null }[] } };
    expect(stored.content.steps.find((step) => step.name === "Review the pictures")?.lane_name).toBe("Pilot");
  });

  test("lays the Configuration tab out compactly: settings in a row, a failure mode editor, bounded lists, rows named by typing", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const made = await post<{ id: string }>(request, headers, `/projects/${world.projectId}/modules/workflow_capture/workflows`, {
      title: "Repair a blade", default_failure_description: "Stop and **tell the site lead**.",
    });
    await loginAs(page, world.email);
    await openTab(page, world, "configuration", made.id);

    // The card is named for the tab and the short settings share a row.
    await expect(page.getByRole("heading", { level: 2, name: "Configuration" })).toBeVisible();
    await expect(page.getByRole("heading", { level: 2, name: "Details" })).toHaveCount(0);
    const top = async (name: string) => (await page.getByText(name, { exact: true }).first().boundingBox())?.y ?? -1;
    expect(Math.abs((await top("Lane labels")) - (await top("Line names")))).toBeLessThan(2);
    await expect(page.getByRole("textbox", { name: "Default failure mode" })).toContainText("tell the site lead");
    await expect(page.getByRole("button", { name: /Help: Visible views/ })).toHaveCount(1);

    // Each group has one Add control; an added row's name is selected, so typing names it.
    const structure = page.getByRole("region", { name: /^Pools and lanes/ });
    await structure.getByRole("button", { name: "Add", exact: true }).click();
    await page.getByRole("menuitem", { name: "Pool" }).click();
    const pool = structure.getByRole("textbox", { name: "Pool name" });
    await expect(pool).toBeFocused();
    await page.keyboard.type("Hangar");
    await page.keyboard.press("Tab");
    await expect(pool).toHaveValue("Hangar");

    const stages = page.getByRole("region", { name: /^Stages/ });
    await stages.getByRole("button", { name: "New stage" }).click();
    await expect(stages.getByRole("textbox", { name: "Stage name" })).toBeFocused();
    await page.keyboard.type("Arrive");
    await page.keyboard.press("Tab");

    const areas = page.getByRole("region", { name: /^Areas/ });
    await expect(areas.getByText(/Physical evidence, Customer actions, Frontstage actions/)).toBeVisible();
    await areas.getByRole("button", { name: "Add the standard areas" }).click();
    await expect(areas.getByRole("textbox", { name: "Area name" })).toHaveCount(5);
    await expect(areas.getByRole("button", { name: "Add the standard areas" })).toHaveCount(0);

    // Each table stops at a bounded width on a wide page.
    for (const [name, widest] of [["Pools and lanes", 62], ["Areas", 44], ["Stages", 32]] as const) {
      const width = (await page.getByRole("table", { name, exact: true }).boundingBox())!.width;
      expect(width, name).toBeLessThanOrEqual(widest * 16 + 1);
    }
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });
  });

  test("stores each setting on the Configuration tab as it is changed, the failure mode on Save, and reports a save another person made first", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const api = `${API}/projects/${world.projectId}/modules/workflow_capture/workflows/${world.workflowId}`;
    const stored = async () => (await (await request.get(api, { headers })).json()) as Record<string, string | number>;
    await loginAs(page, world.email);
    await openTab(page, world, "configuration");
    await expect(page.getByRole("heading", { name: "Workflow settings" })).toBeVisible();

    // There is no Edit workflow step on the tab: each choice is stored as it is made, with a confirmation.
    await expect(page.getByRole("button", { name: "Edit workflow" })).toHaveCount(0);
    const choices: [string, string, string][] = [
      ["Lane labels", "actor", "lane_label"], ["Line names", "hidden", "line_names"],
      ["Connection routing", "separate", "connection_routing"], ["Boundary event symbol", "bolt", "boundary_symbol"],
      ["Boundary event position", "outside", "boundary_position"],
    ];
    for (const [name, value, key] of choices) {
      const list = page.getByRole("combobox", { name });
      await list.selectOption(value);
      await expect(page.getByText("Setting saved.").last()).toBeVisible();
      await expect(list).toBeEnabled();
      expect((await stored())[key]).toBe(value);
    }
    await page.reload();
    for (const [name, value] of choices) await expect(page.getByRole("combobox", { name })).toHaveValue(value);

    // The failure mode is typed freely: its one Save is unavailable until the text changes, and nothing is stored before it.
    const text = page.getByRole("textbox", { name: "Default failure mode" });
    const save = page.getByRole("button", { name: "Save failure handling", exact: true });
    await expect(save).toBeDisabled();
    await text.fill("Stop and tell the supervisor.");
    await expect(save).toBeEnabled();
    expect((await stored()).default_failure_description).toBe("Stop the inspection and tell the site lead.");
    await save.click();
    await expect(page.getByText("Default failure mode saved.")).toBeVisible();
    await expect(save).toBeDisabled();
    expect((await stored()).default_failure_description).toBe("Stop and tell the supervisor.");

    // Another person saves first: this change is refused, nothing is overwritten, and Reload loads theirs.
    const current = await stored();
    const other = await request.put(api, { headers, data: { row_version: current.row_version, line_names: "right" } });
    expect(other.ok()).toBeTruthy();
    await page.getByRole("combobox", { name: "Lane labels" }).selectOption("name_and_actor");
    const alert = page.getByRole("alert").filter({ hasText: "Another person changed this workflow first" });
    await expect(alert).toBeVisible();
    expect((await stored()).lane_label).toBe("actor");
    await alert.getByRole("button", { name: "Reload" }).click();
    await expect(alert).toBeHidden();
    await expect(page.getByRole("combobox", { name: "Line names" })).toHaveValue("right");
    await expect(page.getByRole("combobox", { name: "Lane labels" })).toHaveValue("actor");
  });

  test("keeps the last lane's line on its branch, the columns and the row buttons in line down the rows, and stacks a narrow table without overflow", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const made = await post<{ id: string }>(request, headers, `/projects/${world.projectId}/modules/workflow_capture/workflows`, { title: "Inspect a blade" });
    const base = `/projects/${world.projectId}/modules/workflow_capture/workflows/${made.id}`;
    const pool = await post<{ id: string }>(request, headers, `${base}/lanes`, { name: "Crew", kind: "pool" });
    for (const name of ["Rigger", "Analyst", "Supervisor"]) await post(request, headers, `${base}/lanes`, { name, kind: "lane", pool_id: pool.id });
    await post(request, headers, `${base}/lanes`, { name: "Laboratory", kind: "pool" });
    await post(request, headers, `${base}/stages`, { name: "Arrive" });
    await loginAs(page, world.email);

    for (const width of [1400, 1000, 600]) {
      await page.setViewportSize({ width, height: 900 });
      await openTab(page, world, "configuration", made.id);
      const structure = page.getByRole("region", { name: /^Pools and lanes/ });
      await expect(structure.getByRole("table", { name: "Pools and lanes" }).locator("tbody")).toHaveCount(5);
      // Each lane's controls are on its own row: its line still ends on its own branch.
      await expect(structure.getByRole("combobox", { name: "Actor of lane Supervisor" })).toBeVisible();

      const geometry = await page.evaluate(() => {
        const rows = [...document.querySelectorAll<HTMLElement>('table[aria-label="Pools and lanes"] tbody')];
        return rows.map((record) => {
          const input = record.querySelector("input")!.getBoundingClientRect();
          const buttons = record.querySelector<HTMLElement>('button[aria-label^="Actions for"]')!.getBoundingClientRect();
          const line = record.querySelector<HTMLElement>(".tree-row__line--end");
          const lineBox = line?.getBoundingClientRect();
          const branchY = line && lineBox ? lineBox.top + parseFloat(getComputedStyle(line, "::after").top) + 0.5 : null;
          return {
            kindLeft: record.querySelector("tr")!.children[2]?.getBoundingClientRect().left, buttonsLeft: buttons.left, buttonsRight: buttons.right,
            field: input.top + input.height / 2, lineBottom: lineBox?.bottom ?? null, branchY,
          };
        });
      });
      expect(geometry).toHaveLength(5);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow).toBeLessThanOrEqual(0);
      for (const row of geometry) expect(row.buttonsRight).toBeLessThanOrEqual(width);
      if (width > 720) {
        const kinds = geometry.map((row) => row.kindLeft!);
        expect(Math.max(...kinds) - Math.min(...kinds)).toBeLessThan(1);
        const buttons = geometry.map((row) => row.buttonsLeft);
        expect(Math.max(...buttons) - Math.min(...buttons)).toBeLessThan(1);
        const ended = geometry.filter((row) => row.branchY !== null);
        expect(ended).toHaveLength(1);
        expect(Math.abs(ended[0].branchY! - ended[0].field)).toBeLessThan(2);
        expect(ended[0].lineBottom! - ended[0].branchY!).toBeLessThan(2);
      }
    }
  });

  test("edits a pool, lane or area on its own row, with the keyboard, and keeps the table's order and deletes", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const made = await post<{ id: string }>(request, headers, `/projects/${world.projectId}/modules/workflow_capture/workflows`, { title: "Table of settings" });
    const base = `/projects/${world.projectId}/modules/workflow_capture/workflows/${made.id}`;
    const pool = await post<{ id: string }>(request, headers, `${base}/lanes`, { name: "Crew", kind: "pool" });
    const second = await post<{ id: string }>(request, headers, `${base}/lanes`, { name: "Lab", kind: "pool" });
    await post(request, headers, `${base}/lanes`, { name: "Rigger", kind: "lane", pool_id: pool.id });
    await post(request, headers, `${base}/areas`, { name: "Customer", line_above: false, line_label: "" });
    await loginAs(page, world.email);
    await openTab(page, world, "configuration", made.id);

    const lanes = page.getByRole("table", { name: "Pools and lanes" });
    for (const heading of ["Name", "Kind", "Pool", "Actor", "Area"]) await expect(lanes.getByRole("columnheader", { name: new RegExp(`^${heading}`) })).toBeVisible();
    // The controls are on the lane's own row: no settings button, no panel under the row.
    await expect(page.getByRole("button", { name: /^Settings of/ })).toHaveCount(0);
    const poolChoice = lanes.getByRole("combobox", { name: "Pool of lane Rigger" });
    await expect(poolChoice).toHaveValue(pool.id);
    await expect(lanes.getByRole("combobox", { name: "Actor of lane Rigger" })).toBeVisible();
    await expect(lanes.getByRole("combobox", { name: "Area of lane Rigger" })).toBeVisible();
    await expect(lanes.locator("tr.directory-table-details")).toHaveCount(0);

    // A change on the row is kept by the page's save: move the lane to the other pool, with the keyboard.
    await poolChoice.focus();
    await poolChoice.selectOption(second.id);
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });
    await expect(lanes.getByRole("button", { name: "Hide the 1 lane of pool Lab" })).toBeVisible();
    await expect(poolChoice).toHaveValue(second.id);

    // A lane is given an area by typing a new name on its row; the area joins the Areas table.
    const area = lanes.getByRole("combobox", { name: "Area of lane Rigger" });
    await area.fill("Back office");
    await page.getByRole("option", { name: 'Create "Back office"' }).click();
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });
    await expect(page.getByRole("table", { name: "Areas" }).getByRole("textbox", { name: "Area name", exact: true })).toHaveCount(2);

    // An area's line is set on its own row: the label is unavailable until a line is drawn, and an area has no settings button.
    const areas = page.getByRole("table", { name: "Areas" });
    await expect(page.getByRole("button", { name: /^Settings of area/ })).toHaveCount(0);
    const lineLabel = areas.getByRole("textbox", { name: "Line label of area Customer" });
    await expect(lineLabel).toBeDisabled();
    await areas.getByRole("checkbox", { name: "Line above area Customer" }).check();
    await lineLabel.fill("Line of interaction");
    await lineLabel.press("Tab");
    await expect(lineLabel).toHaveValue("Line of interaction");
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });

    // The row's menu holds only Add lane and Delete; a stage has no settings button.
    await lanes.getByRole("button", { name: "Actions for pool Lab" }).click();
    await expect(page.getByRole("menuitem")).toHaveText(["Add lane", "Delete pool"]);
    await page.keyboard.press("Escape");
    await expect(page.getByRole("button", { name: /^Settings of stage/ })).toHaveCount(0);

    await lanes.getByRole("button", { name: "Actions for pool Crew" }).click();
    await page.getByRole("menuitem", { name: "Delete pool" }).click();
    await expect(lanes.getByRole("textbox", { name: "Pool name" })).toHaveCount(1);
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });
  });

  test("adds a pool and a lane in the BPMN view, moves a step into the lane and keeps a moved position", async ({ page, request }) => {
    const world = await buildWorld(request);
    await saveManually(request, world.email);
    await loginAs(page, world.email);
    const headers = await apiHeaders(request, world.email);
    await openTab(page, world, "configuration");

    // The pools and lanes are the Configuration tab's; the BPMN tab has no list of them.
    const structure = page.getByRole("region", { name: /^Pools and lanes/ });
    await structure.getByRole("button", { name: "Add", exact: true }).click();
    await page.getByRole("menuitem", { name: "Pool" }).click();
    const poolName = structure.getByRole("textbox", { name: "Pool name" });
    await poolName.fill("Warehouse");
    await poolName.press("Tab");
    await structure.getByRole("button", { name: "Actions for pool Warehouse" }).click();
    await page.getByRole("menuitem", { name: "Add lane" }).click();
    await expect(structure.getByRole("textbox", { name: "Lane name" })).toHaveValue("Lane 1");
    await page.getByRole("tab", { name: "BPMN" }).click();
    const nodes = page.locator(".react-flow__node");
    await expect(nodes.filter({ hasText: "Plan the flight" })).toBeVisible();
    await expect(page.getByRole("region", { name: /^Pools and lanes/ })).toHaveCount(0);

    // The step is put in the lane from its editor, and the pool and lane are drawn around it.
    await nodes.filter({ hasText: "Plan the flight" }).click();
    const editor = page.getByRole("dialog", { name: /^Edit step/ });
    await editor.getByRole("combobox", { name: "Lane" }).click();
    await page.getByRole("option", { name: /Lane 1/ }).click();
    await editor.getByRole("button", { name: "Save" }).click();
    await expect(editor).toBeHidden();
    await expect(nodes.filter({ hasText: "Warehouse" })).toBeVisible();

    // A step moved to a new place keeps it.
    const task = nodes.filter({ hasText: "Plan the flight" });
    await expect(task).toBeFocused();
    const before = await task.getAttribute("style");
    for (let press = 0; press < 3; press += 1) await page.keyboard.press("ArrowRight");
    await expect.poll(() => task.getAttribute("style")).not.toBe(before);

    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Changes saved.")).toBeVisible();
    const stored = await (await request.get(
      `${API}/projects/${world.projectId}/modules/workflow_capture/workflows/${world.workflowId}`, { headers },
    )).json() as { content: { steps: { name: string; bpmn_x: number | null; lane_name: string | null; pool_name: string | null }[] } };
    const moved = stored.content.steps.find((step) => step.name === "Plan the flight");
    expect(moved?.pool_name).toBe("Warehouse");
    expect(moved?.lane_name).toBe("Lane 1");
    expect(moved?.bpmn_x).not.toBeNull();

    await page.reload();
    await expect(nodes.filter({ hasText: "Warehouse" })).toBeVisible();
    await page.getByRole("button", { name: "Arrange" }).click();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Changes saved.")).toBeVisible();
  });

  test("hides a view, which removes its tab and keeps its data until the view is shown again", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await addBlueprintGrid(request, world);
    await openTab(page, world, "outline");
    const tabs = page.getByRole("tablist").filter({ has: page.getByRole("tab", { name: "Outline" }) });
    await expect(tabs.getByRole("tab")).toHaveCount(5);
    await tabs.getByRole("tab", { name: "Configuration" }).click();

    const visible = (view: string) => page.getByRole("checkbox", { name: `Show the ${view} view` });
    await visible("BPMN").click();
    await expect(tabs.getByRole("tab", { name: "BPMN" })).toHaveCount(0);
    await visible("Service blueprint").click();
    await expect(tabs.getByRole("tab", { name: "Service blueprint" })).toHaveCount(0);
    // One view always stays visible.
    await expect(visible("Outline")).toBeDisabled();

    await page.reload();
    await expect(tabs.getByRole("tab")).toHaveCount(3);
    await tabs.getByRole("tab", { name: "Configuration" }).click();
    await visible("Service blueprint").click();
    await page.getByRole("tab", { name: "Service blueprint" }).click();
    await expect(page.getByText("Line of visibility", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Stage Arrive", exact: true })).toBeVisible();
  });

  test("fills in a service blueprint from the keyboard, saves it automatically and downloads it", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const { headers, api } = await addBlueprintGrid(request, world);
    for (const [name, area] of [["Physical evidence", 0], ["Customer actions", 1]] as const) {
      const found = await (await request.get(api, { headers })).json() as { content: { areas: { id: string }[] } };
      await post(request, headers, `${api.replace(API, "")}/lanes`, { name, kind: "lane", area_id: found.content.areas[area].id });
    }
    await openTab(page, world, "blueprint");
    await expect(page.getByText("Line of visibility", { exact: true })).toBeVisible();

    const status = page.getByRole("status", { name: "Save status" });
    const add = async (what: string) => {
      await page.getByRole("button", { name: "Add", exact: true }).click();
      await page.getByRole("menuitem", { name: what, exact: true }).click();
    };
    await add("Stage");
    await expect(page.getByRole("button", { name: "Stage Stage 2", exact: true })).toBeVisible();

    // A step with no lane or stage is drawn in the implicit cell, the first row and column, and the arrow keys carry it out to the first real cell.
    const step = (place: string) => page.getByRole("button", { name: new RegExp(`Plan the flight, ${place}$`) });
    await step("no lane, no stage").focus();
    // An arrow key moves a step once it is selected, which Enter does; Escape closes its editor and returns the focus.
    await page.keyboard.press("Enter");
    await page.keyboard.press("Escape");
    await expect(step("no lane, no stage")).toBeFocused();
    for (const key of ["ArrowDown", "ArrowRight"]) await page.keyboard.press(key);
    await expect(step("Physical evidence lane, Arrive stage")).toBeFocused();
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("ArrowRight");
    await expect(step("Customer actions lane, Stage 2 stage")).toBeFocused();
    // An automatic save follows once editing pauses.
    await expect(status).toHaveText(/^Saved /, { timeout: 20_000 });
    await expect(page.getByText("Unsaved changes", { exact: true })).toBeHidden();
    await expect(step("Customer actions lane, Stage 2 stage")).toBeFocused();

    await page.reload();
    await expect(step("Customer actions lane, Stage 2 stage")).toBeVisible();
    const svg = await exportFile(page, "SVG picture");
    expect(svg.name).toMatch(/Inspect a turbine\.svg$/);
    expect(svg.content.toString()).toContain("Line of visibility");
    expect(svg.content.toString()).toContain("Plan the");
    const png = await exportFile(page, "PNG picture");
    expect(png.content.subarray(1, 4).toString()).toBe("PNG");
  });

  test("draws a step with no lane or stage in the muted implicit row and column, which come and go with the steps in them", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const { headers, api } = await addBlueprintGrid(request, world);
    const path = api.replace(API, "");
    await post(request, headers, `${path}/lanes`, { name: "Pilot", kind: "lane" });
    await openTab(page, world, "blueprint");

    // Both steps have no lane and no stage in effect, and nothing is listed apart from the grid.
    const grid = page.getByRole("group", { name: "Service blueprint", exact: true });
    await expect(grid.getByRole("button", { name: /Plan the flight, no lane, no stage$/ })).toBeVisible();
    await expect(grid.getByRole("button", { name: /Fly the pattern, no lane, no stage$/ })).toBeVisible();
    await expect(page.getByText("Not on the grid")).toHaveCount(0);
    const noLane = grid.getByRole("group", { name: /^No lane\./ });
    const noStage = grid.getByRole("group", { name: /^No stage\./ });
    await expect(noLane).toBeVisible();
    await expect(noStage).toBeVisible();
    await expect(grid.getByRole("button", { name: /^(Lane No lane|Stage No stage)/ })).toHaveCount(0);

    // The implicit column is the first one and the implicit row the first row, so a step starts where a person looks first.
    const left = async (target: Locator) => (await target.boundingBox())?.x ?? Number.NaN;
    const top = async (target: Locator) => (await target.boundingBox())?.y ?? Number.NaN;
    expect(await left(noStage)).toBeLessThan(await left(grid.getByRole("button", { name: "Stage Arrive", exact: true })));
    expect(await top(noLane)).toBeLessThan(await top(grid.getByRole("button", { name: "Lane Pilot", exact: true })));

    // A tooltip says what the muted name is.
    await noStage.hover();
    await expect(page.getByText(/Steps with no stage in effect are drawn here/)).toBeVisible();

    // An unset lane or stage takes the one of the step before it, so moving the second step out leaves the first in the
    // implicit cell and the row and column stay.
    const fly = grid.getByRole("button", { name: /Fly the pattern/ });
    await fly.focus();
    await page.keyboard.press("Enter");
    await page.keyboard.press("Escape");
    await expect(fly).toBeFocused();
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("ArrowRight");
    await expect(grid.getByRole("button", { name: /Fly the pattern, Pilot lane, Arrive stage$/ })).toBeVisible();
    // In a stage it is drawn to the right of the implicit column that the other step is still in.
    expect(await left(grid.getByRole("button", { name: /Fly the pattern/ }))).toBeGreaterThan(await left(grid.getByRole("button", { name: /Plan the flight/ })));
    await expect(noLane).toBeVisible();
    await expect(noStage).toBeVisible();

    // The data keeps a null lane and stage for the step in the implicit cell, and the download draws the same words.
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });
    const found = await (await request.get(api, { headers })).json() as { content: { steps: { name: string; lane_id: string | null; stage_id: string | null }[] } };
    expect(found.content.steps.find((candidate) => candidate.name === "Plan the flight")).toMatchObject({ lane_id: null, stage_id: null });
    const svg = await exportFile(page, "SVG picture");
    expect(svg.content.toString()).toContain("No lane");
    expect(svg.content.toString()).toContain("No stage");

    // With the last step moved out, the implicit row and column are no longer drawn.
    const plan = grid.getByRole("button", { name: /Plan the flight/ });
    await plan.focus();
    await page.keyboard.press("Enter");
    await page.keyboard.press("Escape");
    await expect(plan).toBeFocused();
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("ArrowRight");
    await expect(noLane).toHaveCount(0);
    await expect(noStage).toHaveCount(0);
  });

  test("zooms the service blueprint and pans and zooms the BPMN canvas, both tall, without moving the page", async ({ page, request }) => {
    const world = await buildWorld(request);
    await saveManually(request, world.email);
    await addBlueprintGrid(request, world);
    await loginAs(page, world.email);
    const viewport = page.viewportSize()!;

    await openTab(page, world, "blueprint");
    const grid = page.getByRole("group", { name: "Service blueprint", exact: true });
    await expect(grid).toBeVisible();
    const scale = async () => Number(/scale\(([\d.]+)\)/.exec(await page.locator(".blueprint").evaluate((el) => (el as HTMLElement).style.transform))?.[1]);
    expect((await grid.boundingBox())!.height).toBeLessThanOrEqual(viewport.height);
    expect(await scale()).toBe(1);
    await page.getByRole("button", { name: "Zoom in" }).click();
    await expect.poll(scale).toBe(1.25);
    await page.getByRole("button", { name: /Zoom 125%/ }).click();
    await expect.poll(scale).toBe(1);
    // Keys zoom from a focused control of the grid, and a pinch (Control with the wheel) zooms the grid and not the page.
    await grid.getByRole("button", { name: /^Stage / }).first().focus();
    await page.keyboard.press("-");
    await expect.poll(scale).toBe(0.8);
    await page.keyboard.press("0");
    await expect.poll(scale).toBe(1);
    await grid.hover();
    await page.keyboard.down("Control");
    await page.mouse.wheel(0, -60);
    await page.keyboard.up("Control");
    await expect.poll(scale).toBeGreaterThan(1);
    expect(await page.evaluate(() => window.visualViewport?.scale ?? 1)).toBe(1);
    await page.getByRole("button", { name: "Fit to view" }).click();
    await expect.poll(scale).toBeLessThanOrEqual(1);

    await openTab(page, world, "bpmn");
    const canvas = page.getByRole("group", { name: "BPMN view", exact: true });
    await expect(page.locator(".react-flow__node").first()).toBeVisible();
    expect((await canvas.boundingBox())!.height).toBeGreaterThanOrEqual(Math.floor(viewport.height * 0.7) - 1);
    const view = () => page.locator(".react-flow__viewport").evaluate((el) => (el as HTMLElement).style.transform);
    const settle = async () => { let last = ""; for (let n = 0; n < 20 && (await view()) !== last; n += 1) { last = await view(); await page.waitForTimeout(150); } };
    await settle();
    const start = await view();
    await canvas.hover();
    const top = await page.evaluate(() => window.scrollY);
    await page.mouse.wheel(120, 0);
    await expect.poll(view).not.toBe(start);
    const panned = await view();
    expect(panned.split("scale")[1]).toBe(start.split("scale")[1]);
    await page.keyboard.down("Control");
    await page.mouse.wheel(0, -80);
    await page.keyboard.up("Control");
    await expect.poll(view).not.toBe(panned);
    expect(await page.evaluate(() => window.scrollY)).toBe(top);
    expect(await page.evaluate(() => window.visualViewport?.scale ?? 1)).toBe(1);
  });

  /** Puts the world's two steps on the blueprint's grid (the first lane of the customer area, two stages) and returns their ids. */
  async function placeTheSteps(request: APIRequestContext, world: World): Promise<{ api: string; headers: Record<string, string>; steps: { id: string; name: string }[] }> {
    const { headers, api } = await addBlueprintGrid(request, world);
    const path = api.replace(API, "");
    await post(request, headers, `${path}/stages`, { name: "Order" });
    const found = await (await request.get(api, { headers })).json() as {
      content: { areas: { id: string }[]; stages: { id: string }[]; steps: { id: string; name: string }[] };
    };
    const lanes = [];
    for (const area of [1, 3]) {
      lanes.push(await post<{ id: string }>(request, headers, `${path}/lanes`, { name: `Lane ${area}`, kind: "lane", area_id: found.content.areas[area].id }));
    }
    const [first, second] = found.content.steps;
    const place = [[first, lanes[0], found.content.stages[0]], [second, lanes[1], found.content.stages[1]]] as const;
    for (const [step, lane, stage] of place) {
      const response = await request.put(`${API}/projects/${world.projectId}/modules/workflow_capture/steps/${step.id}`, {
        headers, data: { row_version: 1, lane_id: lane.id, stage_id: stage.id },
      });
      expect(response.ok(), `PUT step: ${response.status()}`).toBeTruthy();
    }
    return { api, headers, steps: [first, second] };
  }

  test("puts the zoom controls on the toolbar beside Add and Export, and a zoomed grid still places a step from the keyboard", async ({ page, request }) => {
    const world = await buildWorld(request);
    await placeTheSteps(request, world);
    await loginAs(page, world.email);
    await openTab(page, world, "blueprint");
    const toolbar = page.getByRole("toolbar", { name: "Service blueprint tools" });
    await expect(toolbar).toBeVisible();
    const names = ["Add", "Export", "Zoom out", /Zoom 100%/, "Zoom in", "Fit to view"];
    const tops = [];
    for (const name of names) {
      const box = (await toolbar.getByRole("button", { name }).boundingBox())!;
      tops.push(Math.round(box.y));
      expect(Math.round(box.height)).toBe(28);
    }
    expect(new Set(tops).size).toBe(1);

    const scale = async () => Number(/scale\(([\d.]+)\)/.exec(await page.locator(".blueprint").evaluate((el) => (el as HTMLElement).style.transform))?.[1]);
    await toolbar.getByRole("button", { name: "Zoom in" }).click();
    await expect.poll(scale).toBe(1.25);
    const step = (place: string) => page.getByRole("button", { name: new RegExp(`Plan the flight, ${place}$`) });
    await step("Lane 1 lane, Arrive stage").focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toBeHidden();
    await step("Lane 1 lane, Arrive stage").focus();
    await page.keyboard.press("ArrowRight");
    await expect(step("Lane 1 lane, Order stage")).toBeFocused();
    expect(await scale()).toBe(1.25);
    await toolbar.getByRole("button", { name: "Fit to view" }).click();
    await expect.poll(scale).toBeLessThanOrEqual(1);
  });

  test("sets an area's name, line and line label on its one row, and the Service blueprint draws the line with its label", async ({ page, request }) => {
    const world = await buildWorld(request);
    await placeTheSteps(request, world);
    await loginAs(page, world.email);
    await openTab(page, world, "configuration");

    const areas = page.getByRole("table", { name: "Areas" });
    await expect(page.getByRole("button", { name: /^Settings of area/ })).toHaveCount(0);
    await expect(areas.getByRole("columnheader")).toContainText(["Area", "Line above", "Line label"]);
    const lineLabel = areas.getByRole("textbox", { name: "Line label of area Customer actions" });
    await expect(lineLabel).toBeDisabled();
    const name = areas.getByRole("textbox", { name: "Area name" }).nth(1);
    await expect(name).toHaveValue("Customer actions");
    await name.fill("Customer steps");
    await name.press("Tab");
    // The name, the checkbox and the label are on one row.
    const row = areas.getByRole("row").filter({ has: page.getByRole("textbox", { name: "Line label of area Customer steps" }) });
    await row.getByRole("checkbox", { name: "Line above area Customer steps" }).check();
    const label = row.getByRole("textbox", { name: "Line label of area Customer steps" });
    await expect(label).toBeEnabled();
    await label.fill("Line of order");
    await label.press("Tab");
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });

    await page.getByRole("tab", { name: "Service blueprint" }).click();
    await expect(page.locator(".blueprint__line-name").filter({ hasText: "Line of order" })).toHaveCount(1);
    await expect(page.locator(".blueprint__line-name")).toHaveCount(4);
  });

  test("writes the names of the lines where the Line names setting says, on the screen and in the picture", async ({ page, request }) => {
    const world = await buildWorld(request);
    await placeTheSteps(request, world);
    await loginAs(page, world.email);
    await openTab(page, world, "blueprint");
    const names = page.locator(".blueprint__line-name");
    await expect(names).toHaveCount(3);
    await expect(names.first()).toHaveAttribute("text-anchor", "start");
    const header = (await exportFile(page, "SVG picture")).content.toString();
    expect(header).toContain("Line of visibility");
    expect(header).not.toContain('text-anchor="end"');

    const choose = async (value: string) => {
      await page.getByRole("tab", { name: "Details" }).click();
      await page.locator(".record-header").getByRole("button", { name: /^Edit/ }).click();
      const form = page.getByRole("dialog", { name: named("Edit", "WFL-001") });
      await openAdvancedOptions(form);
      await form.getByRole("combobox", { name: "Line names" }).selectOption(value);
      await form.getByRole("button", { name: "Save" }).click();
      await expect(form).toBeHidden();
      await page.getByRole("tab", { name: "Service blueprint" }).click();
    };
    await choose("right");
    await expect(names.first()).toHaveAttribute("text-anchor", "end");
    const right = (await exportFile(page, "SVG picture")).content.toString();
    expect(right).toContain("Line of visibility");
    expect(right).toContain('text-anchor="end"');

    await choose("hidden");
    await expect(names).toHaveCount(0);
    expect((await exportFile(page, "SVG picture")).content.toString()).not.toContain("Line of visibility");
    await page.getByRole("tab", { name: "Configuration" }).click();
    await expect(page.getByText("Line names", { exact: true }).first()).toBeVisible();
  });

  test("draws connections in opposite directions apart, each leaving a step from a different side than the one a connection arrives on, for either Connection routing", async ({ page, request }) => {
    const world = await buildWorld(request);
    const { api, headers, steps } = await placeTheSteps(request, world);
    const flows = `${api.replace(API, "")}/flows`;
    await post(request, headers, flows, { source_step_id: steps[0].id, target_step_id: steps[1].id });
    await post(request, headers, flows, { source_step_id: steps[1].id, target_step_id: steps[0].id });
    await loginAs(page, world.email);

    type Point = [number, number];
    /** The screen position of each drawn connection's points, and of each step, read from the rendered grid. */
    const geometry = () => page.evaluate(() => {
      const lines = [...document.querySelectorAll<SVGPolylineElement>("[data-flow] polyline")].map((line) => {
        const matrix = line.ownerSVGElement!.getScreenCTM()!;
        return [...line.points].map((point): [number, number] => {
          const moved = new DOMPoint(point.x, point.y).matrixTransform(matrix);
          return [Math.round(moved.x * 10) / 10, Math.round(moved.y * 10) / 10];
        });
      });
      const boxes = [...document.querySelectorAll<HTMLElement>("[data-element^='step:']")].map((step) => {
        const box = step.getBoundingClientRect();
        return { left: box.left, top: box.top, right: box.right, bottom: box.bottom };
      });
      return { lines, boxes };
    });
    const segments = (line: Point[]) => line.slice(1).map((end, index) => [line[index], end] as [Point, Point]);
    /** The length two segments share along one line (0 when they only cross or touch at a point). */
    const shared = ([a, b]: [Point, Point], [c, d]: [Point, Point]) => {
      for (const axis of [0, 1]) {
        const other = 1 - axis;
        if (![a, b, c, d].every((p) => Math.abs(p[other] - a[other]) < 0.5)) continue;
        const low = Math.max(Math.min(a[axis], b[axis]), Math.min(c[axis], d[axis]));
        const high = Math.min(Math.max(a[axis], b[axis]), Math.max(c[axis], d[axis]));
        if (high - low > 0.5) return high - low;
      }
      return 0;
    };
    /** The face of the nearest step box the point sits on. */
    const face = (point: Point, boxes: { left: number; top: number; right: number; bottom: number }[]) => {
      const faces = boxes.flatMap((box, index) => [
        { index, face: "left", gap: Math.abs(point[0] - box.left) + Math.max(0, box.top - point[1], point[1] - box.bottom) },
        { index, face: "right", gap: Math.abs(point[0] - box.right) + Math.max(0, box.top - point[1], point[1] - box.bottom) },
        { index, face: "top", gap: Math.abs(point[1] - box.top) + Math.max(0, box.left - point[0], point[0] - box.right) },
        { index, face: "bottom", gap: Math.abs(point[1] - box.bottom) + Math.max(0, box.left - point[0], point[0] - box.right) },
      ]);
      return faces.sort((x, y) => x.gap - y.gap)[0];
    };
    const check = async () => {
      await expect(page.locator("[data-flow]")).toHaveCount(2);
      const { lines, boxes } = await geometry();
      const [forward, back] = lines;
      let along = 0;
      for (const one of segments(forward)) for (const other of segments(back)) along += shared(one, other);
      expect(along, "the two connections share a stretch").toBe(0);
      // The steps are clear of each other, so at each one the departing and the arriving connection meet different sides.
      for (const index of [0, 1]) {
        const here = [forward[0], back[0], forward[forward.length - 1], back[back.length - 1]]
          .map((point) => ({ point, ...face(point, boxes) })).filter((found) => found.index === index);
        expect(here.length).toBe(2);
        expect(here[0].face, "a departure and an arrival meet one side").not.toBe(here[1].face);
      }
      const ends = lines.flatMap((line) => [line[0], line[line.length - 1]].map((point) => point.join(",")));
      expect(new Set(ends).size, "two connection ends meet at one point").toBe(4);
    };

    for (const routing of ["merge", "separate"]) {
      await openTab(page, world, "details");
      await page.locator(".record-header").getByRole("button", { name: /^Edit/ }).click();
      const form = page.getByRole("dialog", { name: named("Edit", "WFL-001") });
      await openAdvancedOptions(form);
      await form.getByRole("combobox", { name: "Connection routing" }).selectOption(routing);
      await form.getByRole("button", { name: "Save" }).click();
      await expect(form).toBeHidden();
      await openTab(page, world, "blueprint");
      await check();
    }

    await openTab(page, world, "bpmn");
    const bpmn = (await exportFile(page, "BPMN file")).content.toString();
    const waypoints = [...bpmn.matchAll(/<(?:\w+:)?BPMNEdge\b[^>]*>([\s\S]*?)<\/(?:\w+:)?BPMNEdge>/g)].map((edge) =>
      [...edge[1].matchAll(/<(?:\w+:)?waypoint x="([-\d.]+)" y="([-\d.]+)"/g)].map((point): Point => [Number(point[1]), Number(point[2])]));
    const drawn = waypoints.filter((line) => line.length >= 2);
    expect(drawn.length).toBeGreaterThanOrEqual(2);
    for (let one = 0; one < drawn.length; one++) {
      for (let other = one + 1; other < drawn.length; other++) {
        let along = 0;
        for (const a of segments(drawn[one])) for (const b of segments(drawn[other])) along += shared(a, b);
        expect(along, "two connections in the BPMN file share a stretch").toBe(0);
      }
    }
  });

  test("keeps the words of a connection off the steps and the lines, even a failure connection back to an earlier stage", async ({ page, request }) => {
    const world = await buildWorld(request);
    const { api, headers, steps } = await placeTheSteps(request, world);
    const failure = await post<{ id: string }>(request, headers, `${api.replace(API, "")}/flows`, {
      source_step_id: steps[1].id, target_step_id: steps[0].id, flow_kind: "failure", label: "Pictures unusable",
    });
    await loginAs(page, world.email);
    await openTab(page, world, "blueprint");
    const words = page.locator(".blueprint__layer").last().locator("text");
    // The words wrap to two lines.
    await expect(words.locator("tspan")).toHaveText(["Pictures", "unusable"]);
    const meets = (a: { x: number; y: number; width: number; height: number }, b: { x: number; y: number; width: number; height: number }) =>
      a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
    const text = (await words.boundingBox())!;
    for (const element of await page.locator("[data-element^='step:']").all()) {
      expect(meets(text, (await element.boundingBox())!), "the words meet a step").toBe(false);
    }
    // No connection or dotted line is drawn through the words.
    const crossing = await page.evaluate(() => {
      const box = (document.querySelector(".blueprint__layer:last-of-type text") as SVGGraphicsElement).getBoundingClientRect();
      return [...document.querySelectorAll<SVGGeometryElement>(".blueprint__layer:first-of-type line, .blueprint__layer:first-of-type polyline")].filter((shape) => {
        const rect = shape.getBoundingClientRect();
        const horizontal = rect.height < 3;
        const vertical = rect.width < 3;
        if (!horizontal && !vertical) return false;
        return rect.left < box.right && box.left < rect.right && rect.top < box.bottom && box.top < rect.bottom;
      }).length;
    });
    expect(crossing).toBe(0);

    // The words are nearer their own connection than any other connection.
    const nearest = () => page.evaluate((id) => {
      const box = (document.querySelector(".blueprint__layer:last-of-type text") as SVGGraphicsElement).getBoundingClientRect();
      const gap = (rect: DOMRect) => Math.max(rect.left - box.right, box.left - rect.right, rect.top - box.bottom, box.top - rect.bottom, 0);
      const lines = [...document.querySelectorAll<SVGPolylineElement>(".blueprint__layer:first-of-type g[data-flow]")];
      const gaps = lines.map((g) => ({ own: g.getAttribute("data-flow") === id, gap: gap(g.querySelector("polyline")!.getBoundingClientRect()) }));
      return { own: Math.min(...gaps.filter((g) => g.own).map((g) => g.gap)), others: Math.min(...gaps.filter((g) => !g.own).map((g) => g.gap), Infinity) };
    }, failure.id);
    const near = await nearest();
    expect(near.own, "the words sit beside their own connection").toBeLessThanOrEqual(8);
    expect(near.others).toBeGreaterThanOrEqual(near.own);

    // An edit elsewhere (the workflow's own text) does not move the words, and the download draws them where the screen does.
    const where = () => words.locator("tspan").evaluateAll((spans) => spans.map((span) => `${span.getAttribute("x")},${span.getAttribute("y")}`));
    const placed = await where();
    await page.reload();
    await expect(words.locator("tspan")).toHaveText(["Pictures", "unusable"]);
    expect(await where()).toEqual(placed);
    const svg = (await exportFile(page, "SVG picture")).content.toString();
    const [first, second] = placed.map((pair) => pair.split(",").map(Number));
    expect(svg).toContain(`<text x="${first[0]}" y="${first[1]}"`);
    expect(svg).toContain(`<text x="${second[0]}" y="${second[1]}"`);
    expect(svg).toContain("<title>Pictures unusable</title>");
  });

  test("puts the words of a failure connection on the side with room, not beside the line that joins two steps", async ({ page, request }) => {
    const world = await buildWorld(request);
    const { api, headers } = await addBlueprintGrid(request, world);
    const path = api.replace(API, "");
    const inspect = await post<{ id: string }>(request, headers, `${path}/stages`, { name: "Inspect" });
    const report = await post<{ id: string }>(request, headers, `${path}/stages`, { name: "Report" });
    const areas = ((await (await request.get(api, { headers })).json()) as { content: { areas: { id: string }[] } }).content.areas;
    const pilot = await post<{ id: string }>(request, headers, `${path}/lanes`, { name: "Pilot", kind: "lane", area_id: areas[1].id });
    const analyst = await post<{ id: string }>(request, headers, `${path}/lanes`, { name: "Analyst", kind: "lane", area_id: areas[3].id });
    const stepsPath = `/projects/${world.projectId}/modules/workflow_capture/workflows/${world.workflowId}/steps`;
    const step = (name: string, lane: string, stage: string) => post<{ id: string }>(request, headers, stepsPath, { name, step_type: "task", lane_id: lane, stage_id: stage });
    const fly = await step("Fly the pattern", pilot.id, inspect.id);
    const transfer = await step("Transfer the pictures from the memory card", pilot.id, inspect.id);
    const review = await step("Review the pictures", analyst.id, report.id);
    const flow = (source: string, target: string, kind: string, label = "") => post<{ id: string }>(request, headers, `${path}/flows`, { source_step_id: source, target_step_id: target, flow_kind: kind, label });
    await flow(fly.id, transfer.id, "sequence");
    await flow(transfer.id, review.id, "sequence");
    const failure = await flow(review.id, fly.id, "failure", "Pictures unusable");
    await loginAs(page, world.email);
    await openTab(page, world, "blueprint");
    const words = page.locator(".blueprint__layer").last().locator("text");
    await expect(words.locator("tspan")).toHaveText(["Pictures", "unusable"]);
    // The words are drawn right of the failure line's vertical stretch, on the side with room.
    const gutter = Number((await page.locator(`.blueprint__layer:first-of-type g[data-flow="${failure.id}"] polyline`).getAttribute("points"))!.split(" ")[1].split(",")[0]);
    const left = Number(await words.locator("tspan").first().getAttribute("x"));
    expect(await words.getAttribute("text-anchor")).toBe("start");
    expect(left, "the words are right of the failure line").toBeGreaterThan(gutter);
    // They are nearer their own line than any other connection.
    const text = (await words.boundingBox())!;
    const line = (await page.locator(`.blueprint__layer:first-of-type g[data-flow="${failure.id}"] polyline`).boundingBox())!;
    const others = await page.locator(`.blueprint__layer:first-of-type g[data-flow]:not([data-flow="${failure.id}"]) polyline`).evaluateAll(
      (shapes) => shapes.map((shape) => { const r = shape.getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; }),
    );
    const gap = (a: { x: number; y: number; width: number; height: number }, b: { x: number; y: number; width: number; height: number }) =>
      Math.max(b.x - (a.x + a.width), a.x - (b.x + b.width), b.y - (a.y + a.height), a.y - (b.y + b.height), 0);
    const own = gap(text, line);
    for (const other of others) expect(gap(text, other), "the words are nearer their own line than another").toBeGreaterThanOrEqual(own);
  });

  test("opens the editor of a diagram element in a movable dialog, with no panel beside either diagram", async ({ page, request }) => {
    const world = await buildWorld(request);
    await saveManually(request, world.email);
    const { headers, api } = await addBlueprintGrid(request, world);
    const found = await (await request.get(api, { headers })).json() as { content: { areas: { id: string }[] } };
    await post(request, headers, `${api.replace(API, "")}/lanes`, { name: "Customer actions", kind: "lane", area_id: found.content.areas[0].id });
    await loginAs(page, world.email);
    const status = page.getByRole("status", { name: "Save status" });

    await openTab(page, world, "bpmn");
    const canvas = page.getByRole("group", { name: "BPMN view", exact: true });
    const nodes = page.locator(".react-flow__node");
    const task = nodes.filter({ hasText: "Fly the pattern" });
    await expect(task).toBeVisible();
    // Nothing sits beside the diagram, so it takes the whole width of the tab's own column.
    await expect(page.getByRole("heading", { name: /^Workflow settings/ })).toHaveCount(0);
    const tabs = (await page.getByRole("tablist").first().boundingBox())!;
    expect((await canvas.boundingBox())!.width).toBeGreaterThanOrEqual(tabs.width - 2);

    // A click opens the editor in a dialog centred on the screen and wider than a popover, with the step's name and
    // Close at the top; Escape closes it and the shape has the focus again.
    const editor = page.getByRole("dialog", { name: /^Edit step/ });
    await task.click();
    await expect(editor).toBeVisible();
    await expect(editor.getByRole("heading", { name: /Fly the pattern/ })).toBeVisible();
    await expect(editor.getByRole("button", { name: "Close" })).toBeVisible();
    const view = page.viewportSize()!;
    const opened = (await editor.boundingBox())!;
    expect(Math.abs(opened.x + opened.width / 2 - view.width / 2)).toBeLessThan(3);
    expect(opened.width).toBeGreaterThan(28 * 16 + 40);
    await page.keyboard.press("Escape");
    await expect(editor).toBeHidden();
    await expect(task).toBeFocused();

    // Enter opens it again; a press beside the dialog does not close it, and Close does.
    await page.keyboard.press("Enter");
    await expect(editor).toBeVisible();
    await page.mouse.click(4, view.height - 4);
    await expect(editor).toBeVisible();
    await editor.getByRole("button", { name: "Close" }).click();
    await expect(editor).toBeHidden();
    await expect(task).toBeFocused();

    // A drag moves the shape and opens nothing.
    const box = (await task.boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2 + 40, box.y + box.height / 2 + 50, { steps: 6 });
    await page.mouse.up();
    await expect(status).toHaveText(/^Unsaved changes/);
    await expect(editor).toBeHidden();

    // A real pointer drags the dialog by its header, so the diagram can be seen; it is kept inside the window; the arrow keys
    // on its move button do the same; Home centres it again.
    await task.click();
    await expect(editor).toBeVisible();
    const start = (await editor.boundingBox())!;
    const title = (await editor.getByRole("heading", { name: /Fly the pattern/ }).boundingBox())!;
    await page.mouse.move(title.x + 4, title.y + title.height / 2);
    await page.mouse.down();
    await page.mouse.move(title.x + 4 - 100, title.y + title.height / 2 + 120, { steps: 8 });
    await page.mouse.up();
    const dragged = (await editor.boundingBox())!;
    expect(Math.round(dragged.x - start.x)).toBe(-100);
    expect(Math.round(dragged.y - start.y)).toBe(120);
    await page.mouse.move(title.x - 96, title.y + 124);
    await page.mouse.down();
    await page.mouse.move(view.width * 3, view.height * 3, { steps: 8 });
    await page.mouse.up();
    const pushed = (await editor.boundingBox())!;
    expect(pushed.x + pushed.width).toBeLessThanOrEqual(view.width + 1);
    expect(pushed.y).toBeLessThan(view.height - 40);
    const handle = editor.getByRole("button", { name: /^Move dialog/ });
    await handle.focus();
    await page.keyboard.press("Home");
    expect(Math.abs(((await editor.boundingBox())!.x) - start.x)).toBeLessThan(2);
    await page.keyboard.press("ArrowLeft");
    await page.keyboard.press("ArrowLeft");
    expect(Math.round(start.x - (await editor.boundingBox())!.x)).toBe(48);

    // The place is kept: the next dialog opens where this one was left.
    await editor.getByRole("button", { name: "Close" }).click();
    await task.click();
    expect(Math.round(start.x - (await editor.boundingBox())!.x)).toBe(48);
    await editor.getByRole("button", { name: /^Move dialog/ }).focus();
    await page.keyboard.press("Home");

    // A pick list opened inside it keeps it open, and an edit is shown on the diagram only once it is saved.
    await editor.getByRole("textbox", { name: /^Name/ }).fill("Fly the new pattern");
    await expect(nodes.filter({ hasText: "Fly the new pattern" })).toHaveCount(0);
    await editor.getByRole("combobox", { name: "Stage" }).click();
    await page.keyboard.press("Escape");
    await expect(editor).toBeVisible();
    await editor.getByRole("button", { name: "Save" }).click();
    await expect(editor).toBeHidden();
    await expect(nodes.filter({ hasText: "Fly the new pattern" })).toBeVisible();
    await expect(task).toBeHidden();

    // A connection has its editor too, titled by its two ends. The automatic start and end connections have none.
    const edge = canvas.locator(".react-flow__edge:not([data-id^=\"auto-\"])").first();
    await edge.scrollIntoViewIfNeeded();
    const onEdge = await edge.locator("path").first().evaluate((el) => {
      const path = el as unknown as SVGPathElement;
      const at = path.getPointAtLength(path.getTotalLength() / 2);
      const m = path.getScreenCTM()!;
      return { x: at.x * m.a + at.y * m.c + m.e, y: at.x * m.b + at.y * m.d + m.f };
    });
    await page.mouse.click(onEdge.x, onEdge.y);
    await expect(page.getByRole("dialog", { name: /^Edit connection/ })).toBeVisible();
    await page.keyboard.press("Escape");

    // The Service blueprint opens the editor of a stage and a lane on its button.
    await openTab(page, world, "blueprint");
    await expect(page.getByRole("heading", { name: /^Workflow settings/ })).toHaveCount(0);
    await page.getByRole("button", { name: "Stage Arrive", exact: true }).click();
    const stage = page.getByRole("dialog", { name: /^Edit stage/ });
    await expect(stage).toBeVisible();
    await expect(stage.getByRole("textbox", { name: /^Name/ })).toHaveValue("Arrive");
    await page.keyboard.press("Escape");
    await expect(page.getByRole("button", { name: "Stage Arrive", exact: true })).toBeFocused();
    await page.getByRole("button", { name: /^Lane / }).first().click();
    await expect(page.getByRole("dialog", { name: /^Edit lane/ })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog", { name: /^Edit lane/ })).toBeHidden();

    // The workflow's settings, pools, lanes and stages are on the Configuration tab.
    await page.getByRole("tab", { name: "Configuration" }).click();
    await expect(page.getByRole("heading", { name: /^Workflow settings/ })).toBeVisible();
    await expect(page.getByRole("group", { name: "Visible views" })).toBeVisible();
    await expect(page.getByRole("region", { name: /^Pools and lanes/ })).toBeVisible();
    await expect(page.getByRole("region", { name: /^Stages/ })).toBeVisible();
  });

  test("keeps the element dialog full width and unmoved on a phone, and asks before discarding a change", async ({ page, request }) => {
    const world = await buildWorld(request);
    await saveManually(request, world.email);
    await page.setViewportSize({ width: 390, height: 800 });
    await loginAs(page, world.email);
    await openTab(page, world, "bpmn");
    const task = page.locator(".react-flow__node").filter({ hasText: "Fly the pattern" });
    await task.click();
    const editor = page.getByRole("dialog", { name: /^Edit step/ });
    await expect(editor).toBeVisible();
    // Full width, not movable: no move button, and a drag on the header does nothing.
    const box = (await editor.boundingBox())!;
    expect(box.width).toBeGreaterThan(390 - 60);
    await expect(editor.getByRole("button", { name: /^Move dialog/ })).toHaveCount(0);
    const title = (await editor.getByRole("heading", { name: /Fly the pattern/ }).boundingBox())!;
    await page.mouse.move(title.x + 4, title.y + title.height / 2);
    await page.mouse.down();
    await page.mouse.move(title.x + 4, title.y + 160, { steps: 6 });
    await page.mouse.up();
    expect(Math.round((await editor.boundingBox())!.y)).toBe(Math.round(box.y));

    // Close with a change asks first; Keep editing returns to it and Discard drops it.
    await editor.getByRole("textbox", { name: /^Name/ }).fill("Fly the changed pattern");
    await editor.getByRole("button", { name: "Close" }).click();
    const ask = page.getByRole("dialog", { name: "Discard unsaved changes?" });
    await ask.getByRole("button", { name: "Keep editing" }).click();
    await expect(editor).toBeVisible();
    await editor.getByRole("button", { name: "Close" }).click();
    await page.getByRole("dialog", { name: "Discard unsaved changes?" }).getByRole("button", { name: "Discard changes" }).click();
    await expect(editor).toBeHidden();
    await expect(page.locator(".react-flow__node").filter({ hasText: "Fly the pattern" })).toBeVisible();
    await expect(page.getByRole("status", { name: "Save status" })).not.toHaveText(/^Unsaved changes/);
  });

  test("never sends a browser-only identifier: a lane made in the New step form survives an automatic save while the form is open, and unsaved steps are not read from the server", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const repair = await post<{ id: string }>(
      request, headers, `/projects/${world.projectId}/modules/workflow_capture/workflows`, { title: "Repair a blade" },
    );
    const browserOnly: string[] = [];
    page.on("request", (r) => {
      const text = `${decodeURIComponent(r.url())} ${r.postData() ?? ""}`;
      if (text.includes("new:")) browserOnly.push(`${r.method()} ${text}`);
    });
    await loginAs(page, world.email);
    await openTab(page, world, "outline", repair.id);

    await page.getByRole("button", { name: "New step" }).click();
    const dialog = page.getByRole("dialog", { name: "New step" });
    await dialog.getByRole("textbox", { name: /^Name/ }).fill("Sand the surface");
    await dialog.getByRole("textbox", { name: /^Name/ }).press("Tab");
    const lane = dialog.getByRole("combobox", { name: "Lane" });
    await lane.fill("Technician");
    await page.getByRole("option", { name: /Create .Technician./ }).click();
    // The lane is stored by the automatic save while the form is still open.
    const saved = page.getByRole("status", { name: "Save status" });
    await expect(saved).toHaveText(/^Saved /, { timeout: 15_000 });
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(dialog).toBeHidden();
    await expect(saved).toHaveText(/^Saved /, { timeout: 15_000 });
    await expect(saved).not.toHaveText(/Not saved/);

    const stored = await (await request.get(
      `${API}/projects/${world.projectId}/modules/workflow_capture/workflows/${repair.id}`, { headers },
    )).json() as { content: { lanes: { id: string; name: string }[]; steps: { name: string; lane_id: string | null }[] } };
    expect(stored.content.lanes.map((l) => l.name)).toEqual(["Technician"]);
    expect(stored.content.steps.map((s) => [s.name, s.lane_id])).toEqual([["Sand the surface", stored.content.lanes[0].id]]);
    expect(browserOnly).toEqual([]);
  });

  test("reads nothing from the server about a step that is not stored yet", async ({ page, request }) => {
    const world = await buildWorld(request);
    await saveManually(request, world.email);
    const browserOnly: string[] = [];
    page.on("request", (r) => {
      const text = `${decodeURIComponent(r.url())} ${r.postData() ?? ""}`;
      if (text.includes("new:")) browserOnly.push(`${r.method()} ${text}`);
    });
    await loginAs(page, world.email);
    await openTab(page, world, "outline");
    await page.getByRole("button", { name: "New step" }).click();
    const dialog = page.getByRole("dialog", { name: "New step" });
    await dialog.getByRole("textbox", { name: /^Name/ }).fill("Land the drone");
    await dialog.getByRole("textbox", { name: /^Name/ }).press("Tab");
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(dialog).toBeHidden();
    const outline = page.getByRole("table", { name: "Steps" });
    await expect(outline.getByRole("row").filter({ hasText: "Land the drone" })).toBeVisible();
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText("Unsaved changes kept in this browser");
    expect(browserOnly).toEqual([]);
  });

  test("keeps the editor of a step made in the BPMN view open when the automatic save stores the step", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await openTab(page, world, "bpmn");
    const nodes = page.locator(".react-flow__node");
    await expect(nodes.filter({ hasText: "Plan the flight" })).toBeVisible();
    await page.getByRole("button", { name: "Add step" }).click();
    await page.getByRole("menuitem", { name: "Task", exact: true }).click();
    const form = page.getByRole("dialog", { name: "New step" });
    await form.getByRole("textbox", { name: /^Name/ }).fill("Check the weather");
    await form.getByRole("button", { name: "Save" }).click();
    const added = nodes.filter({ hasText: "Check the weather" });
    await expect(added).toBeVisible();
    await added.click();
    const editor = page.getByRole("dialog", { name: /^Edit step/ });
    await expect(editor).toBeVisible();
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 15_000 });
    await expect(editor).toBeVisible();
    await expect(editor.getByRole("heading", { name: /Check the weather/ })).toBeVisible();
  });

  test("keeps changes in the browser with Auto-save off, until Save or sign out", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const { headers, api } = await addBlueprintGrid(request, world);
    await openTab(page, world, "blueprint");
    const autosave = page.getByRole("switch", { name: "Auto-save" });
    await expect(autosave).toBeChecked();
    const stored = page.waitForResponse((r) => r.url().includes("/auth/me/preferences") && r.ok());
    await autosave.click();
    await stored;

    await page.getByRole("button", { name: "Add", exact: true }).click();
    await page.getByRole("menuitem", { name: "Stage", exact: true }).click();
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText("Unsaved changes kept in this browser");
    await page.reload();
    await expect(page.getByRole("button", { name: "Stage Stage 2", exact: true })).toBeVisible();
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText("Unsaved changes kept in this browser");
    const before = await (await request.get(api, { headers })).json() as { content: { stages: unknown[] } };
    expect(before.content.stages).toHaveLength(1);

    const drafts = () => page.evaluate(() => Object.keys(localStorage).filter((key) => key.startsWith("reqtrack.editorDraft.")).length);
    expect(await drafts()).toBe(1);
    await logout(page);
    await expect.poll(drafts).toBe(0);
  });

  test("changes a workflow during its review, which stays under review and says so where guarded", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/admin/workflow-capture-settings`);
    await ensureExpanded(page, "Review");
    await page.getByRole("combobox", { name: "Changes during review" }).selectOption("guarded");
    await expect(page.getByRole("button", { name: "Use inherited value" })).toBeVisible();
    await expect(page.getByRole("combobox", { name: "Changes during review" })).toHaveValue("guarded");
    // A short value never fills the page: the select is as wide as its options.
    expect((await page.getByRole("combobox", { name: "Changes during review" }).boundingBox())?.width).toBeLessThan(480);

    await openTab(page, world, "outline");
    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Promote to Under review" }).click();
    await page.getByRole("dialog", { name: "Submit this workflow for review?" }).getByRole("button", { name: "Submit" }).click();
    await expect(page.getByText("Workflow submitted for review.")).toBeVisible();
    await expect(page.getByText("Changed since submission", { exact: true })).toBeHidden();

    await page.getByRole("button", { name: named("Actions for", "STP-002") }).click();
    await page.getByRole("menuitem", { name: "Edit step" }).click();
    const panel = page.getByRole("dialog", { name: named("Step", "STP-002") });
    await panel.getByRole("textbox", { name: "Name" }).fill("Fly the new pattern");
    await panel.getByRole("textbox", { name: "Name" }).press("Tab");
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });
    await expect(page.getByText("Changed since submission", { exact: true })).toBeVisible();
    await expectCurrentStep(page, "Under review");
  });

  test("stops a submission until the flow check passes", async ({ page, request }) => {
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

    const flowCheck = page.getByRole("button", { name: /^Flow check/ });
    await flowCheck.click();
    const problems = page.getByRole("group", { name: "Problems found" });
    await problems.getByRole("button", { name: "Check workflow" }).click();
    await expect(problems.getByRole("listitem")).toHaveCount(2);
    await problems.getByRole("button", { name: /STP-002$/ }).click();
    await expect(problems).toBeHidden();
    const panel = page.getByRole("dialog", { name: named("Step", "STP-002") });
    await expect(panel.getByRole("textbox", { name: "Name" })).toHaveValue("Fly the pattern");
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();

    const submit = async () => {
      await page.getByRole("button", { name: "Workflow actions" }).click();
      await page.getByRole("menuitem", { name: "Promote to Under review" }).click();
      await page.getByRole("dialog", { name: "Submit this workflow for review?" }).getByRole("button", { name: "Submit" }).click();
    };
    await submit();
    // The refusal opens the list, so what stopped the move is shown without another click.
    await expect(problems).toContainText("has no failure path");
    await page.keyboard.press("Escape");
    await expect(problems).toBeHidden();
    await expect(page.getByRole("list", { name: /Lifecycle/ }).locator('[aria-current="step"]')).toContainText("Draft");

    await page.locator(".record-header").getByRole("button", { name: /^Edit/ }).click();
    const form = page.getByRole("dialog", { name: named("Edit", "WFL-001") });
    await openAdvancedOptions(form);
    await form.getByRole("textbox", { name: "Default failure mode" }).fill("Stop and tell the site lead.");
    await form.getByRole("combobox", { name: "Failure handled by" }).selectOption(world.stepId);
    await form.getByRole("button", { name: "Save" }).click();
    await expect(form).toBeHidden();
    await page.getByRole("tab", { name: "Details" }).click();
    await expect(page.getByText("Failure handled by", { exact: true })).toBeVisible();

    await flowCheck.click();
    await problems.getByRole("button", { name: "Check workflow" }).click();
    await expect(problems.getByText("No problems found.")).toBeVisible();
    await page.keyboard.press("Escape");
    await submit();
    await expect(page.getByText("Workflow submitted for review.")).toBeVisible();
  });

  test("marks an approved workflow that the project's content rule refuses", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    const empty = await post<{ id: string }>(request, headers, `${base}/workflows`, { title: "Nothing drawn" });
    await moveTo(request, world, empty.id, "approved");
    await page.goto(`${base}/${empty.id}`);
    await expect(page.locator(".record-header h1")).toContainText("Nothing drawn");
    // Approved content cannot change, so there is no Flow check button, and a warning alone is no reason for a badge.
    await expect(page.getByRole("note", { name: "Approved workflow" })).toBeVisible();
    await expect(page.getByRole("button", { name: /^Flow check/ })).toHaveCount(0);
    await expect(page.getByText("No longer valid")).toBeHidden();

    await page.goto(`/projects/${world.projectId}/admin/workflow-capture-settings`);
    await ensureExpanded(page, "Approval");
    await page.getByRole("combobox", { name: "Content needed to approve" }).selectOption("steps_required");
    await expect(page.getByRole("button", { name: "Use inherited value" })).toBeVisible();
    await expect(page.getByRole("combobox", { name: "Content needed to approve" })).toHaveValue("steps_required");

    await page.goto(`${base}/${empty.id}`);
    // The badge is the way to the reasons; there is still no Flow check button and no way to check again.
    await expect(page.getByRole("button", { name: /^Flow check/ })).toHaveCount(0);
    await page.locator(".record-header").getByRole("button", { name: "No longer valid" }).click();
    const problems = page.getByRole("group", { name: "Problems found" });
    await expect(problems).toContainText("The workflow has no steps.");
    await expect(problems.getByRole("button", { name: "Check workflow" })).toHaveCount(0);
    await page.keyboard.press("Escape");
    await expect(problems).toBeHidden();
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

  test("shows the core fields first and the settings in a closed Advanced options section, saving a changed setting", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture`);

    await page.getByRole("button", { name: "New workflow" }).click();
    const form = page.getByRole("dialog", { name: "New workflow" });
    const toggle = form.getByRole("button", { name: "Advanced options section" });
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(form.getByRole("combobox", { name: "Lane labels" })).toHaveCount(0);
    for (const name of ["Workflow title", "Purpose", "Description"]) {
      await expect(form.getByRole("textbox", { name }).first()).toBeVisible();
    }
    await expect(form.getByText("Owner", { exact: true })).toBeVisible();

    // A setting changed in the section is saved with the workflow.
    await form.getByRole("textbox", { name: "Workflow title" }).fill("Order with a bolt");
    await openAdvancedOptions(form);
    await form.getByRole("combobox", { name: "Boundary event symbol" }).selectOption("bolt");
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await form.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText(/Workflow .*created/)).toBeVisible();

    await page.getByRole("table", { name: "Workflows" }).getByRole("row").filter({ hasText: "Order with a bolt" })
      .getByRole("link").first().click();
    await page.getByRole("tab", { name: "Configuration" }).click();
    await expect(page.getByRole("combobox", { name: "Boundary event symbol" })).toHaveValue("bolt");
  });

  test("the New workflow Description is three lines when empty and grows with its text", async ({ page, request }) => {
    const world = await buildWorld(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture`);

    await page.getByRole("button", { name: "New workflow" }).click();
    const form = page.getByRole("dialog", { name: "New workflow" });
    const box = (name: string) => form.getByRole("textbox", { name }).first()
      .locator("xpath=ancestor-or-self::*[contains(@class,'md-box')][1]");
    const height = async (name: string) => Math.round((await box(name).boundingBox())?.height ?? 0);

    // Empty: one line taller than the two-line Purpose, not the six lines the field once held.
    const purpose = await height("Purpose");
    const empty = await height("Description");
    const lineHeight = await box("Description").evaluate((el) => parseFloat(getComputedStyle(el).lineHeight));
    expect(Math.round((empty - purpose) / lineHeight)).toBe(1);

    // Typed lines grow the box, and clearing them returns it to three lines.
    await form.getByRole("textbox", { name: "Description" }).first().click();
    await page.keyboard.type(["First", "Second", "Third", "Fourth", "Fifth", "Sixth"].join("\n"));
    await expect.poll(() => height("Description")).toBeGreaterThan(empty + lineHeight * 2);
    await page.keyboard.press("ControlOrMeta+a");
    await page.keyboard.press("Delete");
    await expect.poll(() => height("Description")).toBe(empty);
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

    await page.getByRole("tab", { name: "Outline" }).click();
    await page.getByRole("button", { name: "New step" }).click();
    const step = page.getByRole("dialog", { name: "New step" });
    await step.getByRole("textbox", { name: /^Name/ }).fill("Choose the supplier");
    await step.getByRole("textbox", { name: /^Name/ }).press("Tab");
    await step.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("table", { name: "Steps" })).toContainText("Choose the supplier");
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });
    await page.reload();
    await expect(page.getByRole("table", { name: "Steps" })).toContainText("Choose the supplier");
  });

  test("calls another workflow, which names its caller, leads back to it and cannot be withdrawn while called", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    const checks = await post<{ id: string }>(request, headers, `${base}/workflows`, {
      title: "Check the aircraft", default_failure_description: "Stop and tell the site lead.",
    });
    await post(request, headers, `${base}/workflows/${checks.id}/steps`, { name: "Inspect the rotors", step_type: "manual_task" });
    // Only an Approved workflow can be called.
    await moveTo(request, world, checks.id, "approved");
    await loginAs(page, world.email);
    await openTab(page, world, "outline");

    await page.getByRole("button", { name: "New step" }).click();
    const form = page.getByRole("dialog", { name: "New step" });
    await form.getByRole("textbox", { name: /^Name/ }).fill("Run the checks");
    await form.getByRole("textbox", { name: /^Name/ }).press("Tab");
    const calls = form.getByLabel("Calls", { exact: true });
    const option = calls.getByRole("option", { name: /Check the aircraft/ });
    await expect(option).toHaveCount(1);
    await calls.selectOption((await option.getAttribute("value")) as string);
    await form.getByRole("button", { name: "Save" }).click();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });

    const outline = page.getByRole("table", { name: "Steps" });
    await showOutlineColumns(page, "Calls");
    await outline.getByRole("link", { name: /Check the aircraft/ }).click();
    await expect(page.getByRole("heading", { level: 1, name: /Check the aircraft/ })).toBeVisible();
    await page.getByRole("tab", { name: "Outline" }).click();
    await expect(page.getByRole("list", { name: "Callers of this workflow" })).toContainText("Run the checks");

    const refused = await withdrawRecord(page, "Workflow", "Retired");
    await expect(refused.getByText(/1 step calls a workflow this would remove/)).toBeVisible();
    await refused.getByRole("button", { name: "Close" }).click();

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
    await page.getByRole("button", { name: /^Version \d+, all versions$/ }).click();
    await expect(page.getByRole("dialog", { name: "Versions" })).toContainText("Published from a project");
    await page.keyboard.press("Escape");

    await page.goto(address);
    const second = await publish();
    await expect(second.getByLabel("Publish as")).toHaveValue("update");
    await second.getByRole("button", { name: "Publish", exact: true }).click();
    await expect(page.getByText("Published to the organisation as a draft.")).toBeVisible();
    await expect(page.getByRole("link", { name: /WFL-002 Inspect a turbine/ })).toHaveCount(1);
  });

  test("names a lane's actor in the configuration, which links the two records", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const enabled = await request.put(`${API}/orgs/${world.organizationId}/modules/stakeholders`, {
      headers, data: { enabled: true },
    });
    expect(enabled.ok()).toBeTruthy();
    const persona = await post<{ id: string }>(
      request, headers, `/projects/${world.projectId}/modules/stakeholders/personas`, { name: "Field pilot" },
    );
    await loginAs(page, world.email);
    await openTab(page, world, "outline");

    await page.getByRole("tab", { name: "Configuration" }).click();
    const structure = page.getByRole("region", { name: /^Pools and lanes/ });
    await structure.getByRole("button", { name: "Add", exact: true }).click();
    await page.getByRole("menuitem", { name: "Lane" }).click();
    const laneName = structure.getByRole("textbox", { name: "Lane name" }).last();
    await laneName.fill("Technician");
    await laneName.press("Tab");
    await structure.getByRole("combobox", { name: "Actor of lane Technician" }).selectOption(`persona:${persona.id}`);
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });
    await expect(structure.getByRole("link", { name: /Persona: .*PER-001 Field pilot/ })).toBeVisible();
    await structure.getByRole("link", { name: /Persona: .*PER-001 Field pilot/ }).click();

    await expect(page.getByRole("heading", { level: 1, name: /Field pilot/ })).toBeVisible();
    await expect(page.getByRole("link", { name: /WFL-001 Inspect a turbine/ })).toBeVisible();
    await expect(page.getByText("Lane: Technician")).toBeVisible();
  });

  test("names a blueprint lane's actor, which is written on the drawing and in the download", async ({ page, request }) => {
    const world = await buildWorld(request);
    const headers = await apiHeaders(request, world.email);
    const enabled = await request.put(`${API}/orgs/${world.organizationId}/modules/stakeholders`, {
      headers, data: { enabled: true },
    });
    expect(enabled.ok()).toBeTruthy();
    const persona = await post<{ id: string }>(
      request, headers, `/projects/${world.projectId}/modules/stakeholders/personas`, { name: "Field pilot" },
    );
    const grid = await addBlueprintGrid(request, world);
    const found = await (await request.get(grid.api, { headers })).json() as { content: { areas: { id: string }[] } };
    await post(request, headers, `${grid.api.replace(API, "")}/lanes`, {
      name: "Customer actions", kind: "lane", area_id: found.content.areas[1].id,
    });
    await loginAs(page, world.email);
    await openTab(page, world, "outline");

    await page.locator(".record-header").getByRole("button", { name: /^Edit/ }).click();
    const form = page.getByRole("dialog", { name: named("Edit", "WFL-001") });
    await openAdvancedOptions(form);
    await form.getByRole("combobox", { name: "Lane labels" }).selectOption("name_and_actor");
    await form.getByRole("button", { name: "Save" }).click();
    await expect(form).toBeHidden();

    // The blueprint's own lane: written on the screen and in the download, and removed again.
    await openTab(page, world, "blueprint");
    await page.getByRole("button", { name: "Lane Customer actions", exact: true }).click();
    const laneEditor = page.getByRole("dialog", { name: /^Edit lane/ });
    await laneEditor.getByRole("combobox", { name: "Actor" }).selectOption(`persona:${persona.id}`);
    await laneEditor.getByRole("button", { name: "Save" }).click();
    await expect(laneEditor).toBeHidden();
    await expect(page.getByRole("button", { name: "Lane Customer actions (Field pilot)" })).toBeVisible();
    await expect(page.getByRole("status", { name: "Save status" })).toHaveText(/^Saved /, { timeout: 20_000 });
    const svg = await exportFile(page, "SVG picture");
    expect(svg.content.toString()).toContain("pilot)");

    // The lane's button opens the editor again.
    await page.getByRole("button", { name: "Lane Customer actions (Field pilot)" }).click();
    await laneEditor.getByRole("combobox", { name: "Actor" }).selectOption("");
    await laneEditor.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("button", { name: "Lane Customer actions", exact: true })).toBeVisible();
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

  test("copies a workflow as a replacement, reads the replaced workflow's links on request, and withdraws it on approval", async ({ page, request }) => {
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
    await moveTo(request, world, world.workflowId, "approved");
    await loginAs(page, world.email);
    const base = `/projects/${world.projectId}/modules/workflow_capture`;
    await page.goto(`${base}/${world.workflowId}`);

    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Copy workflow" }).click();
    const copy = page.getByRole("dialog", { name: named("Copy", "WFL-001") });
    await expect(copy.getByRole("checkbox", { name: /Replaces this workflow/ })).not.toBeChecked();
    await copy.getByRole("checkbox", { name: /Replaces this workflow/ }).check();
    await copy.getByRole("button", { name: "Copy", exact: true }).click();

    await expect(page.getByText(/^Copied to (\S+-)?WFL-002 as a draft\.$/)).toBeVisible();
    await expect(page.getByRole("heading", { level: 1, name: /Inspect a turbine \(copy\)/ })).toBeVisible();
    await expect(page.getByText("Replaces", { exact: true })).toBeVisible();
    const copyId = new URL(page.url()).pathname.split("/").pop() as string;
    expect(await linkedPainPoints(request, world, copyId)).toEqual([]);

    // The panel reads the replaced workflow's links and writes nothing until a link is chosen.
    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Related records" }).click();
    const panel = page.getByRole("dialog", { name: /^Related records of / });
    const row = panel.getByRole("listitem").filter({ hasText: "Reports arrive late" });
    await expect(row).toContainText("Occurs at");
    expect(await linkedPainPoints(request, world, copyId)).toEqual([]);
    await row.getByRole("button", { name: /^Actions for / }).click();
    await page.getByRole("menuitem", { name: "Link to workflow" }).click();
    await expect(row).toContainText("Addressed by this workflow");
    await expect.poll(() => linkedPainPoints(request, world, copyId)).toEqual(["Reports arrive late"]);
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();

    // Approval says it withdraws the replaced workflow, and does.
    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Promote to Under review" }).click();
    await page.getByRole("dialog", { name: "Submit this workflow for review?" }).getByRole("button", { name: "Submit" }).click();
    await expect(page.getByText("Workflow submitted for review.")).toBeVisible();
    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Promote to Approved" }).click();
    const approve = page.getByRole("dialog", { name: "Approve this workflow?" });
    await expect(approve).toContainText(/Approving also withdraws (\S+-)?WFL-001/);
    await approve.getByRole("button", { name: "Approve" }).click();
    await expect(page.getByText("Workflow approved.")).toBeVisible();

    await page.goto(`${base}/${world.workflowId}`);
    await expectCurrentStep(page, "Withdrawn");
    await expect(page.getByText("Replaced by", { exact: true })).toBeVisible();

    // Compare reads the two side by side.
    await page.getByRole("button", { name: "Workflow actions" }).click();
    await page.getByRole("menuitem", { name: "Compare" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Compare workflows" })).toBeVisible();
    await page.getByRole("checkbox", { name: /WFL-002/ }).click();
    await expect(page.getByRole("checkbox", { name: /WFL-002/ })).toBeChecked();
    const first = page.getByRole("group", { name: /^Reading 1: / });
    const second = page.getByRole("group", { name: /^Reading 2: / });
    await expect(first).toContainText("Inspect a turbine");
    await expect(second.getByRole("list", { name: /^Steps of / })).toContainText("Fly the pattern");
    await expect(first.getByRole("list", { name: "Linked Pain Points" })).toContainText("Reports arrive late");
  });
});
