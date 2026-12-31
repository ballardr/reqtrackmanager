import { expect, test, type APIRequestContext } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: a compliance officer schedules and completes the reviews of a standard itself, links the project's
 * evidence to an assignment's review and to a required action, and moves an assignment to a newer published version of
 * its standard after reading what changed.
 *
 * Each test builds a disposable organisation, administrator and project through `setUpOrg`; the standards, assignments,
 * evidence and reviews are created through the API, and the screens under test are driven through the UI.
 */

type Headers = { Authorization: string };

/** Creates a standard with one published version `v1.0` holding one requirement (and optionally one required action). */
async function publishedStandard(
  request: APIRequestContext, headers: Headers, orgId: string, suffix: number, requiredActionName?: string,
) {
  const base = `${API_BASE_URL}/api/v1/orgs/${orgId}/modules/compliance`;
  const post = async (path: string, data?: unknown) => {
    const response = await request.post(`${base}${path}`, { headers, data });
    expect(response.ok(), `${path}: ${await response.text()}`).toBeTruthy();
    return response.json();
  };
  const reference = `E2E-RVW-${suffix}`;
  const standard = await post("/standards", { reference, name: `E2E Review Standard ${suffix}`, initial_version_label: "v1.0" });
  const versions = await (await request.get(`${base}/standards/${standard.id}/versions`, { headers })).json();
  const versionPath = `/standards/${standard.id}/versions/${versions[0].id}`;
  const requirementName = `E2E Review Requirement ${suffix}`;
  const requirement = await post(`${versionPath}/requirements`, { name: requirementName });
  if (requiredActionName) {
    const actionType = await post("/action-types", { name: `E2E Review Action Type ${suffix}` });
    await post(`${versionPath}/requirements/${requirement.id}/required-actions`, { action_type_id: actionType.id, name: requiredActionName });
  }
  await post(`${versionPath}/publish`);
  return { base, post, reference, standardId: standard.id as string, versionId: versions[0].id as string, requirementName };
}

