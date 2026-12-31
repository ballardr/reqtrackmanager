import crypto from "node:crypto";
import { readFile } from "node:fs/promises";

import { expect, type APIRequestContext, type Page, test } from "@playwright/test";

import { deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD } from "../../e2e-workflows/helpers";
import { chooseReport, listReports, reportPickerButton } from "../../e2e-workflows/reportPicker";
import { pickReportFormat, reportDownloadButton } from "../../reportDownload";

const API_BASE_URL = "http://localhost:8000";
/** The three Traceability reports: the URL slug (also the download's file name) and the title the picker shows. */
const REPORTS = [
  { slug: "traceability-matrices", title: "Traceability matrices" },
  { slug: "traceability-coverage", title: "Traceability coverage" },
  { slug: "traceability-exceptions", title: "Traceability exceptions" },
];

/**
 * Job to be done: the Traceability matrices, coverage and exceptions reports appear in the shared Reports picker, show
 * the project's records counted by type, and download as PDF and CSV. A project with the module off offers none.
 *
 * Everything is created through the API in a disposable, uniquely named org and deleted afterwards.
 */
installCleanupHook();

async function api(request: APIRequestContext, email: string, password = PASSWORD) {
  const login = await request.post(`${API_BASE_URL}/api/v1/auth/login`, { data: { email, password } });
  return { Authorization: `Bearer ${(await login.json()).access_token}` };
}

/** A disposable org with Traceability on, an org admin, a project and one requirement; the page is logged in as the admin. */
async function setup(page: Page, request: APIRequestContext) {
  const suffix = `${Date.now()}-${crypto.randomUUID().slice(0, 8)}`;
  const adminEmail = `e2e-trace-reports-${suffix}@example.com`;
  const serverHeaders = await api(request, "admin@example.com", "ChangeMe123!");
  const org = await (await request.post(`${API_BASE_URL}/api/v1/orgs`, {
    headers: serverHeaders, data: { name: `E2E Traceability Reports ${suffix}` },
  })).json();
  deleteOrgOnCleanup({ id: org.id });
  await request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/users`, {
    headers: serverHeaders,
    data: { email: adminEmail, display_name: "E2E Traceability Reports Admin", password: PASSWORD, role: "org_admin" },
  });
  await loginAs(page, adminEmail, PASSWORD);
  const headers = await api(request, adminEmail);
  const enable = await request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/traceability`, {
    headers, data: { enabled: true, default_project_enabled: true },
  });
  expect(enable.ok(), await enable.text()).toBeTruthy();
  const project = await (await request.post(`${API_BASE_URL}/api/v1/projects`, {
    headers, data: { organization_id: org.id, name: `Traceability Reports Project ${suffix}`, summary: "" },
  })).json();
  const component = await (await request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/components`, {
    headers, data: { name: "Software", prefix: "SW" },
  })).json();
  const category = await (await request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/categories`, {
    headers, data: { name: "Performance", prefix: "PERF", component_id: component.id },
  })).json();
  const requirement = await request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/requirements`, {
    headers, data: { name: `Unlinked requirement ${suffix}`, component_id: component.id, category_id: category.id },
  });
  expect(requirement.ok(), await requirement.text()).toBeTruthy();
  return { org, project, headers };
}

test.describe("Traceability: report designer reports", () => {
  test("the project Reports page lists the three Traceability reports", async ({ page, request }) => {
    const { project } = await setup(page, request);
    await page.goto(`/projects/${project.id}?reports=choose`);

    await expect(reportPickerButton(page)).toHaveAttribute("aria-label", "Report: Requirements report");
    expect(await listReports(page)).toEqual(expect.arrayContaining(REPORTS.map((r) => r.title)));
  });

  test("the coverage report counts the project's records by type", async ({ page, request }) => {
    const { project } = await setup(page, request);
    await page.goto(`/projects/${project.id}?reports=choose&report=traceability-coverage`);

    const types = page.getByRole("region", { name: "Coverage by record type" });
    await expect(types.getByRole("row", { name: /Requirement/ })).toContainText("1");
    await expect(types).not.toContainText("undefined");
  });

  test("each Traceability report downloads as PDF and CSV", async ({ page, request }) => {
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
          if (kind === "CSV" && report.slug === "traceability-coverage") {
            const csv = await readFile((await download.path())!, "utf8");
            expect(csv.split("\n")[0]).toContain("Record type,Records,Orphans");
          }
        }
      });
    }
  });

  test("a project with the module off offers no Traceability reports", async ({ page, request }) => {
    const { project, headers } = await setup(page, request);
    const off = await request.put(`${API_BASE_URL}/api/v1/projects/${project.id}/modules/traceability/enablement`, {
      headers, data: { enabled: false },
    });
    expect(off.ok(), await off.text()).toBeTruthy();

    await page.goto(`/projects/${project.id}?reports=choose`);
    await expect(page.getByRole("button", { name: "Generate PDF" })).toBeVisible();
    const offered = await listReports(page);
    expect(offered.filter((title) => REPORTS.some((r) => r.title === title))).toEqual([]);
  });
});
