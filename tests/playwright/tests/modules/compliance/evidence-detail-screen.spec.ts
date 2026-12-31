import { expect, test } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";
import { createPublishedStandardViaApi } from "./helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: a piece of evidence has a page of its own, at an address that can be shared. A compliance officer opens
 * the address of a piece of evidence and reads its title and where it belongs.
 *
 * Builds its own disposable organisation and project with Compliance on and a standard assigned; the evidence is created through the API as setup.
 */
test.describe("Compliance Module: evidence page", () => {
  test("the address of a piece of evidence opens its page", async ({ page }) => {
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "EvDetail", false, "Compliance");
    const title = `E2E Evidence Page ${suffix}`;
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}`;

    // The project's Compliance pages open once a standard is assigned to the project.
    const { standardId, versionId } = await createPublishedStandardViaApi(page, {
      orgName: org.name, reference: `E2E-EVD-${suffix}`, name: `E2E Evidence Page Standard ${suffix}`, requirementName: `E2E Evidence Page Requirement ${suffix}`,
    });
    const assigned = await page.request.post(`${base}/modules/compliance/project-compliance`, {
      headers: adminHeaders, data: { standard_id: standardId, standard_version_id: versionId },
    });
    expect(assigned.ok(), await assigned.text()).toBeTruthy();

    const created = await page.request.post(`${base}/modules/compliance/evidence`, {
      headers: adminHeaders, data: { title },
    });
    expect(created.ok(), await created.text()).toBeTruthy();
    const evidence = await created.json();

    await page.goto(`/projects/${project.id}/modules/compliance/evidence/${evidence.id}`);
    await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/modules/compliance/evidence/${evidence.id}$`));
    await expect(page.getByRole("heading", { name: new RegExp(title) })).toBeVisible();
  });
});
