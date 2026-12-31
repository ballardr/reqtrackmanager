import { expect, test } from "@playwright/test";

import { API_BASE_URL, setUpOrg } from "../modules/stakeholders/helpers";
import { apiLogin, installCleanupHook, loginAs, logout, PASSWORD } from "./helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: follow a record's discussion without asking anyone. A person's first comment on a record subscribes
 * them, so they are told of later comments; the Watching tab shows them and offers Unsubscribe; once they unsubscribe,
 * a later comment of their own does not subscribe them again, and comments by others no longer notify them.
 *
 * Disposable org, admin and project via `setUpOrg`; the requirement and the other person's comments through the API,
 * the person's own comments and the Watching tab through the UI.
 */
test.describe("Record subscriptions", () => {
  test("a first comment subscribes, Unsubscribe stops the notices and a later comment does not subscribe again", async ({ page }) => {
    const { suffix, org, project, adminHeaders } = await setUpOrg(page, "SubComment");
    const api = `${API_BASE_URL}/api/v1`;
    const post = async (path: string, data: unknown, headers = adminHeaders) => {
      const resp = await page.request.post(`${api}${path}`, { headers, data });
      expect(resp.ok(), await resp.text()).toBeTruthy();
      const body = await resp.text();
      return body ? JSON.parse(body) : null;
    };
    const email = `e2e-subcomment-person-${suffix}@example.com`;
    const person = await post(`/orgs/${org.id}/users`, {
      email, display_name: `Sub Person ${suffix}`, password: PASSWORD, role: "member",
    });
    await post(`/projects/${project.id}/roles`, { user_id: person.user_id, role: "member" });
    const bystanderEmail = `e2e-subcomment-bystander-${suffix}@example.com`;
    const bystander = await post(`/orgs/${org.id}/users`, {
      email: bystanderEmail, display_name: `Sub Bystander ${suffix}`, password: PASSWORD, role: "member",
    });
    await post(`/projects/${project.id}/roles`, { user_id: bystander.user_id, role: "member" });
    const component = await post(`/projects/${project.id}/components`, { name: "Sub", prefix: "SB" });
    const category = await post(`/projects/${project.id}/categories`, { name: "Comment", prefix: "CM", component_id: component.id });
    const requirement = await post(`/projects/${project.id}/requirements`, {
      name: `Followed ${suffix}`, component_id: component.id, category_id: category.id,
    });
    const comments = `/projects/${project.id}/requirements/${requirement.id}/comments`;
    const personToken = (await apiLogin(page.request, email)).access_token;
    const bystanderToken = (await apiLogin(page.request, bystanderEmail)).access_token;
    const noticesFor = async (token: string) => {
      const resp = await page.request.get(`${api}/notifications`, { headers: { Authorization: `Bearer ${token}` } });
      return (await resp.json()).filter((n: { type: string; entity_id: string }) => n.type === "comment_added" && n.entity_id === requirement.id);
    };

    await logout(page);
    await loginAs(page, email, PASSWORD);
    await page.goto(`/projects/${project.id}/requirements/${requirement.id}`);
    const addComment = async (text: string) => {
      await page.getByRole("textbox", { name: "Add a comment" }).fill(text);
      await page.getByRole("button", { name: "Add comment", exact: true }).click();
      await expect(page.locator(".comment-row", { hasText: text })).toBeVisible();
    };

    await test.step("before commenting the person is not watching and may subscribe", async () => {
      await page.getByRole("tab", { name: "Watching", exact: true }).click();
      await expect(page.getByText("No one is watching.")).toBeVisible();
      await expect(page.getByRole("button", { name: "Subscribe", exact: true })).toBeVisible();
    });

    await test.step("a first comment subscribes the person and the tab shows it", async () => {
      await addComment("My first comment");
      await expect(page.getByRole("tab", { name: "Watching (1)" })).toBeVisible();
      await expect(page.getByRole("tabpanel", { name: "Watching (1)" }).getByText(`Sub Person ${suffix}`)).toBeVisible();
      await expect(page.getByRole("button", { name: "Unsubscribe", exact: true })).toBeVisible();
    });

    await test.step("another person's comment notifies the subscriber", async () => {
      // A second subscriber marks when a comment's notices have been sent, so "the person was not told" is checked after it.
      const subscribed = await page.request.put(`${api}/projects/${project.id}/artefacts/requirement/${requirement.id}/subscription`, {
        headers: { Authorization: `Bearer ${bystanderToken}` },
      });
      expect(subscribed.status()).toBe(204);
      await post(comments, { body: "A reply from the administrator" });
      await expect.poll(async () => (await noticesFor(personToken)).length).toBe(1);
    });

    await test.step("Unsubscribe stops the notices", async () => {
      await page.getByRole("button", { name: "Unsubscribe", exact: true }).click();
      await expect(page.getByRole("button", { name: "Subscribe", exact: true })).toBeVisible();
      await expect(page.getByRole("tabpanel", { name: /^Watching/ }).getByText(`Sub Person ${suffix}`)).toHaveCount(0);
      await post(comments, { body: "A second reply from the administrator" });
      await expect.poll(async () => (await noticesFor(bystanderToken)).length).toBe(2);
      expect(await noticesFor(personToken)).toHaveLength(1);
    });

    await test.step("a later comment of the person's own does not subscribe them again", async () => {
      await addComment("My second comment");
      await expect(page.getByRole("button", { name: "Subscribe", exact: true })).toBeVisible();
      await expect(page.getByRole("tabpanel", { name: /^Watching/ }).getByText(`Sub Person ${suffix}`)).toHaveCount(0);
    });
  });
});
