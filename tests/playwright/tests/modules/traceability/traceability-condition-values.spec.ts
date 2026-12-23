import { expect, test } from "@playwright/test";

import { installCleanupHook, selectProjectAdminGroup } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: a traceability manager limits a rule to requirements in a state. The Status condition offers the
 * record type's states by their labels, a list to tick for "Is one of", and the rule stores the state key, so no state
 * key is typed or read.
 *
 * The test builds its own disposable org (see `../stakeholders/helpers.ts`), so it depends on no seeded state.
 */

const MODULE_NAME = "Traceability & Governance";

test.describe("Traceability rule condition values", () => {
  test("a status condition is chosen from the states by label and stores the state key", async ({ page }) => {
    test.setTimeout(180_000);
    const { project, adminHeaders } = await setUpOrg(page, "TraceCondValues", false, MODULE_NAME);
    const base = `/projects/${project.id}`;

    await page.goto(`${base}/admin`);
    await selectProjectAdminGroup(page, "Traceability rules", "Governance");
    await page.getByRole("button", { name: "New rule", exact: true }).click();
    const dialog = page.getByRole("dialog", { name: "New rule" });
    await dialog.getByRole("textbox", { name: "Name" }).fill("Approved requirements are covered");
    await dialog.getByRole("combobox", { name: "Record type", exact: true }).selectOption({ label: "Requirement" });

    await test.step("the Status value is a list of labelled states", async () => {
      await dialog.getByRole("button", { name: "Applies when: add condition" }).click();
      await dialog.getByRole("combobox", { name: "Applies when 1: property" }).selectOption({ label: "Status" });
      const value = dialog.getByRole("combobox", { name: "Applies when 1: value" });
      await expect(value.getByRole("option", { name: "Approved", exact: true })).toHaveCount(1);
      await expect(value.getByRole("option", { name: /_/ })).toHaveCount(0);
      await value.selectOption({ label: "Approved" });
    });

    await test.step("\"is one of\" offers the same states to tick", async () => {
      await dialog.getByRole("combobox", { name: "Applies when 1: comparison" }).selectOption({ label: "is one of" });
      await expect(dialog.getByRole("textbox", { name: "Applies when 1: values" })).toHaveCount(0);
      await dialog.getByRole("button", { name: /Applies when 1: values/ }).click();
      await page.getByRole("checkbox", { name: "Approved", exact: true }).check();
      await page.keyboard.press("Escape");
    });

    await test.step("the rule stores the state key", async () => {
      await dialog.getByRole("button", { name: "Requires: add link requirement" }).click();
      await dialog.getByRole("button", { name: "Requires 1: record types" }).click();
      await page.getByRole("checkbox", { name: "Requirement", exact: true }).check();
      await page.keyboard.press("Escape");
      await dialog.getByRole("button", { name: "Create" }).click();
      await expect(page.getByText("Rule created.")).toBeVisible();
      const response = await page.request.get(`${API_BASE_URL}/api/v1${base}/modules/traceability/rules`, { headers: adminHeaders });
      type Node = { op: string; field?: string; value?: unknown; children?: Node[]; child?: Node };
      const rules: { name: string; applies_when: Node | null }[] = (await response.json()).rules;
      const rule = rules.find((r) => r.name === "Approved requirements are covered");
      const conditions = (node: Node | null | undefined): Node[] =>
        !node ? [] : node.op === "condition" ? [node] : [...(node.children ?? []).flatMap(conditions), ...conditions(node.child)];
      expect(conditions(rule?.applies_when)).toMatchObject([{ field: "status", value: ["approved"] }]);
    });
  });
});
