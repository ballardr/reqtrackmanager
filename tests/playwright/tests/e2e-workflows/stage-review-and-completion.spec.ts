import { expect, test } from "@playwright/test";

import { createDisposableProject, installCleanupHook, loginAs, logout, moveStageToPhase, onCleanup, ORG_NAMES, PASSWORD, PERSONAS, chooseRecordMenuAction, promoteTo, expectCanPromote, expectCurrentStep } from "./helpers";

/**
 * Job to be done: a project stage's full lifecycle: scoping, a review period stakeholders can explicitly approve or
 * reject (C-R-05), PM approval (which locks requirements and writes a baseline, C-G-10/C-G-12), and completion,
 * optionally cascaded to the stage's requirements (C-P-02, C-P-03).
 *
 * Uses a disposable project (archived by the cleanup hook): an approved stage carries a `Baseline` record and can
 * never be deleted, and its transitions are one-way, so a stage cycled in a seeded project would stay there for good
 * and every run would make that project's pages longer. A new project has no stakeholder, so the test grants one
 * through a direct API call to exercise the review-response UI as a real stakeholder.
 *
 * Setup (the project, the stage, its two requirements, the member's 403 probe) goes through the API, requirements are
 * opened by URL, and the PM's session headers are captured once; only the PM's review/approve/complete actions and the
 * stakeholder's review response stay in the UI, since those are what this spec tests.
 */
const API = "http://localhost:8000/api/v1";

