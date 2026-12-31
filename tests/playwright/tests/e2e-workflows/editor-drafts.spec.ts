import { expect, type Page, test } from "@playwright/test";

import { setUpOrg } from "../modules/stakeholders/helpers";
import { installCleanupHook } from "./helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API = "http://localhost:8000/api/v1";
const overviewStored = (page: Page) => page.waitForResponse((r) => r.url().endsWith("/overview-layout") && r.request().method() === "PUT");
const saveStatus = (page: Page) => page.getByRole("status", { name: "Save status" });

/** Turns Auto-save off through the switch and waits for the choice to be stored. */
async function autoSaveOff(page: Page) {
  const stored = page.waitForResponse((r) => r.url().includes("/auth/me/preferences") && r.ok());
  await page.getByRole("switch", { name: "Auto-save" }).click();
  await stored;
}

/**
 * Job to be done: a person editing the overview, a report pack or the record grid does not lose the work by
 * navigating away, reloading or closing the tab. Each editor keeps its unsaved changes as a draft in this browser and
 * puts them back; the overview stores by itself once editing pauses (the person's one Auto-save choice); the Save key
 * stores in all three. The pack and the grid never save by themselves: a pack save is a version with a note, and a grid
 * save is one audited update per record.
 *
 * Every test works in its own disposable organisation and administrator, so the Auto-save choice never leaks.
 */
