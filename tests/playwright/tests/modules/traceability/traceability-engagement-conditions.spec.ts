import { expect, type Page, test } from "@playwright/test";

import { installCleanupHook, selectProjectAdminGroup } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: a person who sets a project's traceability policy asks that a Decision is approved only after an
 * engagement that covered a given persona, was run by a given group and has taken place. The rule keeps to the persona when
 * it is renamed.
 *
 * The test builds its own disposable org, so it depends on no seeded state and on no other test having run.
 */

const MODULE_NAME = "Traceability & Governance";
type Headers = { Authorization: string };

async function send(page: Page, headers: Headers, method: "post" | "get" | "put", path: string, data?: unknown, status?: number) {
  const response = await page.request[method](`${API_BASE_URL}/api/v1${path}`, { headers, data });
  if (status === undefined) expect(response.ok(), await response.text()).toBeTruthy();
  else expect(response.status(), await response.text()).toBe(status);
  return response.status() === 204 ? null : response.json();
}

/** A calendar date `days` from today in the browser's own time zone. */
function day(days: number): string {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return [date.getFullYear(), String(date.getMonth() + 1).padStart(2, "0"), String(date.getDate()).padStart(2, "0")].join("-");
}

test("a decision is approved only after an engagement that meets the rule's conditions", async ({ page }) => {
  test.setTimeout(120_000);
  const { org, project, adminHeaders } = await setUpOrg(page, "RuleEngage", false, MODULE_NAME);
  for (const key of ["decisions", "stakeholders"]) {
    await send(page, adminHeaders, "put", `/orgs/${org.id}/modules/${key}`, { enabled: true, default_project_enabled: true });
  }
  const base = `/projects/${project.id}`;
  const people = `${base}/modules/stakeholders`;
  const persona = await send(page, adminHeaders, "post", `${people}/personas`, { name: "Clinician" });
  const board = await send(page, adminHeaders, "post", `/orgs/${org.id}/groups`, { name: "Review board" });

  await test.step("the rule dialog asks for the persona, the group and the date", async () => {
    await page.goto(`${base}/admin`);
    await selectProjectAdminGroup(page, "Traceability rules", "Governance");
    await page.getByRole("button", { name: "New rule", exact: true }).click();
    const dialog = page.getByRole("dialog", { name: "New rule" });
    await dialog.getByRole("combobox", { name: "Record type", exact: true }).selectOption({ label: "Decision" });
    await dialog.getByRole("button", { name: "Requires: add link requirement" }).click();
    await dialog.getByRole("button", { name: "Requires 1: record types" }).click();
    await page.getByRole("checkbox", { name: "Engagement", exact: true }).check();
    await page.keyboard.press("Escape");
    await dialog.getByRole("button", { name: "Requires 1: Engagement: covers persona" }).click();
    await page.getByRole("checkbox", { name: "Clinician" }).check();
    await page.keyboard.press("Escape");
    await dialog.getByRole("button", { name: "Add to Facilitated by" }).click();
    const picker = page.getByRole("dialog", { name: "Add to Facilitated by" });
    await picker.getByRole("combobox").fill("Review");
    await picker.getByText("Review board").click();
    await dialog.getByRole("checkbox", { name: "Requires 1: Engagement: has taken place" }).check();
    await dialog.getByRole("radio", { name: "Blocking" }).check();
    await dialog.getByRole("checkbox", { name: "Refuse a forward change of status" }).check();
    await dialog.getByRole("button", { name: "Statuses checked", exact: true }).click();
    await page.getByRole("checkbox", { name: "Approved", exact: true }).check();
    await page.keyboard.press("Escape");
    await expect(dialog.getByRole("status")).toContainText("covers persona Clinician and is facilitated by Review board and has taken place");
    await dialog.getByRole("textbox", { name: "Name" }).fill("Decisions follow a review meeting");
    await dialog.getByRole("button", { name: "Create" }).click();
    await expect(page.getByText("Rule created.")).toBeVisible();
  });

  const types: { id: string }[] = await send(page, adminHeaders, "get", `${base}/modules/decisions/decision-types`);
  const decision = await send(page, adminHeaders, "post", `${base}/modules/decisions`, {
    title: "Choose the bus", decision_type_id: types[0].id, context: "Two candidates", decision_statement: "CAN FD",
  });
  const engagement = await send(page, adminHeaders, "post", `${people}/engagements`, {
    title: "Architecture review", channel: "meeting", engagement_date: day(7), persona_ids: [persona.id],
    facilitators: [{ type: "org_group", id: board.id }],
  });
  const linkTypes: { id: string; forward_name: string }[] = await send(page, adminHeaders, "get", `/orgs/${org.id}/link-types`);
  await send(page, adminHeaders, "post", `${base}/artefacts/decision/${decision.id}/links`, {
    link_type_id: linkTypes.find((t) => t.forward_name === "Depends on")!.id, direction: "outgoing", other_type: "engagement",
    other_id: engagement.id,
  });
  const decisions = `${base}/modules/decisions/${decision.id}`;
  await send(page, adminHeaders, "post", `${decisions}/submit-for-review`);

  await test.step("a planned engagement does not count, and the refusal names what is missing", async () => {
    const refused = await send(page, adminHeaders, "post", `${decisions}/approve`, {}, 409);
    expect(JSON.stringify(refused)).toContain("has taken place");
  });

  await test.step("the rule follows the persona when it is renamed", async () => {
    await send(page, adminHeaders, "put", `${people}/personas/${persona.id}`, { name: "Ward clinician" });
    await page.goto(`${base}/admin`);
    await selectProjectAdminGroup(page, "Traceability rules", "Governance");
    await expect(page.getByRole("row", { name: /Decisions follow a review meeting/ })).toContainText("covers persona Ward clinician");
  });

  await test.step("the decision is approved once the engagement has taken place", async () => {
    await send(page, adminHeaders, "put", `${people}/engagements/${engagement.id}`, { engagement_date: day(0) });
    await send(page, adminHeaders, "post", `${decisions}/approve`, {});
  });
});
