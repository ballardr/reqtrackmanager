import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API = "http://localhost:8000";

/** A box's top-left corner in canvas units, from the transform React Flow gives the node (a top-level box is absolute). */
async function positionOf(page: Page, label: string): Promise<{ x: number; y: number }> {
  return page.getByLabel(label, { exact: true }).locator("xpath=ancestor-or-self::*[contains(@class,'react-flow__node')][1]").evaluate((el) => {
    const match = /translate\(\s*(-?[\d.]+)px,\s*(-?[\d.]+)px\s*\)/.exec((el as HTMLElement).style.transform);
    if (!match) throw new Error(`no transform on ${(el as HTMLElement).className}`);
    return { x: Number(match[1]), y: Number(match[2]) };
  });
}

/** Creates an active element through the API (setup) and returns its id. */
async function createElement(request: APIRequestContext, base: string, headers: Record<string, string>, name: string): Promise<string> {
  const types = await (await request.get(`${base}/element-types`, { headers })).json();
  const created = await request.post(`${base}/elements`, { headers, data: { name, element_type_id: types[0].id, activate: true } });
  expect(created.ok(), await created.text()).toBeTruthy();
  return (await created.json()).id;
}

/** Chooses a direction from the Auto arrange menu. */
async function autoArrange(page: Page, direction: "Left to right" | "Top to bottom") {
  await page.getByRole("button", { name: "Auto arrange" }).click();
  await page.getByRole("menuitem", { name: direction }).click();
}

/**
 * Job to be done: an architect with many boxes laid out by chance presses Auto arrange and gets a readable drawing in the chosen
 * direction, can undo it, and keeps it only by saving.
 *
 * Disposable org, admin and project via `setUpOrg` with System Architecture on; elements, connections, states and the two
 * diagrams are created through the API as setup, the behaviour under test through the UI.
 */
