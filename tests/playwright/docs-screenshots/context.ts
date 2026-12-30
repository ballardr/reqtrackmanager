/**
 * Module: docs-screenshots/context
 *
 * The helpers a screenshot entry in `manifest.ts` is written with: signing in as a demonstration persona, finding a
 * project by name, opening a page of it through the navigation rail, opening a record from a list by its title,
 * and writing the image.
 *
 * Responsibilities: keep every entry short (navigation and framing only) and the capture rules in one place: the demo
 * announcement is dismissed before any image, and an image is written only after the page has settled.
 * Dependencies: `@playwright/test`; the demonstration data of `backend/scripts/seed_demo_data.py`.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { expect, type Locator, type Page } from "@playwright/test";

import { selectOrgAdminGroup, selectProjectAdminGroup } from "../tests/e2e-workflows/helpers";

const API = process.env.DOCS_SHOTS_API_URL ?? "http://localhost:8000";
/** A line a page shows while it is still reading its data: it starts with Loading or Reading and ends with an ellipsis,
 * so a heading that only starts with one of those words is not one. */
const LOADING_LINE = /^(Loading|Reading)\b.*…$/;
export const PERSONA = { email: "demo.admin@example.com", password: "DemoDemo123!" };
/** The platform's server administrator of the throwaway stack (`SERVER_ADMIN_EMAIL` and `SERVER_ADMIN_PASSWORD`). */
export const SERVER_ADMIN = { email: process.env.DOCS_SHOTS_ADMIN_EMAIL ?? "admin@example.com", password: process.env.DOCS_SHOTS_ADMIN_PASSWORD ?? "ChangeMe123!" };
export const OUT_DIR = path.resolve(process.env.DOCS_SHOTS_OUT ?? path.join(path.dirname(fileURLToPath(import.meta.url)), "../../../docs/website/static/img/screenshots"));

/** The state one run shares between entries. */
export interface Ctx {
  page: Page;
  /** Opens a page of a project by its name, e.g. `project("Falcon-3 Inspection Drone", "/requirements")`. */
  project: (name: string, subPath?: string) => Promise<string>;
  /** Clicks a link of the project's navigation rail by its label. */
  rail: (label: string | RegExp) => Promise<void>;
  /** Opens a record or page from the main content by the text of its link. */
  open: (text: string | RegExp) => Promise<void>;
  /** The main content area. */
  main: () => Locator;
  /** Writes the current page, or `locator` only, as `<file>.png`; `fullPage` takes the whole scrollable page and
   * `asIs` leaves the pointer and the focus where they are, for an image of a tooltip or of a field in use. */
  shot: (file: string, locator?: Locator, options?: { fullPage?: boolean; asIs?: boolean }) => Promise<void>;
  /** Scrolls the heading with this text to the top of the window. */
  scrollTo: (heading: string | RegExp) => Promise<void>;
  /** Opens a group of Project Administration (`ctx.admin("Lifecycles")`, or a group inside a parent: `("Pain point scoring", "Pain Points")`). */
  admin: (project: string, group: string, parent?: string) => Promise<void>;
  /** Opens a group of Organisation Administration of the demonstration organisation. */
  orgAdmin: (group: string, parent?: string) => Promise<void>;
  /** Names the record types as the entry shows them: the product's own terms (`plain`), or the demonstration project's "Spec" and "ECR". */
  useTerms: (terms: "plain" | "demo") => Promise<void>;
  /** The persona's access token, for a setup the entry needs through the API. */
  token: string;
  /** Waits for the page to stop loading. */
  settle: () => Promise<void>;
  /** The id of an organisation or project by name. */
  idOf: (kind: "orgs" | "projects", name: string) => Promise<string>;
  organizationId: () => Promise<string>;
}

/**
 * Signs the persona in through the sign-in form and dismisses the demonstration announcement.
 *
 * @param page The page to sign in on.
 * @param account The account to sign in with; the demonstration persona when left out.
 * @returns The persona's access token, for API reads that find ids by name.
 */
