import fs from "node:fs";
import path from "node:path";

import { expect, test, type Page, type Response } from "@playwright/test";

import { installCleanupHook, loginAs, selectOrgAdminGroup, SERVER_ADMIN_LOGIN } from "./e2e-workflows/helpers";
import { setUpOrg } from "./modules/stakeholders/helpers";

// Deletes this file's disposable organisation after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: every screen the interface coverage report names as the way to reach a backend operation opens for
 * the role the report gives and loads without a server error, so the report's claim that a person can reach the feature
 * is proved from the running application and not only from the static scan (`scripts/interface_coverage.py`).
 *
 * The walk reads `docs/interface-coverage.json`, which the script regenerates with `--write`, fills `:orgId` and `:projectId`
 * from a disposable organisation with every module on, and opens each address that needs no further record. A screen for
 * one record (`:requirementId`) is opened by the specification of its own feature. The public sign-in screens redirect a
 * signed-in person and are opened by their own specifications.
 */
interface ReportedScreen {
  address: string;
  role: string;
  operations: number;
}

const PUBLIC_ADDRESSES = new Set(["/login", "/forgot-password", "/reset-password", "/confirm-email", "/oidc-complete", "/signup"]);

/** The screens the report names, as addresses with their parameters filled; record screens and public screens are left out. */
function walkable(role: "server" | "other", ids: { orgId: string; projectId: string }): string[] {
  const file = path.resolve(process.cwd(), "../../docs/interface-coverage.json");
  const screens: ReportedScreen[] = JSON.parse(fs.readFileSync(file, "utf-8"));
  const addresses = new Set<string>();
  for (const screen of screens) {
    if ((screen.role === "Server administrator") !== (role === "server")) continue;
    if (PUBLIC_ADDRESSES.has(screen.address) || screen.address.includes("*")) continue;
    const withoutOptional = screen.address.replace(/\/:\w+\?/g, "");
    const needed = [...withoutOptional.matchAll(/\/:(\w+)/g)].map((match) => match[1]);
    if (needed.some((name) => name !== "orgId" && name !== "projectId")) continue;
    addresses.add(withoutOptional.replace(":orgId", ids.orgId).replace(":projectId", ids.projectId));
  }
  return [...addresses].sort();
}

/** Opens every address in turn and returns the failures: a server error while the screen loads, an uncaught error, or a redirect to the sign-in screen. */
async function openAll(page: Page, addresses: string[]): Promise<string[]> {
  const problems: string[] = [];
  let current = "";
  const onResponse = (response: Response) => {
    if (response.url().includes("/api/") && response.status() >= 400) {
      problems.push(`${current}: ${response.status()} ${response.request().method()} ${new URL(response.url()).pathname}`);
    }
  };
  const onError = (error: Error) => problems.push(`${current}: page error: ${error.message}`);
  page.on("response", onResponse);
  page.on("pageerror", onError);
  try {
    for (const address of addresses) {
      current = address;
      await page.goto(address);
      await page.waitForLoadState("networkidle");
      if (new URL(page.url()).pathname.startsWith("/login")) problems.push(`${address}: redirected to sign-in`);
    }
  } finally {
    page.off("response", onResponse);
    page.off("pageerror", onError);
  }
  return problems;
}

test.describe("Interface coverage: reported screens open", () => {
  test("every screen reported for an organisation member or administrator opens", async ({ page }) => {
    // One request round per screen with several panels each: the budget grows with the report.
    test.setTimeout(600_000);
    const { org, project } = await setUpOrg(page, "IfaceWalk");
    await page.goto(`/orgs/${org.id}/admin`);
    await selectOrgAdminGroup(page, "Modules");
    const selects = page.getByRole("combobox", { name: / availability$/ });
    for (let index = 0; index < (await selects.count()); index += 1) {
      const select = selects.nth(index);
      if ((await select.locator("option[value=default_on]").count()) > 0) await select.selectOption("default_on");
    }
    const addresses = walkable("other", { orgId: org.id, projectId: project.id });
    expect(addresses.length).toBeGreaterThan(40);
    expect(await openAll(page, addresses)).toEqual([]);
  });

  test("every screen reported for a server administrator opens", async ({ page }) => {
    test.setTimeout(120_000);
    await loginAs(page, SERVER_ADMIN_LOGIN.email, SERVER_ADMIN_LOGIN.password);
    const addresses = walkable("server", { orgId: "", projectId: "" });
    expect(addresses.length).toBeGreaterThan(0);
    expect(await openAll(page, addresses)).toEqual([]);
  });
});
