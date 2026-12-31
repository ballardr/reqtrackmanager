import { expect, test } from "@playwright/test";

import { deleteOrgOnCleanup, installCleanupHook, loginAs } from "./e2e-workflows/helpers";
import { buildWorld, PASSWORD, signIn } from "./governanceTasks/world.ts";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: a stakeholder, who does not hold the Link permission, cannot remove a link of an approved
 * requirement, so the link row offers a request to the people who hold it. The request records a reason, changes
 * nothing, and tells the holders; a person with no access is refused and a Link holder is told to act directly.
 *
 * Uses a disposable organisation built through the API: an organisation administrator (who holds every permission), a
 * project manager who approves, and a stakeholder.
 */
test.describe("Asking the Link holders to remove a link", () => {
  async function setUp(page: import("@playwright/test").Page, label: string) {
    const world = await buildWorld(page.request, label);
    deleteOrgOnCleanup({ id: world.org.id });
    const approved = await world.requirement("Approved requirement");
    const other = await world.requirement("Other requirement");
    await world.link(approved, other);
    await world.as.mgr.post(`/projects/${world.project.id}/requirements/${approved.id}/approve`, {});
    return { world, approved };
  }

  test("a stakeholder asks for the removal of a link of an approved requirement", async ({ page }) => {
    const { world, approved } = await setUp(page, "LinkRequest");
    await loginAs(page, world.people.mem.email, PASSWORD);
    await page.goto(`/projects/${world.project.id}/requirements/${approved.id}`);

    await page.getByRole("button", { name: /^Actions for link:/ }).click();
    await expect(page.getByText(/Links of an approved requirement can be changed directly only with the Link permission/)).toBeVisible();
    await expect(page.getByRole("menuitem", { name: "Request confirmation" })).toHaveCount(0);
    await page.getByRole("menuitem", { name: "Request removal" }).click();

    const dialog = page.getByRole("dialog", { name: "Request removal of this link" });
    await expect(dialog.getByRole("button", { name: "Send request" })).toBeDisabled();
    await dialog.getByLabel(/Reason/).fill("Created in error");
    await dialog.getByRole("button", { name: "Send request" }).click();
    await expect(page.getByText("Request sent to the people who hold the Link permission.")).toBeVisible();

    const links = await world.as.gov.get(`/projects/${world.project.id}/artefacts/requirement/${approved.id}/link-graph?depth=1&direction=both`);
    expect(links.edges, "a request leaves the link as it was").toHaveLength(1);
    // The notice is stored by a job that runs after the request's commit.
    const asked = async () => (await world.as.gov.get("/notifications")).filter((n: { type: string }) => n.type === "link_change_requested");
    await expect.poll(async () => (await asked()).length).toBe(1);
    const [notice] = await asked();
    expect(notice.body).toContain("Created in error");
    expect(notice.entity_id).toBe(approved.id);
    const requesterInbox = await world.as.mem.get("/notifications");
    expect(requesterInbox.filter((n: { type: string }) => n.type === "link_change_requested")).toHaveLength(0);
  });

  test("a person with no access is refused and a Link holder is told to act directly", async ({ page }) => {
    const { world, approved } = await setUp(page, "LinkRequestRefused");
    const link = (await world.as.gov.get(`/projects/${world.project.id}/artefacts/requirement/${approved.id}/link-graph?depth=1&direction=both`)).edges[0];
    const email = `e2e-link-outsider-${Date.now()}@example.com`;
    await world.server.post(`/orgs/${world.org.id}/users`, { email, display_name: "Olive Outsider", password: PASSWORD, role: "member" });
    const outsider = await signIn(page.request, email, PASSWORD);
    await outsider.post(
      `/projects/${world.project.id}/artefacts/requirement/${approved.id}/links/${link.id}/request`,
      { action: "remove", reason: "Wrong" }, 403,
    );
    const refusal = await world.as.gov.post(
      `/projects/${world.project.id}/artefacts/requirement/${approved.id}/links/${link.id}/request`,
      { action: "remove", reason: "Wrong" }, 409,
    );
    expect(refusal.detail, "a holder of the permission is told to change the link themselves").toContain("change this link yourself");
  });
});
