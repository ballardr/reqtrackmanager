import crypto from "node:crypto";
import { readFile } from "node:fs/promises";

import { expect, type APIRequestContext, type Page, test } from "@playwright/test";

import { deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD } from "../../e2e-workflows/helpers";
import { chooseReport, listReports, reportPickerButton } from "../../e2e-workflows/reportPicker";
import { pickReportFormat, reportDownloadButton } from "../../reportDownload";

const API_BASE_URL = "http://localhost:8000";
/** The two Compliance reports: the URL slug (also the download's file name) and the title the picker shows. */
const REPORTS = [
  { slug: "compliance-assessment", title: "Compliance assessment" },
  { slug: "compliance-roll-up", title: "Compliance roll-up" },
];

/**
 * Job to be done: a project's Compliance assessment and the Compliance roll-up appear in the shared Reports picker,
 * download as PDF and CSV, and the roll-up is also served for the organisation to its Compliance managers. The
 * existing Export on the Compliance screens is unchanged (its own specifications cover it).
 *
 * Everything is created through the API in a disposable, uniquely named org and deleted afterwards.
 */
installCleanupHook();

async function api(request: APIRequestContext, email: string, password = PASSWORD) {
  const login = await request.post(`${API_BASE_URL}/api/v1/auth/login`, { data: { email, password } });
  return { Authorization: `Bearer ${(await login.json()).access_token}` };
}

/** A disposable org with Compliance on, an org admin and a project; leaves the page logged in as the admin. */
async function setup(page: Page, request: APIRequestContext) {
  const suffix = `${Date.now()}-${crypto.randomUUID().slice(0, 8)}`;
  const adminEmail = `e2e-compliance-reports-${suffix}@example.com`;
  const serverHeaders = await api(request, "admin@example.com", "ChangeMe123!");
  const org = await (await request.post(`${API_BASE_URL}/api/v1/orgs`, {
    headers: serverHeaders, data: { name: `E2E Compliance Reports ${suffix}` },
  })).json();
  deleteOrgOnCleanup({ id: org.id });
  await request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
    headers: serverHeaders,
    data: { email: adminEmail, display_name: "E2E Compliance Reports Admin", password: PASSWORD, role: "org_admin" },
  });
  await loginAs(page, adminEmail, PASSWORD);
  const headers = await api(request, adminEmail);
  const enable = await request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/compliance`, {
    headers, data: { enabled: true, default_project_enabled: true },
  });
  expect(enable.ok(), await enable.text()).toBeTruthy();
  const project = await (await request.post(`${API_BASE_URL}/api/v1/projects`, {
    headers, data: { organization_id: org.id, name: `Compliance Reports Project ${suffix}`, summary: "" },
  })).json();
  return { org, project, headers };
}

test.describe("Compliance: report designer reports", () => {
  test("the project Reports page lists both Compliance reports", async ({ page, request }) => {
    const { project } = await setup(page, request);
    await page.goto(`/projects/${project.id}?reports=choose`);

    await expect(reportPickerButton(page)).toHaveAttribute("aria-label", "Report: Requirements report");
    expect(await listReports(page)).toEqual(expect.arrayContaining(REPORTS.map((r) => r.title)));

    await chooseReport(page, "Compliance assessment");
    await expect(page).toHaveURL(/report=compliance-assessment/);
    await expect(page.getByRole("region", { name: "Requirement assessments" })).toBeVisible();
  });

  test("each Compliance report downloads as PDF and CSV", async ({ page, request }) => {
    const { project } = await setup(page, request);
    await page.goto(`/projects/${project.id}?reports=choose`);
    await expect(reportPickerButton(page)).toHaveAttribute("aria-label", "Report: Requirements report");

    for (const report of REPORTS) {
      await test.step(`${report.title}: PDF and CSV`, async () => {
        await chooseReport(page, report.title);
        await expect(reportDownloadButton(page)).toBeVisible();
        for (const kind of ["PDF", "CSV"] as const) {
          await pickReportFormat(page, kind);
          const [download] = await Promise.all([
            page.waitForEvent("download"),
            reportDownloadButton(page).click(),
          ]);
          expect(download.suggestedFilename()).toBe(`${report.slug}.${kind.toLowerCase()}`);
          if (kind === "CSV" && report.slug === "compliance-assessment") {
            const csv = await readFile((await download.path())!, "utf8");
            expect(csv.split("\n")[0]).toContain("Standard,Requirement,Applicability,Status,Approval,Actions,Evidence");
          }
        }
      });
    }
  });

  test("the organisation roll-up is served to the organisation's administrator", async ({ page, request }) => {
    const { org, headers } = await setup(page, request);
    const resp = await request.get(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/compliance/reports/compliance-roll-up`, {
      headers,
    });
    expect(resp.ok(), await resp.text()).toBeTruthy();
    const body = await resp.json();
    expect(body.sections.map((s: { key: string }) => s.key)).toEqual([
      "assignments", "non_compliant", "pending_approvals", "expiring_evidence",
    ]);
  });
});
