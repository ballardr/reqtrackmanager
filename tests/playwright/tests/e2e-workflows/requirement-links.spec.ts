import { expect, test } from "@playwright/test";

import { loginAs, openProject, openRequirementByCode, PERSONAS, PROJECT_NAMES, showLinkRelationships, closeDialogWithoutSaving } from "./helpers";
import { openAddLinkDialog } from "../modules/linksPanel";

/**
 * Job to be done: two requirements can be linked with a typed, bidirectional relationship (C-G-09): the link renders
 * with the correct display name from whichever requirement's page is open (`forward_name` from the source,
 * `reverse_name` from the target), resolved server-side, and can be removed from either end.
 *
 * Uses Alpha-1, which `backend/scripts/seed_e2e_dataset.py` seeds with a fixed custom link type ("E2E
 * Supersedes"/"E2E Is superseded by") and one fixed link (SW-PERF-002 -> HW-FN-001) that this spec only reads. The
 * create/remove flow uses two different, untouched requirements (HW-FN-005/SW-PERF-006), so the shared fixture is
 * never mutated.
 *
 * Links are shown and edited in the shared Links panel (`ArtefactLinksPanel`): "Add link" opens a dialog (record
 * finder, then the relationship) and removing a link goes through a `ConfirmDialog` (Tier 1). A link's phrase is
 * also one of the dialog's `<option>` labels, so every assertion is scoped to the panel's rendered rows (their
 * badge, or the real `<a>`) rather than a bare `getByText`.
 */
function linkBadge(page: import("@playwright/test").Page, text: string) {
  return page.locator(".artefact-links__phrase-label", { hasText: text });
}

const linksPanel = (page: import("@playwright/test").Page) => page.getByRole("region", { name: "Links", exact: true });

/** Links the open requirement to the requirement named `target` with `relationship` via the panel's dialog. */
async function addRequirementLink(page: import("@playwright/test").Page, relationship: string, target: string) {
  await openAddLinkDialog(page, linksPanel(page));
  const modal = page.getByRole("dialog", { name: "Add a link" });
  await modal.getByLabel("Link to").selectOption({ label: "Requirement" });
  await modal.getByLabel("Search").fill(target);
  const targetSelect = modal.getByLabel("Record");
  await expect(targetSelect.locator("option", { hasText: target })).toHaveCount(1);
  await targetSelect.selectOption({ label: await targetSelect.locator("option", { hasText: target }).innerText() });
  // The relationship is chosen after the record, from those usable for it.
  await modal.getByLabel("Relationship").selectOption({ label: relationship });
  await modal.getByRole("button", { name: "Add link" }).click();
  await expect(modal).not.toBeVisible();
}

/** Removes the link whose row reads `phrase`, confirming the dialog. */
async function removeLink(page: import("@playwright/test").Page, phrase: string) {
  await linksPanel(page).getByRole("button", { name: new RegExp(`^Remove link: ${phrase}`) }).click();
  const dialog = page.getByRole("dialog", { name: "Remove this link?" });
  await dialog.getByRole("button", { name: "Remove link" }).click();
  await expect(dialog).not.toBeVisible();
}

/** Signs in and opens Alpha-1's requirement list. */
async function openRequirements(page: import("@playwright/test").Page) {
  await showLinkRelationships(page);
  await loginAs(page, PERSONAS.orgAdminAlphaBeta.email);
  await openProject(page, PROJECT_NAMES.alpha1);
  await page.getByRole("link", { name: "Requirements", exact: true }).click();
}

/**
 * Resets one test's pair before it runs: deletes any `source` -> `target` link an earlier
 * run left behind (a run that times out before its removal step leaks the link, and the picker then omits the
 * already-linked target). Never touches the seeded SW-PERF-002 -> HW-FN-001 fixture.
 */
async function removeLeftoverLinks(page: import("@playwright/test").Page, source: string, target: string) {
  const projectId = page.url().match(/projects\/([0-9a-f-]+)/)![1];
  const token = await page.evaluate(() => localStorage.getItem("reqtrack_token"));
  const headers = { Authorization: `Bearer ${token}` };
  const base = `http://localhost:8000/api/v1/projects/${projectId}/requirements`;
  const matches: { id: string; unique_code: string }[] = await (
    await page.request.get(`${base}?search=${source}`, { headers })
  ).json();
  const requirement = matches.find((r) => r.unique_code === source);
  if (!requirement) return;
  const links: { id: string; other_requirement_unique_code: string }[] = await (
    await page.request.get(`${base}/${requirement.id}/links`, { headers })
  ).json();
  for (const link of links.filter((l) => l.other_requirement_unique_code === target)) {
    await page.request.delete(`${base}/${requirement.id}/links/${link.id}`, { headers });
  }
}

