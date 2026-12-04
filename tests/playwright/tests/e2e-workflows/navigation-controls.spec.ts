import { expect, test } from "@playwright/test";

import { apiHeaders, installCleanupHook, loginAs, onCleanup, PERSONAS } from "./helpers";

// Archives this file's disposable projects after each test.
installCleanupHook();

/**
 * Job to be done: a person always knows where they are in a tree of nested projects and how to go back, with one
 * control for each job (the project trail, the back link, the return link, the title switcher).
 *
 * Covers: the trail above every page of a nested project (links to the ancestors, the project last, nothing for a
 * top-level project), the back link on a sign-in page, and the title switcher beside a project's name.
 */
const API = "http://localhost:8000/api/v1";

test.describe("navigation controls", () => {
  test("a nested project shows its trail above every page and a top-level project shows none", async ({ page }) => {
    const email = PERSONAS.orgAdminAlphaBeta.email;
    const headers = await apiHeaders(page.request, email);
    const orgs: { id: string }[] = await (await page.request.get(`${API}/orgs`, { headers })).json();
    const suffix = Date.now();
    const create = async (name: string, extra: object) => {
      const resp = await page.request.post(`${API}/projects`, { headers, data: { organization_id: orgs[0].id, name, summary: "", ...extra } });
      expect(resp.ok()).toBeTruthy();
      const body: { id: string } = await resp.json();
      onCleanup(async (cleanupRequest) => {
        await cleanupRequest.post(`${API}/projects/${body.id}/archive`, { headers: await apiHeaders(cleanupRequest, email) });
      });
      return body.id;
    };
    const parentName = `E2E Trail Parent ${suffix}`;
    const childName = `E2E Trail Child ${suffix}`;
    const parentId = await create(parentName, { can_be_parent: true });
    const childId = await create(childName, { parent_project_id: parentId });

    await loginAs(page, email);

    await test.step("the child's overview and a deeper page show the trail once, ending in the project's name", async () => {
      for (const path of [`/projects/${childId}`, `/projects/${childId}/history`]) {
        await page.goto(path);
        const trail = page.getByRole("navigation", { name: "Project trail" });
        await expect(trail).toHaveCount(1);
        await expect(trail.getByRole("link", { name: parentName, exact: true })).toHaveAttribute("href", `/projects/${parentId}`);
        await expect(trail.getByText(childName, { exact: true })).toHaveAttribute("aria-current", "page");
      }
    });

    await test.step("following the trail opens the parent, which has no trail of its own", async () => {
      await page.goto(`/projects/${childId}`);
      await page.getByRole("navigation", { name: "Project trail" }).getByRole("link", { name: parentName, exact: true }).click();
      await expect(page).toHaveURL(new RegExp(`/projects/${parentId}$`));
      await expect(page.getByRole("heading", { level: 1, name: parentName })).toBeVisible();
      await expect(page.getByRole("navigation", { name: "Project trail" })).toHaveCount(0);
    });

    await test.step("the project name has one switcher beside it", async () => {
      await page.goto(`/projects/${childId}`);
      await expect(page.getByRole("button", { name: "Switch project" })).toHaveCount(1);
    });
  });

  test("a sign-in page leads back with the same control as a record page", async ({ page }) => {
    await page.goto("/forgot-password");
    await page.getByRole("link", { name: "← Sign in", exact: true }).click();
    await expect(page).toHaveURL(/\/login/);
  });
});
