import { expect, test } from "@playwright/test";

import { apiHeaders, createDisposableProject, installCleanupHook, loginAs, PASSWORD, PERSONAS } from "./helpers";

const API = "http://localhost:8000/api/v1";

/**
 * Job to be done: a person who can see a project's status page switches to the Calendar view and sees each component's
 * whole range with its stages inside it, finds what a bar is by hovering it, opens its dates with a click, chooses what is
 * drawn, and a project manager who switches dragging on changes a stage's end by dragging its edge.
 *
 * Uses a disposable project and people created for the test: the view choice is stored per person, so a persona shared
 * with another spec could have its table or timeline changed between a click and a reload.
 */
test.describe("project status calendar view", () => {
  installCleanupHook();

  test("bars nest in their component, hover and click give detail, Show and Span change the drawing, and dragging saves", async ({ page }) => {
    test.setTimeout(120_000);
    const adminEmail = PERSONAS.orgAdminAlphaBeta.email;
    const project = await createDisposableProject(page.request, adminEmail, "E2E Delivery Calendar");
    const headers = await apiHeaders(page.request, adminEmail);
    const [component] = project.components;
    expect((await page.request.post(`${API}/projects/${project.projectId}/stages`, { headers, data: { name: "E2E Calendar Build" } })).ok()).toBeTruthy();
    const stages: { id: string; name: string }[] = await (await page.request.get(`${API}/projects/${project.projectId}/stages`, { headers })).json();
    expect(stages.length).toBeGreaterThan(1);
    const phases: { id: string; name: string }[] = (await (await page.request.get(
      `${API}/projects/${project.projectId}/stage-workflows`, { headers })).json())[0].phases;
    expect((await page.request.put(`${API}/projects/${project.projectId}/component-phases-settings`, { headers, data: { mode: "on" } })).ok()).toBeTruthy();
    for (const [stage, from, to] of [[stages[0], "2099-01-05", "2099-01-16"], [stages[1], "2099-01-26", "2099-02-06"]] as const) {
      const put = await page.request.put(`${API}/projects/${project.projectId}/stages/${stage.id}/phase-plans`, {
        headers, data: { component_id: component.id, ranges: [{ phase_id: phases[0].id, expected_from: from, expected_to: to }] },
      });
      expect(put.ok()).toBeTruthy();
    }

    const managerEmail = `e2e-calendar-manager-${Date.now()}@example.com`;
    const created = await page.request.post(`${API}/orgs/${project.organizationId}/users`, {
      headers, data: { email: managerEmail, display_name: "E2E Calendar Manager", password: PASSWORD, role: "member" },
    });
    expect(created.ok()).toBeTruthy();
    expect((await page.request.post(`${API}/projects/${project.projectId}/roles`, {
      headers, data: { user_id: (await created.json()).user_id, role: "project_manager" },
    })).ok()).toBeTruthy();

    await loginAs(page, managerEmail);
    await page.goto(`/projects/${project.projectId}/stage-phases?month=2099-01`);
    await page.getByRole("button", { name: "Calendar view" }).click();
    await expect(page.getByRole("heading", { name: "Project calendar" })).toBeVisible();
    const month = page.getByRole("region", { name: /January 2099/ });
    await expect(month).toBeVisible();
    const track = (stageId: string) => page.locator(`[data-testid="calendar-bar-t:${component.id}:${stageId}"]`);
    const day = (value: string) => page.locator(`[data-day="${value}"]`);

    await test.step("a stage's bar sits over its days inside the component's whole range", async () => {
      const bar = (await track(stages[0].id).first().boundingBox())!;
      const first = (await day("2099-01-05").boundingBox())!;
      expect(Math.abs(bar.x - first.x)).toBeLessThan(6);
      const whole = (await page.locator(`[data-outer="c:${component.id}"]`).first().boundingBox())!;
      expect(bar.x).toBeGreaterThanOrEqual(whole.x - 1);
      expect(bar.y).toBeGreaterThanOrEqual(whole.y - 1);
      expect(bar.y + bar.height).toBeLessThanOrEqual(whole.y + whole.height + 1);
    });

    await test.step("hovering a bar gives its status and dates; clicking opens the dates of every status", async () => {
      await track(stages[0].id).first().hover();
      await expect(page.getByText(/Status: /).first()).toBeVisible();
      await track(stages[0].id).first().click();
      await expect(page.getByRole("dialog", { name: `Expected dates: ${component.name}, ${stages[0].name}` })).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog")).toHaveCount(0);
    });

    const options = page.getByRole("dialog", { name: "View options" });
    const openOptions = async () => {
      if (!(await options.isVisible())) await page.getByRole("button", { name: /^View options/ }).click();
      await expect(options).toBeVisible();
    };
    const closeOptions = async () => {
      await page.getByRole("button", { name: /^View options/ }).click();
      await expect(options).toHaveCount(0);
    };

    await test.step("the legend is closed until asked for and names each kind of bar", async () => {
      await expect(page.getByRole("dialog", { name: "Calendar legend" })).toHaveCount(0);
      await page.getByRole("button", { name: "Legend" }).click();
      const legend = page.getByRole("dialog", { name: "Calendar legend" });
      await expect(legend.getByText(/whole range/)).toBeVisible();
      await expect(legend.getByText(/Overdue/)).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(legend).toHaveCount(0);
    });

    await test.step("Show chooses components only or stages only", async () => {
      await openOptions();
      await page.getByRole("combobox", { name: "Show" }).selectOption({ label: "Components only" });
      await expect(page.locator(`[data-testid="calendar-bar-c:${component.id}"]`).first()).toBeVisible();
      await expect(track(stages[0].id)).toHaveCount(0);
      await page.getByRole("combobox", { name: "Show" }).selectOption({ label: "Stages only" });
      await expect(page.locator(`[data-testid="calendar-bar-c:${component.id}"]`)).toHaveCount(0);
      await expect(track(stages[0].id).first()).toContainText(component.name);
      await page.getByRole("combobox", { name: "Show" }).selectOption({ label: "Components and stages" });
      await expect(page).not.toHaveURL(/show=/);
      await closeOptions();
    });

    await test.step("the span widens to a quarter and a year, and Next steps by the span", async () => {
      await openOptions();
      await page.getByRole("combobox", { name: "Span" }).selectOption({ label: "Quarter" });
      await expect(page.locator(".dc-month")).toHaveCount(3);
      await page.getByRole("combobox", { name: "Span" }).selectOption({ label: "Year" });
      await expect(page.locator(".dc-month")).toHaveCount(12);
      await page.getByRole("combobox", { name: "Span" }).selectOption({ label: "Month" });
      await closeOptions();
      await page.getByRole("button", { name: "Next month" }).click();
      await expect(page.getByRole("heading", { name: /February 2099/ })).toBeVisible();
      await page.getByRole("button", { name: "Previous month" }).click();
      await expect(page.getByRole("heading", { name: /January 2099/ })).toBeVisible();
    });

    await test.step("dragging is off until switched on; then an edge is a few pixels inside the bar and saves the new end", async () => {
      await expect(page.locator(".dc-handle")).toHaveCount(0);
      await page.getByRole("button", { name: "Drag to change dates" }).click();
      const handle = track(stages[0].id).last().locator(".dc-handle--end");
      const grip = (await handle.boundingBox())!;
      expect(grip.width).toBeLessThanOrEqual(8);
      const target = (await day("2099-01-21").boundingBox())!;
      await page.mouse.move(grip.x + grip.width / 2, grip.y + grip.height / 2);
      await page.mouse.down();
      await page.mouse.move(target.x + target.width / 2, target.y + target.height / 2, { steps: 8 });
      await expect(day("2099-01-19")).toHaveAttribute("data-active", "true");
      const saved = page.waitForResponse((response) => response.url().includes(`/stages/${stages[0].id}/phase-plans`) && response.request().method() === "PUT");
      await page.mouse.up();
      expect((await saved).ok()).toBeTruthy();
      await expect(page.getByText("Status schedule saved.")).toBeVisible();
      const plans = await (await page.request.get(`${API}/projects/${project.projectId}/phase-plans`, { headers })).json();
      const row = plans.plans.find((p: { stage_id: string; component_id: string | null; phase_id: string }) =>
        p.stage_id === stages[0].id && p.component_id === component.id && p.phase_id === phases[0].id);
      expect([row.expected_from, row.expected_to]).toEqual(["2099-01-05", "2099-01-21"]);
    });

    await test.step("Escape abandons a drag and the dialog stays the keyboard way to edit", async () => {
      const bar = track(stages[1].id).first();
      await bar.scrollIntoViewIfNeeded();
      const box = (await bar.boundingBox())!;
      await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
      await page.mouse.down();
      await page.mouse.move(box.x + box.width / 2 + 60, box.y + box.height / 2, { steps: 4 });
      await expect(page.locator(".dc-bar[data-dragging]").first()).toBeVisible();
      await page.keyboard.press("Escape");
      await page.mouse.up();
      await expect(page.locator(".dc-bar[data-dragging]")).toHaveCount(0);
      // The pointer rests on the bar, whose details open on hover and cover the switch: leave the bar first.
      await page.mouse.move(0, 0);
      await expect(page.getByRole("tooltip")).toHaveCount(0);
      await page.getByRole("button", { name: "Drag to change dates" }).click();
      await bar.focus();
      await page.keyboard.press("Enter");
      await expect(page.getByRole("dialog", { name: `Expected dates: ${component.name}, ${stages[1].name}` })).toBeVisible();
    });
  });

  test("a member who cannot manage the project sees described bars with no editing and no drag switch", async ({ page }) => {
    test.setTimeout(90_000);
    const adminEmail = PERSONAS.orgAdminAlphaBeta.email;
    const project = await createDisposableProject(page.request, adminEmail, "E2E Delivery Calendar Member");
    const headers = await apiHeaders(page.request, adminEmail);
    const [component] = project.components;
    const stages: { id: string }[] = await (await page.request.get(`${API}/projects/${project.projectId}/stages`, { headers })).json();
    const phases: { id: string }[] = (await (await page.request.get(`${API}/projects/${project.projectId}/stage-workflows`, { headers })).json())[0].phases;
    expect((await page.request.put(`${API}/projects/${project.projectId}/component-phases-settings`, { headers, data: { mode: "on" } })).ok()).toBeTruthy();
    expect((await page.request.put(`${API}/projects/${project.projectId}/stages/${stages[0].id}/phase-plans`, {
      headers, data: { component_id: component.id, ranges: [{ phase_id: phases[0].id, expected_from: "2099-01-05", expected_to: "2099-01-16" }] },
    })).ok()).toBeTruthy();
    const memberEmail = `e2e-calendar-member-${Date.now()}@example.com`;
    const created = await page.request.post(`${API}/orgs/${project.organizationId}/users`, {
      headers, data: { email: memberEmail, display_name: "E2E Calendar Member", password: PASSWORD, role: "member" },
    });
    expect(created.ok()).toBeTruthy();
    expect((await page.request.post(`${API}/projects/${project.projectId}/roles`, {
      headers, data: { user_id: (await created.json()).user_id, role: "member" },
    })).ok()).toBeTruthy();

    await loginAs(page, memberEmail);
    await page.goto(`/projects/${project.projectId}/stage-phases?month=2099-01`);
    await page.getByRole("button", { name: "Calendar view" }).click();
    const bar = page.locator(`[data-testid="calendar-bar-t:${component.id}:${stages[0].id}"]`).first();
    await expect(bar).toBeVisible();
    await expect(bar).toHaveAttribute("role", "group");
    await expect(page.getByRole("button", { name: "Drag to change dates" })).toHaveCount(0);
    await bar.click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
  });
});
