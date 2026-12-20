// module-ownership-ok: page groups are a core navigation mechanism spanning two modules; Context & Strategy and Decisions are the sample modules
import { randomUUID } from "node:crypto";

import { expect, type Page, test } from "@playwright/test";

import { deleteOrgOnCleanup, installCleanupHook, loginAs, PASSWORD } from "./helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const apiBaseUrl = "http://localhost:8000";

const railLink = (page: Page, name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true });

/**
 * Job to be done: related record lists share one rail entry and one tab strip. Decisions and Open questions (two
 * modules) are the Decisions group; Strategies, Future states and Guiding principles are the Strategy group; Pain
 * points stand alone. A group with a member switched off falls back to that member's own entry.
 *
 * Uses a disposable organisation with both modules on, created through the API per the repo's idempotency rule.
 */
async function setupProject(page: Page) {
  const suffix = `${Date.now()}-${randomUUID().slice(0, 8)}`;
  const adminEmail = `e2e-groups-admin-${suffix}@example.com`;
  const serverAdminToken = (
    await (
      await page.request.post(`${apiBaseUrl}/api/v1/auth/login`, { data: { email: "admin@example.com", password: "ChangeMe123!" } })
    ).json()
  ).access_token;
  const serverAdminHeaders = { Authorization: `Bearer ${serverAdminToken}` };
  const org = await (
    await page.request.post(`${apiBaseUrl}/api/v1/orgs`, { headers: serverAdminHeaders, data: { name: `E2E Groups Org ${suffix}` } })
  ).json();
  deleteOrgOnCleanup({ id: org.id });
  await page.request.post(`${apiBaseUrl}/api/v1/orgs/${org.id}/users`, {
    headers: serverAdminHeaders,
    data: { email: adminEmail, display_name: "E2E Groups Admin", password: PASSWORD, role: "org_admin" },
  });
  const adminHeaders = {
    Authorization: `Bearer ${(
      await (await page.request.post(`${apiBaseUrl}/api/v1/auth/login`, { data: { email: adminEmail, password: PASSWORD } })).json()
    ).access_token}`,
  };
  for (const moduleKey of ["context_strategy", "decisions"]) {
    await page.request.put(`${apiBaseUrl}/api/v1/orgs/${org.id}/modules/${moduleKey}`, {
      headers: adminHeaders, data: { enabled: true, default_project_enabled: true },
    });
  }
  const project = await (
    await page.request.post(`${apiBaseUrl}/api/v1/projects`, {
      headers: adminHeaders, data: { organization_id: org.id, name: `E2E Groups Project ${suffix}`, summary: "" },
    })
  ).json();
  await loginAs(page, adminEmail, PASSWORD);
  return { project, adminHeaders };
}

test.describe("page groups: one rail entry and one tab strip", () => {
  test("the rail has one entry per group and each tab opens its own page", async ({ page }) => {
    const { project } = await setupProject(page);
    await page.goto(`/projects/${project.id}`);

    await expect(railLink(page, "Decisions")).toBeVisible();
    await expect(railLink(page, "Strategy")).toBeVisible();
    await expect(railLink(page, "Pain points")).toBeVisible();
    for (const member of ["Open questions", "Strategies", "Future states", "Guiding principles"]) {
      await expect(railLink(page, member)).toHaveCount(0);
    }

    // The Decisions group spans two modules: its first tab is Decisions, its second Open questions.
    await railLink(page, "Decisions").click();
    await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/modules/decisions(?:\\?.*)?$`));
    await expect(page.getByRole("tab")).toHaveText(["Decisions", "Open questions"]);
    await expect(page.getByRole("tab", { name: "Decisions" })).toHaveAttribute("aria-selected", "true");

    await page.getByRole("tab", { name: "Open questions" }).click();
    await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/modules/context_strategy/open-questions(?:\\?.*)?$`));
    await expect(page.getByRole("heading", { level: 1, name: "Open questions" })).toBeVisible();
    await expect(page.getByRole("tab", { name: "Open questions" })).toHaveAttribute("aria-selected", "true");
    // The rail entry of the group stays marked on every member's page.
    await expect(railLink(page, "Decisions")).toHaveClass(/active/);

    // The Strategy group: three tabs in the group's order.
    await railLink(page, "Strategy").click();
    await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/modules/context_strategy/strategies(?:\\?.*)?$`));
    await expect(page.getByRole("tab")).toHaveText(["Strategies", "Future states", "Guiding principles"]);
    await page.getByRole("tab", { name: "Guiding principles" }).click();
    await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/modules/context_strategy/guiding-principles(?:\\?.*)?$`));
    await expect(railLink(page, "Strategy")).toHaveClass(/active/);

    // Pain points stand alone: no strip.
    await railLink(page, "Pain points").click();
    await expect(page.getByRole("heading", { level: 1, name: "Pain points" })).toBeVisible();
    await expect(page.getByRole("tablist")).toHaveCount(0);
  });

  test("a deep link to a member shows the strip, and a record's back link returns to its tab", async ({ page }) => {
    const { project, adminHeaders } = await setupProject(page);
    const created = await (
      await page.request.post(`${apiBaseUrl}/api/v1/projects/${project.id}/modules/context_strategy/open-questions`, {
        headers: adminHeaders, data: { question: "Which regions are in scope?", priority: "high" },
      })
    ).json();
    await page.goto(`/projects/${project.id}/modules/context_strategy/open-questions`);
    await expect(page.getByRole("tab", { name: "Open questions" })).toHaveAttribute("aria-selected", "true");

    await page.goto(`/projects/${project.id}/modules/context_strategy/open-questions/${created.id}`);
    await page.getByRole("link", { name: /Open questions/ }).first().click();
    await expect(page).toHaveURL(new RegExp(`/projects/${project.id}/modules/context_strategy/open-questions(?:\\?.*)?$`));
    await expect(page.getByRole("tab", { name: "Open questions" })).toHaveAttribute("aria-selected", "true");
  });

  test("switching a member off falls back to that member's own entry; the group can be renamed", async ({ page }) => {
    const { project, adminHeaders } = await setupProject(page);
    await page.request.put(`${apiBaseUrl}/api/v1/projects/${project.id}/nav-labels`, {
      headers: adminHeaders, data: { names: { "group:strategy": "Direction" } },
    });
    await page.goto(`/projects/${project.id}`);
    await expect(railLink(page, "Direction")).toBeVisible();
    await expect(railLink(page, "Strategy")).toHaveCount(0);

    for (const sub of ["strategy", "future_state"]) {
      await page.request.put(`${apiBaseUrl}/api/v1/projects/${project.id}/modules/context_strategy/subcomponents/${sub}`, {
        headers: adminHeaders, data: { enabled: false },
      });
    }
    await page.goto(`/projects/${project.id}`);
    await expect(railLink(page, "Guiding principles")).toBeVisible();
    await expect(railLink(page, "Direction")).toHaveCount(0);
    await railLink(page, "Guiding principles").click();
    await expect(page.getByRole("tablist")).toHaveCount(0);
  });
});
