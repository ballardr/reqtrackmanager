import { expect, test } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { clickMenuRow } from "../../menuTree";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: an architect organises a long list of elements into folders (Software, with Modules inside it),
 * files an element when creating it, narrows the list to a folder, moves several elements at once and deletes a folder
 * without losing anything. Folders only organise the list; they change nothing about the model.
 *
 * Disposable org, admin and project via `setUpOrg` with System Architecture switched on; everything else through the UI.
 */
test.describe("System Architecture: folders", () => {
  test("an architect files, filters, moves and deletes folders of elements", async ({ page }) => {
    const { suffix, project } = await setUpOrg(page, "Folders", false, "System Architecture");
    const auth = `Auth ${suffix}`;
    const loose = `Loose ${suffix}`;

    await test.step("open the Elements tab, which starts with no folders", async () => {
      await page.goto(`/projects/${project.id}/modules/architecture?tab=elements`);
      await expect(page.getByRole("button", { name: "New folder" })).toHaveCount(0);
      await expect(page.getByRole("button", { name: /^Folder / })).toHaveCount(0);
      await page.getByRole("button", { name: "List actions" }).click();
      await expect(page.getByRole("menuitem", { name: "New folder" })).toBeVisible();
      await expect(page.getByRole("menuitem", { name: "Edit folder" })).toHaveCount(0);
      await page.keyboard.press("Escape");
    });

    await test.step("make a folder and a folder inside the chosen one", async () => {
      await page.getByRole("button", { name: "List actions" }).click();
      await clickMenuRow(page, "New folder");
      const dialog = page.getByRole("dialog", { name: "New folder" });
      await dialog.getByLabel("Name", { exact: true }).fill("Software");
      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByText("Folder created.")).toBeVisible();
      await page.getByRole("button", { name: "Folder Software" }).click();

      await page.getByRole("button", { name: "List actions" }).click();
      await clickMenuRow(page, "New folder");
      const inner = page.getByRole("dialog", { name: "New folder" });
      await expect(inner.getByRole("button", { name: "Parent folder", exact: true })).toContainText("Software");
      await inner.getByLabel("Name", { exact: true }).fill("Modules");
      await inner.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByRole("button", { name: "Folder Modules" })).toBeVisible();
    });

    await test.step("file a new element in the inner folder from the create form", async () => {
      await page.getByRole("button", { name: "New element" }).click();
      const dialog = page.getByRole("dialog", { name: "New element" });
      await dialog.getByLabel("Name", { exact: true }).fill(auth);
      await dialog.getByRole("button", { name: "Folder", exact: true }).click();
      await page.getByRole("radio", { name: "Modules" }).click();
      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByText(/Element( \S+-\d+)? created\./)).toBeVisible();
    });

    await test.step("add an element with no folder, then narrow the list by folder", async () => {
      // Software is still the chosen folder, which would hide a new element filed nowhere: clear the choice first.
      await page.getByRole("button", { name: "Folder Software" }).click();
      await page.getByRole("button", { name: "New element" }).click();
      const dialog = page.getByRole("dialog", { name: "New element" });
      await dialog.getByLabel("Name", { exact: true }).fill(loose);
      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.locator("tr", { hasText: loose })).toBeVisible();
      await expect(page.locator("tr", { hasText: auth }).getByText("Software/Modules")).toBeVisible();

      await page.getByRole("button", { name: "Folder Software" }).click();
      await expect(page.locator("tr", { hasText: loose })).toHaveCount(0);
      await expect(page.locator("tr", { hasText: auth })).toBeVisible();
      await page.getByRole("checkbox", { name: "Include sub-folders" }).uncheck();
      await expect(page.locator("tr", { hasText: auth })).toHaveCount(0);
      await page.getByRole("checkbox", { name: "Include sub-folders" }).check();
      await page.getByRole("button", { name: "Folder Software" }).click(); // choosing it again clears the filter
      await expect(page.locator("tr", { hasText: loose })).toBeVisible();
    });

    await test.step("move the loose element into a folder from the selection", async () => {
      await page.locator("tr", { hasText: loose }).getByRole("checkbox").check();
      await expect(page.getByText("1 selected")).toBeVisible();
      await page.getByRole("button", { name: "Move to folder" }).click();
      const dialog = page.getByRole("dialog", { name: /Move 1 element to a folder/ });
      await dialog.getByRole("button", { name: "Folder", exact: true }).click();
      await page.getByRole("radio", { name: "Software", exact: true }).click();
      const moved = page.waitForResponse((r) => r.url().includes("/element-folders/move-records") && r.ok());
      await dialog.getByRole("button", { name: "Move", exact: true }).click();
      await moved;
      await expect(page.getByText("1 element moved.")).toBeVisible();
      await expect(page.locator("tr", { hasText: loose }).getByText("Software", { exact: true })).toBeVisible();
    });

    await test.step("deleting the inner folder moves its element up and survives a reload", async () => {
      await page.getByRole("button", { name: "Folder Modules" }).click();
      await page.getByRole("button", { name: "List actions" }).click();
      await clickMenuRow(page, "Delete folder");
      const confirm = page.getByRole("dialog", { name: "Delete folder Modules?" });
      await expect(confirm.getByText(/Nothing else is deleted/)).toBeVisible();
      await confirm.getByRole("button", { name: "Delete", exact: true }).click();
      await expect(page.getByText("Folder deleted.")).toBeVisible();
      await page.reload();
      await expect(page.getByRole("button", { name: "Folder Modules" })).toHaveCount(0);
      await expect(page.locator("tr", { hasText: auth }).getByText("Software", { exact: true })).toBeVisible();
    });
  });

  test("an architect files a block diagram and a state machine diagram together from the Diagrams list", async ({ page }) => {
    const { suffix, project } = await setUpOrg(page, "DiagramFolders", false, "System Architecture");
    const controller = `Controller ${suffix}`;
    const context = `Context ${suffix}`;
    const modes = `Modes ${suffix}`;

    await test.step("make the element, one diagram of each type and a folder", async () => {
      await page.goto(`/projects/${project.id}/modules/architecture?tab=elements`);
      await page.getByRole("button", { name: "New element" }).click();
      const element = page.getByRole("dialog", { name: "New element" });
      await element.getByLabel("Name", { exact: true }).fill(controller);
      await element.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.locator("tr", { hasText: controller })).toBeVisible();

      for (const [name, type] of [[context, "Block diagram"], [modes, "State machine diagram"]]) {
        await page.goto(`/projects/${project.id}/modules/architecture?tab=diagrams`);
        await page.getByRole("button", { name: "New diagram" }).click();
        const dialog = page.getByRole("dialog", { name: "New diagram" });
        await dialog.getByLabel("Type", { exact: true }).selectOption({ label: type });
        await dialog.getByLabel("Name", { exact: true }).fill(name);
        if (type === "State machine diagram") {
          const choice = dialog.getByLabel("Element", { exact: true });
          await choice.selectOption({ index: 1 });
        }
        await dialog.getByRole("button", { name: "Save", exact: true }).click();
        await expect(page).toHaveURL(/\/(diagrams|state-machine-diagrams)\/[0-9a-f-]+/);
      }
      await page.goto(`/projects/${project.id}/modules/architecture?tab=diagrams`);
      await page.getByRole("button", { name: "List actions" }).click();
      await clickMenuRow(page, "New folder");
      const folder = page.getByRole("dialog", { name: "New folder" });
      await folder.getByLabel("Name", { exact: true }).fill("Flight");
      await folder.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByRole("button", { name: "Folder Flight" })).toBeVisible();
    });

    await test.step("select both and move them in one step", async () => {
      await page.locator("tr", { hasText: context }).getByRole("checkbox").check();
      await page.locator("tr", { hasText: modes }).getByRole("checkbox").check();
      await expect(page.getByText("2 selected")).toBeVisible();
      await page.getByRole("button", { name: "Move to folder" }).click();
      const dialog = page.getByRole("dialog", { name: /Move 2 diagrams to a folder/ });
      await dialog.getByRole("button", { name: "Folder", exact: true }).click();
      await page.getByRole("radio", { name: "Flight", exact: true }).click();
      await dialog.getByRole("button", { name: "Move", exact: true }).click();
      await expect(page.getByText("2 diagrams moved.")).toBeVisible();
    });

    await test.step("the folder holds both after a reload", async () => {
      await page.reload();
      await page.getByRole("button", { name: "Folder Flight" }).click();
      await expect(page.locator("tr", { hasText: context }).getByText("Flight", { exact: true })).toBeVisible();
      await expect(page.locator("tr", { hasText: modes }).getByText("Flight", { exact: true })).toBeVisible();
    });
  });
});
