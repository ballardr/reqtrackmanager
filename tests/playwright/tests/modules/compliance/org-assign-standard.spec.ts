import { expect, test } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { setUpOrg } from "../stakeholders/helpers";
import { createPublishedStandardViaApi, openComplianceStatusTab } from "./helpers";

// Deletes the disposable organisation after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: a Compliance Manager assigns a published standard version to a project from the organisation's By
 * standard tab, on the project's behalf, without being a member of that project's page.
 */
test.describe("Compliance Module: assigning a standard from the organisation view", () => {
  test("a Compliance Manager assigns a standard to a project that has none", async ({ page }) => {
    const { suffix, org, project } = await setUpOrg(page, "OrgAssign", false, "Compliance");
    const reference = `E2E-ASSIGN-${suffix}`;
    const standardName = `E2E Org Assign Standard ${suffix}`;
    await createPublishedStandardViaApi(page, { orgName: org.name, reference, name: standardName, requirementName: `E2E Org Assign Requirement ${suffix}` });

    await openComplianceStatusTab(page, "By standard", org.name);
    await expect(page.getByText("No compliance assignments match these filters.")).toBeVisible();

    await page.getByRole("button", { name: "Assign standard" }).click();
    const dialog = page.getByRole("dialog", { name: "Assign compliance standard" });
    const assign = dialog.getByRole("button", { name: "Assign", exact: true });
    await expect(assign).toBeDisabled();
    await dialog.getByLabel("Project", { exact: true }).selectOption({ label: project.name });
    await dialog.getByLabel("Standard", { exact: true }).selectOption({ label: `${reference} — ${standardName}` });
    await dialog.getByLabel("Standard version").selectOption({ label: "v1.0" });
    await assign.click();
    await expect(page.getByText("Standard assigned to project.")).toBeVisible();

    await page.getByRole("button", { name: new RegExp(`Expand projects for ${reference}`) }).click();
    await expect(page.getByRole("link", { name: project.name })).toBeVisible();
  });
});
