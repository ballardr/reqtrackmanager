import { expect, type Page, test } from "@playwright/test";

import { installCleanupHook, selectOrgResourcesGroup } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "./helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: an organisation's own Persona and Stakeholder are worked on from the organisation's pages, not
 * only through the API: a person opens the record from the organisation's resource list, activates it, edits it and
 * reads its versions, attaches a file, discusses it in comments (with a file, a heart, an edit and a delete), and
 * places a Stakeholder in an organisation group.
 *
 * Each test builds its own disposable organisation through the API, so nothing here depends on seeded state or on
 * another test, and it can be repeated against the same database.
 */

interface RecordKind {
  label: string;
  plural: string;
  segment: "personas" | "stakeholders";
}

const PERSONA: RecordKind = { label: "Persona", plural: "Personas", segment: "personas" };
const STAKEHOLDER: RecordKind = { label: "Stakeholder", plural: "Stakeholders", segment: "stakeholders" };

/** Opens the record from the organisation's resource list, as a person does. */
async function openFromList(page: Page, kind: RecordKind, name: string): Promise<void> {
  await page.goto("/org-resources");
  await selectOrgResourcesGroup(page, kind.plural);
  await page.getByRole("button", { name }).click();
  await expect(page).toHaveURL(new RegExp(`/orgs/[^/]+/modules/stakeholders/${kind.segment}/[^/]+$`));
  await expect(page.getByRole("heading", { name })).toBeVisible();
}

/** Every request the page makes to the organisation's Stakeholders API, as `METHOD path` (the path after the module). */
function recordCalls(page: Page, orgId: string): string[] {
  const calls: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    const prefix = `/api/v1/orgs/${orgId}/modules/stakeholders/`;
    if (path.startsWith(prefix)) calls.push(`${request.method()} ${path.slice(prefix.length)}`);
  });
  return calls;
}

/** The operations of the shared record pages that this file's steps are expected to have called on the organisation. */
function expectCalled(calls: string[], segment: string, operations: [string, RegExp][]): void {
  for (const [method, path] of operations) {
    const matches = calls.some((call) => {
      const [callMethod, callPath] = call.split(" ");
      return callMethod === method && new RegExp(`^${segment}/[^/]+${path.source}$`).test(callPath);
    });
    expect(matches, `${method} ${segment}/{id}${path.source}`).toBeTruthy();
  }
}

const DISCUSSION: [string, RegExp][] = [
  ["GET", /\/versions/],
  ["GET", /\/comments/],
  ["POST", /\/comments/],
  ["PATCH", /\/comments\/[^/]+/],
  ["DELETE", /\/comments\/[^/]+/],
  ["PUT", /\/comments\/[^/]+\/reaction/],
  ["POST", /\/comments\/[^/]+\/files/],
  ["GET", /\/files/],
  ["POST", /\/files/],
  ["DELETE", /\/files\/[^/]+/],
];

async function runDiscussion(page: Page, suffix: number): Promise<void> {
  const original = `Organisation comment ${suffix}`;
  const edited = `Organisation comment ${suffix} (reworded)`;

  await page.getByRole("textbox", { name: "Add a comment" }).fill(original);
  await page
    .locator('label[title="Attach a file"] input[type="file"]')
    .last()
    .setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("comment attachment") });
  await page.getByRole("button", { name: "Add comment", exact: true }).click();
  const row = page.locator(".comment-row", { hasText: original });
  await expect(row).toBeVisible();
  await expect(row.getByText("notes.txt")).toBeVisible();

  const heart = row.getByRole("button", { name: "Like this comment" });
  await heart.click();
  await expect(heart).toContainText("1");
  // The heart is stored, not only drawn: it is still there when the page is loaded again.
  await page.reload();
  const reloaded = page.locator(".comment-row", { hasText: original }).getByRole("button", { name: "Like this comment" });
  await expect(reloaded).toContainText("1");
  await expect(reloaded).toHaveAttribute("aria-pressed", "true");

  await page.locator(".comment-row", { hasText: original }).getByRole("button", { name: "Edit comment", exact: true }).click();
  const editing = page.locator(".comment-row", { has: page.locator("textarea") });
  await editing.locator("textarea").fill(edited);
  await editing.locator('input[type="file"]').setInputFiles({
    name: "second.txt", mimeType: "text/plain", buffer: Buffer.from("added while editing"),
  });
  await editing.getByRole("button", { name: "Save", exact: true }).click();
  const editedRow = page.locator(".comment-row", { hasText: edited });
  await expect(editedRow.getByText("(edited)")).toBeVisible();
  await expect(editedRow.getByText("second.txt")).toBeVisible();

  await editedRow.getByRole("button", { name: "Delete comment", exact: true }).click();
  await page.getByRole("dialog", { name: "Delete comment" }).getByRole("button", { name: "Delete comment" }).click();
  await expect(page.getByText(edited)).toHaveCount(0);
}

