import { expect, test } from "@playwright/test";

import { installCleanupHook, promoteTo } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: an approver is told that a Decision rests on a comparison nobody has approved, and may approve all the same.
 * The comparison is concluded and the Decision created from it through the API.
 */
test("approving a Decision says when its comparison has not been approved, and does not prevent it", async ({ page }) => {
  const { project, adminHeaders } = await setUpOrg(page, "CmpAdvisory", false, "Decision Management");
  const base = `${API_BASE_URL}/api/v1/projects/${project.id}/modules/decisions`;
  const send = async (method: "GET" | "POST", path: string, data?: unknown) => {
    const response = await page.request.fetch(`${base}${path}`, { method, headers: adminHeaders, data });
    expect(response.ok(), await response.text()).toBeTruthy();
    return response.json();
  };
  const [comparisonType] = await send("GET", "/comparison-types");
  const comparison = await send("POST", "/comparisons", { title: "Which database?", comparison_type_id: comparisonType.id });
  const started = await send("POST", `/comparisons/${comparison.id}/start`, { row_version: comparison.row_version });
  const concluded = await send("POST", `/comparisons/${comparison.id}/conclude`, { row_version: started.row_version });
  const [decisionType] = await send("GET", "/decision-types");
  const made = await send("POST", `/comparisons/${comparison.id}/decision`, { decision_type_id: decisionType.id });
  expect(made.is_linked).toBe(true);

  await page.goto(`/projects/${project.id}/modules/decisions/${made.decision_id}`);
  await promoteTo(page, "Under review");
  await promoteTo(page, "Approved");
  const dialog = page.getByRole("dialog", { name: "Approve this Decision?" });
  const notice = dialog.getByRole("status", { name: "Before you approve" });
  await expect(notice).toContainText(`${comparison.unique_code} Which database? is concluded and has not been approved.`);
  await dialog.getByRole("button", { name: "Cancel" }).click();

  const approved = await page.request.post(`${base}/comparisons/${comparison.id}/approve`, {
    headers: adminHeaders, data: { row_version: concluded.row_version },
  });
  expect(approved.ok(), await approved.text()).toBeTruthy();
  const checked = page.waitForResponse((r) => r.url().endsWith("/approval-advisories"));
  await promoteTo(page, "Approved");
  await checked;
  await expect(dialog).toBeVisible();
  await expect(notice).toHaveCount(0);
  await dialog.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("Decision approved.")).toBeVisible();
});