test.describe("requirement traceability links", () => {
  // Separate tests, one pair of requirements each, so each stays within the default time budget under load.
  test("the seeded custom link type reads correctly from both ends", async ({ page }) => {
    await openRequirements(page);

    await test.step("the seeded fixed link shows the forward name on its source requirement", async () => {
      await openRequirementByCode(page, "SW-PERF-002");
      await expect(linkBadge(page, "E2E Supersedes")).toBeVisible();
      await expect(page.getByRole("link", { name: /HW-FN-001/ })).toBeVisible();
    });

    await test.step("and the reverse name on its target requirement", async () => {
      await page.getByRole("link", { name: /HW-FN-001/ }).click();
      await expect(page.url()).toContain("/requirements/");
      await expect(linkBadge(page, "E2E Is superseded by")).toBeVisible();
      await expect(page.getByRole("link", { name: /SW-PERF-002/ })).toBeVisible();
    });
  });

  test("a link added in the panel shows on both ends and is removed from either", async ({ page }) => {
    await openRequirements(page);
    await removeLeftoverLinks(page, "HW-FN-005", "SW-PERF-006");

    await test.step("add a new 'Depends on' link between two other requirements via the panel's 'Add link' dialog", async () => {
      await page.getByRole("link", { name: "Requirements", exact: true }).click();
      await openRequirementByCode(page, "HW-FN-005");
      await addRequirementLink(page, "Depends on", "SW-PERF-006");
      await expect(linkBadge(page, "Depends on")).toBeVisible();
      await expect(page.getByRole("link", { name: /SW-PERF-006/ })).toBeVisible();
    });

    await test.step("the reverse name shows on the target requirement's own page", async () => {
      await page.getByRole("link", { name: "Requirements", exact: true }).click();
      await openRequirementByCode(page, "SW-PERF-006");
      await expect(linkBadge(page, "Is a dependency of")).toBeVisible();
      await expect(page.getByRole("link", { name: /HW-FN-005/ })).toBeVisible();
    });

    await test.step("remove the link from the target requirement's own page (confirming the ConfirmDialog); it disappears from both ends", async () => {
      await removeLink(page, "Is a dependency of");
      await expect(linkBadge(page, "Is a dependency of")).toHaveCount(0);

      await page.getByRole("link", { name: "Requirements", exact: true }).click();
      await openRequirementByCode(page, "HW-FN-005");
      await expect(linkBadge(page, "Depends on")).toHaveCount(0);
    });
  });

  test("the add-link dialog's search narrows the offered records", async ({ page }) => {
    await openRequirements(page);
    await removeLeftoverLinks(page, "HW-FN-007", "SW-PERF-008");

    await test.step("only the matching record is offered, and the link can be made and removed", async () => {
      // An otherwise-untouched pair (neither seeded with a fixed link/action/attachment nor used by any other spec),
      // added then immediately removed so this step is self-contained and leaves no state behind.
      await page.getByRole("link", { name: "Requirements", exact: true }).click();
      await openRequirementByCode(page, "HW-FN-007");
      await openAddLinkDialog(page, linksPanel(page));
      const modal = page.getByRole("dialog", { name: "Add a link" });
      await modal.getByLabel("Link to").selectOption({ label: "Requirement" });
      await modal.getByLabel("Search").fill("SW-PERF-008");
      // The search actually filters: only the matching requirement is offered.
      await expect(modal.getByLabel("Record").locator("option", { hasText: "SW-PERF-008" })).toHaveCount(1);
      await expect(modal.getByLabel("Record").locator("option", { hasText: "HW-FN-001" })).toHaveCount(0);
      await closeDialogWithoutSaving(modal, { unsaved: true });
      await addRequirementLink(page, "Depends on", "SW-PERF-008");
      await expect(linkBadge(page, "Depends on")).toBeVisible();
      await expect(page.getByRole("link", { name: /SW-PERF-008/ })).toBeVisible();

      await removeLink(page, "Depends on");
      await expect(linkBadge(page, "Depends on")).toHaveCount(0);
    });
  });
});
