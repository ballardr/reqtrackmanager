import { expect, test, type Page } from "@playwright/test";

import { installCleanupHook, selectOptionContaining } from "../../e2e-workflows/helpers";
import { openAddLinkDialog } from "../linksPanel";
import { createRisk } from "../risk_management/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done:
 * record which part of the system a risk affects, and which part a stakeholder uses, from the Links panel of the
 * risk and of the stakeholder, and see the link again from the element.
 *
 * Each test builds its own disposable organisation.
 */

/** Links the open record to the element `name` with `relationship`, through the Links panel. */
async function linkToElement(page: Page, relationship: string, name: string): Promise<void> {
  const panel = page.getByRole("region", { name: "Links", exact: true });
  await openAddLinkDialog(page, panel);
  const dialog = page.getByRole("dialog", { name: "Add a link" });
  await dialog.getByLabel("Link to").selectOption({ label: "Element" });
  const record = dialog.getByLabel("Record");
  await expect(record.locator("option", { hasText: name })).toHaveCount(1);
  await selectOptionContaining(record, name);
  await dialog.getByLabel("Relationship").selectOption({ label: relationship });
  await dialog.getByRole("button", { name: "Add link" }).click();
  await expect(page.getByText("Link added.").last()).toBeVisible();
  await expect(panel.getByRole("link", { name: new RegExp(name) })).toBeVisible();
}

/** A disposable project with System Architecture and Risk Management on, and one active element. */
async function setUpElement(page: Page, label: string) {
  const setup = await setUpOrg(page, label);
  for (const key of ["architecture", "risk_management"]) {
    const enabled = await page.request.put(`${API_BASE_URL}/api/v1/orgs/${setup.org.id}/modules/${key}`, { headers: setup.adminHeaders, data: { enabled: true } });
    expect(enabled.ok(), await enabled.text()).toBeTruthy();
  }
  const api = `${API_BASE_URL}/api/v1/projects/${setup.project.id}/modules/architecture`;
  const types = await (await page.request.get(`${api}/element-types`, { headers: setup.adminHeaders })).json();
  const name = `Flight controller ${setup.suffix}`;
  const created = await page.request.post(`${api}/elements`, { headers: setup.adminHeaders, data: { name, element_type_id: types[0].id, activate: true } });
  expect(created.ok(), await created.text()).toBeTruthy();
  return { ...setup, element: { id: (await created.json()).id as string, name } };
}

test("a risk impacts an element, and the element shows the risk", async ({ page }) => {
  const { suffix, project, adminHeaders, element } = await setUpElement(page, "ElRisk");
  const title = `Controller fails ${suffix}`;
  const risk = await createRisk(page, project.id, adminHeaders, { title });

  await page.goto(`/projects/${project.id}/modules/risk_management/risks/${risk.id}`);
  await linkToElement(page, "Impacts", element.name);

  await page.goto(`/projects/${project.id}/modules/architecture/elements/${element.id}`);
  await expect(page.getByRole("region", { name: "Links", exact: true }).getByRole("link", { name: new RegExp(title) })).toBeVisible();
});

test("a stakeholder uses an element, and the element shows the stakeholder", async ({ page }) => {
  const { suffix, project, adminHeaders, element } = await setUpElement(page, "ElStake");
  const name = `Launch operator ${suffix}`;
  const created = await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/modules/stakeholders/stakeholders`, { headers: adminHeaders, data: { name } });
  expect(created.ok(), await created.text()).toBeTruthy();

  await page.goto(`/projects/${project.id}/modules/stakeholders/stakeholders/${(await created.json()).id}`);
  await linkToElement(page, "Uses", element.name);

  await page.goto(`/projects/${project.id}/modules/architecture/elements/${element.id}`);
  await expect(page.getByRole("region", { name: "Links", exact: true }).getByRole("link", { name: new RegExp(name) })).toBeVisible();
});