test.describe("Editor drafts", () => {
  test("the overview stores by itself, and with Auto-save off keeps a draft across a reload that the Save key stores", async ({ page }) => {
    const { project } = await setUpOrg(page, "overview-draft");
    await page.goto(`/projects/${project.id}`);

    await test.step("with Auto-save on, a change is stored once editing pauses and Done leaves the editor", async () => {
      await page.getByRole("button", { name: "Customise overview" }).click();
      const editor = page.locator('[data-overview-editor="project"]');
      await expect(editor.getByRole("button", { name: "Save", exact: true })).toHaveCount(0);
      const stored = overviewStored(page);
      await editor.getByRole("button", { name: "Hide Change requests rejected" }).click();
      expect((await stored).ok()).toBeTruthy();
      await expect(saveStatus(page)).toHaveText(/^Saved /);
      await editor.getByRole("button", { name: "Done" }).click();
      await expect(page.locator('[data-widget-id="cr-rejected"]')).toHaveCount(0);
      await page.reload();
      await expect(page.locator('[data-widget-id="cr-approved"]')).toBeVisible();
      await expect(page.locator('[data-widget-id="cr-rejected"]')).toHaveCount(0);
    });

    await test.step("with Auto-save off, a change is kept as a draft and comes back after a reload", async () => {
      await page.getByRole("button", { name: "Customise overview" }).click();
      const editor = page.locator('[data-overview-editor="project"]');
      await autoSaveOff(page);
      await editor.getByRole("button", { name: "Hide Change requests approved" }).click();
      await expect(saveStatus(page)).toHaveText("Unsaved changes kept in this browser");
      await page.reload();
      await page.getByRole("button", { name: "Customise overview" }).click();
      await expect(page.locator('[data-overview-editor="project"]').getByRole("button", { name: "Show Change requests approved" })).toBeVisible();
      await expect(saveStatus(page)).toHaveText("Unsaved changes kept in this browser");
    });

    await test.step("the Save key stores the restored draft", async () => {
      const stored = overviewStored(page);
      await page.keyboard.press("ControlOrMeta+s");
      expect((await stored).ok()).toBeTruthy();
      await expect(page.getByText("Overview saved.")).toBeVisible();
      await expect(page.locator('[data-widget-id="cr-approved"]')).toHaveCount(0);
    });
  });

  test("a report pack keeps its unsaved changes across a reload, Discard changes drops them, and the Save key opens the note", async ({ page }) => {
    const { project, adminHeaders } = await setUpOrg(page, "pack-draft");
    const created = await page.request.post(`${API}/projects/${project.id}/report-packs`, {
      headers: adminHeaders, data: { name: "Draft pack", description: "", definition: { schema_version: 1, entries: [] } },
    });
    expect(created.ok(), await created.text()).toBeTruthy();
    const pack = await created.json();
    await page.goto(`/projects/${project.id}/report-packs/${pack.id}`);
    const fileName = page.getByRole("textbox", { name: "Zip file name" });

    await test.step("an edit is kept across a reload", async () => {
      await fileName.fill("handover");
      await expect(page.getByText("Unsaved changes")).toBeVisible();
      await page.reload();
      await expect(fileName).toHaveValue("handover");
      await expect(page.getByText("Unsaved changes")).toBeVisible();
    });

    await test.step("Discard changes returns the pack to its stored version and removes the draft", async () => {
      await page.getByRole("button", { name: "Discard changes" }).click();
      await page.getByRole("dialog", { name: "Discard your changes?" }).getByRole("button", { name: "Discard changes" }).click();
      await expect(fileName).toHaveValue("");
      await page.reload();
      await expect(fileName).toHaveValue("");
      await expect(page.getByText("Unsaved changes")).toHaveCount(0);
    });

    await test.step("leaving keeps the draft without asking, and the Save key stores a version from the note popover", async () => {
      await fileName.fill("handover");
      await page.getByRole("button", { name: /Report packs/ }).click();
      await expect(page.getByRole("dialog", { name: "Leave without saving?" })).toHaveCount(0);
      await page.goBack();
      await expect(fileName).toHaveValue("handover");
      await page.locator("body").click({ position: { x: 0, y: 0 } });
      await page.keyboard.press("ControlOrMeta+s");
      const popover = page.getByRole("dialog", { name: "Save new version" });
      await popover.getByRole("textbox", { name: "Note on this change" }).fill("From the key");
      await popover.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByText("Saved as version 2.")).toBeVisible();
      await expect(page.getByText("Unsaved changes")).toHaveCount(0);
    });
  });

  test("the record grid keeps its changes across a reload and the Save key saves them", async ({ page, request }) => {
    const { project, adminHeaders, suffix } = await setUpOrg(page, "grid-draft", false, "Context & Strategy");
    const base = `${API}/projects/${project.id}/modules/context_strategy`;
    const types = await (await request.get(`${base}/pain-point-types`, { headers: adminHeaders })).json();
    const created = await request.post(`${base}/pain-points`, {
      headers: adminHeaders, data: { pain_point_type_id: types[0].id, title: `Draft problem ${suffix}`, description: "x" },
    });
    expect(created.ok(), await created.text()).toBeTruthy();
    const painPoint = await created.json();

    await page.goto(`/projects/${project.id}/modules/context_strategy/pain-points`);
    await page.getByRole("button", { name: "Grid view" }).click();
    const severity = () => page.getByRole("table", { name: "Pain points grid" }).getByRole("combobox", { name: `Severity for ${painPoint.unique_code}` });

    await test.step("a changed cell is kept across a reload", async () => {
      await severity().selectOption({ label: "Blocker" });
      await expect(page.getByRole("button", { name: "Save 1 change" })).toBeEnabled();
      await page.reload();
      await page.getByRole("button", { name: "Grid view" }).click();
      await expect(severity().locator("option:checked")).toHaveText("Blocker");
      await expect(page.getByRole("button", { name: "Save 1 change" })).toBeEnabled();
    });

    await test.step("the Save key saves the restored change and the draft is gone after a reload", async () => {
      await page.keyboard.press("ControlOrMeta+s");
      await expect(page.getByText("1 saved.")).toBeVisible();
      await page.reload();
      await page.getByRole("button", { name: "Grid view" }).click();
      await expect(severity().locator("option:checked")).toHaveText("Blocker");
      await expect(page.getByRole("button", { name: "Save changes" })).toBeDisabled();
    });
  });
});
