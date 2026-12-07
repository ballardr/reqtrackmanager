import { expect, test } from "@playwright/test";

import { API_BASE_URL, setUpOrg } from "../modules/stakeholders/helpers";
import { installCleanupHook, loginAs, logout, openOrgGroupPage, PASSWORD, selectOrgAdminGroup } from "./helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: someone who knows who belongs to a team, but is not an administrator, keeps the team's group up to
 * date. An organisation administrator names a manager on a group from the group's panel; the manager finds the group
 * under Groups I manage in the navigation, adds and removes a member there, and sees that a group whose users come
 * from the directory cannot have its users changed.
 *
 * Disposable org, admin, people and groups via `setUpOrg` and the API, all named with this run's suffix; the
 * appointment, the member changes and the locked directory group through the UI.
 */
test.describe("Group managers", () => {
  test("an administrator names a manager, who adds and removes a member under Groups I manage", async ({ page }) => {
    const { suffix, org, adminHeaders } = await setUpOrg(page, "GroupMgr");
    const api = `${API_BASE_URL}/api/v1`;
    const post = async (path: string, data: unknown) => {
      const resp = await page.request.post(`${api}${path}`, { headers: adminHeaders, data });
      expect(resp.ok(), await resp.text()).toBeTruthy();
      const body = await resp.text();
      return body ? JSON.parse(body) : null;
    };

    const managerName = `E2E GroupMgr Manager ${suffix}`;
    const managerEmail = `e2e-groupmgr-manager-${suffix}@example.com`;
    const joinerName = `E2E GroupMgr Joiner ${suffix}`;
    const residentName = `E2E GroupMgr Resident ${suffix}`;
    const teamName = `Mgr Team ${suffix}`;
    const directoryName = `Mgr Directory ${suffix}`;

    const manager = await post(`/orgs/${org.id}/users`, { email: managerEmail, display_name: managerName, password: PASSWORD, role: "member" });
    await post(`/orgs/${org.id}/users`, {
      email: `e2e-groupmgr-joiner-${suffix}@example.com`, display_name: joinerName, password: PASSWORD, role: "member",
    });
    const resident = await post(`/orgs/${org.id}/users`, {
      email: `e2e-groupmgr-resident-${suffix}@example.com`, display_name: residentName, password: PASSWORD, role: "member",
    });
    await post(`/orgs/${org.id}/groups`, { name: teamName });
    const directory = await post(`/orgs/${org.id}/groups`, { name: directoryName });
    await post(`/orgs/${org.id}/groups/${directory.id}/members`, { user_id: resident.user_id });
    const synced = await page.request.patch(`${api}/orgs/${org.id}/groups/${directory.id}`, {
      headers: adminHeaders, data: { idp_synced_group_name: `e2e-mgr-directory-${suffix}`, granted_org_role: null },
    });
    expect(synced.ok(), await synced.text()).toBeTruthy();
    await post(`/orgs/${org.id}/groups/${directory.id}/managers`, { principal: { type: "user", id: manager.user_id }, may_appoint: false });

    await test.step("the administrator names the manager from the group's panel", async () => {
      await page.goto(`/orgs/${org.id}/admin`);
      await selectOrgAdminGroup(page, "Groups");
      const panel = await openOrgGroupPage(page, teamName);
      await expect(panel.getByText("This group has no managers. Administrators change its members.")).toBeVisible();
      await panel.getByRole("button", { name: "Add manager" }).click();
      await page.getByRole("combobox", { name: "Manager to add" }).fill(managerName);
      await page.getByRole("option", { name: new RegExp(managerName) }).click();
      await expect(page.getByText("Manager added.")).toBeVisible();
      await expect(panel.getByRole("checkbox", { name: `${managerName} may appoint managers` })).not.toBeChecked();
      await panel.getByRole("link", { name: /Groups$/ }).click();
    });

    await logout(page);
    await loginAs(page, managerEmail, PASSWORD);

    await test.step("the manager opens Groups I manage from the navigation", async () => {
      await page.goto("/projects");
      await page.getByRole("navigation").getByRole("link", { name: "Groups I manage" }).click();
      await expect(page.getByRole("heading", { name: "Groups I manage" })).toBeVisible();
      const groupsTable = page.getByRole("table", { name: "Groups I manage" });
      await expect(groupsTable.getByRole("link", { name: new RegExp(`^${teamName}`) }).first()).toBeVisible();
      await expect(groupsTable.getByRole("link", { name: new RegExp(`^${directoryName}`) }).first()).toBeVisible();
    });

    await test.step("the manager adds a member and removes them again", async () => {
      await page.getByRole("table", { name: "Groups I manage" }).getByRole("link", { name: new RegExp(`^${teamName}`) }).first().click();
      const panel = page.getByRole("region", { name: `${teamName} details` });
      await panel.getByPlaceholder("Type a name or email to add…").fill(joinerName);
      await page.getByRole("option", { name: new RegExp(joinerName) }).click();
      await expect(page.getByText("Member added.")).toBeVisible();
      // The member's own control, not their name: the panel's history names them too.
      const remove = panel.getByRole("button", { name: `Remove ${joinerName}` });
      await expect(remove).toBeVisible();

      await remove.click();
      await expect(page.getByText("Member removed.")).toBeVisible();
      await expect(remove).toHaveCount(0);
      await panel.getByRole("link", { name: /Groups I manage$/ }).click();
    });

    await test.step("a directory group shows its users locked, with the reason", async () => {
      await page.getByRole("table", { name: "Groups I manage" }).getByRole("link", { name: new RegExp(`^${directoryName}`) }).first().click();
      const panel = page.getByRole("region", { name: `${directoryName} details` });
      await expect(panel.getByText(/come from the organisation's directory/)).toBeVisible();
      await expect(panel.getByText(residentName, { exact: true })).toBeVisible();
      await expect(panel.getByRole("button", { name: `Remove ${residentName}` })).toHaveCount(0);
      await expect(panel.getByPlaceholder("Type a name or email to add…")).toHaveCount(0);
      await panel.getByRole("link", { name: /Groups I manage$/ }).click();
    });
  });
});
