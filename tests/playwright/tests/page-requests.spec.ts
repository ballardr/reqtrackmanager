import { expect, test, type Page, type Request, type Response } from "@playwright/test";

import { installCleanupHook } from "./e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "./modules/stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * The most API requests opening each record page may make: what it makes plus two. Every request of a page is paid by each
 * person who opens a record, so the number decides how the product behaves with many people. A part every page needs
 * belongs in a combined read (docs/modules.md, "Combined page reads"); raise a ceiling only for a request that only this
 * page needs.
 */
const CEILINGS = { requirement: 21, decision: 15, pain_point: 17, open_question: 14, stakeholder: 22, engagement: 26 };

type RecordType = keyof typeof CEILINGS;

/** One record of each type of `CEILINGS` and its page's address, in a disposable organisation. */
async function recordPages(page: Page): Promise<Record<RecordType, string>> {
  const { suffix, org, project, adminHeaders: headers } = await setUpOrg(page, "PageRequests");
  const api = `${API_BASE_URL}/api/v1`;
  const base = `${api}/projects/${project.id}`;
  const post = async (url: string, data: object) => {
    const made = await page.request.post(url, { headers, data });
    expect(made.ok(), await made.text()).toBeTruthy();
    return made.json();
  };
  const firstOf = async (url: string) => (await (await page.request.get(url, { headers })).json())[0].id as string;
  for (const module of ["context_strategy", "decisions", "traceability"]) {
    const enabled = await page.request.put(`${api}/orgs/${org.id}/modules/${module}`, { headers, data: { enabled: true } });
    expect(enabled.ok(), await enabled.text()).toBeTruthy();
  }
  const component = await post(`${base}/components`, { name: "Software", prefix: "SW" });
  const category = await post(`${base}/categories`, { name: "Performance", prefix: "PERF", component_id: component.id });
  const modules = `${base}/modules`;
  const requirement = await post(`${base}/requirements`, {
    name: `Boot quickly ${suffix}`, component_id: component.id, category_id: category.id,
  });
  const decision = await post(`${modules}/decisions`, {
    title: `Use one supplier ${suffix}`, decision_statement: "One supplier.",
    decision_type_id: await firstOf(`${modules}/decisions/decision-types`),
  });
  const painPoint = await post(`${modules}/context_strategy/pain-points`, {
    title: `Slow export ${suffix}`, pain_point_type_id: await firstOf(`${modules}/context_strategy/pain-point-types`),
  });
  const question = await post(`${modules}/context_strategy/open-questions`, { question: `Which supplier ${suffix}?` });
  const stakeholder = await post(`${modules}/stakeholders/stakeholders`, { name: `Sam Sponsor ${suffix}` });
  const engagement = await post(`${modules}/stakeholders/engagements`, {
    title: `Supplier review ${suffix}`, channel: "meeting", engagement_date: "2026-01-15",
  });
  const root = `/projects/${project.id}`;
  return {
    requirement: `${root}/requirements/${requirement.id}`,
    decision: `${root}/modules/decisions/${decision.id}`,
    pain_point: `${root}/modules/context_strategy/pain-points/${painPoint.id}`,
    open_question: `${root}/modules/context_strategy/open-questions/${question.id}`,
    stakeholder: `${root}/modules/stakeholders/stakeholders/${stakeholder.id}`,
    engagement: `${root}/modules/stakeholders/engagements/${engagement.id}`,
  };
}

/** Opens an address as a fresh load and returns the API reads it made and the addresses its combined reads answered. */
async function open(page: Page, address: string): Promise<{ asked: string[]; carried: Set<string>; combined: number }> {
  const asked: string[] = [];
  const answers: Promise<{ parts: { path: string }[] }>[] = [];
  const record = (request: Request) => {
    if (request.url().startsWith(API_BASE_URL) && request.method() !== "OPTIONS") asked.push(request.url().slice(API_BASE_URL.length));
  };
  const read = (response: Response) => {
    if (/\/page-(shell|panels)$/.test(response.url()) && response.request().method() === "GET") answers.push(response.json());
  };
  page.on("request", record);
  page.on("response", read);
  await Promise.all([page.waitForResponse(/\/page-panels$/), page.goto(address)]);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.waitForLoadState("networkidle");
  page.off("request", record);
  page.off("response", read);
  const carried = (await Promise.all(answers)).flatMap((answer) => answer.parts.map((part) => part.path));
  return { asked, carried: new Set(carried), combined: answers.length };
}

/**
 * Job to be done: a record page opens with few API requests. Its shell, its project and its shared panels are read in three
 * combined reads, none of whose parts is requested again on its own, and the whole page stays under its ceiling.
 */
test.describe("Requests of a record page", () => {
  test("a record page makes three combined reads and stays under its ceiling", async ({ page }) => {
    const pages = await recordPages(page);
    for (const [type, address] of Object.entries(pages)) {
      await test.step(`the ${type} page`, async () => {
        const { asked, carried, combined } = await open(page, address);
        expect(combined, `combined reads of ${type}`).toBe(3);
        expect(carried.size, `parts carried for ${type}`).toBeGreaterThan(25);
        expect(asked.filter((path) => carried.has(path)), `parts ${type} requested again on their own`).toEqual([]);
        expect(asked.length, `requests of ${type}:\n${asked.join("\n")}`).toBeLessThanOrEqual(CEILINGS[type as RecordType]);
      });
    }
  });
});
