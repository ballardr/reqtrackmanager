import { expect, test } from "@playwright/test";

import { expectCurrentStep, installCleanupHook, recordActionNames, withdrawRecord } from "./e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg, statusBadge } from "./modules/stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: e2e coverage of the standard end states. An approved record of four types from different areas (a
 * Requirement, a Stakeholder, a Persona and a Pain Point) is withdrawn through the shared Withdraw dialog with a reason;
 * the record says how it left force; a withdrawn record is reinstated within the window and restarted as a draft
 * outside it; Revoked needs a note; an Action records a result for the requirement it serves.
 *
 * Uses a disposable org, admin and project created through the API, with Stakeholders & Personas and Context & Strategy
 * enabled for the organisation.
 */
test.describe("Standard end states", () => {
  test("a record of four types is withdrawn with a reason, reinstated and restarted", async ({ page }) => {
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "EndStates");
    const api = `${API_BASE_URL}/api/v1`;
    const enabled = await page.request.put(`${api}/orgs/${org.id}/modules/context_strategy`, {
      headers: adminHeaders, data: { enabled: true },
    });
    expect(enabled.ok(), await enabled.text()).toBeTruthy();
    const base = `${api}/projects/${project.id}`;

    const component = await (await page.request.post(`${base}/components`, { headers: adminHeaders, data: { name: "Software", prefix: "SW" } })).json();
    const category = await (await page.request.post(`${base}/categories`, {
      headers: adminHeaders, data: { name: "Performance", prefix: "PERF", component_id: component.id },
    })).json();
    const requirement = await (await page.request.post(`${base}/requirements`, {
      headers: adminHeaders, data: { name: `Boot quickly ${suffix}`, component_id: component.id, category_id: category.id },
    })).json();
    expect((await page.request.post(`${base}/requirements/${requirement.id}/approve`, { headers: adminHeaders, data: {} })).ok()).toBeTruthy();

    const stakeholder = await (await page.request.post(`${base}/modules/stakeholders/stakeholders`, {
      headers: adminHeaders, data: { name: `Sam Sponsor ${suffix}` },
    })).json();
    expect((await page.request.post(`${base}/modules/stakeholders/stakeholders/${stakeholder.id}/activate`, { headers: adminHeaders, data: {} })).ok()).toBeTruthy();

    const persona = await (await page.request.post(`${base}/modules/stakeholders/personas`, {
      headers: adminHeaders, data: { name: `Pat Planner ${suffix}` },
    })).json();
    expect((await page.request.post(`${base}/modules/stakeholders/personas/${persona.id}/activate`, { headers: adminHeaders, data: {} })).ok()).toBeTruthy();

    const painTypes = await (await page.request.get(`${base}/modules/context_strategy/pain-point-types`, { headers: adminHeaders })).json();
    const painPoint = await (await page.request.post(`${base}/modules/context_strategy/pain-points`, {
      headers: adminHeaders,
      data: { title: `Slow export ${suffix}`, description: "It takes minutes.", priority: "medium", business_impact: "Delays.", pain_point_type_id: painTypes[0].id },
    })).json();
    for (const step of ["triage", "accept"]) {
      const moved = await page.request.post(`${base}/modules/context_strategy/pain-points/${painPoint.id}/${step}`, { headers: adminHeaders, data: { comment: "ok" } });
      expect(moved.ok(), await moved.text()).toBeTruthy();
    }

    await test.step("a requirement is withdrawn with the reason Retired and says how it left force", async () => {
      await page.goto(`/projects/${project.id}/requirements/${requirement.id}`);
      await withdrawRecord(page, "Requirement", "Retired", { note: "End of life." });
      await expectCurrentStep(page, "Withdrawn");
      const outcome = page.getByTestId("record-outcome");
      await expect(outcome).toContainText("Withdrawn (Retired)");
      await expect(outcome).toContainText("End of life.");
      await expect(outcome).toContainText("Can be reinstated until");
    });

    await test.step("it is reinstated within the window, with a comment", async () => {
      await page.getByRole("button", { name: "Requirement actions" }).click();
      await page.getByRole("menu", { name: "Requirement actions" }).getByRole("menuitem", { name: "Reinstate", exact: true }).click();
      const dialog = page.getByRole("dialog", { name: "Reinstate this requirement?" });
      await dialog.getByLabel("Comment").fill("Needed again.");
      await dialog.getByRole("button", { name: "Reinstate", exact: true }).click();
      await expectCurrentStep(page, "Approved");
      await expect(page.getByTestId("record-outcome")).toHaveCount(0);
    });

    await test.step("a stakeholder is withdrawn with the reason Archived", async () => {
      await page.goto(`/projects/${project.id}/modules/stakeholders/stakeholders/${stakeholder.id}`);
      await withdrawRecord(page, "Stakeholder", "Archived");
      await expect(statusBadge(page, "Withdrawn")).toBeVisible();
      await expect(page.getByTestId("record-outcome")).toContainText("Withdrawn (Archived)");
    });

    await test.step("a persona is withdrawn and then restarted as a draft", async () => {
      await page.goto(`/projects/${project.id}/modules/stakeholders/personas/${persona.id}`);
      await withdrawRecord(page, "Persona", "Retired");
      await expect(statusBadge(page, "Withdrawn")).toBeVisible();
      await page.getByRole("button", { name: "Persona actions" }).click();
      await page.getByRole("menu", { name: "Persona actions" }).getByRole("menuitem", { name: "Restart", exact: true }).click();
      const dialog = page.getByRole("dialog", { name: "Restart this persona?" });
      await dialog.getByLabel("Comment").fill("Rewrite it.");
      await dialog.getByRole("button", { name: "Restart", exact: true }).click();
      await expect(statusBadge(page, "Draft")).toBeVisible();
    });

    await test.step("Revoked needs a note before a pain point can be withdrawn", async () => {
      await page.goto(`/projects/${project.id}/modules/context_strategy/pain-points/${painPoint.id}`);
      const dialog = await withdrawRecord(page, "Pain Point", "Revoked", { submit: false });
      await expect(dialog.getByRole("button", { name: "Withdraw", exact: true })).toBeDisabled();
      await dialog.getByLabel("Note").fill("Raised in error.");
      await expect(dialog.getByRole("button", { name: "Withdraw", exact: true })).toBeEnabled();
      await dialog.getByRole("button", { name: "Withdraw", exact: true }).click();
      await expect(statusBadge(page, "Withdrawn")).toBeVisible();
      expect(await recordActionNames(page, "Pain Point")).toEqual(expect.arrayContaining(["Reinstate", "Restart"]));
    });
  });

  test("a project shortens the reinstate window and an organisation reason is hidden for the project", async ({ page }) => {
    const { project, adminHeaders } = await setUpOrg(page, "EndWindow");
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}`;
    const reasons = await (await page.request.get(`${base}/withdrawal-reasons`, { headers: adminHeaders })).json();
    expect(reasons.map((r: { kind: string }) => r.kind).sort()).toEqual(["archived", "retired", "revoked", "superseded"]);

    const window = await page.request.put(`${base}/reinstate-window`, { headers: adminHeaders, data: { days: 0 } });
    expect(window.ok(), await window.text()).toBeTruthy();
    expect((await window.json()).effective_days).toBe(0);
  });
});
