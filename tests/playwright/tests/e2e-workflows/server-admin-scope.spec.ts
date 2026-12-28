import { expect, test } from "@playwright/test";

import { apiHeaders, createDisposableServerAdmin, deleteOrgOnCleanup, installCleanupHook, loginAs, ORG_NAMES, PASSWORD, PERSONAS, SERVER_ADMIN_LOGIN } from "./helpers";

// Deletes the disposable organisation (even on timeout).
installCleanupHook();

/**
 * Job to be done: as a server administrator who is not a member of any organisation, I can see the deployment-wide
 * Server Management console (every org, for oversight and support) but cannot see or act on any organisation's or
 * project's content: server admin is a narrow, cross-tenant management role, not a backdoor into tenant data (see
 * backend/app/services/rbac.py's documented carve-outs).
 *
 * Persona: ServerAdminOnly (zero org memberships; see backend/scripts/seed_e2e_dataset.py).
 */
test.describe("server admin with zero org memberships", () => {
  test("sees Server Management + all orgs, but no project/org content", async ({ page }) => {
    await loginAs(page, PERSONAS.serverAdmin.email);

    await test.step("Administration section lists every org on the deployment", async () => {
      await expect(page.getByText("Administration")).toBeVisible();
      await page.getByRole("link", { name: "Organisations", exact: true }).click();
      await expect(page).toHaveURL(/\/server\/organisations$/);
      await expect(page.getByText(ORG_NAMES.alpha)).toBeVisible();
      await expect(page.getByText(ORG_NAMES.beta)).toBeVisible();
      await expect(page.getByText(ORG_NAMES.gamma)).toBeVisible();
    });

    await test.step("Global Projects view is empty (no project role anywhere)", async () => {
      await page.getByRole("link", { name: "Projects", exact: true }).click();
      await expect(page.getByText("No projects to show.")).toBeVisible();
    });

    await test.step("opening an org's admin page shows what is managed without membership, not its content", async () => {
      // Reached via the server-wide org directory (`/server/organisations`), the nav-linked path for a server admin to any
      // org's admin page regardless of membership, not `/orgs`: that page backs the nav rail's personal "My organisations"
      // link and is scoped to the caller's memberships (`GET /orgs?mine=true`), so a zero-membership server admin sees the
      // same empty state as anyone else with no organisations.
      await page.getByRole("link", { name: "Organisations", exact: true }).click();
      // Style guide "Pattern: action menu" — the row's Edit/Disable-Enable/
      // Delete buttons now live behind one `ActionMenu` kebab trigger
      // (ServerOrganisationsPage.tsx), not a standalone link.
      await page.getByRole("button", { name: `${ORG_NAMES.alpha} actions` }).click();
      await expect(page.getByRole("menu", { name: `${ORG_NAMES.alpha} actions` })).toBeVisible();
      await page.getByRole("menuitem", { name: "Administration" }).click();
      // The directory record and the storage and work figures are what a server administrator may read (docs/soc2 access
      // control policy); members, groups and records stay refused, so none of their pages are in the menu.
      await expect(page.getByRole("heading", { name: ORG_NAMES.alpha, exact: true })).toBeVisible();
      await expect(page.getByText("You are not a member of this organisation")).toBeVisible();
      await expect(page.getByRole("heading", { name: "Users" })).toHaveCount(0);
      const nav = page.getByRole("navigation", { name: "Organisation admin sections" });
      await expect(nav.getByRole("link")).toHaveText(["Overview", "Organisation details", "Users"]);
      await expect(page.getByRole("table", { name: "Usage" }).getByRole("row", { name: /Status Active/ })).toBeVisible();
    });

    await test.step("a raw API call against org content still 403s (not just a hidden UI element)", async () => {
      const orgsResp = await page.request.get("http://localhost:8000/api/v1/orgs", {
        headers: { Authorization: `Bearer ${await page.evaluate(() => localStorage.getItem("reqtrack_token"))}` },
      });
      const orgs = await orgsResp.json();
      const alpha = orgs.find((o: { name: string }) => o.name === ORG_NAMES.alpha);
      const usersResp = await page.request.get(`http://localhost:8000/api/v1/orgs/${alpha.id}/users`, {
        headers: { Authorization: `Bearer ${await page.evaluate(() => localStorage.getItem("reqtrack_token"))}` },
      });
      expect(usersResp.status()).toBe(403);
    });
  });

  test("manages an organisation from its settings without joining it, then joins it", async ({ page }) => {
    const operator = await createDisposableServerAdmin(page.request, "operator-view");
    const orgName = `Operator View Org ${Date.now()}`;
    const headers = await apiHeaders(page.request, SERVER_ADMIN_LOGIN.email, SERVER_ADMIN_LOGIN.password);
    const org = await (await page.request.post("http://localhost:8000/api/v1/orgs", { headers, data: { name: orgName } })).json();
    deleteOrgOnCleanup({ id: org.id });
    await loginAs(page, operator);
    const nav = page.getByRole("navigation", { name: "Organisation admin sections" });

    await test.step("disable it on the Status page, which then offers Enable and no Users page", async () => {
      await page.goto(`/orgs/${org.id}/admin/server/status`);
      await page.getByRole("button", { name: "Disable" }).click();
      await page.getByRole("dialog", { name: `Disable "${orgName}"?` }).getByRole("button", { name: "Disable" }).click();
      await expect(page.getByText("This organisation is disabled")).toBeVisible();
      await expect(nav.getByRole("link", { name: "Users" })).toHaveCount(0);
      await page.reload();
      await page.getByRole("button", { name: "Enable" }).click();
      await expect(page.getByText("You are not a member of this organisation")).toBeVisible();
    });

    await test.step("create an administrator for the organisation", async () => {
      await nav.getByRole("link", { name: "Users" }).click();
      const form = page.getByRole("region", { name: "Create an admin user" });
      await form.getByLabel(/^Email/).fill(`operator-view-${org.id}@example.com`);
      await form.getByLabel(/^Name/).fill("Operator View Admin");
      await form.getByLabel(/^Password/).fill(PASSWORD);
      await form.getByRole("button", { name: "New user" }).click();
      await expect(form.getByText(/User created/)).toBeVisible();
    });

    await test.step("join it: the full settings open, with Server administration last", async () => {
      await page.getByRole("button", { name: "Become admin of this organisation" }).click();
      await expect(nav.getByRole("link", { name: "Groups", exact: true })).toBeVisible();
      await expect(page.getByText("You are not a member of this organisation")).toHaveCount(0);
      await expect(nav.getByRole("button").last()).toHaveText("Server administration");
    });

    await test.step("delete it on the Status page", async () => {
      await page.goto(`/orgs/${org.id}/admin/server/status`);
      await page.getByRole("button", { name: "Delete", exact: true }).click();
      await page.getByPlaceholder(orgName).fill(orgName);
      await page.getByRole("button", { name: "Permanently delete" }).click();
      await expect(page).toHaveURL(/\/server\/organisations$/);
      await expect(page.getByRole("row", { name: new RegExp(orgName) })).toHaveCount(0);
    });
  });
});
