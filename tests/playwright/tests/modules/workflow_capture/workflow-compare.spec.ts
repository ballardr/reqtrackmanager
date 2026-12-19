import { type APIRequestContext, expect, test } from "@playwright/test";

import {
  apiHeaders, deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD, SERVER_ADMIN_LOGIN,
} from "../../e2e-workflows/helpers";

/**
 * Job to be done: a process owner reads two workflows of a project side by side. The Compare page takes the workflows to read
 * from its address, offers every workflow of the project to add or remove, and shows the purpose of each reading.
 * Each test builds its own organisation through the API and deletes it afterwards, so it runs alone, repeated or in any order.
 */
const API = "http://localhost:8000/api/v1";

async function post<T>(request: APIRequestContext, headers: Record<string, string>, path: string, data: unknown): Promise<T> {
  const response = await request.post(`${API}${path}`, { headers, data });
  expect(response.ok(), `POST ${path}: ${response.status()}`).toBeTruthy();
  return (response.status() === 204 ? undefined : await response.json()) as T;
}

test.describe("Workflow Capture: compare workflows", () => {
  installCleanupHook();

  test("the Compare page reads two workflows side by side and a third can be added", async ({ page, request }) => {
    const suffix = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const admin = await apiHeaders(request, SERVER_ADMIN_LOGIN.email, SERVER_ADMIN_LOGIN.password);
    const org = await post<{ id: string }>(request, admin, "/orgs", { name: `E2E Workflow Compare ${suffix}` });
    deleteOrgOnCleanup({ id: org.id });
    const email = `e2e-workflow-compare-${suffix}@example.com`;
    await post(request, admin, `/orgs/${org.id}/users`, {
      email, display_name: "E2E Workflow Compare Admin", password: PASSWORD, role: "org_admin",
    });
    const headers = await apiHeaders(request, email);
    const enabled = await request.put(`${API}/orgs/${org.id}/modules/workflow_capture`, { headers, data: { enabled: true } });
    expect(enabled.ok()).toBeTruthy();
    const project = await post<{ id: string }>(request, headers, "/projects", {
      organization_id: org.id, name: `Workflow compare project ${suffix}`, summary: "",
    });
    const base = `/projects/${project.id}/modules/workflow_capture`;
    const made: { id: string; title: string }[] = [];
    for (const [title, purpose] of [
      ["Inspect a turbine", "Record the condition of the blades."],
      ["Service a turbine", "Replace the worn bearings."],
      ["Retire a turbine", "Remove it from the register."],
    ]) {
      made.push(await post<{ id: string; title: string }>(request, headers, `${base}/workflows`, { title, purpose }));
    }

    await loginAs(page, email, PASSWORD);

    await test.step("with no workflow chosen the page asks for two to four", async () => {
      await page.goto(`${base}/compare`);
      await expect(page).toHaveURL(new RegExp(`${base}/compare$`));
      await expect(page.getByRole("heading", { name: "Compare workflows" })).toBeVisible();
      await expect(page.getByText("Choose two to four workflows to compare them.")).toBeVisible();
    });

    await test.step("two workflows chosen from the address are read side by side", async () => {
      await page.goto(`${base}/compare?reading=${made[0].id}&reading=${made[1].id}`);
      await expect(page.getByRole("checkbox", { name: new RegExp(made[0].title) })).toBeChecked();
      await expect(page.getByRole("checkbox", { name: new RegExp(made[1].title) })).toBeChecked();
      await expect(page.getByRole("checkbox", { name: new RegExp(made[2].title) })).not.toBeChecked();
      await expect(page.getByText("Record the condition of the blades.")).toBeVisible();
      await expect(page.getByText("Replace the worn bearings.")).toBeVisible();
    });

    await test.step("choosing a third workflow adds its reading and writes it to the address", async () => {
      // The address is written through the router, which commits after the click, so the state is awaited, not read at once.
      await page.getByRole("checkbox", { name: new RegExp(made[2].title) }).click();
      await expect(page.getByRole("checkbox", { name: new RegExp(made[2].title) })).toBeChecked();
      await expect(page.getByText("Remove it from the register.")).toBeVisible();
      await expect(page).toHaveURL(new RegExp(`reading=${made[2].id}`));
    });
  });
});
