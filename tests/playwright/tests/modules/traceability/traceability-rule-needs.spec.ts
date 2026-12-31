import { expect, type Page, test } from "@playwright/test";

import { installCleanupHook, selectProjectAdminGroup } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Jobs to be done, for a person who sets a project's traceability policy:
 * - An Open Question cannot be completed until a Decision is linked to it, and the refusal names the rule.
 * - A Blocking rule on a record type of a module that is off switches the module on, adds the sub-type it names and says so
 *   on the configuration screen, where neither can be changed; what a lower rule names can be added to the required setup.
 * - The rules are read as a diagram, and an arrow opens its rule.
 *
 * Each test builds its own disposable org, so none depends on seeded state or on another test having run.
 */

const MODULE_NAME = "Traceability & Governance";
type Headers = { Authorization: string };

async function send(page: Page, headers: Headers, method: "post" | "get" | "put", path: string, data?: unknown, status?: number) {
  const response = await page.request[method](`${API_BASE_URL}/api/v1${path}`, { headers, data });
  if (status === undefined) expect(response.ok(), await response.text()).toBeTruthy();
  else expect(response.status(), await response.text()).toBe(status);
  return response.status() === 204 ? null : response.json();
}

const offer = (page: Page, headers: Headers, orgId: string, key: string, on: boolean) =>
  send(page, headers, "put", `/orgs/${orgId}/modules/${key}`, { enabled: true, default_project_enabled: on });

