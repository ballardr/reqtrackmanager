import { expect, test } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";
import { createPublishedStandardViaApi, selectFilterOption } from "./helpers";

// Deletes the disposable organisations after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: a project assigned to many standards narrows its Compliance page by text and by state, on the Standards
 * and Outstanding tabs, and finds the page as it was left after a reload. Builds its own organisation, so it depends on
 * no seeded assignment.
 */
test.describe("Compliance: search and filters of the project page", () => {
  test("the Standards tab narrows by text and state and keeps the filters on reload", async ({ page }) => {
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "PcvFilters", false, "Compliance");
    const names = [`Network Safety ${suffix}`, `Records Retention ${suffix}`];
    for (const [index, name] of names.entries()) {
      const { standardId, versionId } = await createPublishedStandardViaApi(page, {
        orgName: org.name, reference: `E2E-FLT-${index}-${suffix}`, name, requirementName: `${name} requirement`,
        requiredAction: { name: `${name} action`, actionTypeName: `E2E Filter Type ${index} ${suffix}` },
      });
      const assigned = await page.request.post(
        `${API_BASE_URL}/api/v1/projects/${project.id}/modules/compliance/project-compliance`,
        { headers: adminHeaders, data: { standard_id: standardId, standard_version_id: versionId } },
      );
      expect(assigned.ok(), await assigned.text()).toBeTruthy();
    }
    const search = page.getByRole("textbox", { name: "Search standards" });
    const [network, records] = names.map((name) => page.getByRole("row", { name: new RegExp(name) }));

    await test.step("both standards are listed", async () => {
      await page.goto(`/projects/${project.id}/modules/compliance`);
      await expect(network).toBeVisible();
      await expect(records).toBeVisible();
    });

    await test.step("a search keeps the matching standard, also after a reload", async () => {
      await search.fill("retention");
      await expect(network).toHaveCount(0);
      await expect(records).toBeVisible();
      await expect(page).toHaveURL(/q=retention/);
      await page.reload();
      await expect(search).toHaveValue("retention");
      await expect(records).toBeVisible();
      await expect(network).toHaveCount(0);
      await search.fill("");
      await expect(network).toBeVisible();
    });

    await test.step("a state that no standard is in empties the list, and the state both are in lists them", async () => {
      await selectFilterOption(page, "Compliance", "Compliant");
      await expect(network).toHaveCount(0);
      await expect(records).toHaveCount(0);
      await page.reload();
      await expect(page.getByRole("combobox", { name: "Compliance", exact: true })).toHaveValue("compliant");
      await expect(network).toHaveCount(0);
      await selectFilterOption(page, "Compliance", "Not assessed");
      await expect(network).toBeVisible();
      await expect(records).toBeVisible();
    });

    await test.step("another tab starts with its own filters, and Outstanding has a search", async () => {
      await page.getByRole("tab", { name: "Outstanding" }).click();
      await expect(page).not.toHaveURL(/compliance=/);
      await expect(page.getByText(`${names[0]} action`)).toBeVisible();
      await page.getByRole("textbox", { name: "Search outstanding items" }).fill("retention");
      await expect(page.getByText(`${names[0]} action`)).toHaveCount(0);
      await expect(page.getByText(`${names[1]} action`)).toBeVisible();
      await page.reload();
      await expect(page.getByRole("tab", { name: "Outstanding" })).toHaveAttribute("aria-selected", "true");
      await expect(page.getByText(`${names[0]} action`)).toHaveCount(0);
      await expect(page.getByText(`${names[1]} action`)).toBeVisible();
    });
  });
});
