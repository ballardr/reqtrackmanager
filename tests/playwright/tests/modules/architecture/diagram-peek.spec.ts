import { expect, test, type Page } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API = "http://localhost:8000";

/**
 * Job to be done: a person editing a block diagram checks what is inside a block (its diagram of the inside, or its state
 * machine diagram) without leaving the page, so unsaved edits stay where they are, and goes to the diagram only when they choose.
 *
 * Disposable org, admin and project via `setUpOrg` with System Architecture on. Through the API: a plant element holding a
 * pump (its child), a diagram of the plant's inside, a state machine diagram of the plant, a plain element, and the block
 * diagram that places them all.
 */
async function setUp(page: Page, label: string) {
  const { suffix, project, adminHeaders } = await setUpOrg(page, label, true, "System Architecture");
  const arch = `${API}/api/v1/projects/${project.id}/modules/architecture`;
  const types = await (await page.request.get(`${arch}/element-types`, { headers: adminHeaders })).json();
  const post = async (path: string, data: object) => {
    const res = await page.request.post(`${arch}/${path}`, { headers: adminHeaders, data });
    expect(res.ok(), await res.text()).toBeTruthy();
    return res.json();
  };
  const plant = await post("elements", { name: `Plant ${suffix}`, element_type_id: types[0].id, activate: true });
  await post("elements", { name: `Pump ${suffix}`, element_type_id: types[0].id, parent_id: plant.id, activate: true });
  const other = await post("elements", { name: `Shed ${suffix}`, element_type_id: types[0].id, activate: true });
  const inside = await post("diagrams", { name: `Plant inside ${suffix}`, scope_element_id: plant.id, activate: true, populate: true });
  const machine = await post("state-machine-diagrams", { name: `Plant modes ${suffix}`, element_id: plant.id });
  const diagram = await post("diagrams", { name: `Site ${suffix}`, activate: true, populate: true });
  const root = `/projects/${project.id}/modules/architecture`;
  return { suffix, plant, other, inside, machine, diagram, root, blockPath: `${root}/diagrams/${diagram.id}` };
}

test.describe("System Architecture: peek inside a block", () => {
  test("the badge previews the diagram of the inside, read-only, and leaves unsaved changes alone", async ({ page }) => {
    const s = await setUp(page, "Peek");
    await page.goto(s.blockPath);
    const plantBox = page.getByLabel(`Plant ${s.suffix}, node`, { exact: true });
    await expect(plantBox).toBeVisible();

    await test.step("only blocks with something inside carry a preview badge", async () => {
      await expect(page.getByRole("button", { name: /^Preview what is inside/ })).toHaveCount(1);
      const shed = page.locator(".react-flow__node", { has: page.getByLabel(`Shed ${s.suffix}, node`, { exact: true }) });
      await expect(shed.getByRole("button", { name: /^Preview what is inside/ })).toHaveCount(0);
    });

    await test.step("make an unsaved change", async () => {
      await page.getByLabel(`Shed ${s.suffix}, node`, { exact: true }).focus();
      await page.keyboard.press("Enter");
      await page.keyboard.press("ArrowRight");
      await expect(page.getByRole("button", { name: "Save diagram" })).toBeEnabled();
    });

    await test.step("the badge lists the diagram of the inside and the state machine diagram, and the first is previewed", async () => {
      await page.getByRole("button", { name: "Preview what is inside (2 available)" }).click();
      await page.getByRole("button", { name: new RegExp(`Plant inside ${s.suffix}`) }).click();
      const panel = page.getByRole("dialog", { name: new RegExp(`^Preview of .*Plant inside ${s.suffix}`) });
      await expect(panel).toBeVisible();
      await expect(panel.getByLabel(`Pump ${s.suffix}, node`, { exact: true })).toBeVisible();
    });

    await test.step("closing the panel leaves the page, its address and its unsaved change as they were", async () => {
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog")).toHaveCount(0);
      await expect(page).toHaveURL(new RegExp(`${s.blockPath}`));
      await expect(page.getByRole("button", { name: "Save diagram" })).toBeEnabled();
    });
  });

  test("Open asks before discarding changes and then goes to the diagram", async ({ page }) => {
    const s = await setUp(page, "PeekOpen");
    await page.goto(s.blockPath);
    await page.getByLabel(`Shed ${s.suffix}, node`, { exact: true }).focus();
    await page.keyboard.press("Enter");
    await page.keyboard.press("ArrowRight");
    await expect(page.getByRole("button", { name: "Save diagram" })).toBeEnabled();

    await page.getByRole("button", { name: "Preview what is inside (2 available)" }).click();
    await page.getByRole("button", { name: new RegExp(`Plant inside ${s.suffix}`) }).click();
    await page.getByRole("dialog", { name: /^Preview of/ }).getByRole("button", { name: "Open diagram" }).click();
    const confirm = page.getByRole("dialog", { name: "Leave this diagram?" });
    await expect(confirm).toBeVisible();
    await confirm.getByRole("button", { name: "Leave" }).click();
    await expect(page).toHaveURL(new RegExp(`${s.root}/diagrams/${s.inside.id}`));
  });

  test("the Selection card and the Outline reach the preview by keyboard, and a state machine diagram can be previewed", async ({ page }) => {
    const s = await setUp(page, "PeekKey");
    await page.goto(s.blockPath);
    const plantBox = page.getByLabel(`Plant ${s.suffix}, node`, { exact: true });
    await expect(plantBox).toBeVisible();

    await test.step("the Selection card lists what is inside; Back returns to the list", async () => {
      await plantBox.focus();
      await page.keyboard.press("Enter");
      await page.getByRole("group", { name: "Actions" }).getByRole("button", { name: "Preview inside" }).click();
      const list = page.getByRole("dialog", { name: `Inside Plant ${s.suffix}` });
      await expect(list).toBeVisible();
      await list.getByRole("button", { name: new RegExp(`Plant modes ${s.suffix}`) }).click();
      const preview = page.getByRole("dialog", { name: new RegExp(`^Preview of .*Plant modes ${s.suffix}`) });
      await expect(preview).toBeVisible();
      await preview.getByRole("button", { name: `Inside Plant ${s.suffix}` }).click();
      await expect(page.getByRole("dialog", { name: `Inside Plant ${s.suffix}` })).toBeVisible();
      await page.keyboard.press("Escape");
    });

    await test.step("the Outline has a Preview inside button beside the element", async () => {
      await page.goto(`${s.blockPath}?tab=outline`);
      await page.getByRole("button", { name: "Preview inside" }).first().click();
      await expect(page.getByRole("dialog", { name: `Inside Plant ${s.suffix}` })).toBeVisible();
    });
  });
});
