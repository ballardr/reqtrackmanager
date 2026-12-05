import { expect, test } from "@playwright/test";

import { apiHeaders, createDisposableProject, installCleanupHook, loginAs, PASSWORD, PERSONAS } from "./helpers";

const API = "http://localhost:8000/api/v1";

/**
 * Job to be done: anyone who can see a project opens its Project status page and sees, for each stage and each component's
 * track, how far along it is, when it is expected to finish and whether it is overdue, as a table or a timeline; a project
 * manager moves a stage and sets its dates there, a track's owner (not a manager) only moves their own track.
 *
 * Uses a disposable project (archived by the cleanup hook) and people created for each test: the table or timeline choice
 * is stored per person, so a manager shared with another spec could have it changed between a click and a reload.
 */
test.describe("project stages on the project status page", () => {
  installCleanupHook();

  test("progress, dates and overdue read in both views, and a manager schedules in place", async ({ page }) => {
    test.setTimeout(90_000);
    const adminEmail = PERSONAS.orgAdminAlphaBeta.email;
    const project = await createDisposableProject(page.request, adminEmail, "E2E Delivery Plan");
    const headers = await apiHeaders(page.request, adminEmail);
    const [first] = project.components;
    const stages: { id: string; name: string; phase_id: string }[] =
      await (await page.request.get(`${API}/projects/${project.projectId}/stages`, { headers })).json();
    const workflowPhases: { id: string; name: string }[] = (await (await page.request.get(
      `${API}/projects/${project.projectId}/stage-workflows`, { headers })).json())[0].phases;
    expect((await page.request.put(`${API}/projects/${project.projectId}/component-phases-settings`, { headers, data: { mode: "on" } })).ok()).toBeTruthy();

    // A range that ended long ago on the stage's current phase makes the stage overdue.
    const planned = await page.request.put(`${API}/projects/${project.projectId}/stages/${stages[0].id}/phase-plan`, {
      headers, data: { phase_id: stages[0].phase_id, expected_from: "2020-01-01", expected_to: "2020-02-01" },
    });
    expect(planned.ok()).toBeTruthy();
    expect(workflowPhases.length).toBeGreaterThan(1);
    const managerEmail = `e2e-delivery-manager-${Date.now()}@example.com`;
    const manager = await page.request.post(`${API}/orgs/${project.organizationId}/users`, {
      headers, data: { email: managerEmail, display_name: "E2E Delivery Manager", password: PASSWORD, role: "member" },
    });
    expect(manager.ok()).toBeTruthy();
    const managerId: string = (await manager.json()).user_id;
    expect((await page.request.post(`${API}/projects/${project.projectId}/roles`, { headers, data: { user_id: managerId, role: "project_manager" } })).ok()).toBeTruthy();

    await loginAs(page, managerEmail);
    await page.goto(`/projects/${project.projectId}/stage-phases`);

    await test.step("the page is in the navigation because the project has stages, titled Project stages", async () => {
      await expect(page.getByRole("link", { name: "Project status" })).toBeVisible();
      await expect(page.getByRole("heading", { name: "Project status", level: 1 })).toBeVisible();
      await expect(page.getByRole("heading", { name: "Project stages" })).toBeVisible();
    });

    await test.step("the table shows progress, the expected range and an overdue badge", async () => {
      const stageTable = page.getByRole("table", { name: "Status by stage" });
      await expect(stageTable.getByRole("columnheader", { name: "Progress" })).toBeVisible();
      await expect(stageTable.getByRole("columnheader", { name: "Current status dates" })).toBeVisible();
      await expect(stageTable.getByRole("columnheader", { name: "Whole stage dates" })).toBeVisible();
      await expect(stageTable.getByText("Overdue", { exact: true })).toBeVisible();
      await expect(stageTable.getByText(/^Step 1 of \d+$/).first()).toBeVisible();
    });

    await test.step("the timeline draws the same rows and the choice is kept on reload", async () => {
      await page.getByRole("button", { name: "Timeline view" }).click();
      await expect(page.getByRole("list", { name: "Delivery timeline" }).first()).toBeVisible();
      await expect(page.getByRole("list", { name: "Delivery timeline" }).first().getByText("Overdue", { exact: true })).toBeVisible();
      await page.waitForLoadState("networkidle");
      await page.reload();
      await expect(page.getByRole("list", { name: "Delivery timeline" }).first()).toBeVisible();
      await page.getByRole("button", { name: "Table view" }).click();
      await expect(page.getByRole("table", { name: "Status by stage" })).toBeVisible();
    });

    await test.step("a manager sets the dates of every status of a track at once", async () => {
      await page.getByRole("button", { name: `Set whole stage dates for ${first.name} in ${stages[0].name}` }).click();
      await expect(page.getByRole("dialog", { name: `Expected dates: ${first.name}, ${stages[0].name}` })).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog")).toHaveCount(0);
      await page.getByRole("button", { name: `Set expected dates for ${first.name} in ${stages[0].name}` }).click();
      const dialog = page.getByRole("dialog");
      for (const [index, start, end] of [[0, "2099-01-01", "2099-02-01"], [1, "2099-03-01", "2099-04-01"]] as const) {
        await dialog.getByLabel(`Expected start of ${workflowPhases[index].name}`, { exact: true }).fill(start);
        await dialog.getByLabel(`Expected end of ${workflowPhases[index].name}`, { exact: true }).fill(end);
      }
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(page.getByRole("dialog")).toHaveCount(0);
      // The current status's own dates and the range of the whole stage are both in the row, and differ.
      const record = page.getByRole("table", { name: /Status by component and stage/ }).locator("tbody").first();
      await expect(record.locator(".delivery-current__range").first()).toHaveText(/2099/);
      const shown = (await record.getByText(/2099/).allInnerTexts()).map((text) => text.trim());
      expect(new Set(shown).size).toBe(2);
    });

    await test.step("both tables draw each row on two lines, and a header on either line sorts", async () => {
      await page.getByRole("button", { name: "Table view" }).click();
      for (const name of [/^Status by stage$/, /Status by component and stage/]) {
        const table = page.getByRole("table", { name });
        for (const [upper, lower] of [["Progress", "Owner"], ["Current status dates", "Whole stage dates"]]) {
          const top = (await table.getByRole("columnheader", { name: upper }).boundingBox())!;
          const bottom = (await table.getByRole("columnheader", { name: lower }).boundingBox())!;
          expect(Math.round(bottom.x)).toBe(Math.round(top.x));
          expect(bottom.y).toBeGreaterThan(top.y);
        }
        // The dates button stands on the status picker's line, after the current status's dates.
        const picker = (await table.getByRole("combobox").first().boundingBox())!;
        const button = (await table.getByRole("button", { name: /^Set expected dates for/ }).first().boundingBox())!;
        const dates = (await table.locator(".delivery-current__range").first().boundingBox())!;
        expect(Math.abs(button.y + button.height / 2 - (picker.y + picker.height / 2))).toBeLessThan(4);
        expect(button.x).toBeGreaterThanOrEqual(dates.x + dates.width);
      }
      const trackTable = page.getByRole("table", { name: /Status by component and stage/ });
      await trackTable.getByRole("button", { name: "Component", exact: true }).click();
      await trackTable.getByRole("button", { name: "Component", exact: true }).click();
      await expect(trackTable.locator("tbody").first().locator("td").first()).toHaveText("Software");
      await trackTable.getByRole("button", { name: "Component", exact: true }).click();
      await expect(trackTable.locator("tbody").first().locator("td").first()).toHaveText("Hardware");
    });

    await test.step("on a narrow screen the headings give way to Sort by and Order above each table", async () => {
      const tracks = page.locator("section").filter({ has: page.getByRole("heading", { name: /^By component$/i }) });
      await expect(tracks.getByRole("combobox", { name: "Sort by" })).toBeHidden();
      await page.setViewportSize({ width: 500, height: 900 });
      await expect(tracks.getByRole("columnheader", { name: "Component" })).toBeHidden();
      const sortBy = tracks.getByRole("combobox", { name: "Sort by" });
      await expect(sortBy).toBeVisible();
      await sortBy.selectOption({ label: "Component" });
      await tracks.getByRole("combobox", { name: "Order" }).selectOption({ label: "Descending" });
      await expect(tracks.getByRole("table").locator("tbody").first().locator("td").first()).toHaveText("Software");
      await sortBy.selectOption({ label: "Project order" });
      await expect(tracks.getByRole("table").locator("tbody").first().locator("td").first()).toHaveText("Hardware");
      await page.setViewportSize({ width: 1280, height: 720 });
    });

    await test.step("the schedule buttons and status pickers keep one place and width on every row at a narrow width", async () => {
      await page.setViewportSize({ width: 800, height: 900 });
      await page.getByRole("button", { name: "Table view" }).click();
      // One position for the stage table's buttons and one for the component table's: the tables are separate.
      const stageTable = page.getByRole("table", { name: "Status by stage" });
      const stageLefts = await stageTable.getByRole("button", { name: /^Set expected dates for/ }).evaluateAll((els) => els.map((el) => Math.round(el.getBoundingClientRect().left)));
      expect(stageLefts.length).toBeGreaterThan(0);
      expect(new Set(stageLefts).size).toBe(1);
      const trackTable = page.getByRole("table", { name: /Status by component and stage/ });
      const trackLefts = await trackTable.getByRole("button", { name: /^Set expected dates for/ }).evaluateAll((els) => els.map((el) => Math.round(el.getBoundingClientRect().left)));
      expect(trackLefts.length).toBeGreaterThan(1);
      expect(new Set(trackLefts).size).toBe(1);
      const widths = await trackTable.getByRole("combobox").evaluateAll((els) => els.map((el) => Math.round(el.getBoundingClientRect().width)));
      expect(widths.length).toBeGreaterThan(1);
      expect(new Set(widths).size).toBe(1);
      await page.setViewportSize({ width: 1280, height: 720 });
    });

    await test.step("a manager moves a stage from the page", async () => {
      const picker = page.getByRole("combobox", { name: `Status of ${stages[0].name}` });
      await picker.selectOption({ label: workflowPhases[1].name });
      await expect(picker.locator("option:checked")).toHaveText(workflowPhases[1].name);
    });
  });

  test("a track's owner who is not a manager cannot schedule or move a stage", async ({ page }) => {
    test.setTimeout(90_000);
    const adminEmail = PERSONAS.orgAdminAlphaBeta.email;
    const project = await createDisposableProject(page.request, adminEmail, "E2E Delivery Plan Member");
    const headers = await apiHeaders(page.request, adminEmail);
    const [first] = project.components;
    const stamp = Date.now();
    const memberEmail = `e2e-delivery-member-${stamp}@example.com`;
    const created = await page.request.post(`${API}/orgs/${project.organizationId}/users`, {
      headers, data: { email: memberEmail, display_name: "E2E Delivery Member", password: PASSWORD, role: "member" },
    });
    expect(created.ok()).toBeTruthy();
    const memberId: string = (await created.json()).user_id;
    expect((await page.request.post(`${API}/projects/${project.projectId}/roles`, { headers, data: { user_id: memberId, role: "member" } })).ok()).toBeTruthy();
    const stages: { id: string; name: string }[] = await (await page.request.get(`${API}/projects/${project.projectId}/stages`, { headers })).json();
    expect((await page.request.put(`${API}/projects/${project.projectId}/component-phases-settings`, { headers, data: { mode: "on" } })).ok()).toBeTruthy();
    expect((await page.request.patch(
      `${API}/projects/${project.projectId}/components/${first.id}/stages/${stages[0].id}/track`,
      { headers, data: { owner: { type: "user", id: memberId } } },
    )).ok()).toBeTruthy();

    await loginAs(page, memberEmail);
    await page.goto(`/projects/${project.projectId}/stage-phases?view=stages`);
    // A stage the person may not move shows its status as text, with no picker.
    await expect(page.getByRole("combobox", { name: `Status of ${stages[0].name}` })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Set (expected|whole stage) dates for/ })).toHaveCount(0);
    await expect(page.getByRole("combobox", { name: `Status of ${first.name} in ${stages[0].name}` })).toBeEnabled();
  });
});