async function runAttachments(page: Page): Promise<void> {
  const attachments = page.getByRole("region", { name: "Attachments" });
  await attachments
    .locator('label[title="Attach a file"] input[type="file"]')
    .first()
    .setInputFiles({ name: "brief.txt", mimeType: "text/plain", buffer: Buffer.from("record attachment") });
  await expect(attachments.getByText("brief.txt")).toBeVisible();
  await attachments.getByRole("button", { name: "Remove brief.txt" }).click();
  await expect(attachments.getByText("brief.txt")).toHaveCount(0);
}

test("an organisation Persona is activated, edited, discussed and given files from the organisation's own page", async ({ page }) => {
  const { suffix, org, adminHeaders } = await setUpOrg(page, "OrgPersonaPage");
  const name = `Org Persona Page ${suffix}`;
  const created = await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/stakeholders/personas`, {
    headers: adminHeaders, data: { name, goals: "Original goal" },
  });
  expect(created.ok()).toBeTruthy();
  const calls = recordCalls(page, org.id);

  await openFromList(page, PERSONA, name);

  await page.getByRole("button", { name: "Next step: Active" }).click();
  await page.getByRole("button", { name: "Promote to Active" }).click();
  await page.getByRole("dialog", { name: "Activate this Persona?" }).getByRole("button", { name: "Activate" }).click();
  await expect(page.getByText("Persona activated.")).toBeVisible();

  await page.getByRole("button", { name: "Edit" }).click();
  const dialog = page.getByRole("dialog", { name: `Edit ${name}` });
  await dialog.getByLabel("Goals").fill("Keep the audit trail complete.");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Keep the audit trail complete.")).toBeVisible();
  await expect(page.getByRole("region", { name: "Versions" })).toContainText("Active");

  await runAttachments(page);
  await runDiscussion(page, suffix);

  expectCalled(calls, "personas", [...DISCUSSION, ["PUT", /$/], ["POST", /\/activate/]]);
});

test("an organisation Stakeholder is discussed, given files and placed in an organisation group from its own page", async ({ page }) => {
  const { suffix, org, adminHeaders } = await setUpOrg(page, "OrgStakeholderPage");
  const name = `Org Stakeholder Page ${suffix}`;
  const groupName = `Org Group ${suffix}`;
  const created = await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/stakeholders/stakeholders`, {
    headers: adminHeaders, data: { name, role: "Sponsor" },
  });
  expect(created.ok()).toBeTruthy();
  const group = await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/stakeholders/stakeholder-groups`, {
    headers: adminHeaders, data: { name: groupName },
  });
  expect(group.ok()).toBeTruthy();
  const calls = recordCalls(page, org.id);

  await openFromList(page, STAKEHOLDER, name);

  await page.getByRole("button", { name: "Organisation groups" }).click();
  await page.getByRole("checkbox", { name: groupName }).click();
  await page.getByRole("button", { name: "Save groups" }).click();
  await expect(page.getByText(groupName).first()).toBeVisible();

  await runAttachments(page);
  await runDiscussion(page, suffix);

  expectCalled(calls, "stakeholders", [...DISCUSSION, ["PUT", /\/groups/]]);
});
