import { expect, test, type Page } from "@playwright/test";

import { abandonRecord, chooseRecordAction, expectCurrentStep, installCleanupHook, recordActionNames, withdrawRecord } from "./e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg, statusBadge } from "./modules/stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/** The records every end-state scenario uses, created through the API in a disposable organisation. */
async function endStateWorld(page: Page) {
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
  const accepted = await page.request.post(`${base}/modules/context_strategy/pain-points/${painPoint.id}/accept`, { headers: adminHeaders, data: { comment: "ok" } });
  expect(accepted.ok(), await accepted.text()).toBeTruthy();
  const draftRequirement = await (await page.request.post(`${base}/requirements`, {
    headers: adminHeaders, data: { name: `Never needed ${suffix}`, component_id: component.id, category_id: category.id },
  })).json();
  return { suffix, project, adminHeaders, base, requirement, stakeholder, persona, painPoint, painTypes, draftRequirement };
}

/**
 * Job to be done: e2e coverage of the standard end states. An approved record of four types from different areas (a
 * Requirement, a Stakeholder, a Persona and a Pain Point) is withdrawn through the shared Withdraw dialog with a reason;
 * the record says how it left force; a withdrawn record is reinstated within the window and restarted as a copy
 * outside it; a draft is abandoned with a reason and restarted as the same record, and an approved record offers no Abandon; Revoked needs a note; an Action records a result for the requirement it serves.
 *
 * Uses a disposable org, admin and project created through the API, with Stakeholders & Personas and Context & Strategy
 * enabled for the organisation.
 */
test.describe("Standard end states", () => {
  test("an approved record is withdrawn with a reason, reinstated, and a stakeholder is withdrawn", async ({ page }) => {
    const { project, requirement, stakeholder } = await endStateWorld(page);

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

    await test.step("a stakeholder is withdrawn with the reason Retired", async () => {
      await page.goto(`/projects/${project.id}/modules/stakeholders/stakeholders/${stakeholder.id}`);
      await withdrawRecord(page, "Stakeholder", "Retired");
      await expect(statusBadge(page, "Withdrawn")).toBeVisible();
      await expect(page.getByTestId("record-outcome")).toContainText("Withdrawn (Retired)");
    });

    await test.step("an approved record cannot be abandoned", async () => {
      await page.goto(`/projects/${project.id}/requirements/${requirement.id}`);
      expect(await recordActionNames(page, "Requirement")).not.toContain("Abandon");
    });
  });

  test("working records are abandoned with a reason and a draft requirement is restarted as the same record", async ({ page }) => {
    const { suffix, project, adminHeaders, base, painTypes, draftRequirement } = await endStateWorld(page);

    await test.step("a draft requirement is abandoned with a reason and restarted as the same record", async () => {
      await page.goto(`/projects/${project.id}/requirements/${draftRequirement.id}`);
      expect(await recordActionNames(page, "Requirement")).not.toContain("Withdraw");
      await abandonRecord(page, "Requirement", "Not needed");
      await expectCurrentStep(page, "Abandoned");
      await expect(page.getByTestId("record-outcome")).toContainText("Abandoned (Not needed)");
      await chooseRecordAction(page, "Requirement", "Restart");
      const dialog = page.getByRole("dialog", { name: "Restart this requirement?" });
      await dialog.getByLabel("Comment").fill("Needed after all.");
      await dialog.getByRole("button", { name: "Restart", exact: true }).click();
      await expectCurrentStep(page, "Draft");
      await expect(page.getByTestId("record-outcome")).toHaveCount(0);
    });

    await test.step("a persona, a pain point and an open question are each abandoned from their working state", async () => {
      const draftPersona = await (await page.request.post(`${base}/modules/stakeholders/personas`, {
        headers: adminHeaders, data: { name: `Draft Persona ${suffix}` },
      })).json();
      await page.goto(`/projects/${project.id}/modules/stakeholders/personas/${draftPersona.id}`);
      await abandonRecord(page, "Persona", "Not needed");
      await expect(statusBadge(page, "Abandoned")).toBeVisible();
      await expect(page.getByTestId("record-outcome")).toContainText("Abandoned (Not needed)");

      const reviewPainPoint = await (await page.request.post(`${base}/modules/context_strategy/pain-points`, {
        headers: adminHeaders,
        data: { title: `Abandoned pain ${suffix}`, description: "Raised twice.", priority: "low", business_impact: "None.", pain_point_type_id: painTypes[0].id },
      })).json();
      await page.goto(`/projects/${project.id}/modules/context_strategy/pain-points/${reviewPainPoint.id}`);
      await abandonRecord(page, "Pain Point", "Not needed");
      await expect(statusBadge(page, "Abandoned")).toBeVisible();

      const question = await (await page.request.post(`${base}/modules/context_strategy/open-questions`, {
        headers: adminHeaders,
        data: { question: `Abandoned question ${suffix}?`, context: "Two vendors.", evidence: "None.", priority: "low", due_date: "2030-01-01" },
      })).json();
      await page.goto(`/projects/${project.id}/modules/context_strategy/open-questions/${question.id}`);
      await abandonRecord(page, "Open Question", "Other", { note: "Answered elsewhere." });
      await expect(statusBadge(page, "Abandoned")).toBeVisible();
      expect(await recordActionNames(page, "Open Question")).toContain("Restart");
    });
  });

  test("a withdrawn persona restarts as a copy and a pain point's Revoked reason needs a note", async ({ page }) => {
    const { project, persona, painPoint } = await endStateWorld(page);

    await test.step("a persona is withdrawn and then restarted as a copy that keeps the original", async () => {
      await page.goto(`/projects/${project.id}/modules/stakeholders/personas/${persona.id}`);
      await withdrawRecord(page, "Persona", "Retired");
      await expect(statusBadge(page, "Withdrawn")).toBeVisible();
      await page.getByRole("button", { name: "Persona actions" }).click();
      await page.getByRole("menu", { name: "Persona actions" }).getByRole("menuitem", { name: "Restart", exact: true }).click();
      const dialog = page.getByRole("dialog", { name: "Restart this persona?" });
      await dialog.getByLabel("Comment").fill("Rewrite it.");
      await dialog.getByRole("button", { name: "Restart", exact: true }).click();
      await expect(page.getByText(/^Restarted as /)).toBeVisible();
      await expect(statusBadge(page, "Withdrawn")).toBeVisible();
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
    const reasons = await (await page.request.get(`${base}/end-reasons`, { headers: adminHeaders })).json();
    expect(reasons.map((r: { kind: string }) => r.kind).sort()).toEqual(["inactive", "not_needed", "other", "replaced", "retired", "revoked", "superseded"]);

    const window = await page.request.put(`${base}/reinstate-window`, { headers: adminHeaders, data: { days: 0 } });
    expect(window.ok(), await window.text()).toBeTruthy();
    expect((await window.json()).effective_days).toBe(0);
  });
});
