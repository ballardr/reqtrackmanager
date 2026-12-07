import { expect, test, type Page } from "@playwright/test";

import { apiLogin, ensureExpanded, expectFilterLayout, loginAs, ORG_NAMES, PERSONAS, selectOrgAdminGroup, withFilters } from "./helpers";

/**
 * Job to be done: an administrator narrows a long list (organisation Users, Groups) with the same filter layout at every
 * width: a side card when the list has room, one toolbar with a Filters popover and removable chips when it has not, and a
 * Users table that shows every column without scrolling sideways.
 */
async function openOrgUsers(page: Page): Promise<void> {
  await loginAs(page, PERSONAS.orgAdminAlphaBeta.email);
  await page.goto("/orgs");
  await page.getByRole("link", { name: ORG_NAMES.alpha }).click();
  await expect(page).toHaveURL(/\/orgs\/[^/]+\/admin$/);
  await selectOrgAdminGroup(page, "Users");
  await ensureExpanded(page, "Organisation users");
  await expect(page.getByText(PERSONAS.orgAdminAlphaBeta.email)).toBeVisible();
}

test.describe("a list with no room for a side card", () => {
  test.use({ viewport: { width: 1280, height: 800 } });

  test("shows a toolbar with a Filters popover and chips, and the Users table fits", async ({ page }) => {
    await openOrgUsers(page);

    await test.step("the filters are one toolbar above the table; the fields are not drawn until the button opens them", async () => {
      await expectFilterLayout(page, "bar");
      await expect(page.getByRole("heading", { name: "Filters", exact: true })).toHaveCount(0);
      await expect(page.getByRole("combobox", { name: "Organisation role" })).toHaveCount(0);
      await expect(page.getByPlaceholder("Search by name or email")).toBeVisible();
      await expect(page.getByRole("button", { name: "Add user" })).toBeVisible();
    });

    await test.step("a chosen filter is counted on the button and shown as a chip that removes it", async () => {
      await withFilters(page, () => page.getByRole("combobox", { name: "Organisation role" }).selectOption({ label: "Project creator" }));
      await expect(page.getByRole("button", { name: "Filters (1)" })).toBeVisible();
      const chips = page.getByRole("list", { name: "Active filters" });
      await expect(chips.getByText("Organisation role: Project creator")).toBeVisible();
      await chips.getByRole("button", { name: "Remove the filter Organisation role: Project creator" }).click();
      await expect(page.getByRole("list", { name: "Active filters" })).toHaveCount(0);
      await expect(page.getByRole("button", { name: "Filters", exact: true })).toBeVisible();
    });

    await test.step("every column is drawn and the table does not scroll sideways", async () => {
      const table = page.getByRole("table", { name: "Organisation users" });
      for (const name of ["Email", "Name", "Roles", "Status", "Last login", "2FA"]) {
        await expect(table.getByRole("columnheader", { name: new RegExp(`^${name}`) })).toBeVisible();
      }
      const fits = await table.locator("xpath=..").evaluate((scroller) => scroller.scrollWidth <= scroller.clientWidth + 1);
      expect(fits).toBe(true);
    });
  });

  test("a list whose only filter is the search keeps its toolbar", async ({ page, request }) => {
    await openOrgUsers(page);
    // An organisation with no group shows an empty state, not the table whose layout is checked: the test makes its own group.
    const orgId = new URL(page.url()).pathname.split("/")[2];
    const headers = { Authorization: `Bearer ${(await apiLogin(request, PERSONAS.orgAdminAlphaBeta.email)).access_token}` };
    const created = await request.post(`http://localhost:8000/api/v1/orgs/${orgId}/groups`, {
      headers, data: { name: `Toolbar group ${Date.now()}` },
    });
    expect(created.ok()).toBe(true);
    const group = await created.json();
    try {
      // The page read its groups when it loaded, so the new group needs a fresh load.
      await page.goto(`/orgs/${orgId}/admin/groups`);
      await expectFilterLayout(page, "bar");
      await expect(page.getByPlaceholder("Search by name")).toBeVisible();
      await expect(page.getByRole("button", { name: /^Filters/ })).toHaveCount(0);
      await expect(page.getByRole("button", { name: "New group" })).toBeVisible();
    } finally {
      await request.delete(`http://localhost:8000/api/v1/orgs/${orgId}/groups/${group.id}`, { headers });
    }
  });
});

test.describe("a list with room for a side card", () => {
  test.use({ viewport: { width: 1900, height: 1000 } });

  test("shows the filters as a card beside the table", async ({ page }) => {
    await openOrgUsers(page);
    await expectFilterLayout(page, "side");
    await expect(page.getByRole("heading", { name: "Filters", exact: true })).toBeVisible();
    await expect(page.getByRole("combobox", { name: "Organisation role" })).toBeVisible();
    await expect(page.getByRole("button", { name: /^Filters/ })).toHaveCount(0);
    await expect(page.getByText(/\d+ total/)).toBeVisible();
  });
});