test.describe("Compliance: reviews, evidence links and version migration", () => {
  test("a standard's own review is scheduled, opened, edited and completed from its Reviews section", async ({ page }) => {
    const { suffix, org, adminHeaders } = await setUpOrg(page, "ComplianceStdReview", false, "Compliance");
    const { standardId } = await publishedStandard(page.request, adminHeaders, org.id, suffix);
    const title = `Annual audit of the standard ${suffix}`;

    await page.goto(`/standards/${standardId}`);
    await page.getByRole("link", { name: "Reviews" }).click();
    await expect(page).toHaveURL(new RegExp(`/standards/${standardId}/reviews$`));
    await expect(page.getByText("No reviews scheduled for this standard yet.")).toBeVisible();

    // --- Schedule.
    await page.getByRole("button", { name: "Schedule review" }).click();
    const form = page.getByRole("dialog", { name: "Schedule review" });
    await form.getByLabel("Frequency label").fill(title);
    await form.getByLabel("Next due date").fill("2030-02-01");
    await form.getByLabel("Recurs every (days)").fill("365");
    await form.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("button", { name: title, exact: true })).toBeVisible();

    // --- The title opens the detail, which has no evidence: evidence belongs to a project.
    await page.getByRole("button", { name: title, exact: true }).click();
    const detail = page.getByRole("dialog", { name: title });
    await expect(detail.getByText("Every 365 days")).toBeVisible();
    await expect(detail.getByText("2030-02-01")).toBeVisible();
    await expect(detail.getByRole("group", { name: /^Evidence for/ })).toHaveCount(0);
    await detail.getByRole("button", { name: "Close" }).click();

    // --- Edit the due date from the row's menu.
    await page.getByRole("button", { name: `Actions for ${title}` }).click();
    await page.getByRole("menuitem", { name: "Edit" }).click();
    const edit = page.getByRole("dialog", { name: "Edit review" });
    await edit.getByLabel("Next due date").fill("2030-03-01");
    await edit.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("due 2030-03-01")).toBeVisible();

    // --- Complete it: the recurring review schedules its next cycle, so the history keeps both rows.
    await page.getByRole("button", { name: `Actions for ${title}` }).click();
    await page.getByRole("menuitem", { name: "Complete" }).click();
    const complete = page.getByRole("dialog", { name: "Complete review" });
    await complete.getByRole("combobox", { name: "Review outcome" }).selectOption({ label: "Satisfactory" });
    await complete.getByRole("button", { name: "Complete" }).click();
    await expect(page.getByText("Satisfactory", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: title, exact: true })).toHaveCount(2);
  });

  test("an assignment's review links the project's evidence and unlinks it again", async ({ page }) => {
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "ComplianceRvwEvidence", false, "Compliance");
    const { post, reference, standardId, versionId } = await publishedStandard(page.request, adminHeaders, org.id, suffix);
    const projectBase = `${API_BASE_URL}/api/v1/projects/${project.id}/modules/compliance`;
    const assignment = await post(`/projects/${project.id}/project-compliance`, { standard_id: standardId, standard_version_id: versionId });
    const evidenceTitle = `E2E Access Review Minutes ${suffix}`;
    const evidence = await page.request.post(`${projectBase}/evidence`, { headers: adminHeaders, data: { title: evidenceTitle } });
    expect(evidence.ok(), await evidence.text()).toBeTruthy();
    const reviewTitle = `Quarterly access review ${suffix}`;
    const review = await page.request.post(`${projectBase}/project-compliance/${assignment.id}/reviews`, {
      headers: adminHeaders, data: { frequency_label: reviewTitle, next_due_date: "2030-01-01" },
    });
    expect(review.ok(), await review.text()).toBeTruthy();

    await page.goto(`/projects/${project.id}/modules/compliance`);
    await page.getByText(new RegExp(reference)).click();
    await page.getByRole("tab", { name: "Reviews" }).click();
    await page.getByRole("button", { name: reviewTitle, exact: true }).click();

    const detail = page.getByRole("dialog", { name: reviewTitle });
    const evidenceGroup = detail.getByRole("group", { name: "Evidence for this review" });
    await expect(evidenceGroup.getByText("No evidence linked to this review yet.")).toBeVisible();
    await evidenceGroup.getByLabel("Link existing evidence to this review").selectOption({ label: evidenceTitle });
    await evidenceGroup.getByRole("button", { name: "Link", exact: true }).click();
    await expect(evidenceGroup.getByRole("button", { name: `Unlink ${evidenceTitle}` })).toBeVisible();

    // The link is the server's: reopening the review shows it.
    await detail.getByRole("button", { name: "Close" }).click();
    await page.getByRole("button", { name: reviewTitle, exact: true }).click();
    await expect(page.getByRole("dialog", { name: reviewTitle }).getByRole("button", { name: `Unlink ${evidenceTitle}` })).toBeVisible();

    await page.getByRole("dialog", { name: reviewTitle }).getByRole("button", { name: `Unlink ${evidenceTitle}` }).click();
    await expect(page.getByRole("dialog", { name: reviewTitle }).getByText("No evidence linked to this review yet.")).toBeVisible();
  });

  test("evidence is linked to a required action, apart from its requirement", async ({ page }) => {
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "ComplianceActionEvidence", false, "Compliance");
    const actionName = `E2E Verify Training ${suffix}`;
    const { post, reference, standardId, versionId, requirementName } = await publishedStandard(page.request, adminHeaders, org.id, suffix, actionName);
    await post(`/projects/${project.id}/project-compliance`, { standard_id: standardId, standard_version_id: versionId });
    const evidenceTitle = `E2E Training Register ${suffix}`;
    const evidence = await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/modules/compliance/evidence`, {
      headers: adminHeaders, data: { title: evidenceTitle },
    });
    expect(evidence.ok(), await evidence.text()).toBeTruthy();

    await page.goto(`/projects/${project.id}/modules/compliance`);
    await page.getByText(new RegExp(reference)).click();
    await page.getByText(requirementName).click();

    const actionGroup = page.getByRole("group", { name: `Evidence for required action ${actionName}` });
    await expect(actionGroup.getByText("No evidence linked to this required action yet.")).toBeVisible();
    await actionGroup.getByLabel(`Link existing evidence to required action ${actionName}`).selectOption({ label: evidenceTitle });
    await actionGroup.getByRole("button", { name: "Link", exact: true }).click();
    await expect(actionGroup.getByRole("button", { name: `Unlink ${evidenceTitle}` })).toBeVisible();

    // The requirement's own evidence is a different link: it stays empty.
    await expect(page.getByRole("group", { name: "Evidence for this requirement" }).getByText("No evidence linked yet.")).toBeVisible();

    await actionGroup.getByRole("button", { name: `Unlink ${evidenceTitle}` }).click();
    await expect(actionGroup.getByText("No evidence linked to this required action yet.")).toBeVisible();
  });

  test("an assignment previews the changes of a newer version and migrates to it", async ({ page }) => {
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "ComplianceMigrate", false, "Compliance");
    const { post, reference, standardId, versionId } = await publishedStandard(page.request, adminHeaders, org.id, suffix);
    const assignmentsUrl = `${API_BASE_URL}/api/v1/projects/${project.id}/modules/compliance/project-compliance`;
    const assignment = await post(`/projects/${project.id}/project-compliance`, { standard_id: standardId, standard_version_id: versionId });

    // --- A newer published version that adds one requirement.
    const added = `E2E Added Requirement ${suffix}`;
    const v2 = await post(`/standards/${standardId}/versions`, { version_label: "v2.0", clone_from_version_id: versionId });
    await post(`/standards/${standardId}/versions/${v2.id}/requirements`, { name: added });
    await post(`/standards/${standardId}/versions/${v2.id}/publish`);

    await page.goto(`/projects/${project.id}/modules/compliance`);
    await page.getByText(new RegExp(reference)).click();
    await page.getByRole("button", { name: "Compliance assignment actions" }).click();
    await page.getByRole("menuitem", { name: "Migrate to a newer version" }).click();

    // --- The preview names the change before anything is applied.
    const dialog = page.getByRole("dialog", { name: "Migrate to a newer version" });
    await expect(dialog.getByLabel("Migrate to version")).toHaveValue(v2.id);
    await expect(dialog.getByText("Added (1)")).toBeVisible();
    await expect(dialog.getByText(added)).toBeVisible();
    const before = await (await page.request.get(assignmentsUrl, { headers: adminHeaders })).json();
    expect(before.filter((a: { is_archived: boolean }) => a.is_archived)).toHaveLength(0);

    // --- Migrate: the new assignment opens and the old one is archived, history kept.
    await dialog.getByRole("button", { name: "Migrate", exact: true }).click();
    await expect(page.getByText(/Migrated to v2\.0\./)).toBeVisible();
    await expect(page.getByRole("heading", { name: new RegExp(reference) })).toBeVisible();
    await expect(page.getByText("v2.0", { exact: true })).toBeVisible();

    const after: { id: string; is_archived: boolean; standard_version_id: string }[] = await (
      await page.request.get(assignmentsUrl, { headers: adminHeaders })
    ).json();
    expect(after.find((a) => a.id === assignment.id)?.is_archived).toBe(true);
    expect(after.find((a) => a.standard_version_id === v2.id)?.is_archived).toBe(false);
  });
});
