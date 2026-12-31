import { expect, test, type APIRequestContext, type Locator, type Page } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API = "http://localhost:8000";

type Headers = Record<string, string>;

const pointOf = (page: Page, label: string, point: string): Locator =>
  page.getByLabel(label, { exact: true }).locator(`.react-flow__handle[data-handleid="${point}"]`);

async function centreOf(locator: Locator): Promise<{ x: number; y: number }> {
  const box = (await locator.boundingBox())!;
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

/** Waits until the opening fit has finished moving the view. */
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

/** Presses `from` and moves to `to`, returning the release step so the caller can time what follows it. */
async function drawUntilRelease(page: Page, from: Locator, to: Locator): Promise<() => Promise<void>> {
  await viewSettled(page);
  const origin = await centreOf(from);
  await page.mouse.move(origin.x - 12, origin.y, { steps: 4 });
  await page.mouse.move(origin.x, origin.y);
  await page.mouse.down();
  const end = await centreOf(to);
  await page.mouse.move(end.x, end.y, { steps: 12 });
  return () => page.mouse.up();
}

async function createElement(request: APIRequestContext, base: string, headers: Headers, name: string, typeId: string): Promise<string> {
  const created = await request.post(`${base}/elements`, { headers, data: { name, element_type_id: typeId, activate: true } });
  expect(created.ok(), await created.text()).toBeTruthy();
  return (await created.json()).id;
}

/**
 * The longest a drawn line may take to show after the create response (milliseconds). Past the response the cost is the
 * browser laying out and painting the boxes, which grows with the diagram; waiting for reads of the diagram would exceed
 * both figures.
 */
const LINE_BUDGET_MS = { small: 150, large: 250 } as const;

/** The frame interval of an idle 60 Hz display, in milliseconds. */
const IDLE_FRAME_MS = 1000 / 60;

/**
 * How many times slower than an idle machine this page is producing frames right now (at least 1): the median
 * interval of twenty animation frames over the idle interval. A busy host stretches every frame, so the budget above
 * is scaled by it; a slower drawing path still exceeds the scaled budget.
 */
async function slowdown(page: Page): Promise<number> {
  const median = await page.evaluate(() => new Promise<number>((resolve) => {
    const stamps: number[] = [];
    const tick = (now: number) => {
      stamps.push(now);
      if (stamps.length > 20) {
        const gaps = stamps.slice(1).map((t, i) => t - stamps[i]).sort((a, b) => a - b);
        resolve(gaps[Math.floor(gaps.length / 2)]);
      } else requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }));
  return Math.max(1, median / IDLE_FRAME_MS);
}

/**
 * Job to be done: an architect who joins two elements sees the line at once. The line is drawn from the create response,
 * with no save of the diagram first when nothing is unsaved, no read of the diagram before it shows and no wait for the
 * Selection card; the budget holds for a small and for a large diagram.
 *
 * Disposable org, admin and project via `setUpOrg` with System Architecture on; the elements, connections and diagram are
 * created through the API as setup, the behaviour under test through the UI.
 */
for (const [label, elementCount] of [["small", 2], ["large", 60]] as const) {
  test(`System Architecture: a drawn connection shows at once on a ${label} diagram`, async ({ page }) => {
    test.setTimeout(240_000);
    const { suffix, project, adminHeaders } = await setUpOrg(page, `ArchSpeed${label}`, true, "System Architecture");
    const arch = `${API}/api/v1/projects/${project.id}/modules/architecture`;
    const types = await (await page.request.get(`${arch}/element-types`, { headers: adminHeaders })).json();
    const kinds = await (await page.request.get(`${arch}/connection-types`, { headers: adminHeaders })).json();
    const ids: string[] = [];
    for (let i = 0; i < elementCount; i++) ids.push(await createElement(page.request, arch, adminHeaders, `Box ${i} ${suffix}`, types[0].id));
    // Every element but the two to be joined is already connected to its neighbour, so the diagram is not empty of lines.
    for (let i = 2; i + 1 < ids.length; i++) {
      const joined = await page.request.post(`${arch}/connections`, {
        headers: adminHeaders,
        data: { connection_type_id: kinds[0].id, source_element_id: ids[i], target_element_id: ids[i + 1], name: "", protocol: "", description: "", activate: false },
      });
      expect(joined.ok(), await joined.text()).toBeTruthy();
    }
    const made = await page.request.post(`${arch}/diagrams`, { headers: adminHeaders, data: { name: `Speed ${suffix}`, activate: true } });
    expect(made.ok(), await made.text()).toBeTruthy();
    const diagram = await made.json();
    const placements = ids.map((id, i) => ({ element_id: id, x: (i % 10) * 300, y: Math.floor(i / 10) * 200 }));
    const laid = await page.request.put(`${arch}/diagrams/${diagram.id}/layout`, { headers: adminHeaders, data: { version: diagram.version, placements, notes: [] } });
    expect(laid.ok(), await laid.text()).toBeTruthy();

    await page.goto(`/projects/${project.id}/modules/architecture/diagrams/${diagram.id}`);
    const first = `Box 0 ${suffix}, node`;
    const second = `Box 1 ${suffix}, node`;
    await expect(page.getByLabel(second, { exact: true })).toBeVisible();
    const before = await page.locator(".react-flow__edge").count();

    // The browser stamps every moment on one clock: the end of the create response, the first change holding the new line
    // and the first holding its Selection card.
    await page.evaluate((expected) => {
      const w = window as unknown as { __lineAt?: number; __cardAt?: number };
      w.__lineAt = undefined;
      w.__cardAt = undefined;
      const seen = () => document.querySelectorAll(".react-flow__edge").length >= expected;
      const carded = () => [...document.querySelectorAll("h2, h3")].some((heading) => /CON-\d+/.test(heading.textContent ?? ""));
      const watcher = new MutationObserver(() => {
        if (w.__lineAt === undefined && seen()) w.__lineAt = performance.now();
        if (w.__cardAt === undefined && carded()) w.__cardAt = performance.now();
        if (w.__lineAt !== undefined && w.__cardAt !== undefined) watcher.disconnect();
      });
      watcher.observe(document.body, { childList: true, subtree: true });
    }, before + 1);
    const pace = await slowdown(page);
    const release = await drawUntilRelease(page, pointOf(page, first, "bottom"), pointOf(page, second, "bottom"));
    const created = page.waitForResponse((r) => r.url().endsWith("/connections") && r.request().method() === "POST");
    await release();
    expect((await created).status()).toBe(201);
    await expect(page.locator(".react-flow__edge")).toHaveCount(before + 1, { timeout: 10_000 });
    await page.waitForFunction(() => (window as unknown as { __cardAt?: number }).__cardAt !== undefined);
    // Drawing the card takes longer than drawing the line on any machine, so the line never waits for it.
    const lead = await page.evaluate(() => {
      const w = window as unknown as { __lineAt: number; __cardAt: number };
      return w.__cardAt - w.__lineAt;
    });
    expect(lead, "the line shows before the Selection card").toBeGreaterThan(0);
    const shown = await page.evaluate(() => {
      const w = window as unknown as { __lineAt?: number };
      const post = performance.getEntriesByType("resource")
        .filter((e) => e.name.endsWith("/connections"))
        .pop() as PerformanceResourceTiming | undefined;
      return w.__lineAt !== undefined && post ? Math.round(w.__lineAt - post.responseEnd) : NaN;
    });
    expect(shown, "the line shows within the budget of the create response").toBeLessThanOrEqual(LINE_BUDGET_MS[label] * pace);
  });
}
