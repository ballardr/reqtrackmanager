// module-ownership-ok: tags are a core mechanism; a Persona is the sample record
import { expect, type Page, test } from "@playwright/test";

import { chooseRecordAddition, holdCleanupsForGroup, installCleanupAfterAll, installCleanupHook, RECORD_ADD_NAME } from "../e2e-workflows/helpers";
import { API_BASE_URL, openNew, openPeople, setUpOrg } from "../modules/stakeholders/helpers";

/**
 * Adds a tag on a Tags administration page: the page draws no creation fields, so "New tag" opens the dialog the
 * tag is named and coloured in (docs/ux-style-guide.md, "Pattern: creation controls on demand").
 */
async function addAdminTag(page: Page, name: string): Promise<void> {
  await page.getByRole("button", { name: "New tag", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "New tag" });
  await dialog.getByRole("textbox", { name: "Name", exact: true }).fill(name);
  await dialog.getByRole("button", { name: "Add tag", exact: true }).click();
  await expect(page.getByText("Tag added.")).toBeVisible();
  await expect(dialog).toHaveCount(0);
}

/** The Tags page shows no creation fields until "New tag" is pressed, and the new tag then appears in the table. */
test("the Tags page creates a tag on request, not from fields drawn above the table", async ({ page }) => {
  const { suffix, project } = await setUpOrg(page, "TagsOnDemand");
  const name = `On request ${suffix}`;
  await page.goto(`/projects/${project.id}/admin/tags`);
  await expect(page.getByRole("button", { name: "New tag", exact: true })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Name", exact: true })).toHaveCount(0);

  await addAdminTag(page, name);
  await expect(page.getByRole("table", { name: "Tags", exact: true }).getByText(name)).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Name", exact: true })).toHaveCount(0);
});

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: classify records with lightweight labels, find them again by label, and keep the
 * vocabulary tidy. This walks the whole loop on personas (a module record, so it also shows tags need
 * no per-module code): tag a record from its header, filter a list by the tag, rename the tag, add a
 * second tag and move every record to it with a previewed reclassify, then delete it with the strict
 * confirmation.
 *
 * Disposable org, created through the API and removed afterwards, so the spec depends on no seeded
 * state and can be repeated against the same database.
 */
test.describe.serial("tag a record, filter by the tag, rename it, reclassify and delete it", () => {
  // The scenario is one disposable organisation shared by its tests, each of which has its own time limit.
  installCleanupAfterAll();

  let page: Page;
  let suffix: number;
  let project: { id: string };
  let adminHeaders: { Authorization: string };
  let tagged: { id: string };
  let tagName: string;
  let renamed: string;
  let replacement: string;

  test.beforeAll(async ({ browser }) => {
    page = await (await browser.newContext()).newPage();
    ({ suffix, project, adminHeaders } = await setUpOrg(page, "Tags"));
    holdCleanupsForGroup();
    const create = async (name: string) =>
      (await (await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/modules/stakeholders/personas`, {
        headers: adminHeaders, data: { name },
      })).json()) as { id: string };
    tagged = await create(`Tagged persona ${suffix}`);
    await create(`Plain persona ${suffix}`);
    tagName = `Safety ${suffix}`;
    renamed = `Safety case ${suffix}`;
    replacement = `Regulatory ${suffix}`;
  });

  test.afterAll(async () => {
    await page.context().close();
  });

  test("a tag is added from the record's header and survives a reload", async () => {
  await page.goto(`/projects/${project.id}/modules/stakeholders/personas/${tagged.id}`);
  const plus = page.getByRole("button", { name: RECORD_ADD_NAME });
  await chooseRecordAddition(page, "Add tag");
  const box = page.getByRole("combobox", { name: "Tags" });
  await box.fill(tagName);
  // The chip shows at once and is saved in the background: wait for the save before reloading.
  const saved = page.waitForResponse((r) => r.url().includes("/tags") && r.request().method() === "PUT" && r.ok());
  await page.getByRole("option", { name: `Add tag "${tagName}"` }).click();
  await expect(page.getByRole("button", { name: `Remove tag ${tagName}` })).toBeVisible();
  await saved;
  // The (+) is level with the tag chip beside it (their vertical centres match).
  const chipBox = (await page.locator(".tag-chip").first().boundingBox())!;
  const plusBox = (await plus.boundingBox())!;
  expect(Math.abs((chipBox.y + chipBox.height / 2) - (plusBox.y + plusBox.height / 2))).toBeLessThan(1.5);
  await page.reload();
  await expect(page.getByRole("button", { name: `Remove tag ${tagName}` })).toBeVisible();
  });

  test("the tag shows in the record's Activity tab", async () => {
  await page.getByRole("tab", { name: "Activity" }).click();
  await expect(page.getByText(`added the tag "${tagName}"`)).toBeVisible();
  });

  test("the People list is narrowed by the tag", async () => {
  await page.goto(`/projects/${project.id}/modules/stakeholders/people?kind=persona`);
  await expect(page.getByText(`Plain persona ${suffix}`)).toBeVisible();
  await page.getByRole("button", { name: "Tags", exact: true }).click();
  await page.getByRole("checkbox", { name: tagName }).check();
  await page.keyboard.press("Escape");
  await expect(page.getByText(`Tagged persona ${suffix}`)).toBeVisible();
  await expect(page.getByText(`Plain persona ${suffix}`)).toBeHidden();
  });

  test("Project Admin renames the tag and every record shows the new name", async () => {
  await page.goto(`/projects/${project.id}/admin/tags`);
  await page.getByRole("button", { name: tagName, exact: true }).click();
  await page.getByRole("menuitem", { name: `Rename ${tagName}` }).click();
  const dialog = page.getByRole("dialog", { name: `Rename ${tagName}` });
  await dialog.getByRole("textbox").fill(renamed);
  await dialog.getByRole("button", { name: "Save name" }).click();
  await expect(page.getByText("Tag renamed.")).toBeVisible();
  await expect(page.getByRole("table", { name: "Tags", exact: true }).getByText(renamed)).toBeVisible();
  await page.goto(`/projects/${project.id}/modules/stakeholders/personas/${tagged.id}`);
  await expect(page.getByRole("button", { name: `Remove tag ${renamed}` })).toBeVisible();
  });

  test("the record count opens where the tag is used, in a dialog and not a page section", async () => {
  await page.goto(`/projects/${project.id}/admin/tags`);
  await expect(page.getByRole("heading", { name: "Where tags are used" })).toHaveCount(0);
  await page.getByRole("button", { name: `Show where ${renamed} is used`, exact: true }).click();
  const dialog = page.getByRole("dialog", { name: `Where "${renamed}" is used` });
  const row = dialog.getByRole("row", { name: /Persona/ });
  await expect(row).toContainText("1 record");
  await row.getByRole("button", { name: /Reclassify/ }).click();
  const reclassify = page.getByRole("dialog", { name: `Reclassify records tagged "${renamed}"` });
  await expect(reclassify.getByRole("combobox", { name: "Only these record types" })).toBeVisible();
  await expect(dialog).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(reclassify).toHaveCount(0);
  });

  test("a custom colour is typed as a hex code and shown on the tag; a bad code is refused", async () => {
  await page.goto(`/projects/${project.id}/admin/tags`);
  await page.getByRole("button", { name: renamed, exact: true }).click();
  await page.getByRole("menuitem", { name: `Change colour of ${renamed}` }).click();
  const dialog = page.getByRole("dialog", { name: `Change colour of ${renamed}` });
  const hex = dialog.getByRole("textbox", { name: `Colour of ${renamed} (hex code)` });
  await hex.fill("12f");
  await expect(dialog.getByRole("alert")).toHaveCount(0);
  await hex.fill("12f;x");
  await expect(dialog.getByRole("alert")).toBeVisible();
  await hex.fill("12f");
  await dialog.getByRole("button", { name: "Save colour" }).click();
  await expect(page.getByText("Colour saved.")).toBeVisible();
  await expect(page.getByRole("table", { name: "Tags", exact: true }).getByText("#1122ff")).toBeVisible();
  });

  test("a previewed reclassify moves the record to another tag", async () => {
  await page.goto(`/projects/${project.id}/admin/tags`);
  await addAdminTag(page, replacement);
  await page.getByRole("button", { name: renamed, exact: true }).click();
  await page.getByRole("menuitem", { name: `Reclassify records tagged ${renamed}` }).click();
  const dialog = page.getByRole("dialog", { name: `Reclassify records tagged "${renamed}"` });
  await dialog.getByRole("button", { name: "Add these tags" }).click();
  await page.getByRole("checkbox", { name: replacement }).check();
  await page.keyboard.press("Escape");
  await expect(dialog.getByRole("button", { name: "Apply" })).toBeDisabled();
  await dialog.getByRole("button", { name: "Preview" }).click();
  await expect(dialog.getByText("1 record matched: 1 tag addition and 1 removal.")).toBeVisible();
  await dialog.getByRole("button", { name: "Apply" }).click();
  await expect(page.getByText("Reclassified 1 record.")).toBeVisible();
  await page.goto(`/projects/${project.id}/modules/stakeholders/personas/${tagged.id}`);
  await expect(page.getByRole("button", { name: `Remove tag ${replacement}` })).toBeVisible();
  await expect(page.getByRole("button", { name: `Remove tag ${renamed}` })).toBeHidden();
  });

  test("deleting a tag needs its name typed and removes it from the record", async () => {
  await page.goto(`/projects/${project.id}/admin/tags`);
  await page.getByRole("button", { name: replacement, exact: true }).click();
  await page.getByRole("menuitem", { name: `Delete ${replacement}` }).click();
  const dialog = page.getByRole("dialog", { name: `Delete tag "${replacement}"?` });
  await expect(dialog.getByText(/removed from 1 record/)).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Delete tag" })).toBeDisabled();
  await dialog.getByRole("textbox").fill(replacement);
  await dialog.getByRole("button", { name: "Delete tag" }).click();
  await expect(page.getByText("Tag deleted. It was removed from 1 record.")).toBeVisible();
  await page.goto(`/projects/${project.id}/modules/stakeholders/personas/${tagged.id}`);
  await expect(page.getByRole("button", { name: `Remove tag ${replacement}` })).toBeHidden();
  });
});

/**
 * A restricted project accepts only listed tags: the record's box is a picker, an unlisted name is
 * refused with who can add it, and a tag the administrator adds becomes pickable.
 */
test("a restricted project accepts only listed tags", async ({ page }) => {
  const { suffix, project, adminHeaders } = await setUpOrg(page, "TagsRestricted");
  const persona = (await (await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/modules/stakeholders/personas`, {
    headers: adminHeaders, data: { name: `Restricted persona ${suffix}` },
  })).json()) as { id: string };
  const listed = `Listed ${suffix}`;

  await page.goto(`/projects/${project.id}/admin/tags`);
  await page.getByRole("combobox", { name: "Who can add a new tag" }).selectOption("restricted");
  await expect(page.getByText("Tag setting saved.")).toBeVisible();
  await addAdminTag(page, listed);

  await page.goto(`/projects/${project.id}/modules/stakeholders/personas/${persona.id}`);
  await chooseRecordAddition(page, "Add tag");
  const box = page.getByRole("combobox", { name: "Tags" });
  await expect(box).toHaveAttribute("placeholder", "Choose a tag…");
  await box.fill(`Made up ${suffix}`);
  await box.press("Enter");
  await expect(page.getByRole("alert").filter({ hasText: "Ask a project administrator" })).toBeVisible();
  await box.fill("");
  await box.fill(listed);
  await page.getByRole("option", { name: listed }).click();
  await expect(page.getByRole("button", { name: `Remove tag ${listed}` })).toBeVisible();
});

/**
 * The create form has a Tags field: the tags chosen there are applied once the record exists, and
 * "Tag selected" in the Requirements list adds a tag to several requirements in one previewed step.
 */
test("a create form applies the chosen tags, and the Requirements list tags the selected rows", async ({ page }) => {
  const { suffix, project, adminHeaders } = await setUpOrg(page, "TagsCreate");
  const personaName = `Created with tags ${suffix}`;
  const tag = `Pilot ${suffix}`;

  await test.step("a persona created with a tag carries it", async () => {
    await openPeople(page, project.id, "persona");
    await openNew(page, "Persona");
    const dialog = page.getByRole("dialog", { name: "New Persona (project)" });
    await dialog.getByLabel("Persona name").fill(personaName);
    await dialog.getByRole("button", { name: "Add tag" }).click();
    // The picker is a popover outside the dialog.
    await page.getByRole("combobox", { name: "Tags" }).fill(tag);
    await page.getByRole("option", { name: `Add tag "${tag}"` }).click();
    await expect(dialog.getByRole("button", { name: `Remove tag ${tag}` })).toBeVisible();
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await page.getByRole("button", { name: personaName }).click();
    await expect(page.getByRole("button", { name: `Remove tag ${tag}` })).toBeVisible();
  });

  await test.step("selected requirements are tagged together after a preview", async () => {
    const category = await (
      await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/components`, {
        headers: adminHeaders, data: { name: "Core", prefix: "COR" },
      })
    ).json();
    const sub = await (
      await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/categories`, {
        headers: adminHeaders, data: { component_id: category.id, name: "General", prefix: "GEN" },
      })
    ).json();
    const names = [`Bulk A ${suffix}`, `Bulk B ${suffix}`];
    for (const name of names) {
      const created = await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/requirements`, {
        headers: adminHeaders, data: { name, component_id: category.id, category_id: sub.id },
      });
      expect(created.ok()).toBeTruthy();
    }
    const created = await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/tags`, {
      headers: adminHeaders, data: { name: `Bulk ${suffix}` },
    });
    expect(created.ok()).toBeTruthy();

    await page.goto(`/projects/${project.id}/requirements`);
    await page.getByRole("button", { name: "List view" }).click();
    for (const name of names) await page.getByLabel(new RegExp(`^Select .*${name}$`)).check();
    await page.getByRole("button", { name: "Tag selected" }).click();
    const dialog = page.getByRole("dialog", { name: "Tag 2 selected requirements" });
    await dialog.getByRole("button", { name: "Add these tags" }).click();
    await page.getByRole("checkbox", { name: `Bulk ${suffix}` }).check();
    await page.keyboard.press("Escape");
    await dialog.getByRole("button", { name: "Preview" }).click();
    await expect(dialog.getByText("2 records matched: 2 tag additions and 0 removals.")).toBeVisible();
    await dialog.getByRole("button", { name: "Apply" }).click();
    await expect(page.getByText("Reclassified 2 records.")).toBeVisible();

    await page.getByRole("button", { name: "Tags", exact: true }).click();
    await page.getByRole("checkbox", { name: `Bulk ${suffix}` }).check();
    await page.keyboard.press("Escape");
    for (const name of names) await expect(page.getByText(name)).toBeVisible();
  });
});

/**
 * A record the organisation owns uses the organisation's tags, kept on Org Resources: tagged from a project
 * that shows it, the tag appears there with its usage, and not in the project's own list.
 */
test("an organisation-owned persona is tagged from a project and managed in Org Resources", async ({ page }) => {
  const { suffix, org, project, adminHeaders } = await setUpOrg(page, "TagsOrg");
  const persona = (await (await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/stakeholders/personas`, {
    headers: adminHeaders, data: { name: `Org persona ${suffix}` },
  })).json()) as { id: string };
  const tag = `Strategic ${suffix}`;

  await page.goto(`/projects/${project.id}/modules/stakeholders/personas/${persona.id}`);
  const saved = page.waitForResponse((r) => r.url().includes("/tags") && r.request().method() === "PUT" && r.ok());
  await chooseRecordAddition(page, "Add tag");
  await page.getByRole("combobox", { name: "Tags" }).fill(tag);
  await page.getByRole("option", { name: `Add tag "${tag}"` }).click();
  await saved;

  await page.goto(`/orgs/${org.id}/resources/tags`);
  await expect(page.getByRole("table", { name: "Tags", exact: true }).getByText(tag)).toBeVisible();
  await page.getByRole("button", { name: `Show where ${tag} is used`, exact: true }).click();
  const usage = page.getByRole("dialog", { name: `Where "${tag}" is used` });
  await expect(usage.getByRole("row", { name: /Persona/ })).toContainText("1 record");
  await page.keyboard.press("Escape");
  await expect(usage).toHaveCount(0);

  await page.goto(`/projects/${project.id}/admin/tags`);
  await expect(page.getByRole("table", { name: "Tags", exact: true })).toHaveCount(0);
  await expect(page.getByText(tag)).toBeHidden();
});
