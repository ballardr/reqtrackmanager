import { expect, test } from "@playwright/test";

import { API_BASE_URL, setUpOrg } from "../modules/stakeholders/helpers";
import { installCleanupHook, loginAs, logout, openOrgGroupPage, PASSWORD, selectOrgAdminGroup } from "./helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: someone answerable for a group's access can see who changed it, when and how. An organisation
 * administrator adds a member from the group's panel and reads the change under its History; a manager who is not an
 * administrator reads the same history under Groups I manage; the administrator finds a deleted group in the
 * organisation-wide group history.
 *
 * Disposable org, admin, people and groups via `setUpOrg` and the API, all named with this run's suffix; the member
 * change and the reading of the history through the UI.
 */
test.describe("Group history", () => {
  test("a member change is recorded, read by its manager, and a deleted group stays in the organisation history", async ({ page }) => {
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "GroupHist");
    const api = `${API_BASE_URL}/api/v1`;
    const post = async (path: string, data: unknown) => {
      const resp = await page.request.post(`${api}${path}`, { headers: adminHeaders, data });
      expect(resp.ok(), await resp.text()).toBeTruthy();
      const body = await resp.text();
      return body ? JSON.parse(body) : null;
    };

    const managerName = `E2E GroupHist Manager ${suffix}`;
    const managerEmail = `e2e-grouphist-manager-${suffix}@example.com`;
    const joinerName = `E2E GroupHist Joiner ${suffix}`;
    const teamName = `Hist Team ${suffix}`;
    const retiredName = `Hist Retired ${suffix}`;

    const manager = await post(`/orgs/${org.id}/users`, { email: managerEmail, display_name: managerName, password: PASSWORD, role: "member" });
    await post(`/orgs/${org.id}/users`, {
      email: `e2e-grouphist-joiner-${suffix}@example.com`, display_name: joinerName, password: PASSWORD, role: "member",
    });
    const team = await post(`/orgs/${org.id}/groups`, { name: teamName });
    await post(`/orgs/${org.id}/groups/${team.id}/managers`, { principal: { type: "user", id: manager.user_id }, may_appoint: false });
    const retired = await post(`/orgs/${org.id}/groups`, { name: retiredName });

    await test.step("the administrator adds a member and reads the change under History", async () => {
      await page.goto(`/orgs/${org.id}/admin`);
      await selectOrgAdminGroup(page, "Groups");
      const panel = await openOrgGroupPage(page, teamName);
      await panel.getByPlaceholder("Type a name or email to add…").fill(joinerName);
      await page.getByRole("option", { name: new RegExp(joinerName) }).click();
      await expect(page.getByText("Member added.")).toBeVisible();
      const history = panel.getByRole("table", { name: "Group history" });
      await expect(history.getByText("Created the group")).toBeVisible();
      await expect(history.getByRole("row", { name: new RegExp(`Added.*${joinerName}`) })).toBeVisible();
      await panel.getByRole("link", { name: /Groups$/ }).click();
    });

    await test.step("the administrator deletes a group and finds it in the organisation history", async () => {
      const deleted = await page.request.delete(`${api}/orgs/${org.id}/groups/${retired.id}`, { headers: adminHeaders });
      expect(deleted.ok(), await deleted.text()).toBeTruthy();
      await page.reload();
      await selectOrgAdminGroup(page, "Groups");
      await page.getByRole("button", { name: "Group history section" }).click();
      const table = page.getByRole("table", { name: "Group history" });
      await expect(table.getByRole("row", { name: new RegExp(`${retiredName}.*Deleted the group`) })).toBeVisible();
    });

    await test.step("a project group built from another project names that project in the history", async () => {
      const source = await post("/projects", { organization_id: org.id, name: `Hist Source ${suffix}`, summary: "" });
      const everyone = await post(`/projects/${project.id}/groups`, { name: `Hist Everyone ${suffix}` });
      await post(`/projects/${project.id}/groups/${everyone.id}/members`, { source_project_id: source.id });
      await page.reload();
      await selectOrgAdminGroup(page, "Groups");
      const section = page.getByRole("button", { name: "Group history section" });
      if ((await section.getAttribute("aria-expanded")) !== "true") await section.click();
      const table = page.getByRole("table", { name: "Group history" });
      await expect(table.getByRole("row", { name: new RegExp(`Hist Everyone ${suffix}.*Added every member of the project Hist Source ${suffix}`) })).toBeVisible();
    });

    await logout(page);
    await loginAs(page, managerEmail, PASSWORD);

    await test.step("the manager reads the same history under Groups I manage", async () => {
      await page.goto("/projects");
      await page.getByRole("navigation").getByRole("link", { name: "Groups I manage" }).click();
      await page.getByRole("table", { name: "Groups I manage" }).getByRole("link", { name: new RegExp(`^${teamName}`) }).first().click();
      const panel = page.getByRole("region", { name: `${teamName} details` });
      await expect(panel.getByRole("row", { name: new RegExp(`Added.*${joinerName}`) })).toBeVisible();
      await panel.getByRole("link", { name: /Groups I manage$/ }).click();
    });
  });
});
