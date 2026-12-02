/**
 * Module: docs-screenshots/docs-screenshots.spec
 *
 * Runs every entry of `manifest.ts` against the signed-in demonstration persona and writes its image. One sign-in is
 * shared by the whole run; an entry that fails reports its own name and the others still run.
 *
 * Selecting entries: `DOCS_SHOTS_ONLY` is a comma-separated list of file names (without `.png`) or a `-g` pattern
 * on the Playwright command line. `DOCS_SHOTS_LIST=1` prints the manifest's coverage of the screenshot folder and takes
 * nothing.
 */
import fs from "node:fs";

import { test, type Page } from "@playwright/test";

import { makeContext, OUT_DIR, signIn, type Ctx } from "./context";
import { SHOTS } from "./manifest";

const only = (process.env.DOCS_SHOTS_ONLY ?? "").split(",").map((s) => s.trim()).filter(Boolean);

if (process.env.DOCS_SHOTS_LIST) {
  test("coverage of the screenshot folder", () => {
    const named = new Set(SHOTS.map((s) => s.file));
    const present = fs.readdirSync(OUT_DIR).filter((f) => f.endsWith(".png")).map((f) => f.replace(/\.png$/, ""));
    const missing = present.filter((f) => !named.has(f));
    console.log(`${named.size} entries in the manifest; ${missing.length} of ${present.length} images in the folder have none:\n${missing.join("\n")}`);
  });
} else {
  test.describe.configure({ mode: "default" });
  let page: Page;
  let ctx: Ctx;

  test.beforeAll(async ({ browser }) => {
    const context = await browser.newContext();
    page = await context.newPage();
    ctx = makeContext(page, await signIn(page));
  });

  test.afterAll(async () => {
    await page.context().close();
  });

  // Entries that use the product's own terms run first, then the demonstration project's own ("Spec", "ECR"), so the
  // terminology is changed once and the project history shows one such change.
  const ordered = [...SHOTS].sort((a, b) => Number((a.terms ?? "plain") === "demo") - Number((b.terms ?? "plain") === "demo"));
  for (const shot of ordered) {
    if (only.length > 0 && !only.includes(shot.file)) continue;
    test(shot.file, async () => {
      await page.setViewportSize(shot.viewport ?? { width: 1440, height: 900 });
      await ctx.useTerms(shot.terms ?? "plain");
      await shot.run(ctx);
    });
  }
}
