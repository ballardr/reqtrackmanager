import { expect, test } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API = "http://localhost:8000";

/**
 * Job to be done: an address that names a record or a list of the System Architecture module by its own path keeps working
 * as a link. The Baselines list address opens the Baselines tab, and the address of a state opens the state machine diagram
 * that holds it with the state selected, so a notification, a link or a bookmark of either lands on the right screen.
 *
 * Builds its own disposable organisation and project with the module on, and the element and diagram through the API as setup.
 */
test.describe("System Architecture: list and state addresses", () => {
  test("the Baselines address opens the Baselines tab, and a state address opens its diagram with the state selected", async ({ page }) => {
    const { suffix, project, adminHeaders } = await setUpOrg(page, "ArchRedirects", false, "System Architecture");
    const base = `${API}/api/v1/projects/${project.id}/modules/architecture`;
    const types = await (await page.request.get(`${base}/element-types`, { headers: adminHeaders })).json();
    const element = await (
      await page.request.post(`${base}/elements`, { headers: adminHeaders, data: { name: `Pump ${suffix}`, element_type_id: types[0].id, activate: true } })
    ).json();
    const diagram = await (
      await page.request.post(`${base}/state-machine-diagrams`, { headers: adminHeaders, data: { name: `Pump modes ${suffix}`, element_id: element.id } })
    ).json();
    const added = await page.request.post(`${base}/state-machine-diagrams/${diagram.id}/states`, {
      headers: adminHeaders, data: { version: diagram.version, name: `Priming ${suffix}`, kind: "state", x: 80, y: 80, width: 160, height: 64 },
    });
    expect(added.ok(), await added.text()).toBeTruthy();
    const state = await added.json();

    await test.step("the Baselines address opens the Baselines tab of the architecture page", async () => {
      await page.goto(`/projects/${project.id}/modules/architecture/baselines`);
      await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/modules/architecture\\?tab=baselines$`));
      await expect(page.getByRole("tab", { name: "Baselines" })).toHaveAttribute("aria-selected", "true");
    });

    await test.step("a state address opens the diagram that holds the state, with the state named in the address", async () => {
      await page.goto(`/projects/${project.id}/modules/architecture/states/${state.id}`);
      await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/modules/architecture/state-machine-diagrams/${diagram.id}\\?state=${state.id}$`));
      await expect(page.getByText(`Priming ${suffix}`).first()).toBeVisible();
    });

    await test.step("an address of a state that does not exist says so", async () => {
      await page.goto(`/projects/${project.id}/modules/architecture/states/00000000-0000-0000-0000-000000000000`);
      await expect(page.getByText("This state could not be found, or you do not have access to it.")).toBeVisible();
    });
  });
});
