import { expect, test, type APIRequestContext, type Locator, type Page } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API = "http://localhost:8000";

type Headers = Record<string, string>;

/** A box's attach point (a hidden point keeps its size and stays in the page, so it can be measured when not drawn). */
const pointOf = (page: Page, label: string, point: string): Locator =>
  page.getByLabel(label, { exact: true }).locator(`.react-flow__handle[data-handleid="${point}"]`);

/** The centre of a locator on the screen. */
async function centreOf(locator: Locator): Promise<{ x: number; y: number }> {
  const box = (await locator.boundingBox())!;
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

/** Waits until the opening fit has finished moving the view, so a point measured now is where it stays. */
async function viewSettled(page: Page) {
  const transform = () => page.locator(".react-flow__viewport").evaluate((el) => (el as HTMLElement).style.transform);
  let last = "";
  await expect.poll(async () => {
    const now = await transform();
    const stable = now !== "" && now === last;
    last = now;
    return stable;
  }, { intervals: [150] }).toBe(true);
}

/** Draws a line with the real mouse: presses `from`'s attach point and releases on `to` (an attach point or a box's body). */
async function draw(page: Page, from: Locator, to: Locator) {
  await viewSettled(page);
  const origin = await centreOf(from);
  await page.mouse.move(origin.x - 12, origin.y, { steps: 4 });
  await page.mouse.move(origin.x, origin.y);
  await page.mouse.down();
  const end = await centreOf(to);
  await page.mouse.move(end.x, end.y, { steps: 12 });
  await page.mouse.up();
}

/** Creates an active element through the API (setup) and returns its id. */
async function createElement(request: APIRequestContext, base: string, headers: Headers, name: string): Promise<string> {
  const types = await (await request.get(`${base}/element-types`, { headers })).json();
  const created = await request.post(`${base}/elements`, { headers, data: { name, element_type_id: types[0].id, activate: true } });
  expect(created.ok(), await created.text()).toBeTruthy();
  return (await created.json()).id;
}

/**
 * Job to be done: where an architect draws a line is a deliberate choice. A line drawn from one attach point to another keeps
 * both ends where they were drawn, and one released on a box's body keeps the end it started from and leaves the other
 * automatic, in the block diagram and the state machine editor, with nothing left unsaved.
 *
 * Disposable org, admin and project via `setUpOrg` with System Architecture on; elements, states and diagrams are created
 * through the API as setup, the behaviour under test through the UI.
 */
test.describe("System Architecture: drawn line ends are kept", () => {
  test("a block diagram line keeps both drawn ends, stored with the layout at once", async ({ page }) => {
    const { suffix, project, adminHeaders } = await setUpOrg(page, "ArchDrawn", true, "System Architecture");
    const arch = `${API}/api/v1/projects/${project.id}/modules/architecture`;
    const a = await createElement(page.request, arch, adminHeaders, `Alpha ${suffix}`);
    const b = await createElement(page.request, arch, adminHeaders, `Bravo ${suffix}`);
    const created = await page.request.post(`${arch}/diagrams`, { headers: adminHeaders, data: { name: `Drawn ${suffix}`, activate: true } });
    expect(created.ok(), await created.text()).toBeTruthy();
    const diagram = await created.json();
    const laid = await page.request.put(`${arch}/diagrams/${diagram.id}/layout`, {
      headers: adminHeaders,
      data: { version: diagram.version, placements: [{ element_id: a, x: 0, y: 0 }, { element_id: b, x: 400, y: 0 }], notes: [] },
    });
    expect(laid.ok(), await laid.text()).toBeTruthy();

    await page.goto(`/projects/${project.id}/modules/architecture/diagrams/${diagram.id}`);
    const alpha = `Alpha ${suffix}, node`;
    const bravo = `Bravo ${suffix}, node`;
    await expect(page.getByLabel(bravo, { exact: true })).toBeVisible();

    await test.step("drawing from Alpha's bottom point to Bravo's bottom point creates the connection", async () => {
      await draw(page, pointOf(page, alpha, "bottom"), pointOf(page, bravo, "bottom"));
      await expect(page.getByRole("region", { name: "Selection" })).toBeVisible();
      await expect(page.locator(".react-flow__edge")).toHaveCount(1);
    });

    await test.step("both ends are stored, and the diagram has nothing left to save", async () => {
      await expect(page.getByRole("button", { name: "Save diagram" })).toBeDisabled();
      await expect.poll(async () => {
        const view = await (await page.request.get(`${arch}/diagrams/${diagram.id}/view`, { headers: adminHeaders })).json();
        return view.anchors.map((x: { source_point: string | null; target_point: string | null }) => [x.source_point, x.target_point]);
      }).toEqual([["bottom", "bottom"]]);
    });

    await test.step("a reload draws the line from the same points", async () => {
      await page.reload();
      await expect(page.locator(".react-flow__edge")).toHaveCount(1);
      await expect(page.getByRole("button", { name: "Save diagram" })).toBeDisabled();
    });
  });

  test("a state machine transition keeps its drawn ends, and one released on a state's body leaves that end automatic", async ({ page }) => {
    const { suffix, project, adminHeaders } = await setUpOrg(page, "ArchDrawnSm", true, "System Architecture");
    const arch = `${API}/api/v1/projects/${project.id}/modules/architecture`;
    const elementId = await createElement(page.request, arch, adminHeaders, `Gateway ${suffix}`);
    const made = await page.request.post(`${arch}/state-machine-diagrams`, { headers: adminHeaders, data: { name: `Modes ${suffix}`, element_id: elementId } });
    expect(made.ok(), await made.text()).toBeTruthy();
    let diagram = await made.json();
    for (const [name, x] of [["Idle", 0], ["Running", 400], ["Stopped", 800]] as const) {
      const added = await page.request.post(`${arch}/state-machine-diagrams/${diagram.id}/states`, {
        headers: adminHeaders, data: { version: diagram.version, name, kind: "state", x, y: 0, width: 160, height: 64 },
      });
      expect(added.ok(), await added.text()).toBeTruthy();
      diagram = await (await page.request.get(`${arch}/state-machine-diagrams/${diagram.id}`, { headers: adminHeaders })).json();
    }

    await page.goto(`/projects/${project.id}/modules/architecture/state-machine-diagrams/${diagram.id}`);
    await expect(page.getByLabel("Stopped, node", { exact: true })).toBeVisible();
    const transitions = async (): Promise<[string | null, string | null][]> => {
      const model = await (await page.request.get(`${arch}/state-machine-diagrams/${diagram.id}/model`, { headers: adminHeaders })).json();
      return model.transitions.map((t: { source_point: string | null; target_point: string | null }) => [t.source_point, t.target_point]);
    };

    await test.step("drawing from Idle's bottom point to Running's left point keeps both ends", async () => {
      await draw(page, pointOf(page, "Idle, node", "bottom"), pointOf(page, "Running, node", "left"));
      await expect.poll(transitions).toEqual([["bottom", "left"]]);
      await expect(page.getByRole("button", { name: "Save diagram" })).toBeDisabled();
    });

    await test.step("releasing on Stopped's body keeps the start and leaves the other end automatic", async () => {
      await draw(page, pointOf(page, "Running, node", "bottom"), page.getByLabel("Stopped, node", { exact: true }));
      await expect.poll(transitions).toEqual(expect.arrayContaining([["bottom", "left"], ["bottom", null]]));
      await expect(page.getByRole("button", { name: "Save diagram" })).toBeDisabled();
    });
  });
});
