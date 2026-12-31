import { expect, test, type Page } from "@playwright/test";

import { addDefinition, chooseRecordAction, installCleanupHook, selectOptionContaining, selectProjectAdminGroup, withdrawRecord } from "../../e2e-workflows/helpers";
import { chooseColumn } from "../../columnChooser";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/** The row of the definition grid whose name input holds `value`. */
const gridRow = (page: Page, value: string) =>
  page.locator(`input[value="${value}"]`).first().locator("xpath=ancestor::div[contains(@class,'definition-grid__row')][1]");

/**
 * Job to be done: an architect records the parts of a product and how they connect. Elements nest under a parent, carry
 * ports, are joined by typed connections and move through a lifecycle (a parent cannot retire while a child is in use);
 * the project can hide an organisation's default element type, and a collection shares elements with other projects.
 *
 * Disposable org, admin and project via `setUpOrg` with System Architecture switched on; everything else through the UI.
 */
test.describe("System Architecture: elements, connections and sharing", () => {
  test("an architect builds a small system and connects it", async ({ page }) => {
    const { suffix, project } = await setUpOrg(page, "Architecture", false, "System Architecture");
    const gateway = `Gateway ${suffix}`;
    const orders = `Orders ${suffix}`;

    await test.step("create a top-level element and activate it in one step", async () => {
      await page.goto(`/projects/${project.id}`);
      await page.getByRole("link", { name: "System Architecture", exact: true }).click();
      await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/modules/architecture\\?tab=diagrams`)); // Diagrams is the default tab
      await page.getByRole("tab", { name: "Elements" }).click();
      await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/modules/architecture\\?tab=elements`)); // the list adds its own filters (open=1) to the address
      await page.getByRole("button", { name: "New element" }).click();
      const dialog = page.getByRole("dialog", { name: "New element" });
      await expect(dialog.getByRole("button", { name: "Save", exact: true })).toBeDisabled();
      await dialog.getByLabel("Name", { exact: true }).fill(gateway);
      await dialog.getByRole("button", { name: "Save and activate" }).click();
      await expect(page.getByText(/Element( \S+-\d+)? created\./)).toBeVisible();
      await expect(page.locator("tr", { hasText: gateway }).getByText("Active", { exact: true })).toBeVisible();
    });

    await test.step("create a child under it, left as a draft, and see it nested in the tree", async () => {
      await page.getByRole("button", { name: "New element" }).click();
      const dialog = page.getByRole("dialog", { name: "New element" });
      await dialog.getByLabel("Name", { exact: true }).fill(orders);
      await selectOptionContaining(dialog.getByLabel("Parent element"), gateway);
      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.locator("tr", { hasText: orders }).getByText("Draft", { exact: true })).toBeVisible();

      await page.getByRole("button", { name: "Tree view" }).click();
      const parentItem = page.getByRole("listitem").filter({ has: page.getByRole("link", { name: new RegExp(gateway) }) }).first();
      await expect(parentItem.getByRole("link", { name: new RegExp(orders) })).toBeVisible();
    });

    await test.step("add a port to the parent on its page", async () => {
      await page.getByRole("link", { name: new RegExp(gateway) }).first().click();
      await expect(page.getByRole("heading", { name: new RegExp(gateway) })).toBeVisible();
      const ports = page.getByRole("region", { name: "Ports" });
      await addDefinition(page, "Add port", { Name: "HTTPS API" }, ports);
      await expect(ports.locator('input[value="HTTPS API"]')).toBeVisible();
      // Reloading before the save lands aborts it, so wait for the server to answer.
      const saved = page.waitForResponse((r) => r.request().method() === "PUT" && r.url().includes("/ports/") && r.ok());
      await ports.getByLabel("Direction of HTTPS API").selectOption("in");
      await saved;
      await page.reload();
      await expect(page.getByRole("region", { name: "Ports" }).getByLabel("Direction of HTTPS API")).toHaveValue("in");
    });

    await test.step("connect the two elements through the Connections list", async () => {
      await page.getByRole("link", { name: "System Architecture", exact: true }).click();
      await page.getByRole("tab", { name: "Connections" }).click();
      await expect(page).toHaveURL(/tab=connections/);
      await expect(page.getByText("No connections recorded for this project yet.")).toBeVisible();
      await page.getByRole("button", { name: "New connection" }).click();
      const dialog = page.getByRole("dialog", { name: "New connection" });
      await selectOptionContaining(dialog.getByLabel("Source element"), gateway);
      await selectOptionContaining(dialog.getByLabel("Source port"), "HTTPS API");
      await selectOptionContaining(dialog.getByLabel("Target element"), orders);
      await dialog.getByLabel("Protocol").fill("HTTPS/1.1");
      await dialog.getByRole("button", { name: "Save and activate" }).click();
      await expect(page.getByText(/Connection( \S+-\d+)? created\./)).toBeVisible();
      await chooseColumn(page, "Protocol");
      const row = page.locator("tr", { hasText: "HTTPS/1.1" });
      await expect(row.getByText(new RegExp(`${gateway} \\(HTTPS API\\)`))).toBeVisible();
      await expect(row.getByText(new RegExp(orders))).toBeVisible();
    });
  });

  test("a project hides an organisation default element type and adds it back", async ({ page }) => {
    const { project } = await setUpOrg(page, "ArchitectureDefaults", false, "System Architecture");

    await test.step("hide an organisation default element type in the project, then add it back", async () => {
      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Element types", "System Architecture");
      await gridRow(page, "Subsystem").getByRole("button", { name: "Hide element type in this project" }).click();
      // Wait for the server to record the hide: navigating away first can abort the request and leave the default shown.
      const hidden = page.waitForResponse((r) => r.request().method() !== "GET" && r.url().includes("/modules/architecture/element-types") && r.ok());
      await page.getByRole("dialog", { name: 'Hide "Subsystem" in this project?' }).getByRole("button", { name: "Hide" }).click();
      await hidden;
      await expect(page.locator('input[value="Subsystem"]')).toHaveCount(0);

      await page.goto(`/projects/${project.id}/modules/architecture/elements`);
      await page.getByRole("button", { name: "New element" }).click();
      const typeSelect = page.getByRole("dialog", { name: "New element" }).getByLabel("Element type");
      await expect(typeSelect.locator("option", { hasText: "Subsystem" })).toHaveCount(0);
      await expect(typeSelect.locator("option", { hasText: "Component" })).toHaveCount(1);
      await page.keyboard.press("Escape");

      await page.goto(`/projects/${project.id}/admin`);
      await selectProjectAdminGroup(page, "Element types", "System Architecture");
      await page.getByRole("button", { name: "List actions" }).click();
      await page.getByRole("menuitem", { name: "Add organisation defaults (1)" }).click();
      await page.getByRole("dialog", { name: "Add organisation defaults" }).getByRole("button", { name: "Add 1 default" }).click();
      await expect(page.locator('input[value="Subsystem"]')).toBeVisible();
    });
  });

  test("the tree is remembered, and an address opens a view without changing what is remembered", async ({ page }) => {
    const { project } = await setUpOrg(page, "ArchitectureViews", false, "System Architecture");
    const elements = `/projects/${project.id}/modules/architecture?tab=elements`;
    const view = (name: string) => page.getByRole("button", { name, exact: true });
    // The choice is stored by a request of its own, which a page load before it is answered would abort.
    const choose = async (name: string) => {
      const stored = page.waitForResponse((r) => r.request().method() === "PATCH" && r.url().endsWith("/me/preferences") && r.ok());
      await view(name).click();
      await stored;
    };

    await page.goto(elements);
    await expect(view("List view")).toHaveAttribute("aria-pressed", "true");
    await choose("Tree view");
    await expect(view("Tree view")).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByRole("tab", { name: "Tree" })).toHaveCount(0);

    await page.goto(elements);
    await expect(view("Tree view")).toHaveAttribute("aria-pressed", "true");
    await choose("List view");
    await expect(view("List view")).toHaveAttribute("aria-pressed", "true");

    await page.goto(`${elements}&view=tree`);
    await expect(view("Tree view")).toHaveAttribute("aria-pressed", "true");
    await page.goto(elements);
    await expect(view("List view")).toHaveAttribute("aria-pressed", "true");
  });

  test("the lifecycle track offers the server's moves, and a parent retires only after its child", async ({ page }) => {
    const { suffix, project, adminHeaders } = await setUpOrg(page, "ArchitectureStates", false, "System Architecture");
    const arch = `http://localhost:8000/api/v1/projects/${project.id}/modules/architecture`;
    // An active parent and a draft child under it, created through the API: creating through the form is the first test's job.
    const types = await (await page.request.get(`${arch}/element-types`, { headers: adminHeaders })).json();
    const create = async (data: Record<string, unknown>) => {
      const made = await page.request.post(`${arch}/elements`, { headers: adminHeaders, data: { element_type_id: types[0].id, ...data } });
      expect(made.ok(), await made.text()).toBeTruthy();
      return (await made.json()).id as string;
    };
    const parentId = await create({ name: `Gateway ${suffix}`, activate: true });
    await create({ name: `Orders ${suffix}`, parent_id: parentId });
    await page.goto(`/projects/${project.id}/modules/architecture?tab=elements`);

    await test.step("a parent cannot retire while a child is in use; retire the child first", async () => {
      const moveTo = async (item: string, toast: string) => {
        await chooseRecordAction(page, "Element", item);
        await expect(page.getByText(toast)).toBeVisible();
      };
      await page.getByRole("link", { name: /ELM-002/ }).click();
      await moveTo("Promote to Under review", "Element moved to Under review.");
      await expect(page.locator('[aria-current="step"]', { hasText: "Under review" })).toBeVisible();
      await moveTo("Promote to Active", "Element moved to Active.");

      await page.goBack();
      await page.getByRole("link", { name: /ELM-001/ }).click();
      const refused = await withdrawRecord(page, "Element", "Retired");
      await expect(refused.getByText(/still has 1 child element\(s\) in use/)).toBeVisible();
      await refused.getByRole("button", { name: "Close" }).click();

      await page.goBack();
      await page.getByRole("link", { name: /ELM-002/ }).click();
      await withdrawRecord(page, "Element", "Retired");
      await expect(page.getByText("Withdrawn.")).toBeVisible();
      await page.goBack();
      await page.getByRole("link", { name: /ELM-001/ }).click();
      await withdrawRecord(page, "Element", "Retired");
      await expect(page.getByText("Withdrawn.")).toBeVisible();
    });
  });

  test("one System Architecture page switches between the lists, keeps each tab's filters and redirects the earlier addresses", async ({ page }) => {
    const { project } = await setUpOrg(page, "ArchTabs", false, "System Architecture");
    const base = `/projects/${project.id}/modules/architecture`;

    await test.step("the navigation has one entry, and it opens the Diagrams tab by default", async () => {
      await page.goto(`/projects/${project.id}`);
      await expect(page.getByRole("link", { name: "System Architecture", exact: true })).toHaveCount(1);
      await expect(page.getByRole("link", { name: "Diagrams", exact: true })).toHaveCount(0);
      await page.getByRole("link", { name: "System Architecture", exact: true }).click();
      await expect(page.getByRole("heading", { level: 1, name: "System Architecture" })).toBeVisible();
      await expect(page.getByRole("tab", { name: "Diagrams", selected: true })).toBeVisible();
    });

    await test.step("the tab last chosen is opened next time", async () => {
      await page.getByRole("tab", { name: "Connections" }).click();
      await page.goto(`/projects/${project.id}`);
      await page.getByRole("link", { name: "System Architecture", exact: true }).click();
      await expect(page.getByRole("tab", { name: "Connections", selected: true })).toBeVisible();
      await page.getByRole("tab", { name: "Elements" }).click();
    });

    await test.step("a filter set on one tab is still there after visiting the others", async () => {
      await page.getByLabel("Search elements").fill("gateway");
      await expect(page).toHaveURL(/tab=elements.*q=gateway|q=gateway.*tab=elements/);
      await page.getByRole("tab", { name: "Diagrams" }).click();
      await expect(page).toHaveURL(/tab=diagrams/);
      await expect(page).not.toHaveURL(/q=gateway/);
      await page.getByRole("tab", { name: "Elements" }).click();
      await expect(page).toHaveURL(/q=gateway/);
      await expect(page.getByLabel("Search elements")).toHaveValue("gateway");
    });

    await test.step("the earlier list addresses open their tab", async () => {
      await page.goto(`${base}/connections`);
      await expect(page).toHaveURL(/tab=connections/);
      await expect(page.getByRole("tab", { name: "Connections", selected: true })).toBeVisible();
      await page.goto(`${base}/diagrams`);
      await expect(page).toHaveURL(/tab=diagrams/);
      await expect(page.getByRole("tab", { name: "Diagrams", selected: true })).toBeVisible();
    });
  });

  test("a column header sorts the elements list and the order survives a reload", async ({ page }) => {
    const { suffix, project } = await setUpOrg(page, "ArchSort", false, "System Architecture");
    const first = `Beta ${suffix}`;
    const second = `Alpha ${suffix}`;

    await test.step("create two elements, the later one sorting first by name", async () => {
      await page.goto(`/projects/${project.id}/modules/architecture?tab=elements`);
      for (const name of [first, second]) {
        await page.getByRole("button", { name: "New element" }).click();
        const dialog = page.getByRole("dialog", { name: "New element" });
        await dialog.getByLabel("Name", { exact: true }).fill(name);
        await dialog.getByRole("button", { name: "Save", exact: true }).click();
        await expect(page.locator("tr", { hasText: name })).toBeVisible();
      }
      const names = page.getByRole("table", { name: "Elements" }).locator("tbody tr");
      await expect(names.first()).toContainText(first); // the default order is by creation
    });

    await test.step("the Name header orders ascending, then descending, and the URL keeps it", async () => {
      const table = page.getByRole("table", { name: "Elements" });
      await table.getByRole("button", { name: "Name" }).click();
      await expect(page).toHaveURL(/sort=name.*order=asc|order=asc.*sort=name/);
      await expect(table.locator("tbody tr").first()).toContainText(second);
      await table.getByRole("button", { name: "Name" }).click();
      await expect(page).toHaveURL(/order=desc/);
      await expect(table.locator("tbody tr").first()).toContainText(first);
    });

    await test.step("a reload keeps the order", async () => {
      await page.reload();
      const table = page.getByRole("table", { name: "Elements" });
      await expect(table.getByRole("columnheader", { name: "Name" })).toHaveAttribute("aria-sort", "descending");
      await expect(table.locator("tbody tr").first()).toContainText(first);
    });
  });

  test("a collection groups elements for sharing and the element's page lists the collection", async ({ page }) => {
    const { suffix, project, adminHeaders } = await setUpOrg(page, "ArchShare", true, "System Architecture");
    const apiBase = "http://localhost:8000";
    const element = `Identity ${suffix}`;
    const created = await page.request.post(`${apiBase}/api/v1/projects/${project.id}/modules/architecture/elements`, {
      headers: adminHeaders,
      data: { name: element, element_type_id: (await (await page.request.get(`${apiBase}/api/v1/projects/${project.id}/modules/architecture/element-types`, { headers: adminHeaders })).json())[0].id, activate: true },
    });
    expect(created.ok(), await created.text()).toBeTruthy();

    await page.goto(`/projects/${project.id}/modules/architecture/sharing`);
    await page.getByRole("button", { name: "New collection" }).click();
    const dialog = page.getByRole("dialog", { name: "New collection" });
    await dialog.getByLabel("Name", { exact: true }).fill("Shared infrastructure");
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    const card = page.getByRole("region", { name: "Shared infrastructure" });
    await expect(card.getByText("No elements in this collection.")).toBeVisible();
    await expect(card.getByText("Not shared with anyone yet.")).toBeVisible();

    await selectOptionContaining(card.getByLabel("Add an element to Shared infrastructure"), element);
    await expect(card.getByText(new RegExp(element))).toBeVisible();

    // The element's own page lists the collection it is shared through.
    await page.goto(`/projects/${project.id}/modules/architecture/elements`);
    await page.getByRole("link", { name: /ELM-001/ }).click();
    await expect(page.getByRole("region", { name: "Sharing" }).getByText("Shared infrastructure · 0 grants")).toBeVisible();
  });
});
