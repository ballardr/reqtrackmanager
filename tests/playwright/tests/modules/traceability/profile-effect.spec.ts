import { expect, test } from "@playwright/test";

import { installCleanupHook, selectOrgAdminGroup, withFilters } from "../../e2e-workflows/helpers";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: Playwright e2e coverage of the search and filters of a governance profile's "Effect on projects" list.
 *
 * The test builds its own disposable org, so it does not depend on seeded state or on another test having run.
 */
test("a profile's effect on projects is searched by name or code, filtered, and kept in the address", async ({ page }) => {
  test.setTimeout(120_000);
  const { org, project, child } = await setUpOrg(page, "ProfileEffect", true, "Traceability & Governance");

  await page.goto(`/orgs/${org.id}/admin`);
  await selectOrgAdminGroup(page, "Profiles", "Governance");
  await page.getByRole("button", { name: "New profile" }).click();
  const dialog = page.getByRole("dialog", { name: "New profile" });
  await dialog.getByLabel("Name").fill("Effect profile");
  await dialog.getByLabel("Mode").selectOption({ label: "Default" });
  await dialog.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("heading", { name: "Effect profile" })).toBeVisible();

  const effect = page.getByRole("region", { name: "Effect on projects" });
  const rows = effect.getByRole("table", { name: "Projects reached by this profile" }).locator("tbody tr");
  const search = effect.getByRole("textbox", { name: "Search by project name or code" });
  await expect(rows).toHaveCount(2);

  await search.fill(child!.code);
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText(child!.name);

  await page.reload();
  await expect(search).toHaveValue(child!.code);
  await expect(rows).toHaveCount(1);

  await search.fill(project.name);
  await expect(rows).toContainText(project.name);
  await search.fill("");

  await withFilters(page, async () => {
    // Focus as a click would, so that Escape closes the popover and not the tooltip of the first field's help.
    const choice = page.getByRole("combobox", { name: "Project choice" });
    await choice.focus();
    await choice.selectOption({ label: "Opted in" });
  });
  await expect(effect.getByText("No projects match the search and filters.")).toBeVisible();
});

test("the profile's Overview counts what each kind of policy holds", async ({ page }) => {
  test.setTimeout(120_000);
  const { org } = await setUpOrg(page, "ProfileCounts", true, "Traceability & Governance");

  await page.goto(`/orgs/${org.id}/admin`);
  await selectOrgAdminGroup(page, "Profiles", "Governance");
  await page.getByRole("button", { name: "New profile" }).click();
  const dialog = page.getByRole("dialog", { name: "New profile" });
  await dialog.getByLabel("Name").fill("Counted profile");
  await dialog.getByLabel("Mode").selectOption({ label: "Default" });
  await dialog.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("heading", { name: "Counted profile" })).toBeVisible();

  const sets = page.getByRole("region", { name: "What this profile sets" });
  await expect(sets.getByText(/^\d+ set$/)).toHaveCount(0);

  await page.getByRole("tab", { name: "Rules" }).click();
  await page.getByRole("button", { name: "More ways to add a rule" }).click();
  await page.getByRole("menuitem", { name: "New rule from template" }).click();
  const chooser = page.getByRole("dialog", { name: "New rule from template" });
  await chooser.getByRole("combobox", { name: "Template" }).selectOption({ label: "Requirement has a verifying action" });
  await chooser.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("dialog", { name: "New rule" }).getByRole("button", { name: "Create" }).click();
  await expect(page.getByText("Rule created.")).toBeVisible();

  await page.getByRole("tab", { name: "Overview" }).click();
  await expect(sets.getByText("1 set", { exact: true })).toBeVisible();
});
