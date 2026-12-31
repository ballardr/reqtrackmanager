import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

import { chooseRecordAction, installCleanupHook, withdrawRecord } from "../../e2e-workflows/helpers";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API = "http://localhost:8000";

type Headers = Record<string, string>;

/** Creates a draft element through the API (setup) and returns its id. */
async function draftElement(request: APIRequestContext, base: string, headers: Headers, name: string): Promise<string> {
  const types = await (await request.get(`${base}/element-types`, { headers })).json();
  const created = await request.post(`${base}/elements`, { headers, data: { name, element_type_id: types[0].id } });
  expect(created.ok(), await created.text()).toBeTruthy();
  return (await created.json()).id;
}

/** Creates a draft diagram of two draft elements joined by a draft connection; returns the diagram and the part ids. */
async function draftDiagramWithParts(request: APIRequestContext, base: string, headers: Headers, suffix: string) {
  const a = await draftElement(request, base, headers, `Gateway ${suffix}`);
  const b = await draftElement(request, base, headers, `Ledger ${suffix}`);
  const types = await (await request.get(`${base}/connection-types`, { headers })).json();
  const link = await request.post(`${base}/connections`, {
    headers, data: { name: "Posts to", connection_type_id: types[0].id, source_element_id: a, target_element_id: b },
  });
  expect(link.ok(), await link.text()).toBeTruthy();
  const connection = (await link.json()).id as string;
  const made = await request.post(`${base}/diagrams`, { headers, data: { name: `Payments ${suffix}` } });
  expect(made.ok(), await made.text()).toBeTruthy();
  let diagram = await made.json();
  for (const [index, element] of [a, b].entries()) {
    const placed = await request.post(`${base}/diagrams/${diagram.id}/placements`, {
      headers, data: { version: diagram.version, element_id: element, x: index * 300, y: 0, width: 160, height: 80, collapsed: false },
    });
    expect(placed.ok(), await placed.text()).toBeTruthy();
    diagram = await placed.json();
  }
  return { diagram, elements: [a, b], connection };
}

/** Opens the diagram page and waits until its editor has loaded, so a row of the actions menu acts on the loaded record. */
async function openDiagram(page: Page, projectId: string, diagramId: string) {
  await page.goto(`/projects/${projectId}/modules/architecture/diagrams/${diagramId}`);
  await expect(page.getByRole("button", { name: "Save diagram" })).toBeVisible({ timeout: 30_000 });
}

/** Returns the status of an element or connection. */
async function statusOf(request: APIRequestContext, base: string, headers: Headers, kind: "elements" | "connections", id: string): Promise<string> {
  const response = await request.get(`${base}/${kind}/${id}`, { headers });
  expect(response.ok(), await response.text()).toBeTruthy();
  return (await response.json()).status;
}

/**
 * Job to be done: an architect approving a diagram approves its elements and connections in the same action, and can
 * withdraw the diagram together with the parts nothing else uses.
 *
 * Disposable org, admin and project via `setUpOrg` with System Architecture on; the draft diagram and its parts are created
 * through the API as setup, the behaviour under test through the UI.
 */
test.describe("System Architecture: approving and withdrawing a diagram with its parts", () => {
  test("Activate directly lists the parts, approves them with the diagram and Withdraw offers them back", async ({ page }) => {
    test.setTimeout(120_000);
    const { suffix, project, adminHeaders } = await setUpOrg(page, "ArchParts", true, "System Architecture");
    const base = `${API}/api/v1/projects/${project.id}/modules/architecture`;
    const { diagram, elements, connection } = await draftDiagramWithParts(page.request, base, adminHeaders, suffix);

    await openDiagram(page, project.id, diagram.id);
    await chooseRecordAction(page, "Diagram", "Activate directly");
    const approve = page.getByRole("dialog", { name: "Approve this diagram" });
    await expect(approve).toBeVisible();
    await expect(approve.getByText(`Gateway ${suffix}`)).toBeVisible();
    await expect(approve.getByText(`Ledger ${suffix}`)).toBeVisible();
    await expect(approve.getByText(`Posts to`)).toBeVisible();
    await approve.getByRole("button", { name: "Approve with 3 parts" }).click();
    await expect(approve).toBeHidden({ timeout: 30_000 });

    for (const id of elements) expect(await statusOf(page.request, base, adminHeaders, "elements", id)).toBe("active");
    expect(await statusOf(page.request, base, adminHeaders, "connections", connection)).toBe("active");

    await openDiagram(page, project.id, diagram.id);
    const withdraw = await withdrawRecord(page, "Diagram", "Retired", { submit: false });
    await expect(withdraw.getByRole("group", { name: "Also withdraw these parts" })).toBeVisible();
    await withdraw.getByRole("button", { name: "Withdraw", exact: true }).click();
    await expect(withdraw).toBeHidden({ timeout: 30_000 });

    for (const id of elements) expect(await statusOf(page.request, base, adminHeaders, "elements", id)).toBe("withdrawn");
    expect(await statusOf(page.request, base, adminHeaders, "connections", connection)).toBe("withdrawn");
  });

  test("Approve diagram only leaves the parts as drafts", async ({ page }) => {
    test.setTimeout(120_000);
    const { suffix, project, adminHeaders } = await setUpOrg(page, "ArchPartsOnly", true, "System Architecture");
    const base = `${API}/api/v1/projects/${project.id}/modules/architecture`;
    const { diagram, elements, connection } = await draftDiagramWithParts(page.request, base, adminHeaders, suffix);

    await openDiagram(page, project.id, diagram.id);
    await chooseRecordAction(page, "Diagram", "Activate directly");
    const approve = page.getByRole("dialog", { name: "Approve this diagram" });
    await approve.getByRole("button", { name: "Approve diagram only" }).click();
    await expect(approve).toBeHidden({ timeout: 30_000 });

    for (const id of elements) expect(await statusOf(page.request, base, adminHeaders, "elements", id)).toBe("draft");
    expect(await statusOf(page.request, base, adminHeaders, "connections", connection)).toBe("draft");
  });
});
