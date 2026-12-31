import { expect, type Page, test } from "@playwright/test";

import { installCleanupHook, selectProjectAdminGroup } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: a traceability manager wants a link that would take a requirement past a Required rule's maximum to be
 * refused when it is made, and to be able to switch that refusal off for one rule. The new rule refuses by default, the
 * refusal names the rule, and clearing the option in the rule dialog lets the link through.
 *
 * Each test builds its own disposable org (see `../stakeholders/helpers.ts`), so none depends on seeded state or on
 * another test having run.
 */

const MODULE_NAME = "Traceability & Governance";
const RULE_NAME = "At most one derived requirement";

type Headers = { Authorization: string };

async function send(page: Page, headers: Headers, method: "post" | "get", path: string, data?: unknown, status = 300) {
  const response = await page.request[method](`${API_BASE_URL}/api/v1${path}`, { headers, data });
  if (status === 300) {
    expect(response.status(), await response.text()).toBeLessThan(300);
  } else {
    expect(response.status(), await response.text()).toBe(status);
  }
  return response.status() === 204 ? null : response.json();
}

test.describe("Traceability link refusal", () => {
  test("a link past a Required maximum is refused until the rule's option is cleared", async ({ page }) => {
    test.setTimeout(180_000);
    const { org, project, adminHeaders } = await setUpOrg(page, "TraceRefuse", false, MODULE_NAME);
    const base = `/projects/${project.id}`;
    const component = await send(page, adminHeaders, "post", `${base}/components`, { name: "Software", prefix: "SW" });
    const category = await send(page, adminHeaders, "post", `${base}/categories`, { name: "Performance", prefix: "PERF", component_id: component.id });
    const requirement = (name: string) =>
      send(page, adminHeaders, "post", `${base}/requirements`, { name, component_id: component.id, category_id: category.id });
    const dependant = await requirement("Bus timing");
    const first = await requirement("System timing");
    const second = await requirement("System latency");
    const linkTypes: { id: string; forward_name: string }[] = await send(page, adminHeaders, "get", `/orgs/${org.id}/link-types`);
    const dependsOn = linkTypes.find((t) => t.forward_name === "Depends on")!.id;
    const link = (target: { id: string }, status?: number) =>
      send(page, adminHeaders, "post", `${base}/artefacts/requirement/${dependant.id}/links`, {
        link_type_id: dependsOn, direction: "outgoing", other_type: "requirement", other_id: target.id,
      }, status);

    await test.step("a Required rule that allows one link refuses the second, naming the rule", async () => {
      const rule = await send(page, adminHeaders, "post", `${base}/modules/traceability/rules`, {
        name: RULE_NAME, source_type: "requirement", level: "required",
        requires: { op: "link", targets: [{ artefact_type: "requirement" }], link_types: { mode: "any" }, direction: "outgoing", min: 0, max: 1 },
      });
      expect(rule.refuse_link).toBe(true);
      await link(first);
      const refused = await link(second, 409);
      expect(refused.detail.message).toContain(`traceability rule "${RULE_NAME}"`);
      expect(refused.detail.message).toContain("allows at most 1");
    });

    await test.step("the rule dialog shows the option on, and clearing it saves", async () => {
      await page.goto(`${base}/admin`);
      await selectProjectAdminGroup(page, "Traceability rules", "Governance");
      await page.getByRole("button", { name: `Actions for ${RULE_NAME}` }).click();
      await page.getByRole("menuitem", { name: "Edit rule" }).click();
      const dialog = page.getByRole("dialog", { name: "Edit rule" });
      const option = dialog.getByRole("checkbox", { name: "Refuse a link that exceeds a maximum" });
      await expect(option).toBeChecked();
      await option.uncheck();
      await dialog.getByRole("button", { name: "Save" }).click();
      await expect(dialog).toBeHidden();
    });

    await test.step("the link is made once the rule no longer refuses it", async () => {
      await link(second);
    });
  });
});
