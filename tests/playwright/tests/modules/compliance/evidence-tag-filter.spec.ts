import { expect, test } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { createPublishedStandardViaApi } from "./helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes the disposable organisations after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: a compliance officer narrows the project's Evidence list by tag, as on every other record list.
 * The spec makes its own organisation, project and evidence, so it passes alone, first, last or repeated.
 */
test.describe("Compliance Module: evidence tag filter", () => {
  test("the Evidence list is narrowed to the evidence carrying a chosen tag", async ({ page }) => {
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "EvTagFilter", false, "Compliance");
    const tag = `Audit${suffix}`;
    const tagged = `E2E Tagged Evidence ${suffix}`;
    const untagged = `E2E Untagged Evidence ${suffix}`;
    const base = `${API_BASE_URL}/api/v1/projects/${project.id}`;

    // The project's Compliance page opens once a standard is assigned to it.
    const { standardId, versionId } = await createPublishedStandardViaApi(page, {
      orgName: org.name, reference: `E2E-EVT-${suffix}`, name: `E2E Evidence Tag Standard ${suffix}`, requirementName: `E2E Evidence Tag Requirement ${suffix}`,
    });
    const assigned = await page.request.post(`${base}/modules/compliance/project-compliance`, {
      headers: adminHeaders, data: { standard_id: standardId, standard_version_id: versionId },
    });
    expect(assigned.ok(), await assigned.text()).toBeTruthy();

    const ids: Record<string, string> = {};
    for (const title of [tagged, untagged]) {
      const created = await page.request.post(`${base}/modules/compliance/evidence`, { headers: adminHeaders, data: { title } });
      expect(created.ok(), await created.text()).toBeTruthy();
      ids[title] = (await created.json()).id;
    }
    const tagging = await page.request.put(`${base}/artefacts/compliance_evidence/${ids[tagged]}/tags`, {
      headers: adminHeaders, data: { tags: [tag] },
    });
    expect(tagging.ok(), await tagging.text()).toBeTruthy();

    await page.goto(`/projects/${project.id}/modules/compliance`);
    await page.getByRole("tab", { name: "Evidence" }).click();
    await expect(page.getByText(tagged)).toBeVisible();
    await expect(page.getByText(untagged)).toBeVisible();

    await test.step("choosing the tag keeps only the evidence that carries it", async () => {
      await page.getByRole("button", { name: "Tags" }).click();
      await page.getByRole("checkbox", { name: tag }).check();
      await expect(page.getByText(tagged)).toBeVisible();
      await expect(page.getByText(untagged)).toHaveCount(0);
      await expect(page).toHaveURL(new RegExp(`tag=${tag}`));
    });
  });
});
