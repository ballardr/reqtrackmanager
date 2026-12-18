import { expect, test, type APIRequestContext } from "@playwright/test";

import { deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD } from "../../e2e-workflows/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API_BASE_URL = "http://localhost:8000";

/**
 * Job to be done: a Decision that moves to review tells the people who may approve it, and the decision tells its
 * author, each through the bell and opening the Decision (`services/record_notices.py`, the generic sender every
 * record type uses). The two administrators of a disposable organisation play author and approver; the moves are made
 * through the API so the spec asserts only on the notification surface.
 */
async function token(request: APIRequestContext, email: string, password: string): Promise<string> {
  const response = await request.post(`${API_BASE_URL}/api/v1/auth/login`, { data: { email, password } });
  return (await response.json()).access_token;
}

test.describe("Decision notices", () => {
  test("approval request and decision reach the bell and open the Decision", async ({ page, request }) => {
    const suffix = Date.now();
    const authorEmail = `e2e-notice-author-${suffix}@example.com`;
    const approverEmail = `e2e-notice-approver-${suffix}@example.com`;
    const serverAdmin = { Authorization: `Bearer ${await token(request, "admin@example.com", "ChangeMe123!")}` };

    const org = await (
      await request.post(`${API_BASE_URL}/api/v1/orgs`, { headers: serverAdmin, data: { name: `E2E Notices Org ${suffix}` } })
    ).json();
    deleteOrgOnCleanup({ id: org.id });
    for (const [email, name] of [[authorEmail, "Notice Author"], [approverEmail, "Notice Approver"]]) {
      await request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
        headers: serverAdmin, data: { email, display_name: name, password: PASSWORD, role: "org_admin" },
      });
    }
    const author = { Authorization: `Bearer ${await token(request, authorEmail, PASSWORD)}` };
    const approver = { Authorization: `Bearer ${await token(request, approverEmail, PASSWORD)}` };
    await request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/decisions`, { headers: author, data: { enabled: true } });
    const project = await (
      await request.post(`${API_BASE_URL}/api/v1/projects`, {
        headers: author, data: { organization_id: org.id, name: `E2E Notices Project ${suffix}`, summary: "" },
      })
    ).json();
    await request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/roles`, {
      headers: author, data: { user_id: (await (await request.get(`${API_BASE_URL}/api/v1/auth/me`, { headers: approver })).json()).id, role: "project_manager" },
    });

    const base = `${API_BASE_URL}/api/v1/projects/${project.id}/modules/decisions`;
    const [type] = await (await request.get(`${base}/decision-types`, { headers: author })).json();
    const decision = await (
      await request.post(base, {
        headers: author,
        data: { title: "Adopt the notice sender", decision_statement: "Use one sender.", decision_type_id: type.id },
      })
    ).json();
    for (const step of ["propose", "submit-for-review"]) {
      expect((await request.post(`${base}/${decision.id}/${step}`, { headers: author })).ok()).toBe(true);
    }

    await loginAs(page, approverEmail, PASSWORD);
    await page.goto("/projects");
    await page.getByRole("button", { name: "Notifications", exact: true }).click();
    await page.getByText(/^Approval requested: .*Adopt the notice sender$/).click();
    await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/modules/decisions/${decision.id}$`));

    expect((await request.post(`${base}/${decision.id}/approve`, { headers: approver, data: { comment: "Agreed" } })).ok()).toBe(true);
    await page.context().clearCookies();
    await page.evaluate(() => localStorage.clear());
    await loginAs(page, authorEmail, PASSWORD);
    await page.goto("/projects");
    await page.getByRole("button", { name: "Notifications", exact: true }).click();
    await page.getByText(/^Approved: .*Adopt the notice sender$/).click();
    await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/modules/decisions/${decision.id}$`));
  });
});