test.describe("System Architecture: Auto arrange", () => {
  test("the block diagram editor arranges boxes along their connections, undoes it and stores it on Save", async ({ page }) => {
    const { suffix, project, adminHeaders } = await setUpOrg(page, "ArchArrange", true, "System Architecture");
    const arch = `${API}/api/v1/projects/${project.id}/modules/architecture`;
    const names = [`Alpha ${suffix}`, `Bravo ${suffix}`, `Charlie ${suffix}`];
    const [a, b, c] = await Promise.all(names.map((name) => createElement(page.request, arch, adminHeaders, name)));
    const types = await (await page.request.get(`${arch}/connection-types`, { headers: adminHeaders })).json();
    for (const [source, target] of [[a, b], [b, c]]) {
      const made = await page.request.post(`${arch}/connections`, {
        headers: adminHeaders, data: { name: "Link", connection_type_id: types[0].id, source_element_id: source, target_element_id: target, activate: true },
      });
      expect(made.ok(), await made.text()).toBeTruthy();
    }
    const created = await page.request.post(`${arch}/diagrams`, { headers: adminHeaders, data: { name: `Flow ${suffix}`, activate: true } });
    expect(created.ok(), await created.text()).toBeTruthy();
    const diagram = await created.json();
    // The chain is placed against its order, so the arrangement has something to change.
    const laid = await page.request.put(`${arch}/diagrams/${diagram.id}/layout`, {
      headers: adminHeaders,
      data: {
        version: diagram.version, notes: [], anchors: [], boundaries: [],
        placements: [
          { element_id: a, x: 600, y: 400, width: 160, height: 80, collapsed: false },
          { element_id: b, x: 300, y: 0, width: 160, height: 80, collapsed: false },
          { element_id: c, x: 0, y: 400, width: 160, height: 80, collapsed: false },
        ],
      },
    });
    expect(laid.ok(), await laid.text()).toBeTruthy();
    const labels = names.map((n) => `${n}, node`);

    await page.goto(`/projects/${project.id}/modules/architecture/diagrams/${diagram.id}`);
    await expect(page.getByLabel(labels[0], { exact: true })).toBeVisible();
    const before = await Promise.all(labels.map((l) => positionOf(page, l)));
    await expect(page.getByRole("button", { name: "Save diagram" })).toBeDisabled();

    await test.step("Left to right puts the chain in connection order", async () => {
      await autoArrange(page, "Left to right");
      await expect.poll(async () => (await positionOf(page, labels[0])).x < (await positionOf(page, labels[1])).x).toBe(true);
      const [pa, pb, pc] = await Promise.all(labels.map((l) => positionOf(page, l)));
      expect(pb.x).toBeLessThan(pc.x);
      expect(pa.x).not.toEqual(before[0].x);
      await expect(page.getByRole("button", { name: "Save diagram" })).toBeEnabled();
    });

    await test.step("Undo is one step back to the saved layout", async () => {
      await page.getByRole("button", { name: "Undo" }).click();
      await expect.poll(() => positionOf(page, labels[0])).toEqual(before[0]);
      expect(await positionOf(page, labels[2])).toEqual(before[2]);
      await expect(page.getByRole("button", { name: "Save diagram" })).toBeDisabled();
    });

    await test.step("Top to bottom, saved, is kept after a reload", async () => {
      await autoArrange(page, "Top to bottom");
      await expect.poll(async () => (await positionOf(page, labels[0])).y < (await positionOf(page, labels[1])).y).toBe(true);
      const stored = page.waitForResponse((r) => r.request().method() === "PUT" && r.url().endsWith("/layout") && r.ok());
      await page.getByRole("button", { name: "Save diagram" }).click();
      await stored;
      const arranged = await Promise.all(labels.map((l) => positionOf(page, l)));
      await page.reload();
      await expect(page.getByLabel(labels[0], { exact: true })).toBeVisible();
      for (const [i, label] of labels.entries()) await expect.poll(() => positionOf(page, label)).toEqual(arranged[i]);
      expect(arranged[0].y).toBeLessThan(arranged[1].y);
      expect(arranged[1].y).toBeLessThan(arranged[2].y);
    });
  });

  test("the state machine editor arranges states along their transitions", async ({ page }) => {
    const { suffix, project, adminHeaders } = await setUpOrg(page, "ArchArrangeSm", true, "System Architecture");
    const arch = `${API}/api/v1/projects/${project.id}/modules/architecture`;
    const elementId = await createElement(page.request, arch, adminHeaders, `Gateway ${suffix}`);
    const created = await page.request.post(`${arch}/state-machine-diagrams`, { headers: adminHeaders, data: { name: `Modes ${suffix}`, element_id: elementId } });
    expect(created.ok(), await created.text()).toBeTruthy();
    const diagram = await created.json();
    let version = diagram.version;
    const ids: Record<string, string> = {};
    for (const [name, x, y] of [["Idle", 500, 300], ["Running", 0, 0]] as const) {
      const added = await page.request.post(`${arch}/state-machine-diagrams/${diagram.id}/states`, {
        headers: adminHeaders, data: { version, name, kind: "state", x, y, width: 160, height: 64 },
      });
      expect(added.ok(), await added.text()).toBeTruthy();
      const body = await added.json();
      ids[name] = body.id;
      version = body.state_machine_diagram_version;
    }
    const linked = await page.request.post(`${arch}/state-machine-diagrams/${diagram.id}/transitions`, {
      headers: adminHeaders, data: { version, source_state_id: ids.Idle, target_state_id: ids.Running, event: "start" },
    });
    expect(linked.ok(), await linked.text()).toBeTruthy();

    await page.goto(`/projects/${project.id}/modules/architecture/state-machine-diagrams/${diagram.id}`);
    await expect(page.getByLabel("Idle, node", { exact: true })).toBeVisible();
    await autoArrange(page, "Top to bottom");
    await expect.poll(async () => (await positionOf(page, "Idle, node")).y < (await positionOf(page, "Running, node")).y).toBe(true);
    const stored = page.waitForResponse((r) => r.request().method() === "PUT" && r.url().endsWith("/layout") && r.ok());
    await page.getByRole("button", { name: "Save diagram" }).click();
    await stored;
    const arranged = await positionOf(page, "Running, node");
    await page.reload();
    await expect(page.getByLabel("Running, node", { exact: true })).toBeVisible();
    await expect.poll(() => positionOf(page, "Running, node")).toEqual(arranged);
  });
});
