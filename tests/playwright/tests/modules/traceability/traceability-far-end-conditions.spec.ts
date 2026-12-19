import { expect, type Page, test } from "@playwright/test";

import {
  approveRequirementFromDetail, expectCurrentStep, installCleanupHook, promoteTo, selectProjectAdminGroup,
} from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: a traceability manager asks that an approved requirement links only to requirements that are approved
 * too. The rule starts from a template, carries a condition on the approval of the record at the other end and is
 * enforced when a record is approved, so a draft may link to drafts and the approval is refused until the linked
 * requirement is approved.
 *
 * Each test builds its own disposable org (see `../stakeholders/helpers.ts`), so none depends on seeded state or on
 * another test having run.
 */

const MODULE_NAME = "Traceability & Governance";

type Headers = { Authorization: string };

async function send(page: Page, headers: Headers, method: "post" | "get", path: string, data?: unknown) {
  const response = await page.request[method](`${API_BASE_URL}/api/v1${path}`, { headers, data });
  expect(response.status(), await response.text()).toBeLessThan(300);
  return response.status() === 204 ? null : response.json();
}

test.describe("Traceability far-end conditions", () => {
  test("an approval is refused while a linked requirement is not approved", async ({ page }) => {
    test.setTimeout(180_000);
    const { org, project, adminHeaders } = await setUpOrg(page, "TraceFarEnd", false, MODULE_NAME);
    const base = `/projects/${project.id}`;
    const component = await send(page, adminHeaders, "post", `${base}/components`, { name: "Software", prefix: "SW" });
    const category = await send(page, adminHeaders, "post", `${base}/categories`, { name: "Performance", prefix: "PERF", component_id: component.id });
    const requirement = (name: string) =>
      send(page, adminHeaders, "post", `${base}/requirements`, { name, component_id: component.id, category_id: category.id });
    const dependant = await requirement("Bus timing");
    const upstream = await requirement("System timing");
    const linkTypes: { id: string; forward_name: string }[] = await send(page, adminHeaders, "get", `/orgs/${org.id}/link-types`);
    await send(page, adminHeaders, "post", `${base}/artefacts/requirement/${dependant.id}/links`, {
      link_type_id: linkTypes.find((t) => t.forward_name === "Depends on")!.id, direction: "outgoing", other_type: "requirement",
      other_id: upstream.id,
    });

    await test.step("the rule starts from a template and is enforced at approvals", async () => {
      await page.goto(`${base}/admin`);
      await selectProjectAdminGroup(page, "Traceability rules", "Governance");
      await page.getByRole("button", { name: "More ways to add a rule" }).click();
      await page.getByRole("menuitem", { name: "New rule from template" }).click();
      const chooser = page.getByRole("dialog", { name: "New rule from template" });
      await chooser.getByRole("combobox", { name: "Template" }).selectOption({ label: "Approved records link only to approved records" });
      await chooser.getByRole("combobox", { name: "Record type", exact: true }).selectOption({ label: "Requirement" });
      await chooser.getByRole("combobox", { name: "Linked record type" }).selectOption({ label: "Requirement" });
      await chooser.getByRole("button", { name: "Continue" }).click();
      const dialog = page.getByRole("dialog", { name: "New rule" });
      await expect(dialog.getByRole("combobox", { name: "Level" })).toHaveValue("required");
      await expect(dialog.getByRole("button", { name: "Enforced at", exact: true })).toHaveText(/Manual approvals, Automated approvals/);
      await expect(dialog.getByRole("combobox", { name: "Requires 1: approval of linked record" })).toHaveValue("not_approved");
      await dialog.getByRole("button", { name: "Create" }).click();
      await expect(page.getByText("Rule created.")).toBeVisible();
    });

    await test.step("the project runs the traceability check when a person approves a record", async () => {
      await page.goto(`${base}/admin`);
      await selectProjectAdminGroup(page, "Baseline policy", "Governance");
      await page.getByRole("checkbox", { name: "Stage baseline" }).uncheck();
      await page.getByRole("combobox", { name: "Check record approvals" }).selectOption({ label: "Manual approvals only" });
      await page.getByRole("checkbox", { name: "Traceability rules" }).check();
      await page.getByRole("button", { name: "Save" }).click();
      await expect(page.getByText("Baseline policy saved.")).toBeVisible();
    });

    await test.step("approving the requirement that links to a draft is refused, naming the rule", async () => {
      await page.goto(`${base}/requirements/${dependant.id}`);
      await promoteTo(page, "Approved");
      await page.getByRole("dialog", { name: "Approve this requirement?" }).getByRole("button", { name: "Approve", exact: true }).click();
      await expect(page.getByText(/is not met: .*not approved/).first()).toBeVisible();
    });

    await test.step("it is approved once the linked requirement is", async () => {
      await page.goto(`${base}/requirements/${upstream.id}`);
      await approveRequirementFromDetail(page);
      await expectCurrentStep(page, "Approved");
      await page.goto(`${base}/requirements/${dependant.id}`);
      await approveRequirementFromDetail(page);
      await expectCurrentStep(page, "Approved");
    });
  });
});
