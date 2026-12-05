import { type APIRequestContext, expect, test } from "@playwright/test";

import { installCleanupHook, loginAs, logout, moveStageToPhase, onCleanup, openProject, PASSWORD, PERSONAS, PROJECT_NAMES, chooseRecordMenuAction, promoteTo, expectCanPromote, expectCurrentStep } from "./helpers";

/**
 * Job to be done: a project stage's full lifecycle: scoping, a review period stakeholders can explicitly approve or
 * reject (C-R-05), PM approval (which locks requirements and writes a baseline, C-G-10/C-G-12), and completion,
 * optionally cascaded to the stage's requirements (C-P-02, C-P-03).
 *
 * Uses Alpha-2 (untouched by other specs) so its stage's lifecycle state does not collide with Alpha-1's, which
 * other specs lock via their own "Approve stage" flow. Alpha-2 has no seeded stakeholder, so the test grants one
 * through a direct API call to exercise the review-response UI as a real stakeholder.
 *
 * Creates its own dynamically named stage and two dynamically named requirements targeting it: a stage transition is
 * one-way (scoping -> review -> approved -> completed is terminal, with no "reopen" endpoint), so a fixed stage
 * exhausted by one run would leave later runs unable to find "Start review". Each run cycles its own stage and
 * locks/completes its own requirements rather than mutating shared seed state.
 *
 * The stage is left behind on every run by necessity: once approved it carries a `Baseline` record, and
 * `DELETE /projects/{id}/stages/{id}` refuses to delete a stage with baseline history (C-G-10: baselines are
 * immutable). The two requirements are archived by an onCleanup (afterEach), since archiving has no such
 * restriction and unbounded growth of the requirements list would push rows past a table's pagination window (see
 * docs/decisions.md).
 *
 * Setup (the stage, its two requirements, the member's 403 probe) goes through the API, requirements are opened by
 * URL, and the PM's session headers are captured once; only the PM's review/approve/complete actions and the
 * stakeholder's review response stay in the UI, since those are what this spec tests. A stakeholder grant or
 * requirements leaked by an interrupted run are swept before starting.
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
      // Scoped to this run's own stage row (by its rename `<input>` value):
      // Alpha-2 keeps every earlier run's completed stage alongside it.
      return page.locator(`input[value="${stageName}"]`).locator("xpath=../../..");
    }

    await loginAs(page, PERSONAS.orgAdminAlphaBeta.email);
    const pmHeaders = { Authorization: `Bearer ${await page.evaluate(() => localStorage.getItem("reqtrack_token"))}` };
    await openProject(page, PROJECT_NAMES.alpha2);
    const projectId = page.url().match(/projects\/([0-9a-f-]+)/)![1];
    structureUrl = `/projects/${projectId}/admin/stagesPhases`;
    const { organization_id: orgId } = await (await page.request.get(`${API}/projects/${projectId}`, { headers: pmHeaders })).json();
    const users: { user_id: string; email: string }[] = await (
      await page.request.get(`${API}/orgs/${orgId}/users`, { headers: pmHeaders })
    ).json();
    const stakeholderId = users.find((u) => u.email === PERSONAS.stakeholderAlpha.email)!.user_id;

    /** Revokes the stakeholder grant on Alpha-2 and archives every "E2E
     * Stage Cycle Req" requirement — this run's and any leftovers. */
    async function sweep(api: APIRequestContext) {
      await api.delete(`${API}/projects/${projectId}/roles/${stakeholderId}/stakeholder`, { headers: pmHeaders });
      const reqs: { id: string; name: string }[] = await (
        await api.get(`${API}/projects/${projectId}/requirements?search=${encodeURIComponent("E2E Stage Cycle Req")}`, {
          headers: pmHeaders,
        })
      ).json();
      for (const req of reqs.filter((r) => r.name.startsWith("E2E Stage Cycle Req"))) {
        await api.delete(`${API}/projects/${projectId}/requirements/${req.id}`, { headers: pmHeaders });
      }
    }

    // `stakeholderAlpha` is a shared persona other specs assert an exact
    // project count for, so the Alpha-2 grant below must never outlive this
    // test — swept up front (an interrupted earlier run) and in afterEach.
    await sweep(page.request);
    // Runs again after the test even if it fails or times out (afterEach).
    onCleanup((request) => sweep(request));
    await test.step("set up a fresh stage with two requirements targeting it", async () => {
      const stage = await (await page.request.post(`${API}/projects/${projectId}/stages`, {
        headers: pmHeaders, data: { name: stageName },
      })).json();
      const categories: { id: string; component_id: string }[] = await (
        await page.request.get(`${API}/projects/${projectId}/categories`, { headers: pmHeaders })
      ).json();
      for (const name of [reqNameA, reqNameB]) {
        const resp = await page.request.post(`${API}/projects/${projectId}/requirements`, {
          headers: pmHeaders,
          data: { name, component_id: categories[0].component_id, category_id: categories[0].id, target_stage_id: stage.id },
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
      // memberAlphaBeta has no role at all on Alpha-2 — proves the check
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
