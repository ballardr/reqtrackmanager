import { expect, test, type APIRequestContext } from "@playwright/test";

import { deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD } from "../../e2e-workflows/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API_BASE_URL = "http://localhost:8000";

async function token(request: APIRequestContext, email: string, password: string): Promise<string> {
  const response = await request.post(`${API_BASE_URL}/api/v1/auth/login`, { data: { email, password } });
  return (await response.json()).access_token;
}

/**
 * Job to be done: an organisation owns Future states (Strategies of that type) and Guiding Principles as well as Strategies, and each
 * has a page of its own under the organisation, at an address that can be shared. An organisation administrator opens each and
 * reads its title, and the address a Future State had before it became a Strategy still opens it.
 *
 * Builds its own disposable organisation and administrator; the records are created through the API as setup.
 */
test.describe("Context & Strategy: organisation record pages", () => {
  test("an organisation Future State (a Strategy of that type) and an organisation Guiding Principle open at their own addresses", async ({ page, request }) => {
    const suffix = Date.now();
    const email = `e2e-org-records-${suffix}@example.com`;
    const serverAdmin = { Authorization: `Bearer ${await token(request, "admin@example.com", "ChangeMe123!")}` };
    const org = await (
      await request.post(`${API_BASE_URL}/api/v1/orgs`, { headers: serverAdmin, data: { name: `E2E Org Records Org ${suffix}` } })
    ).json();
    deleteOrgOnCleanup({ id: org.id });
    await request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
      headers: serverAdmin, data: { email, display_name: "Org Records Admin", password: PASSWORD, role: "org_admin" },
    });
    const admin = { Authorization: `Bearer ${await token(request, email, PASSWORD)}` };
    const enabled = await request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/context_strategy`, { headers: admin, data: { enabled: true } });
    expect(enabled.ok(), await enabled.text()).toBeTruthy();
    const base = `${API_BASE_URL}/api/v1/orgs/${org.id}/modules/context_strategy`;
    const futureStateTitle = `Organisation future state ${suffix}`;
    const principleName = `Organisation principle ${suffix}`;
    const types = await (await request.get(`${base}/strategy-types`, { headers: admin })).json();
    const futureState = await request.post(`${base}/strategies`, {
      headers: admin,
      data: {
        title: futureStateTitle, current_state: "Three tools.", desired_future_state: "One tool.",
        strategy_type_id: types.find((t: { name: string }) => t.name === "Future state").id,
      },
    });
    expect(futureState.ok(), await futureState.text()).toBeTruthy();
    const principle = await request.post(`${base}/guiding-principles`, {
      headers: admin, data: { name: principleName, principle_statement: "Prefer one source of truth." },
    });
    expect(principle.ok(), await principle.text()).toBeTruthy();

    await loginAs(page, email, PASSWORD);

    await test.step("the Future State opens at its organisation Strategy address", async () => {
      const id = (await futureState.json()).id;
      await page.goto(`/orgs/${org.id}/modules/context_strategy/strategies/${id}`);
      await expect(page).toHaveURL(new RegExp(`/orgs/${org.id}/modules/context_strategy/strategies/${id}$`));
      await expect(page.getByRole("heading", { name: new RegExp(futureStateTitle) })).toBeVisible();
    });

    await test.step("the address a Future State had before it became a Strategy opens it", async () => {
      const id = (await futureState.json()).id;
      await page.goto(`/orgs/${org.id}/modules/context_strategy/future-states/${id}`);
      await expect(page).toHaveURL(new RegExp(`/orgs/${org.id}/modules/context_strategy/strategies/${id}$`));
      await expect(page.getByRole("heading", { name: new RegExp(futureStateTitle) })).toBeVisible();
    });

    await test.step("the Guiding Principle opens at its organisation address", async () => {
      const id = (await principle.json()).id;
      await page.goto(`/orgs/${org.id}/modules/context_strategy/guiding-principles/${id}`);
      await expect(page).toHaveURL(new RegExp(`/orgs/${org.id}/modules/context_strategy/guiding-principles/${id}$`));
      await expect(page.getByRole("heading", { name: new RegExp(principleName) })).toBeVisible();
    });
  });
});