test.describe("stage review deadlines and completion", () => {
  installCleanupHook();

  test("scoping -> review (with a deadline and a stakeholder response) -> approved -> completed, cascaded", async ({
    page,
  }) => {
    // Budget (docs/decisions.md, "bcrypt login cost under concurrent load"): three real UI logins plus ~20 multi-persona
    // UI round trips at ~0.8s each, about 25s of runtime, leaving ~20s of headroom.
    test.setTimeout(45_000);
    const stamp = Date.now();
    const stageName = `E2E Stage Cycle ${stamp}`;
    const reqNameA = `E2E Stage Cycle Req A ${stamp}`;
    const reqNameB = `E2E Stage Cycle Req B ${stamp}`;
    const reqUrl: Record<string, string> = {};

    // Deep-linked rather than via `selectProjectAdminGroup`, whose
    // `networkidle` wait costs ~2s per visit here; every action below
    // auto-waits for the stage row, so nothing relies on that wait.
    let structureUrl = "";

    /** The phase picker of this run's stage; its name is the stage's, so the row is found without its container. */
    const phasePicker = () => page.getByRole("combobox", { name: `Status of ${stageName}` });

    function stageContainer() {
      // This run's own stage row, found by its rename `<input>` value beside the project's default stage.
      return page.locator(`input[value="${stageName}"]`).locator("xpath=../../..");
    }

    const project = await createDisposableProject(page.request, PERSONAS.orgAdminAlphaBeta.email, "E2E Stage Cycle", ORG_NAMES.alpha);
    const { projectId, organizationId: orgId } = project;
    await loginAs(page, PERSONAS.orgAdminAlphaBeta.email);
    const pmHeaders = { Authorization: `Bearer ${await page.evaluate(() => localStorage.getItem("reqtrack_token"))}` };
    structureUrl = `/projects/${projectId}/admin/stagesPhases`;
    const users: { user_id: string; email: string }[] = await (
      await page.request.get(`${API}/orgs/${orgId}/users`, { headers: pmHeaders })
    ).json();
    const stakeholderId = users.find((u) => u.email === PERSONAS.stakeholderAlpha.email)!.user_id;
    // `stakeholderAlpha` is a shared persona other specs assert an exact project count for, so the grant below must
    // never outlive this test.
    onCleanup(async (request) => {
      await request.delete(`${API}/projects/${projectId}/roles/${stakeholderId}/stakeholder`, { headers: pmHeaders });
    });
    await test.step("set up a fresh stage with two requirements targeting it", async () => {
      const stage = await (await page.request.post(`${API}/projects/${projectId}/stages`, {
        headers: pmHeaders, data: { name: stageName },
      })).json();
      const [category] = project.categories;
      for (const name of [reqNameA, reqNameB]) {
        const resp = await page.request.post(`${API}/projects/${projectId}/requirements`, {
          headers: pmHeaders,
          data: { name, component_id: project.components[0].id, category_id: category.id, target_stage_id: stage.id },
        });
        expect(resp.ok()).toBeTruthy();
        reqUrl[name] = `/projects/${projectId}/requirements/${(await resp.json()).id}`;
      }
    });

    await test.step("PM starts the stage's review and sets a deadline", async () => {
      await page.goto(structureUrl);
      await phasePicker().selectOption({ label: "Review" });
      await expect(phasePicker().locator("option:checked")).toHaveText("Review");

      const future = new Date(Date.now() + 24 * 60 * 60 * 1000);
      await stageContainer().locator('input[type="datetime-local"]').fill(future.toISOString().slice(0, 16));
      await stageContainer().getByRole("button", { name: "Set review deadline" }).click();
      await expect(stageContainer().getByText("Review deadline:")).toBeVisible();
    });

    await test.step("a plain member cannot approve the stage via a direct API call, even while it's in review", async () => {
      const stages: { id: string; name: string }[] = await (
        await page.request.get(`${API}/projects/${projectId}/stages`, { headers: pmHeaders })
      ).json();
      const stageId = stages.find((s) => s.name === stageName)!.id;
      // memberAlphaBeta has no role at all on the project, which proves the check
      // is a real project-manager gate, not merely UI absence.
      const login = await page.request.post(`${API}/auth/login`, {
        data: { email: PERSONAS.memberAlphaBeta.email, password: PASSWORD },
      });
      const memberToken = (await login.json()).access_token;
      const resp = await moveStageToPhase(
        page.request, { Authorization: `Bearer ${memberToken}` }, projectId, stageId, "Approved", false, pmHeaders,
      );
      expect(resp.status()).toBe(403);
    });

    await test.step("a stakeholder responds to the review through the real UI", async () => {
      await page.request.post(`${API}/projects/${projectId}/roles`, {
        headers: pmHeaders, data: { user_id: stakeholderId, role: "stakeholder" },
      });
      await logout(page);
      await loginAs(page, PERSONAS.stakeholderAlpha.email);
      // A stakeholder cannot open project administration; the Project status page offers the response.
      await page.goto(`/projects/${projectId}/stage-phases`);
      await page.getByRole("group", { name: `Review of ${stageName}` }).getByRole("button", { name: "Approve", exact: true }).click();
      await expect(page.getByText(/review recorded/i).first()).toBeVisible();
      // The stakeholder cannot move the stage, so the status is text, not a picker.
      await expect(phasePicker()).toHaveCount(0);
      await expect(page.getByRole("table", { name: "Status by stage" }).getByRole("row", { name: new RegExp(stageName) })).toContainText("Review");
    });

    await test.step("PM approves the stage, which locks its requirements and writes a baseline", async () => {
      await logout(page);
      await loginAs(page, PERSONAS.orgAdminAlphaBeta.email);
      await page.goto(structureUrl);
      await phasePicker().selectOption({ label: "Approved" });
      await expect(phasePicker().locator("option:checked")).toHaveText("Approved");

      await page.goto(reqUrl[reqNameA]);
      await expect(page.getByText("Status: Approved")).toBeVisible();
    });

    await test.step("a locked requirement can be marked completed directly by the PM (no change request needed)", async () => {
      // C-G-11: completion is an overlay marker independent of lifecycle
      // status (`Requirement.is_completed`) — the status badge stays
      // "Approved" throughout; the lifecycle track moves to its Completed step.
      await promoteTo(page, "Completed");
      await expect(page.getByText("Status: Approved")).toBeVisible();
      await expectCurrentStep(page, "Completed");
      await chooseRecordMenuAction(page, "Revert completion");
      await expect(page.getByText("Status: Approved")).toBeVisible();
      await expectCanPromote(page, "Completed");
      await promoteTo(page, "Completed");
      await expectCurrentStep(page, "Completed");
    });

    await test.step("PM completes the stage with cascade, which also completes its still-approved requirements", async () => {
      await page.goto(structureUrl);
      await phasePicker().selectOption({ label: "Completed" });
      const dialog = page.getByRole("dialog", { name: "Mark stage completed" });
      await dialog.getByLabel("Also mark this stage's approved requirements as completed").check();
      await dialog.getByRole("button", { name: "Completed", exact: true }).click();
      await expect(phasePicker().locator("option:checked")).toHaveText("Completed");

      // reqNameB was never manually completed — only the cascade marked it.
      await page.goto(reqUrl[reqNameB]);
      await expect(page.getByText("Status: Approved")).toBeVisible();
      await expectCurrentStep(page, "Completed");
    });
  });
});
