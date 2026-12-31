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
 * Job to be done: an organisation administrator gives an organisation-owned Strategy a review date from its
 * organisation page (`RecordReviewControl`), where no project's tag row exists. The Strategy is created through the API.
 */
test.describe("Organisation Strategy review date", () => {
  test("an organisation administrator adds the review date on the organisation page", async ({ page, request }) => {
    const suffix = Date.now();
    const email = `e2e-org-review-${suffix}@example.com`;
    const serverAdmin = { Authorization: `Bearer ${await token(request, "admin@example.com", "ChangeMe123!")}` };
    const org = await (
      await request.post(`${API_BASE_URL}/api/v1/orgs`, { headers: serverAdmin, data: { name: `E2E Org Review Org ${suffix}` } })
    ).json();
    deleteOrgOnCleanup({ id: org.id });
    await request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
      headers: serverAdmin, data: { email, display_name: "Org Review Admin", password: PASSWORD, role: "org_admin" },
    });
    const admin = { Authorization: `Bearer ${await token(request, email, PASSWORD)}` };
    await request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/context_strategy`, { headers: admin, data: { enabled: true } });
    const strategy = await (
      await request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/context_strategy/strategies`, {
        headers: admin,
        data: {
          title: "Organisation strategy to review", objective: "Grow the offering.", current_state: "Third in the market.",
          desired_future_state: "First in the market.", rationale: "Traceability is the differentiator.",
          expected_outcomes: "More wins.", constraints: "Headcount.", measures_of_success: "Win rate.",
          priority: "high", time_horizon: "long_term",
        },
      })
    ).json();

    await loginAs(page, email, PASSWORD);
    await page.goto(`/orgs/${org.id}/modules/context_strategy/strategies/${strategy.id}`);
    await page.getByRole("button", { name: "Add review date" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Review date").fill(day(60));
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText(/^Review due /)).toBeVisible();
    const read = await (
      await request.get(`${API_BASE_URL}/api/v1/orgs/${org.id}/artefacts/strategy/${strategy.id}/review`, { headers: admin })
    ).json();
    expect(read.review_date).toBe(day(60));
  });
});
