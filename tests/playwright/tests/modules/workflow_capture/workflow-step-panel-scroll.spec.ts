import { type APIRequestContext, expect, type Page, test } from "@playwright/test";

import { apiHeaders, deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD, SERVER_ADMIN_LOGIN } from "../../e2e-workflows/helpers";

/**
 * Job to be done: a person opens a step of a long outline (from its address or by clicking its name) and the side panel
 * shows beside the page without the page moving: the application's header and navigation rail stay in place, the
 * page's cards stay where they were, and closing the panel returns to the same page.
 */
const API = "http://localhost:8000/api/v1";
const STEP_COUNT = 40;

interface World {
  email: string;
  projectId: string;
  workflowId: string;
  lastStepId: string;
}

async function post<T>(request: APIRequestContext, headers: Record<string, string>, path: string, data: unknown): Promise<T> {
  const response = await request.post(`${API}${path}`, { headers, data });
  expect(response.ok(), `POST ${path}: ${response.status()}`).toBeTruthy();
  return (await response.json()) as T;
}

/** An organisation with the module on, its administrator and a project workflow whose outline is long enough to scroll. */
async function buildLongWorkflow(request: APIRequestContext): Promise<World> {
  const suffix = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
  const admin = await apiHeaders(request, SERVER_ADMIN_LOGIN.email, SERVER_ADMIN_LOGIN.password);
  const org = await post<{ id: string }>(request, admin, "/orgs", { name: `E2E Step Panel ${suffix}` });
  deleteOrgOnCleanup({ id: org.id });
  const email = `e2e-step-panel-${suffix}@example.com`;
  await post(request, admin, `/orgs/${org.id}/users`, {
    email, display_name: "E2E Step Panel Admin", password: PASSWORD, role: "org_admin",
  });
  const headers = await apiHeaders(request, email);
  const enabled = await request.put(`${API}/orgs/${org.id}/modules/workflow_capture`, { headers, data: { enabled: true } });
  expect(enabled.ok()).toBeTruthy();
  const project = await post<{ id: string }>(request, headers, "/projects", {
    organization_id: org.id, name: `Step panel project ${suffix}`, summary: "",
  });
  const base = `/projects/${project.id}/modules/workflow_capture`;
  const workflow = await post<{ id: string }>(request, headers, `${base}/workflows`, {
    title: "Inspect a fleet", purpose: "A long outline.",
  });
  let last = "";
  for (let n = 1; n <= STEP_COUNT; n += 1) {
    const step = await post<{ id: string }>(request, headers, `${base}/workflows/${workflow.id}/steps`, {
      name: `Step number ${n}`, step_type: "manual_task",
    });
    last = step.id;
  }
  return { email, projectId: project.id, workflowId: workflow.id, lastStepId: last };
}

/** Where the page's fixed and sticky chrome sits, and how far the document has scrolled. */
async function frame(page: Page) {
  return page.evaluate(() => {
    const top = (selector: string) => document.querySelector(selector)?.getBoundingClientRect().top ?? null;
    return {
      scrollY: window.scrollY,
      bodyScrollTop: document.body.scrollTop,
      htmlScrollTop: document.documentElement.scrollTop,
      header: top(".app-header"),
      rail: top(".nav-rail"),
    };
  });
}

test.describe("opening a step of a long outline", () => {
  installCleanupHook();
  test.use({ viewport: { width: 1280, height: 800 } });

  test("from its address keeps the header, the rail and the page in place, and closing returns to the page", async ({ page, request }) => {
    const world = await buildLongWorkflow(request);
    await loginAs(page, world.email);
    const address = `/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}?tab=outline`;
    await page.goto(address);
    await expect(page.getByRole("table", { name: "Steps" }).getByText("Step number 40")).toBeVisible();
    const before = await frame(page);

    await page.goto(`${address}&step=${world.lastStepId}`);
    const panel = page.getByRole("dialog", { name: /^Step / });
    await expect(panel).toBeVisible();
    const during = await frame(page);
    expect(during.header).toBe(before.header);
    expect(during.rail).toBe(before.rail);
    expect(during.scrollY).toBe(0);
    expect(during.bodyScrollTop).toBe(0);
    await expect(page.locator(".record-header h1")).toBeInViewport();
    await expect(page.getByRole("tab", { name: "Outline" })).toBeInViewport();

    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();
    await expect(page.getByRole("table", { name: "Steps" }).getByText("Selected step")).toBeInViewport();
  });

  test("by a click on a step of a scrolled page leaves the page where it was, before and after the panel", async ({ page, request }) => {
    const world = await buildLongWorkflow(request);
    await loginAs(page, world.email);
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}?tab=outline`);
    const step = page.getByRole("table", { name: "Steps" }).getByRole("button", { name: "Step number 20", exact: true });
    await step.scrollIntoViewIfNeeded();
    await page.mouse.wheel(0, 300);
    await expect.poll(async () => (await frame(page)).scrollY).toBeGreaterThan(0);
    const before = await frame(page);

    await step.click();
    const panel = page.getByRole("dialog", { name: /^Step / });
    await expect(panel).toBeVisible();
    const during = await frame(page);
    expect(during.scrollY).toBe(before.scrollY);
    expect(during.header).toBe(before.header);
    expect(during.rail).toBe(before.rail);
    await expect(step).toBeInViewport();

    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();
    expect((await frame(page)).scrollY).toBe(before.scrollY);
    await expect(step).toBeInViewport();
  });

  test("keeps the Links panel below the application header while the page scrolls", async ({ page, request }) => {
    const world = await buildLongWorkflow(request);
    await loginAs(page, world.email);
    await page.setViewportSize({ width: 1440, height: 800 });
    await page.goto(`/projects/${world.projectId}/modules/workflow_capture/${world.workflowId}?tab=outline`);
    await expect(page.getByRole("table", { name: "Steps" }).getByText("Step number 40")).toBeVisible();
    await page.mouse.move(600, 500);
    await page.mouse.wheel(0, 900);
    await expect.poll(async () => (await frame(page)).scrollY).toBeGreaterThan(0);

    const geometry = await page.evaluate(() => {
      const aside = document.querySelector(".detail-layout__aside")!.getBoundingClientRect();
      const tab = document.querySelector(".detail-layout__aside [role='tab']")!.getBoundingClientRect();
      const hit = document.elementFromPoint(tab.left + tab.width / 2, tab.top + tab.height / 2);
      return {
        asideTop: aside.top, asideBottom: aside.bottom, headerBottom: document.querySelector(".app-header")!.getBoundingClientRect().bottom,
        innerHeight: window.innerHeight, tabIsHit: Boolean(hit?.closest("[role='tab']")),
      };
    });
    expect(geometry.asideTop).toBeGreaterThanOrEqual(geometry.headerBottom);
    expect(geometry.asideBottom).toBeLessThanOrEqual(geometry.innerHeight);
    expect(geometry.tabIsHit).toBe(true);
  });
});
