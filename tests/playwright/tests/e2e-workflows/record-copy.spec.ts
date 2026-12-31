import { expect, test } from "@playwright/test";

import { setUpOrg } from "../modules/stakeholders/helpers";
import { chooseRecordAction, createDisposableProject, installCleanupHook, loginAs, PERSONAS } from "./helpers";

// Archives this file's disposable projects and deletes its disposable organisations after each test.
installCleanupHook();

const API = "http://localhost:8000/api/v1";

/**
 * Job to be done: start a new record from an existing one without retyping it.
 *
 * Covers: the Copy row of a record's actions menu for a requirement (a type copied through its record table), for a
 * diagram (a type with its own copier) and for a change request, which asks for the requirement the copy is raised
 * against; the confirmation names the copy by its code and opens it; the copy is a new
 * draft named "... (copy)" and the source is unchanged; a person without the right to create the type sees no Copy row.
 */
test.describe("copy a record", () => {
  test("a manager copies a requirement and opens the copy from the confirmation", async ({ page }) => {
    const email = PERSONAS.orgAdminAlphaBeta.email;
    const project = await createDisposableProject(page.request, email, "E2E Copy");
    const name = `E2E Copy source ${Date.now()}`;
    const created = await page.request.post(`${API}/projects/${project.projectId}/requirements`, {
      headers: project.headers,
      data: { name, component_id: project.components[0].id, category_id: project.categories[0].id },
    });
    expect(created.ok(), await created.text()).toBeTruthy();
    const sourceId: string = (await created.json()).id;

    await loginAs(page, email);
    await page.goto(`/projects/${project.projectId}/requirements/${sourceId}`);
    await expect(page.getByRole("heading", { name })).toBeVisible();

    await chooseRecordAction(page, "Requirement", "Copy");
    await page.getByRole("button", { name: /^Open .*-002$/ }).click();

    await expect(page).not.toHaveURL(new RegExp(`/requirements/${sourceId}$`));
    await expect(page.getByRole("heading", { name: `${name} (copy)` })).toBeVisible();
    await expect(page.getByRole("button", { name: /^Next step: / })).toBeVisible();

    const list = await (await page.request.get(`${API}/projects/${project.projectId}/requirements`, { headers: project.headers })).json();
    const names: string[] = (Array.isArray(list) ? list : list.items).map((row: { name: string }) => row.name).sort();
    expect(names).toEqual([name, `${name} (copy)`].sort());
  });

  test("an architect copies a diagram and the original stays as it was", async ({ page }) => {
    const { suffix, project, adminHeaders } = await setUpOrg(page, "DiagramCopy", false, "System Architecture");
    const arch = `${API}/projects/${project.id}/modules/architecture`;
    const name = `Main ${suffix}`;
    const made = await page.request.post(`${arch}/diagrams`, { headers: adminHeaders, data: { name, purpose: "Shows the platform", activate: true } });
    expect(made.ok(), await made.text()).toBeTruthy();
    const sourceId: string = (await made.json()).id;

    await page.goto(`/projects/${project.id}/modules/architecture/diagrams/${sourceId}`);
    await expect(page.getByRole("heading", { name })).toBeVisible();
    await chooseRecordAction(page, "Diagram", "Copy");
    await page.getByRole("button", { name: /^Open / }).click();

    await expect(page).not.toHaveURL(new RegExp(`/diagrams/${sourceId}$`));
    await expect(page.getByRole("heading", { name: `${name} (copy)` })).toBeVisible();

    await page.goto(`/projects/${project.id}/modules/architecture/diagrams/${sourceId}`);
    await expect(page.getByRole("heading", { name })).toBeVisible();
    await expect(page.getByText("Shows the platform")).toBeVisible();
  });

  test("a manager copies a change request against another approved requirement", async ({ page }) => {
    const email = PERSONAS.orgAdminAlphaBeta.email;
    const project = await createDisposableProject(page.request, email, "E2E Copy CR");
    const approved = async (name: string) => {
      const made = await page.request.post(`${API}/projects/${project.projectId}/requirements`, {
        headers: project.headers,
        data: { name, component_id: project.components[0].id, category_id: project.categories[0].id },
      });
      expect(made.ok(), await made.text()).toBeTruthy();
      const body = await made.json();
      const approvedResponse = await page.request.post(`${API}/projects/${project.projectId}/requirements/${body.id}/approve`, { headers: project.headers });
      expect(approvedResponse.ok(), await approvedResponse.text()).toBeTruthy();
      return { id: body.id as string, code: body.unique_code as string };
    };
    const first = await approved(`E2E CR first ${Date.now()}`);
    const second = await approved(`E2E CR second ${Date.now()}`);
    const created = await page.request.post(`${API}/projects/${project.projectId}/change-requests`, {
      headers: project.headers,
      data: {
        kind: "modify_requirement", requirement_id: first.id, changed_fields: ["description"],
        proposed_description: "A clearer description", reason: "The wording is ambiguous",
      },
    });
    expect(created.ok(), await created.text()).toBeTruthy();
    const source = await created.json();

    await loginAs(page, email);
    await page.goto(`/projects/${project.projectId}/change-requests/${source.id}`);
    await chooseRecordAction(page, "Change request", "Copy");
    const dialog = page.getByRole("dialog", { name: "Copy change request" });
    await dialog.getByRole("textbox", { name: "Requirement" }).fill(second.code);
    await dialog.getByRole("button", { name: "Copy", exact: true }).click();
    await page.getByRole("button", { name: /^Open / }).click();

    await expect(page).not.toHaveURL(new RegExp(`/change-requests/${source.id}$`));
    const list: { id: string; requirement_id: string }[] = await (
      await page.request.get(`${API}/projects/${project.projectId}/change-requests`, { headers: project.headers })
    ).json();
    expect(list.map((cr) => cr.requirement_id).sort()).toEqual([first.id, second.id].sort());
  });

  test("a stakeholder may copy a requirement and a plain member sees no Copy row", async ({ page }) => {
    const project = await createDisposableProject(page.request, PERSONAS.orgAdminAlphaBeta.email, "E2E Copy Denied");
    const created = await page.request.post(`${API}/projects/${project.projectId}/requirements`, {
      headers: project.headers,
      data: { name: `E2E Copy denied ${Date.now()}`, component_id: project.components[0].id, category_id: project.categories[0].id },
    });
    expect(created.ok(), await created.text()).toBeTruthy();
    const requirementId: string = (await created.json()).id;
    const users: { user_id: string; email: string }[] = await (
      await page.request.get(`${API}/orgs/${project.organizationId}/users`, { headers: project.headers })
    ).json();
    const person = users.find((u) => u.email === PERSONAS.stakeholderAlpha.email)!;
    const roles = `${API}/projects/${project.projectId}/roles`;
    const grant = async (role: string) => {
      const granted = await page.request.post(roles, { headers: project.headers, data: { user_id: person.user_id, role } });
      expect(granted.ok(), await granted.text()).toBeTruthy();
    };
    const copyRow = page.getByRole("menu", { name: "Requirement actions" }).getByRole("menuitem", { name: "Copy", exact: true });
    const openMenu = () => page.getByRole("button", { name: "Requirement actions" }).click();

    await grant("member");
    await loginAs(page, PERSONAS.stakeholderAlpha.email);
    // The row is drawn once the page's combined read says the person may copy, so its absence means something only after that.
    const panels = page.waitForResponse((response) => response.url().endsWith(`/requirement/${requirementId}/page-panels`));
    await page.goto(`/projects/${project.projectId}/requirements/${requirementId}`);
    const read: { parts: { path: string; body: { can_copy?: boolean } }[] } = await (await panels).json();
    expect(read.parts.find((part) => part.path.endsWith("/records/requirement/columns"))?.body.can_copy).toBe(false);
    await openMenu();
    await expect(copyRow).toHaveCount(0);

    await grant("stakeholder");
    await page.reload();
    await openMenu();
    await expect(copyRow).toBeVisible();
  });
});
