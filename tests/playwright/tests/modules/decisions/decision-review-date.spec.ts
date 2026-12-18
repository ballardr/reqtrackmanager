import { expect, test, type APIRequestContext } from "@playwright/test";

import { deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD } from "../../e2e-workflows/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API_BASE_URL = "http://localhost:8000";

/** `YYYY-MM-DD` of the day `days` from today, in the browser's own day. */
function day(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

async function token(request: APIRequestContext, email: string, password: string): Promise<string> {
  const response = await request.post(`${API_BASE_URL}/api/v1/auth/login`, { data: { email, password } });
  return (await response.json()).access_token;
}

/**
 * Job to be done: a person who owns a Decision sets when it is next reviewed, records a review (which moves the date)
 * and removes the date, all from the Decision's header row (`RecordReviewChip`). The record is created through the API
 * so the spec asserts only on the review surface.
 */
test.describe("Decision review date", () => {
  test("add, record a review and clear the date from the Decision page", async ({ page, request }) => {
    const suffix = Date.now();
    const email = `e2e-review-owner-${suffix}@example.com`;
    const serverAdmin = { Authorization: `Bearer ${await token(request, "admin@example.com", "ChangeMe123!")}` };
    const org = await (
      await request.post(`${API_BASE_URL}/api/v1/orgs`, { headers: serverAdmin, data: { name: `E2E Review Org ${suffix}` } })
    ).json();
    deleteOrgOnCleanup({ id: org.id });
    await request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
      headers: serverAdmin, data: { email, display_name: "Review Owner", password: PASSWORD, role: "org_admin" },
    });
    const owner = { Authorization: `Bearer ${await token(request, email, PASSWORD)}` };
    await request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/decisions`, { headers: owner, data: { enabled: true } });
    const project = await (
      await request.post(`${API_BASE_URL}/api/v1/projects`, {
        headers: owner, data: { organization_id: org.id, name: `E2E Review Project ${suffix}`, summary: "" },
      })
    ).json();
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}/modules/decisions`;
    const [type] = await (await request.get(`${base}/decision-types`, { headers: owner })).json();
    const decision = await (
      await request.post(base, {
        headers: owner,
        data: { title: "Review this decision", decision_statement: "Revisit it.", decision_type_id: type.id },
      })
    ).json();

    await loginAs(page, email, PASSWORD);
    await page.goto(`/projects/${project.id}/modules/decisions/${decision.id}`);

    await page.getByRole("button", { name: "Add review date" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Review date").fill(day(30));
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText(/^Review due /)).toBeVisible();

    await page.getByRole("button", { name: "Record review" }).click();
    const recording = page.getByRole("dialog");
    await recording.getByLabel("Review note").fill("Still the right call.");
    await recording.getByLabel("Next review date").fill(day(90));
    await recording.getByRole("button", { name: "Record review" }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);

    const read = await (await request.get(`${API_BASE_URL}/api/v1/projects/${project.id}/artefacts/decision/${decision.id}/review`, { headers: owner })).json();
    expect(read.review_date).toBe(day(90));
    expect(read.last_review_note).toBe("Still the right call.");

    await page.getByRole("button", { name: "Change the review date" }).click();
    const change = page.getByRole("dialog");
    await change.getByLabel("Review date").fill("");
    await change.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("button", { name: "Add review date" })).toBeVisible();
  });

  test("the create form sets the review date once the Decision exists", async ({ page, request }) => {
    const suffix = Date.now();
    const email = `e2e-review-create-${suffix}@example.com`;
    const serverAdmin = { Authorization: `Bearer ${await token(request, "admin@example.com", "ChangeMe123!")}` };
    const org = await (
      await request.post(`${API_BASE_URL}/api/v1/orgs`, { headers: serverAdmin, data: { name: `E2E Review Create Org ${suffix}` } })
    ).json();
    deleteOrgOnCleanup({ id: org.id });
    await request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
      headers: serverAdmin, data: { email, display_name: "Review Creator", password: PASSWORD, role: "org_admin" },
    });
    const owner = { Authorization: `Bearer ${await token(request, email, PASSWORD)}` };
    await request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/decisions`, { headers: owner, data: { enabled: true } });
    const project = await (
      await request.post(`${API_BASE_URL}/api/v1/projects`, {
        headers: owner, data: { organization_id: org.id, name: `E2E Review Create Project ${suffix}`, summary: "" },
      })
    ).json();

    await loginAs(page, email, PASSWORD);
    await page.goto(`/projects/${project.id}/modules/decisions`);
    await page.getByRole("button", { name: "New decision" }).first().click();
    const form = page.getByRole("dialog");
    await form.getByLabel("Decision title").fill("Created with a review date");
    await form.getByLabel("Decision statement").fill("Decide it.");
    await form.getByLabel("Review date").fill(day(45));
    await form.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByRole("cell", { name: "Created with a review date" })).toBeVisible();
    const created = (await (await request.get(`${API_BASE_URL}/api/v1/projects/${project.id}/modules/decisions`, { headers: owner })).json())
      .find((d: { title: string }) => d.title === "Created with a review date");
    await page.goto(`/projects/${project.id}/modules/decisions/${created.id}`);
    await expect(page.getByText(/^Review due /)).toBeVisible();
  });
});
