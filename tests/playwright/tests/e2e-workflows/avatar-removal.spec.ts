import { expect, test } from "@playwright/test";

import { loginAs, PERSONAS } from "./helpers";

const API = "http://localhost:8000";

/**
 * Job to be done: a person who chose a profile picture removes it from their preferences and is told it is gone.
 * The removal asks first and ends in a toast; cancelling keeps the picture.
 */
test.describe("profile picture removal", () => {
  test("a person removes their avatar after confirming", async ({ page }) => {
    await loginAs(page, PERSONAS.stakeholderAlpha.email);
    const session = await page.evaluate(() => localStorage.getItem("reqtrack_token"));
    const headers = { Authorization: `Bearer ${session}` };

    try {
      await test.step("a person with a picture sees it with a remove control", async () => {
        const upload = await page.request.post(`${API}/api/v1/auth/me/avatar`, {
          headers,
          multipart: { file: { name: "avatar.png", mimeType: "image/png", buffer: Buffer.from("fake-png-bytes") } },
        });
        expect(upload.ok()).toBeTruthy();
        await page.goto("/preferences/profile");
        await expect(page.locator('img[src*="/api/v1/files/"]').first()).toBeAttached();
      });

      await test.step("cancelling the confirmation keeps the picture", async () => {
        await page.getByRole("button", { name: "Remove avatar" }).click();
        const dialog = page.getByRole("dialog", { name: "Remove your avatar?" });
        await dialog.getByRole("button", { name: "Cancel" }).click();
        await expect(dialog).toBeHidden();
        await expect(page.locator('img[src*="/api/v1/files/"]').first()).toBeAttached();
      });

      await test.step("confirming removes it, tells the person and clears it on the server", async () => {
        await page.getByRole("button", { name: "Remove avatar" }).click();
        await page.getByRole("dialog", { name: "Remove your avatar?" }).getByRole("button", { name: "Remove avatar" }).click();
        await expect(page.getByText("Avatar removed.")).toBeVisible();
        await expect(page.locator('img[src*="/api/v1/files/"]')).toHaveCount(0);
        await expect(page.getByRole("button", { name: "Remove avatar" })).toHaveCount(0);
        const me = await page.request.get(`${API}/api/v1/auth/me`, { headers });
        expect((await me.json()).avatar_file_id).toBeNull();
      });
    } finally {
      await page.request.delete(`${API}/api/v1/auth/me/avatar`, { headers });
    }
  });
});