test.describe("What a traceability rule asks for and refuses", () => {
  test("a question is completed only once a decision is linked", async ({ page }) => {
    test.setTimeout(120_000);
    const { org, project, adminHeaders } = await setUpOrg(page, "RuleMove", false, MODULE_NAME);
    await offer(page, adminHeaders, org.id, "context_strategy", true);
    await offer(page, adminHeaders, org.id, "decisions", true);
    const base = `/projects/${project.id}`;
    const ruleName = "Completed questions have a decision";
    await send(page, adminHeaders, "post", `${base}/modules/traceability/rules`, {
      name: ruleName, source_type: "open_question", level: "required",
      applies_when: { op: "condition", field: "status", operator: "equals", value: "completed" },
      requires: { op: "link", targets: [{ artefact_type: "decision" }], link_types: { mode: "any" }, direction: "incoming", min: 1 },
    });

    await test.step("the rule dialog switches the refusal on for the Completed status", async () => {
      await page.goto(`${base}/admin`);
      await selectProjectAdminGroup(page, "Traceability rules", "Governance");
      await page.getByRole("button", { name: `Actions for ${ruleName}` }).click();
      await page.getByRole("menuitem", { name: "Edit rule" }).click();
      const dialog = page.getByRole("dialog", { name: "Edit rule" });
      await dialog.getByRole("checkbox", { name: "Refuse a forward change of status" }).check();
      await dialog.getByRole("button", { name: "Statuses checked", exact: true }).click();
      await page.getByRole("checkbox", { name: "Completed" }).check();
      await page.keyboard.press("Escape");
      await expect(dialog.getByRole("status")).toContainText("It is refused a change to Completed.");
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(dialog).toBeHidden();
      await expect(page.getByRole("row", { name: new RegExp(ruleName) })).toContainText("Status changes");
    });

    const questions = `${base}/modules/context_strategy/open-questions`;
    const question = await send(page, adminHeaders, "post", questions, { question: "Which supplier?" });
    await send(page, adminHeaders, "post", `${questions}/${question.id}/investigate`, {});
    const refused = await send(page, adminHeaders, "post", `${questions}/${question.id}/resolve`, {}, 409);
    expect(refused.detail.message).toContain(`Traceability rule "${ruleName}" is not met`);

    const types: { id: string }[] = await send(page, adminHeaders, "get", `${base}/modules/decisions/decision-types`);
    const decision = await send(page, adminHeaders, "post", `${base}/modules/decisions`, {
      title: "Choose supplier A", decision_type_id: types[0].id, context: "Two bids", decision_statement: "Supplier A",
    });
    const linkTypes: { id: string; forward_name: string }[] = await send(page, adminHeaders, "get", `/orgs/${org.id}/link-types`);
    await send(page, adminHeaders, "post", `${base}/artefacts/decision/${decision.id}/links`, {
      link_type_id: linkTypes.find((t) => t.forward_name === "Depends on")!.id, direction: "outgoing", other_type: "open_question", other_id: question.id,
    });
    await send(page, adminHeaders, "post", `${questions}/${question.id}/resolve`, {});
  });

  test("a Blocking rule keeps the module and sub-type it needs, and a lower one recommends", async ({ page }) => {
    test.setTimeout(120_000);
    const { org, project, adminHeaders } = await setUpOrg(page, "RuleNeeds", true, MODULE_NAME);
    for (const key of ["decisions", "context_strategy"]) await offer(page, adminHeaders, org.id, key, false);
    const base = `/projects/${project.id}`;
    const rule = (name: string, level: string, target: object) => send(page, adminHeaders, "post", `${base}/modules/traceability/rules`, {
      name, source_type: "requirement", source_subtype: level === "required" ? "Safety Goal" : null, level,
      requires: { op: "link", targets: [target], link_types: { mode: "any" }, direction: "outgoing", min: 1 },
    });
    await rule("Safety goals follow a decision", "required", { artefact_type: "decision" });
    await rule("Requirements answer a pain point", "warning", { artefact_type: "pain_point" });

    await page.goto(`${base}/admin`);
    await selectProjectAdminGroup(page, "Configuration requirements", "Governance");
    const own = page.getByRole("region", { name: "Project requirements" });
    const held = own.getByRole("list", { name: "Required by traceability rules" });
    await expect(held).toContainText("Type name · Requirement: Safety Goal");
    await expect(held).toContainText("“Safety goals follow a decision”");
    await expect(held.getByRole("button")).toHaveCount(0);
    const status = page.getByRole("table", { name: "Configuration requirement status" });
    await expect(status.getByRole("row", { name: /Requirement: Safety Goal/ })).toContainText("Met");

    await own.getByRole("button", { name: /^Add to required setup: / }).click();
    const dialog = page.getByRole("dialog", { name: "Require a module" });
    await dialog.getByRole("radio", { name: "Turn on and lock" }).check();
    await dialog.getByRole("button", { name: "Add" }).click();
    await expect(own.getByRole("list", { name: "Recommended by traceability rules" })).toHaveCount(0);
    await own.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("Configuration requirements saved.")).toBeVisible();
    const modules: { module_key: string; effective_enabled: boolean }[] = await send(page, adminHeaders, "get", `${base}/modules`);
    for (const key of ["decisions", "context_strategy"]) {
      expect(modules.find((m) => m.module_key === key)?.effective_enabled, key).toBe(true);
    }

    await test.step("the rules read as a diagram, and an arrow opens its rule", async () => {
      await selectProjectAdminGroup(page, "Traceability rules", "Governance");
      await page.getByRole("button", { name: "Diagram" }).click();
      const drawing = page.getByRole("group", { name: "Traceability rules diagram" });
      await expect(drawing.getByText("(Safety Goal)")).toBeVisible();
      await drawing.getByLabel("Connection from Requirement to Pain Point").focus();
      await page.keyboard.press("Enter");
      const edit = page.getByRole("dialog", { name: "Edit rule" });
      await expect(edit.getByRole("textbox", { name: "Name" })).toHaveValue("Requirements answer a pain point");
      await edit.getByRole("button", { name: "Close" }).click();
      await page.getByRole("button", { name: "List", exact: true }).click();
      await expect(page.getByRole("table", { name: "Traceability rules" })).toBeVisible();

      await page.goto(`${base}/modules/traceability/overview?view=hierarchy`);
      await expect(page).toHaveURL(/view=rules&rules_view=tree/);
      await expect(page.getByRole("button", { name: "Tree", exact: true })).toHaveAttribute("aria-pressed", "true");
      await page.getByRole("button", { name: "Diagram" }).click();
      const inEffect = page.getByRole("group", { name: "Rules in effect" });
      await expect(inEffect.getByText("Pain Point")).toBeVisible();
      // What a rule asks for stands left of the records it applies to.
      const left = async (text: string) => (await inEffect.getByText(text).boundingBox())!.x;
      expect(await left("Pain Point")).toBeLessThan(await left("(Safety Goal)"));
    });
  });
});
