import { expect, test } from "@playwright/test";

import { installCleanupHook } from "./e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "./modules/stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: e2e coverage of links to records that left force. A requirement that depends on another is shown a
 * note under its title and a "Review required" pill on the link once the other requirement is withdrawn; the link is then
 * confirmed from its row menu, or replaced by another record, and the note and the pill go.
 *
 * Uses a disposable org, admin and project created through the API.
 */
test.describe("Links to records that left force", () => {
  async function setUp(page: import("@playwright/test").Page, label: string) {
    const { suffix, project, org, adminHeaders } = await setUpOrg(page, label);
    const api = `${API_BASE_URL}/api/v1`;
    const base = `${api}/projects/${project.id}`;
    const component = await (await page.request.post(`${base}/components`, { headers: adminHeaders, data: { name: "Software", prefix: "SW" } })).json();
    const category = await (await page.request.post(`${base}/categories`, {
      headers: adminHeaders, data: { name: "Performance", prefix: "PERF", component_id: component.id },
    })).json();
    const requirement = async (name: string) => (await (await page.request.post(`${base}/requirements`, {
      headers: adminHeaders, data: { name: `${name} ${suffix}`, component_id: component.id, category_id: category.id },
    })).json());
    const linkType = await (await page.request.post(`${api}/orgs/${org.id}/link-types`, {
      headers: adminHeaders, data: { forward_name: `Depends on ${suffix}`, reverse_name: `Is needed by ${suffix}`, flow: "none" },
    })).json();
    const dependant = await requirement("Dependant");
    const needed = await requirement("Needed");
    const other = await requirement("Other");
    const linked = await page.request.post(`${base}/artefacts/requirement/${dependant.id}/links`, {
      headers: adminHeaders,
      data: { link_type_id: linkType.id, direction: "outgoing", other_type: "requirement", other_id: needed.id },
    });
    expect(linked.ok(), await linked.text()).toBeTruthy();
    expect((await page.request.post(`${base}/requirements/${needed.id}/approve`, { headers: adminHeaders, data: {} })).ok()).toBeTruthy();
    const reasons = await (await page.request.get(`${base}/withdrawal-reasons`, { headers: adminHeaders })).json();
    const retired = reasons.find((r: { kind: string }) => r.kind === "retired");
    const withdrawn = await page.request.post(`${base}/artefacts/requirement/${needed.id}/withdraw`, {
      headers: adminHeaders, data: { reason_id: retired.id, note: "No longer needed." },
    });
    expect(withdrawn.ok(), await withdrawn.text()).toBeTruthy();
    return { project, dependant, needed, other };
  }

  test("a link to a withdrawn requirement is marked and confirmed from its row menu", async ({ page }) => {
    const { project, dependant } = await setUp(page, "LinkReviewConfirm");
    await page.goto(`/projects/${project.id}/requirements/${dependant.id}`);

    const note = page.getByTestId("link-review-note");
    await expect(note).toContainText("1 link points to a record that is no longer in force.");
    await expect(page.getByText("Review required")).toBeVisible();

    await page.getByRole("button", { name: /^Actions for link:/ }).click();
    await page.getByRole("menuitem", { name: "Confirm link" }).click();

    await expect(page.getByText("Link confirmed.")).toBeVisible();
    await expect(note).toHaveCount(0);
    await expect(page.getByText("Review required")).toHaveCount(0);
  });

  test("a marked link is replaced by a link to another requirement", async ({ page }) => {
    const { project, dependant, other } = await setUp(page, "LinkReviewReplace");
    await page.goto(`/projects/${project.id}/requirements/${dependant.id}`);

    await page.getByRole("button", { name: /^Actions for link:/ }).click();
    await page.getByRole("menuitem", { name: "Replace link…" }).click();
    const dialog = page.getByRole("dialog", { name: "Replace a link" });
    await dialog.getByLabel("Link to").selectOption({ label: "Requirement" });
    await dialog.getByLabel("Search").fill("Other");
    await dialog.getByLabel("Record").selectOption({ value: other.id });
    await dialog.getByRole("button", { name: "Replace link" }).click();

    await expect(page.getByText("Link replaced.")).toBeVisible();
    await expect(page.getByTestId("link-review-note")).toHaveCount(0);
    await expect(page.getByText("Review required")).toHaveCount(0);
  });
});
