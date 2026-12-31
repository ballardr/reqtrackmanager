import { expect, test } from "@playwright/test";

import { createDisposableProject, installCleanupHook, loginAs, PERSONAS } from "./helpers";

// Archives this file's disposable projects after each test (see createDisposableProject).
installCleanupHook();

/**
 * Job to be done: record that an action passed or failed for a requirement it serves, then take the result back to
 * "Not recorded". The Results card on the action's page offers the result as a choice per requirement; choosing Not
 * recorded clears the result and its note, and each change ends in a toast.
 */
const API = "http://localhost:8000/api/v1";

test.describe("action results", () => {
  test("a recorded result is cleared by choosing Not recorded", async ({ page }) => {
    const email = PERSONAS.orgAdminAlphaBeta.email;
    const project = await createDisposableProject(page.request, email, "E2E Action Result");
    const base = `${API}/projects/${project.projectId}`;
    const requirement = await (await page.request.post(`${base}/requirements`, {
      headers: project.headers,
      data: { name: `E2E Result Req ${Date.now()}`, component_id: project.components[0].id, category_id: project.categories[0].id },
    })).json();
    const actionTypes = await (await page.request.get(`${base}/action-types`, { headers: project.headers })).json();
    const action = await (await page.request.post(`${base}/actions`, {
      headers: project.headers, data: { title: `E2E Result Action ${Date.now()}`, action_type_id: actionTypes[0].id },
    })).json();
    const linked = await page.request.post(`${base}/requirements/${requirement.id}/actions`, {
      headers: project.headers, data: { action_id: action.id },
    });
    expect(linked.ok(), await linked.text()).toBeTruthy();
    const resultName = `Result for ${requirement.unique_code} ${requirement.name}`;
    const storedResults = async () => (await (await page.request.get(`${base}/actions/${action.id}`, { headers: project.headers })).json()).results;

    await loginAs(page, email);
    await page.goto(`/projects/${project.projectId}/actions/${action.id}`);

    await test.step("choosing Passed records the result and says so", async () => {
      await page.getByLabel(resultName).selectOption({ label: "Passed" });
      await expect(page.getByText("Result recorded.")).toBeVisible();
      await expect.poll(async () => (await storedResults()).length).toBe(1);
    });

    await test.step("choosing Not recorded clears it, says so and removes it on the server", async () => {
      await page.getByLabel(resultName).selectOption({ label: "Not recorded" });
      await expect(page.getByText("Result cleared.")).toBeVisible();
      await expect(page.getByLabel(resultName)).toHaveValue("none");
      await expect.poll(async () => (await storedResults()).length).toBe(0);
    });
  });
});
