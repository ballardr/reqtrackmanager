import { expect, test } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable org after the test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: follow a Strategy the organisation owns from its organisation page, the same way as any record. The
 * page has a Watching tab; a first comment subscribes the commenter, Unsubscribe stops it, and a later comment does not
 * subscribe again.
 *
 * Builds its own organisation (see `../stakeholders/helpers.ts`) with Context & Strategy on.
 */
test.describe("organisation Strategy: Watching tab", () => {
  test("a first comment subscribes the commenter and Unsubscribe stops it, at the organisation page", async ({ page }) => {
    const { suffix, org, adminHeaders } = await setUpOrg(page, "OrgStratWatch", false, "Context & Strategy");
    const created = await page.request.post(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/context_strategy/strategies`, {
      headers: adminHeaders, data: { title: `Watched ${suffix} strategy`, objective: "Be followed" },
    });
    expect(created.ok(), await created.text()).toBeTruthy();
    const strategy = await created.json();
    await page.goto(`/orgs/${org.id}/modules/context_strategy/strategies/${strategy.id}`);
    const addComment = async (text: string) => {
      await page.getByRole("textbox", { name: "Add a comment" }).fill(text);
      await page.getByRole("button", { name: "Add comment", exact: true }).click();
      await expect(page.locator(".comment-row", { hasText: text })).toBeVisible();
    };

    await test.step("the page has a Watching tab with a Subscribe button", async () => {
      await page.getByRole("tab", { name: "Watching", exact: true }).click();
      await expect(page.getByText("No one is watching.")).toBeVisible();
      await expect(page.getByRole("button", { name: "Subscribe", exact: true })).toBeVisible();
    });

    await test.step("a first comment subscribes the commenter", async () => {
      await addComment("First thoughts on the strategy");
      await expect(page.getByRole("tab", { name: "Watching (1)" })).toBeVisible();
      await expect(page.getByRole("button", { name: "Unsubscribe", exact: true })).toBeVisible();
    });

    await test.step("Unsubscribe stops it and a later comment does not subscribe again", async () => {
      await page.getByRole("button", { name: "Unsubscribe", exact: true }).click();
      await expect(page.getByRole("tab", { name: "Watching", exact: true })).toBeVisible();
      await addComment("A second remark");
      await expect(page.getByRole("tab", { name: "Watching", exact: true })).toBeVisible();
      await expect(page.getByRole("button", { name: "Subscribe", exact: true })).toBeVisible();
    });
  });
});