export async function signIn(page: Page, account: { email: string; password: string } = PERSONA): Promise<string> {
  await page.goto("/login");
  await page.getByLabel("Email").fill(account.email);
  await page.getByLabel("Password").fill(account.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  const token = await page.evaluate(() => localStorage.getItem("reqtrack_token"));
  // The announcement is read after the page has opened; it is closed here so that no entry's dialog covers it later.
  await page.locator(".announcement-bar").first().waitFor({ timeout: 10_000 }).catch(() => undefined);
  await dismissAnnouncement(page);
  return token ?? "";
}

/** Closes the demonstration-data announcement; the browser remembers the choice for the rest of the run. */
export async function dismissAnnouncement(page: Page): Promise<void> {
  const bar = page.locator(".announcement-bar");
  if (await bar.count()) await bar.getByRole("button").first().click();
}

/**
 * Builds the shared helpers around a signed-in page.
 *
 * @param page The signed-in page.
 * @param token The persona's access token.
 * @param outDir Where images are written.
 * @returns The context passed to every manifest entry.
 */
export function makeContext(page: Page, token: string, outDir: string = OUT_DIR): Ctx {
  const ids = new Map<string, string>();
  const current: { terms: "plain" | "demo" | null } = { terms: null };
  const headers = { Authorization: `Bearer ${token}` };

  async function idOf(kind: "orgs" | "projects", name: string): Promise<string> {
    const key = `${kind}:${name}`;
    const known = ids.get(key);
    if (known) return known;
    const found = await page.request.get(`${API}/api/v1/${kind}`, { headers });
    expect(found.ok(), `list ${kind}`).toBeTruthy();
    const row = ((await found.json()) as { id: string; name: string }[]).find((r) => r.name === name);
    if (!row) throw new Error(`No ${kind} named "${name}" in the demonstration data`);
    ids.set(key, row.id);
    return row.id;
  }

  const settle = async () => {
    await page.waitForLoadState("networkidle");
    // A page draws a "Loading…" line while its parts are read, and a tab or a route may start loading after the network
    // first goes quiet: the page is settled once the line has been absent on three checks in a row.
    for (let clear = 0, tries = 0; clear < 3 && tries < 60; tries++) {
      await page.waitForTimeout(400);
      clear = (await page.getByText(LOADING_LINE).count()) === 0 ? clear + 1 : 0;
    }
  };

  return {
    page,
    idOf,
    organizationId: () => idOf("orgs", "Solstice Robotics"),
    main: () => page.locator("main"),
    settle,
    project: async (name, subPath = "") => {
      const id = await idOf("projects", name);
      await page.goto(`/projects/${id}${subPath}`);
      await settle();
      return id;
    },
    scrollTo: async (heading) => {
      const target = page.getByRole("heading", { name: heading }).first();
      await target.scrollIntoViewIfNeeded();
      // The top bar stays in place while the page scrolls, so the heading is left clear of it.
      await target.evaluate((el) => {
        (el as HTMLElement).style.scrollMarginTop = "72px";
        el.scrollIntoView({ block: "start" });
      });
      await page.waitForTimeout(300);
    },
    token,
    orgAdmin: async (group, parent) => {
      await page.goto(`/orgs/${await idOf("orgs", "Solstice Robotics")}/admin`);
      await settle();
      await selectOrgAdminGroup(page, group, parent);
      await settle();
    },
    useTerms: async (terms) => {
      if (current.terms === terms) return;
      const id = await idOf("projects", "Falcon-3 Inspection Drone");
      const body = terms === "demo" ? { stage: "Phase", requirement: "Spec", change_request: "ECR" } : {};
      const response = await page.request.put(`${API}/api/v1/projects/${id}/terminology`, { headers, data: { terminology: body } });
      expect(response.ok(), "set the project's terms").toBeTruthy();
      current.terms = terms;
    },
    admin: async (project, group, parent) => {
      const id = await idOf("projects", project);
      await page.goto(`/projects/${id}/admin`);
      await settle();
      await selectProjectAdminGroup(page, group, parent);
      await settle();
    },
    rail: async (label) => {
      await page.getByRole("navigation").getByRole("link", { name: label }).first().click();
      await settle();
    },
    open: async (text) => {
      // A list shows a record's title as a link or a button, or only its code as the link of a row that holds the title as text.
      await settle();
      const main = page.locator("main");
      const link = main.getByRole("link", { name: text })
        .or(main.getByRole("button", { name: text }))
        .or(main.getByRole("row").filter({ hasText: text }).getByRole("link")).first();
      // A list hides finished records while "Open only" is ticked; clear it when the record is not listed.
      if (!(await link.isVisible({ timeout: 4000 }).catch(() => false))) {
        await page.getByRole("checkbox", { name: "Open only" }).uncheck({ timeout: 5000 }).catch(() => undefined);
      }
      await link.click();
      await settle();
    },
    shot: async (file, locator, options) => {
      await dismissAnnouncement(page);
      // No tooltip or focus ring from the last click or hover: the pointer rests in the corner and nothing keeps focus.
      if (!options?.asIs) {
        await page.mouse.move(1438, 898);
        await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur?.());
      }
      await settle();
      await expect(page.getByText(LOADING_LINE), "the page is still loading").toHaveCount(0);
      fs.mkdirSync(outDir, { recursive: true });
      const target = path.join(outDir, `${file}.png`);
      if (locator) await locator.screenshot({ path: target });
      else await page.screenshot({ path: target, fullPage: options?.fullPage ?? false });
    },
  };
}
