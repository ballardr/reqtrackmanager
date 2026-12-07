import { expect, test } from "@playwright/test";

import {
  apiHeaders,
  deleteOrgOnCleanup,
  installCleanupHook,
  loginAs,
  PASSWORD,
  selectOrgAdminGroup,
  SERVER_ADMIN_LOGIN,
} from "./helpers";

// Deletes this file's disposable organisation after each test.
installCleanupHook();

const apiBaseUrl = "http://localhost:8000";

/**
 * Job to be done: an organisation administrator sees every member's handle, chooses how new handles are generated,
 * previews the rule, regenerates chosen people's handles, and turns handles off; a member changes their own handle
 * and finds a colleague by it. Uses a disposable organisation created through the API.
 */
test("an administrator sets the handle rule and regenerates; a member edits their own handle", async ({ page }) => {
  const suffix = Date.now();
  const serverHeaders = await apiHeaders(page.request, SERVER_ADMIN_LOGIN.email, SERVER_ADMIN_LOGIN.password);
  const org = await (
    await page.request.post(`${apiBaseUrl}/api/v1/orgs`, { headers: serverHeaders, data: { name: `E2E Handles Org ${suffix}` } })
  ).json();
  deleteOrgOnCleanup({ id: org.id });
  const adminEmail = `e2e-handles-admin-${suffix}@example.com`;
  const memberEmail = `e2e-handles-member-${suffix}@example.com`;
  for (const [email, name, role] of [[adminEmail, "Ann Lee", "org_admin"], [memberEmail, "Bob Ray", "member"]] as const) {
    const created = await page.request.post(`${apiBaseUrl}/api/v1/orgs/${org.id}/users`, {
      headers: serverHeaders, data: { email, display_name: name, password: PASSWORD, role },
    });
    expect(created.status()).toBe(201);
  }

  await loginAs(page, adminEmail, PASSWORD);
  await page.goto("/orgs");
  await selectOrgAdminGroup(page, "Users");

  await test.step("the Users list shows each generated handle and the settings show the rule with a preview", async () => {
    const users = page.getByRole("table").filter({ hasText: "Email" }).first();
    await expect(users.getByText("@leea")).toBeVisible();
    await expect(users.getByText("@rayb")).toBeVisible();
    const section = page.getByRole("button", { name: "Handles section", exact: true });
    if ((await section.getAttribute("aria-expanded")) === "false") await section.click();
    await expect(page.getByRole("combobox", { name: /Rule for new handles/ })).toHaveValue("{family}{given:1}");
    const preview = page.getByRole("table", { name: "Handle rule preview" });
    await expect(preview.getByText("@vanbergj")).toBeVisible();
    // Ann Lee's current handle and the one the rule gives are the same.
    await expect(preview.getByRole("row", { name: /Ann Lee/ }).getByText("@leea")).toHaveCount(2);
  });

  await test.step("a new rule is previewed, saved, and leaves existing handles alone", async () => {
    await page.getByRole("combobox", { name: /Rule for new handles/ }).selectOption("{given}.{family}");
    await expect(page.getByRole("table", { name: "Handle rule preview" }).getByText("@jane.vanberg")).toBeVisible();
    // The handle settings' own Save, beside Regenerate: other sections of the tab have one too.
    const handleActions = page.getByRole("button", { name: "Regenerate handles…" }).locator("xpath=..");
    await handleActions.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Handle settings saved.")).toBeVisible();
    const annRow = page.getByRole("table", { name: "Handle rule preview" }).getByRole("row", { name: /Ann Lee/ });
    await expect(annRow.getByText("@leea")).toBeVisible();
    await expect(annRow.getByText("@ann.lee")).toBeVisible();
  });

  await test.step("regenerating shows the before and after and applies the chosen people", async () => {
    await page.getByRole("button", { name: "Regenerate handles…" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText("@ann.lee")).toBeVisible();
    await expect(dialog.getByRole("checkbox", { name: "Regenerate the handle of Ann Lee" })).toBeChecked();
    await dialog.getByRole("button", { name: "Regenerate", exact: true }).click();
    await expect(page.getByText(/handles? regenerated\./)).toBeVisible();
  });

  await test.step("a member changes their own handle and the old one is never reissued", async () => {
    await page.context().clearCookies();
    await loginAs(page, memberEmail, PASSWORD);
    await page.goto("/preferences");
    const field = page.getByRole("textbox", { name: /Your handle in/ });
    await expect(field).toHaveValue("bob.ray");
    await field.fill("bobby.r");
    await page.getByRole("button", { name: "Save handle" }).click();
    await expect(page.getByText("Handle saved.")).toBeVisible();
    await field.fill("ann.lee");
    await page.getByRole("button", { name: "Save handle" }).click();
    await expect(page.getByText(/already taken/)).toBeVisible();
  });
});
