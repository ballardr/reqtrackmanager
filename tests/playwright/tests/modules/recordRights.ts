import { expect, type Page } from "@playwright/test";

import { expectMayNotPromote, loginAs, logout, PASSWORD, recordActionNames } from "../e2e-workflows/helpers";
import { API_BASE_URL, type setUpOrg } from "./stakeholders/helpers";

/**
 * Shared steps of the specs that check what a person is offered on a record: a member of the project with or without one
 * module role, requests as the organisation administrator, and what a page and a list must show to a person who may read
 * and not change (docs/ux-style-guide.md, "No permission, no item").
 */

/** The disposable organisation of one test, as `setUpOrg` returns it. */
export type Setup = Awaited<ReturnType<typeof setUpOrg>>;

/** Sends a request below the project, as the organisation administrator, and returns its body. */
export async function sendToProject<T = { id: string; version: number; row_version: number }>(
  page: Page, { project, adminHeaders }: Setup, method: "GET" | "POST" | "PUT", path: string, data?: unknown,
): Promise<T> {
  const response = await page.request.fetch(`${API_BASE_URL}/api/v1/projects/${project.id}${path}`, { method, headers: adminHeaders, data });
  expect(response.ok(), await response.text()).toBeTruthy();
  return (await response.json()) as T;
}

/**
 * Adds a member of the project and returns their email.
 *
 * @param key Distinguishes the person's address within the test.
 * @param role The module role they hold, if any.
 */
export async function addProjectMember(
  page: Page, { org, project, suffix, adminHeaders }: Setup, key: string, displayName: string, role?: { module: string; role: string },
): Promise<string> {
  const email = `e2e-member-${key}-${suffix}@example.com`;
  const post = async (path: string, data: unknown) => {
    const response = await page.request.post(`${API_BASE_URL}/api/v1${path}`, { headers: adminHeaders, data });
    expect(response.ok(), await response.text()).toBeTruthy();
    return response;
  };
  const created = await post(`/orgs/${org.id}/users`, { email, display_name: displayName, password: PASSWORD, role: "member" });
  const userId = (await created.json()).user_id;
  await post(`/projects/${project.id}/roles`, { user_id: userId, role: "member" });
  if (role) await post(`/projects/${project.id}/members/${userId}/module-roles`, { module_key: role.module, role_key: role.role });
  return email;
}

/** Signs the current person out and `email` in. */
export async function changePerson(page: Page, email: string): Promise<void> {
  await logout(page);
  await loginAs(page, email);
}

/**
 * Opens a record's page and resolves once the server has said what the reader may do, so an absent control is a decision.
 * The page reads the rights in its combined request (`page-panels`) or, where it makes none, on their own.
 */
export async function openWithRights(page: Page, path: string): Promise<void> {
  const answered = page.waitForResponse((response) =>
    response.request().method() === "GET" && /\/artefacts\/[^/]+\/[^/]+\/(rights|page-panels)$/.test(new URL(response.url()).pathname));
  await page.goto(path);
  expect((await answered).ok()).toBeTruthy();
}

/** The file controls of a record, without those of its comments (a control is a label around its input). */
export const recordFileControls = (page: Page) => page.locator('input[type="file"]:not([aria-label="Comments"] input)');

/** What a record page must look like to a person who may only read it. */
export interface ReaderPage {
  path: string;
  heading: string | RegExp;
  /** The record label of its actions menu. */
  noun: string;
  /** The label of the next step, which carries the padlock; omitted for a record with none. */
  padlockTo?: string;
  /** Names of further buttons the page must not draw. */
  absent?: (string | RegExp)[];
  /** Rows of the actions menu that change nothing. */
  menuRows?: string[];
  /** Whether any reader may add a file to the record. */
  mayAttach?: boolean;
}

/** Opens a record as the current person and asserts that it offers no change. */
export async function expectReadOnlyRecord(page: Page, view: ReaderPage): Promise<void> {
  await openWithRights(page, view.path);
  await expect(page.getByRole("heading", { level: 1, name: view.heading })).toBeVisible();
  if (view.padlockTo) await expectMayNotPromote(page, view.padlockTo);
  for (const name of [/^Next step/, "Edit", ...(view.absent ?? [])]) {
    await expect(page.getByRole("button", { name, exact: typeof name === "string" })).toHaveCount(0);
  }
  await expect(recordFileControls(page)).toHaveCount(view.mayAttach ? 1 : 0);
  expect(await recordActionNames(page, view.noun)).toEqual(view.menuRows ?? []);
}

/** Opens a list as the current person; `create` names its "New ..." control, `offered` whether it must be there. */
export async function expectCreateOffered(
  page: Page, path: string, shown: string | RegExp, create: string, offered: boolean,
): Promise<void> {
  const answered = page.waitForResponse((response) =>
    response.request().method() === "GET" && /\/records\/[^/]+\/columns$/.test(new URL(response.url()).pathname));
  await page.goto(path);
  expect((await answered).ok()).toBeTruthy();
  await expect(page.getByText(shown).first()).toBeVisible();
  const control = page.getByRole("button", { name: create, exact: true });
  if (offered) await expect(control).toBeVisible();
  else await expect(control).toHaveCount(0);
}
