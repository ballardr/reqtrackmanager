import { expect, type Locator, type Page, test } from "@playwright/test";

import { API_BASE_URL, setUpOrg } from "../modules/stakeholders/helpers";
import { installCleanupHook, selectProjectAdminGroup } from "./helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: a person puts a list in the order they want in one action, whatever the distance, with the drag handle at
 * the start of each row. A move is one request, stays after a reload and changes nothing else about the row.
 *
 * Covers: a project's requirement types dragged from last to first (one request, sources unchanged) and moved with the
 * keyboard or a finger, and requirements dragged within their component and category, with the handle unavailable while the list is sorted.
 *
 * Disposable org, admin and project per test; records are created through the API.
 */

/** Drags a row's handle to the top edge of another row, with the steps a pointer makes. */
async function dragAbove(page: Page, handle: Locator, target: Locator): Promise<void> {
  await handle.scrollIntoViewIfNeeded();
  const from = (await handle.boundingBox())!;
  const to = (await target.boundingBox())!;
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
  await page.mouse.down();
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2 - 12, { steps: 3 });
  await page.mouse.move(to.x + 20, to.y + 2, { steps: 8 });
  await page.mouse.up();
}

test.describe("Order of rows", () => {
  test("a project's requirement type is dragged to the front in one request and keeps its source", async ({ page }) => {
    const { project, adminHeaders } = await setUpOrg(page, "RowOrderTypes");
    const url = `${API_BASE_URL}/api/v1/projects/${project.id}/requirement-types`;
    const read = async (): Promise<{ name: string; source: string }[]> =>
      ((await (await page.request.get(url, { headers: adminHeaders })).json()) as { name: string; source: string }[]).map(({ name, source }) => ({ name, source }));
    const before = await read();
    expect(before.length).toBeGreaterThan(2);
    const last = before[before.length - 1].name;

    await page.goto(`/projects/${project.id}/admin`);
    await selectProjectAdminGroup(page, "Fields & actions");
    const list = page.locator(".definition-grid", { has: page.getByRole("button", { name: `Move ${last}`, exact: true }) });
    await expect(list).toBeVisible();
    const moves: string[] = [];
    page.on("request", (r) => { if (r.method() !== "GET" && r.url().includes("/requirement-types")) moves.push(`${r.method()} ${r.postData()}`); });

    await test.step("drag from last to first", async () => {
      await dragAbove(page, list.getByRole("button", { name: `Move ${last}`, exact: true }), list.getByRole("button", { name: `Move ${before[0].name}`, exact: true }));
      await expect(page.getByText(`Moved ${last} to position 1.`)).toBeVisible();
      expect(moves).toEqual(['POST {"position":1}']);
      expect(await read()).toEqual([before[before.length - 1], ...before.slice(0, -1)]);
    });

    await test.step("the keyboard puts it back at the end", async () => {
      const handle = list.getByRole("button", { name: `Move ${last}`, exact: true });
      await handle.focus();
      await page.keyboard.press("Space");
      await expect(page.locator("[data-reorder-live]", { hasText: `Picked up ${last}.` })).toHaveCount(1);
      for (let step = 1; step < before.length; step += 1) await page.keyboard.press("ArrowDown");
      await page.keyboard.press("Space");
      await expect(page.getByText(`Moved ${last} to position ${before.length}.`)).toBeVisible();
      await expect.poll(read).toEqual(before);
    });
  });

  test("a finger that rests on the handle drags the row, and a swipe over it does not", async ({ page }) => {
    const { project, adminHeaders } = await setUpOrg(page, "RowOrderTouch");
    const url = `${API_BASE_URL}/api/v1/projects/${project.id}/requirement-types`;
    const read = async (): Promise<string[]> => ((await (await page.request.get(url, { headers: adminHeaders })).json()) as { name: string }[]).map((t) => t.name);
    const before = await read();
    const last = before[before.length - 1];
    await page.goto(`/projects/${project.id}/admin`);
    await selectProjectAdminGroup(page, "Fields & actions");
    const handleOf = (name: string) => page.getByRole("button", { name: `Move ${name}`, exact: true });
    await handleOf(last).scrollIntoViewIfNeeded();
    const from = (await handleOf(last).boundingBox())!;
    const to = (await handleOf(before[0]).boundingBox())!;
    const [x, y] = [from.x + from.width / 2, from.y + from.height / 2];

    // Real touch input: the browser itself turns it into touch and pointer events, and decides whether it scrolls.
    const touch = await page.context().newCDPSession(page);
    const send = (type: "touchStart" | "touchMove" | "touchEnd", atY = y) =>
      touch.send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x, y: atY }] });
    const chip = page.locator(".row-reorder__chip");

    await test.step("a swipe lifts nothing", async () => {
      await send("touchStart");
      await send("touchMove", y - 40);
      await send("touchEnd");
      await expect(chip).toHaveCount(0);
      expect(await read()).toEqual(before);
    });

    await test.step("a rest lifts the row, and the drop places it", async () => {
      const box = (await handleOf(last).boundingBox())!;
      const start = box.y + box.height / 2;
      const target = to.y + (box.y - from.y) + 2;
      await send("touchStart", start);
      await expect(chip).toBeVisible();
      for (let step = 1; step <= 6; step += 1) await send("touchMove", start + ((target - start) * step) / 6);
      await send("touchEnd");
      await expect(page.getByText(`Moved ${last} to position 1.`)).toBeVisible();
      await expect.poll(read).toEqual([last, ...before.slice(0, -1)]);
    });
  });

  test("a requirement is dragged within its category, and not while the list is sorted by a heading", async ({ page }) => {
    const { suffix, project, adminHeaders } = await setUpOrg(page, "RowOrderReqs");
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}`;
    const component = await (await page.request.post(`${base}/components`, { headers: adminHeaders, data: { name: "Software", prefix: "SW" } })).json();
    const category = await (await page.request.post(`${base}/categories`, {
      headers: adminHeaders, data: { name: "Performance", prefix: "PERF", component_id: component.id },
    })).json();
    const names = ["Alpha", "Bravo", "Charlie"].map((n) => `${n} ${suffix}`);
    for (const name of names) {
      const created = await page.request.post(`${base}/requirements`, { headers: adminHeaders, data: { name, component_id: component.id, category_id: category.id } });
      expect(created.ok(), await created.text()).toBeTruthy();
    }

    await page.goto(`/projects/${project.id}/requirements`);
    await page.getByRole("button", { name: "List view" }).click();
    const table = page.getByRole("table", { name: "Requirements" });
    const handleOf = (name: string) => table.getByRole("button", { name: `Move ${name}`, exact: true });
    const shown = () => table.getByRole("link", { name: new RegExp(suffix) }).allTextContents();
    await expect(handleOf(names[2])).toBeVisible();
    expect(await shown()).toEqual(names);

    await dragAbove(page, handleOf(names[2]), table.getByRole("row").filter({ hasText: names[0] }));
    await expect(page.getByText(`Moved ${names[2]} to position 1.`)).toBeVisible();
    await expect.poll(shown).toEqual([names[2], names[0], names[1]]);
    await page.reload();
    await expect(handleOf(names[2])).toBeVisible();
    expect(await shown()).toEqual([names[2], names[0], names[1]]);

    await table.getByRole("button", { name: "Name", exact: true }).click();
    const blocked = table.getByRole("button", { name: `Move ${names[0]}: Sort by component and category to change the order.` });
    await expect(blocked).toHaveAttribute("aria-disabled", "true");
    await blocked.focus();
    await expect(page.getByRole("tooltip")).toHaveText(`Move ${names[0]}: Sort by component and category to change the order.`);
  });
});
