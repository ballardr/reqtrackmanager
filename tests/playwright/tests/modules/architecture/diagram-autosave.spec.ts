import { expect, test, type Page } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API = "http://localhost:8000";

/** Opens a fresh block diagram with one placed element (created through the API) and returns its names. */
async function openDiagram(page: Page, label: string) {
  const { suffix, project, adminHeaders } = await setUpOrg(page, label, true, "System Architecture");
  const arch = `${API}/api/v1/projects/${project.id}/modules/architecture`;
  const types = await (await page.request.get(`${arch}/element-types`, { headers: adminHeaders })).json();
  const element = await page.request.post(`${arch}/elements`, { headers: adminHeaders, data: { name: `Alpha ${suffix}`, element_type_id: types[0].id, activate: true } });
  expect(element.ok(), await element.text()).toBeTruthy();
  const created = await page.request.post(`${arch}/diagrams`, { headers: adminHeaders, data: { name: `Main ${suffix}`, activate: true, populate: true } });
  expect(created.ok(), await created.text()).toBeTruthy();
  const diagram = await created.json();
  await page.goto(`/projects/${project.id}/modules/architecture/diagrams/${diagram.id}`);
  const node = page.getByLabel(`Alpha ${suffix}, node`, { exact: true });
  await expect(node).toBeVisible();
  return { node, suffix };
}

/** Opens a state machine diagram with an Idle state and returns the Idle node. */
async function openMachine(page: Page, label: string) {
  const { suffix, project, adminHeaders } = await setUpOrg(page, label, true, "System Architecture");
  const base = `${API}/api/v1/projects/${project.id}/modules/architecture`;
  const types = await (await page.request.get(`${base}/element-types`, { headers: adminHeaders })).json();
  const element = await page.request.post(`${base}/elements`, { headers: adminHeaders, data: { name: `Gateway ${suffix}`, element_type_id: types[0].id, activate: true } });
  expect(element.ok(), await element.text()).toBeTruthy();
  const created = await page.request.post(`${base}/state-machine-diagrams`, { headers: adminHeaders, data: { name: `Modes ${suffix}`, element_id: (await element.json()).id } });
  expect(created.ok(), await created.text()).toBeTruthy();
  const diagram = await created.json();
  const added = await page.request.post(`${base}/state-machine-diagrams/${diagram.id}/states`, {
    headers: adminHeaders, data: { version: diagram.version, name: "Idle", kind: "state", x: 160, y: 40, width: 160, height: 64 },
  });
  expect(added.ok(), await added.text()).toBeTruthy();
  await page.goto(`/projects/${project.id}/modules/architecture/state-machine-diagrams/${diagram.id}`);
  const node = page.getByLabel("Idle, node", { exact: true });
  await expect(node).toBeVisible();
  return { node };
}

const layoutSaved = (page: Page) => page.waitForResponse((r) => r.url().endsWith("/layout") && r.request().method() === "PUT");
const saveStatus = (page: Page) => page.getByRole("status", { name: "Save status" });
const saveButton = (page: Page) => page.getByRole("button", { name: "Save diagram", exact: true });

async function move(page: Page, node: ReturnType<Page["getByLabel"]>) {
  await node.focus();
  await page.keyboard.press("Enter");
  await page.keyboard.press("ArrowRight");
}

/** Turns Auto-save off through the switch and waits for the choice to be stored. */
async function autoSaveOff(page: Page) {
  const stored = page.waitForResponse((r) => r.url().includes("/auth/me/preferences") && r.ok());
  await page.getByRole("switch", { name: "Auto-save" }).click();
  await stored;
}

/**
 * Job to be done: an architect edits a drawing and does not lose it. Auto-save stores an edit once editing pauses; with
 * Auto-save off the edit is kept in the browser across a reload until Save (or the Save key) stores it.
 */
test.describe("Drawing auto-save", () => {
  test("a block diagram edit is stored once editing pauses", async ({ page }) => {
    const { node } = await openDiagram(page, "autosave-diagram");
    const stored = layoutSaved(page);
    await move(page, node);
    expect((await stored).ok()).toBeTruthy();
    await expect(saveStatus(page)).toHaveText(/^Saved /);
    await expect(saveButton(page)).toBeDisabled();
  });

  test("with Auto-save off a block diagram edit survives a reload and the Save key stores it", async ({ page }) => {
    const { node } = await openDiagram(page, "autosave-off");
    await autoSaveOff(page);
    await move(page, node);
    await expect(saveStatus(page)).toHaveText("Unsaved changes kept in this browser");
    await page.reload();
    await expect(node).toBeVisible();
    await expect(saveButton(page)).toBeEnabled();
    const stored = layoutSaved(page);
    await page.keyboard.press("ControlOrMeta+s");
    expect((await stored).ok()).toBeTruthy();
    await expect(saveButton(page)).toBeDisabled();
  });

  test("a state machine diagram edit is stored once editing pauses", async ({ page }) => {
    const { node } = await openMachine(page, "autosave-machine");
    const stored = layoutSaved(page);
    await move(page, node);
    expect((await stored).ok()).toBeTruthy();
    await expect(saveStatus(page)).toHaveText(/^Saved /);
  });

  test("with Auto-save off a state machine edit survives a reload", async ({ page }) => {
    const { node } = await openMachine(page, "autosave-machine-off");
    await autoSaveOff(page);
    await move(page, node);
    await expect(saveStatus(page)).toHaveText("Unsaved changes kept in this browser");
    await page.reload();
    await expect(node).toBeVisible();
    await expect(saveButton(page)).toBeEnabled();
  });
});
