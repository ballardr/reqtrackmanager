import { expect, test } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API = "http://localhost:8000";

/**
 * Job to be done: put an element on another block diagram, and take it off one, from the element's own page without opening a
 * diagram editor. The Diagrams card's menu has Add to a diagram (the picker lists only diagrams that do not show the element); a
 * row for a diagram that draws the element has Remove from diagram, which asks first. Each change ends in a toast and the card
 * reads its list again.
 *
 * Disposable org, admin and project via `setUpOrg` with System Architecture on; records are created through the API as setup.
 */
test.describe("System Architecture: add an element to a diagram and remove it", () => {
  test("an element is added to a diagram from its page and removed after confirming", async ({ page }) => {
    const { suffix, project, adminHeaders } = await setUpOrg(page, "ArchPlace", true, "System Architecture");
    const arch = `${API}/api/v1/projects/${project.id}/modules/architecture`;
    const post = async (path: string, data: object) => {
      const res = await page.request.post(`${arch}/${path}`, { headers: adminHeaders, data });
      expect(res.ok(), await res.text()).toBeTruthy();
      return res.json();
    };
    const elementType = (await (await page.request.get(`${arch}/element-types`, { headers: adminHeaders })).json())[0].id;
    const element = await post("elements", { name: `Gateway ${suffix}`, element_type_id: elementType, activate: true });
    const other = await post("elements", { name: `Orders ${suffix}`, element_type_id: elementType, activate: true });
    const network = await post("diagrams", { name: `Network view ${suffix}` });
    const overview = await post("diagrams", { name: `Overview ${suffix}` });
    const saved = await page.request.put(`${arch}/diagrams/${overview.id}/layout`, {
      headers: adminHeaders, data: { version: overview.version, placements: [{ element_id: other.id }] },
    });
    expect(saved.ok(), await saved.text()).toBeTruthy();
    const placedOn = async (diagramId: string) => {
      const view = await (await page.request.get(`${arch}/diagrams/${diagramId}/view`, { headers: adminHeaders })).json();
      return (view.nodes as { element_id: string }[]).map((node) => node.element_id);
    };

    await page.goto(`/projects/${project.id}/modules/architecture/elements/${element.id}`);
    const card = page.getByRole("region", { name: "Diagrams" });

    await test.step("the card says the element is on no diagram and offers a menu with Add to a diagram", async () => {
      await expect(card.getByText("Not on any diagram.")).toBeVisible();
      await expect(card.getByRole("button", { name: /^Remove from diagram/ })).toHaveCount(0);
    });

    await test.step("the dialog asks for a diagram and adds the element to the one chosen", async () => {
      await card.getByRole("button", { name: `Gateway ${suffix} diagram actions` }).click();
      await page.getByRole("menuitem", { name: "Add to a diagram" }).click();
      const dialog = page.getByRole("dialog", { name: `Add Gateway ${suffix} to a diagram` });
      await expect(dialog.getByRole("button", { name: "Add" })).toBeDisabled();
      await dialog.getByRole("combobox", { name: "Diagram" }).selectOption(network.id);
      await dialog.getByRole("button", { name: "Add" }).click();
      await expect(page.getByText(/now shows this element/)).toBeVisible();
      await expect(dialog).toBeHidden();
    });

    await test.step("the card lists the diagram and the diagram holds the element", async () => {
      await expect(card.getByRole("link", { name: new RegExp(`Network view ${suffix}`) })).toBeVisible();
      expect(await placedOn(network.id)).toContain(element.id);
    });

    await test.step("a diagram that already shows the element is no longer offered", async () => {
      await card.getByRole("button", { name: `Gateway ${suffix} diagram actions` }).click();
      await page.getByRole("menuitem", { name: "Add to a diagram" }).click();
      const dialog = page.getByRole("dialog", { name: `Add Gateway ${suffix} to a diagram` });
      await expect(dialog.getByRole("option", { name: new RegExp(`Network view ${suffix}`) })).toHaveCount(0);
      await expect(dialog.getByRole("option", { name: new RegExp(`Overview ${suffix}`) })).toHaveCount(1);
      await dialog.getByRole("button", { name: "Close" }).click();
      await expect(dialog).toBeHidden();
    });

    await test.step("Remove from diagram asks first, and cancelling keeps the element on it", async () => {
      await card.getByRole("button", { name: new RegExp(`Network view ${suffix} actions$`) }).click();
      await page.getByRole("menuitem", { name: "Remove from diagram" }).click();
      const dialog = page.getByRole("dialog", { name: "Remove this element from the diagram?" });
      await dialog.getByRole("button", { name: "Cancel" }).click();
      expect(await placedOn(network.id)).toContain(element.id);
    });

    await test.step("confirming removes the element from the diagram only", async () => {
      await card.getByRole("button", { name: new RegExp(`Network view ${suffix} actions$`) }).click();
      await page.getByRole("menuitem", { name: "Remove from diagram" }).click();
      await page.getByRole("dialog", { name: "Remove this element from the diagram?" }).getByRole("button", { name: "Remove" }).click();
      await expect(page.getByText(/no longer shows this element/)).toBeVisible();
      await expect(card.getByText("Not on any diagram.")).toBeVisible();
      expect(await placedOn(network.id)).not.toContain(element.id);
      const still = await page.request.get(`${arch}/elements/${element.id}`, { headers: adminHeaders });
      expect(still.ok()).toBeTruthy();
    });
  });
});
