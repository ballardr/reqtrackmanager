import { expect, type Page } from "@playwright/test";

import { PASSWORD } from "../../e2e-workflows/helpers";
import { API_BASE_URL, type setUpOrg } from "../stakeholders/helpers";

/** The disposable organisation of one test, as `setUpOrg` returns it. */
export type Setup = Awaited<ReturnType<typeof setUpOrg>>;

/** Sends a request below the project's Decisions module as the organisation administrator and returns its body. */
export async function send<T = { id: string; row_version: number }>(
  page: Page, { project, adminHeaders }: Setup, method: "GET" | "POST" | "PUT", path: string, data?: unknown,
): Promise<T> {
  const response = await page.request.fetch(`${API_BASE_URL}/api/v1/projects/${project.id}/modules/decisions${path}`, {
    method, headers: adminHeaders, data,
  });
  expect(response.ok(), await response.text()).toBeTruthy();
  return (await response.json()) as T;
}

/** Adds a member of the project, with the given Decision Management role if any, and returns their email. */
export async function addMember(
  page: Page, { org, project, suffix, adminHeaders }: Setup, key: string, display_name: string, role_key?: string,
): Promise<string> {
  const email = `e2e-cmp-${key}-${suffix}@example.com`;
  const post = async (path: string, data: unknown) => {
    const response = await page.request.post(`${API_BASE_URL}/api/v1${path}`, { headers: adminHeaders, data });
    expect(response.ok(), await response.text()).toBeTruthy();
    return response;
  };
  const created = await post(`/orgs/${org.id}/users`, { email, display_name, password: PASSWORD, role: "member" });
  const userId = (await created.json()).user_id;
  await post(`/projects/${project.id}/roles`, { user_id: userId, role: "member" });
  if (role_key) await post(`/projects/${project.id}/members/${userId}/module-roles`, { module_key: "decisions", role_key });
  return email;
}
