import { expect, test, type Page } from "@playwright/test";

import { installCleanupHook, openOrgGroupPage, selectOrgAdminGroup, chooseDeleteOrgGroup } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: users and groups on parity — a Pain Point, a Guiding Principle and an
 * Open Question can each be owned by an organisation group or a project group,
 * the Open Question register names a group owner with its kind, and deleting a
 * group that still owns them lets the admin hand them to someone else.
 *
 * Disposable org, admin and project via `setUpOrg` (Context & Strategy switched
 * on); the groups and records are created through the API. The assignments are made
 * through the UI in one test; the register and the group deletion are separate tests
 * that give the records their owners through the API, so each journey fits its own
 * 30-second limit.
 */
test.describe("Context & Strategy: groups as owners", () => {
  /** Creates the disposable organisation, both groups and one record of each type, all unowned except the Guiding Principle. */
  async function arrange(page: Page) {
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "ContextGroups", false, "Context & Strategy");
    const teamName = `Strategy Board ${suffix}`;
    const squadName = `Field Squad ${suffix}`;
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}/modules/context_strategy`;

    const team = await (await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/groups`, { headers: adminHeaders, data: { name: teamName } })).json();
    const squad = await (
      await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/groups`, { headers: adminHeaders, data: { name: squadName } })
    ).json();

    const types = await (await page.request.get(`${base}/pain-point-types`, { headers: adminHeaders })).json();
    const painPoint = await (
      await page.request.post(`${base}/pain-points`, {
        headers: adminHeaders, data: { pain_point_type_id: types[0].id, title: `Reports arrive late ${suffix}`, priority: "high" },
      })
    ).json();
    const principle = await (
      await page.request.post(`${base}/guiding-principles`, {
        headers: adminHeaders,
        data: { name: `Capture once ${suffix}`, principle_statement: "Record each observation exactly once.", owner: { type: "org_group", id: team.id } },
      })
    ).json();
    const question = await (
      await page.request.post(`${base}/open-questions`, { headers: adminHeaders, data: { question: `One vendor ${suffix}?`, priority: "medium" } })
    ).json();

    return { suffix, org, project, adminHeaders, base, team, squad, teamName, squadName, types, painPoint, principle, question };
  }

  /** Makes the project group the Open Question's owner, and the organisation group the Pain Point's, through the API. */
  async function ownByApi(page: Page, a: Awaited<ReturnType<typeof arrange>>) {
    const { suffix, adminHeaders, base, team, squad, types, painPoint, question } = a;
    expect(
      (await page.request.put(`${base}/pain-points/${painPoint.id}`, {
        headers: adminHeaders,
        data: { pain_point_type_id: types[0].id, title: `Reports arrive late ${suffix}`, priority: "high", owner: { type: "org_group", id: team.id } },
      })).ok(),
    ).toBeTruthy();
    expect(
      (await page.request.put(`${base}/open-questions/${question.id}`, {
        headers: adminHeaders,
        data: { question: `One vendor ${suffix}?`, priority: "medium", owner: { type: "project_group", id: squad.id } },
      })).ok(),
    ).toBeTruthy();
  }

  test("a group is assigned as an owner and is named with its kind", async ({ page }) => {
    const { suffix, project, painPoint, question, principle, teamName, squadName } = await arrange(page);

    // --- Assign the org group to the Pain Point and the project group to the Open Question.
    await page.goto(`/projects/${project.id}/modules/context_strategy/pain-points/${painPoint.id}`);
    await expect(page.getByRole("heading", { name: `Reports arrive late ${suffix}` })).toBeVisible();
    await page.getByRole("button", { name: /^(Assign|Change): Pain Point owner$/ }).click();
    await page.getByRole("combobox", { name: "Pain Point owner" }).fill("Strategy Board");
    await page.getByRole("option", { name: new RegExp(teamName) }).click();
    await expect(page.getByText("Owner updated.")).toBeVisible();

    await page.goto(`/projects/${project.id}/modules/context_strategy/open-questions/${question.id}`);
    await expect(page.getByRole("heading", { name: `One vendor ${suffix}?` })).toBeVisible();
    await page.getByRole("button", { name: /^(Assign|Change): Open Question owner$/ }).click();
    await page.getByRole("combobox", { name: "Open Question owner" }).fill("Field Squad");
    await page.getByRole("option", { name: new RegExp(squadName) }).click();
    await expect(page.getByText("Owner updated.")).toBeVisible();

    // The group is named with its kind, and survives a reload.
    await page.reload();
    await expect(page.getByText(squadName).first()).toBeVisible();
    await expect(page.getByText(/^Project group/).first()).toBeVisible();
    await page.goto(`/projects/${project.id}/modules/context_strategy/pain-points/${painPoint.id}`);
    await expect(page.getByText(teamName).first()).toBeVisible();
    await expect(page.getByText(/^Organisation group/).first()).toBeVisible();

    // The Guiding Principle created with a group owner shows it too.
    await page.goto(`/projects/${project.id}/modules/context_strategy/guiding-principles/${principle.id}`);
    await expect(page.getByText(teamName).first()).toBeVisible();
  });

  test("the Open Question register prints a group owner with its kind", async ({ page }) => {
    const arranged = await arrange(page);
    await ownByApi(page, arranged);
    const { project, squadName } = arranged;

    // --- The Open Question register prints the group with its kind, rather than a person's name.
    await page.goto(`/projects/${project.id}?reports=choose&report=open-question-register`);
    await expect(page.getByText(`${squadName} (Project group)`).first()).toBeVisible();
  });

  test("deleting an organisation group that owns records hands them to someone else", async ({ page }) => {
    const arranged = await arrange(page);
    const { org, project, teamName, squadName, painPoint, question } = arranged;
    await ownByApi(page, arranged);

    // --- Deleting the org group is blocked while it owns records; hand them to the admin.
    await page.goto(`/orgs/${org.id}/admin`);
    await selectOrgAdminGroup(page, "Groups");
    const panel = await openOrgGroupPage(page, teamName);
    await chooseDeleteOrgGroup(page, panel);
    await page.getByRole("dialog", { name: `Delete "${teamName}"?` }).getByRole("button", { name: "Delete group" }).click();

    const inUse = page.getByRole("dialog", { name: `Delete “${teamName}”?` });
    await expect(inUse.getByText(/1 pain point owners/)).toBeVisible();
    await expect(inUse.getByText(/1 guiding principle owners/)).toBeVisible();
    // Every Context & Strategy owner is optional, so no replacement is required.
    await expect(inUse.getByText("Some of these fields are required, so a replacement is needed.")).toHaveCount(0);
    await inUse.getByRole("combobox", { name: "New owner" }).fill("E2E ContextGroups Admin");
    await inUse.getByRole("option", { name: /E2E ContextGroups Admin/ }).click();
    await inUse.getByRole("button", { name: "Confirm delete" }).click();
    await expect(page.getByText("Group deleted", { exact: true })).toBeVisible();

    // The records now name the admin; the project-group Open Question is untouched.
    await page.goto(`/projects/${project.id}/modules/context_strategy/pain-points/${painPoint.id}`);
    await expect(page.getByText(/E2E ContextGroups Admin/).first()).toBeVisible();
    await expect(page.getByText(teamName)).toHaveCount(0);
    await page.goto(`/projects/${project.id}/modules/context_strategy/open-questions/${question.id}`);
    await expect(page.getByText(squadName).first()).toBeVisible();
  });
});
