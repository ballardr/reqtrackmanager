/**
 * Playwright configuration of the documentation screenshot run (`docs-screenshots/`, separate from the test suite so
 * `npx playwright test` never takes screenshots). It runs against the demonstration data of the Docker Compose stack
 * (`backend/scripts/seed_demo_data.py`) and writes into the docs website's screenshot folder, or `DOCS_SHOTS_OUT`.
 */
import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  testMatch: "docs-screenshots.spec.ts",
  timeout: 90_000,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.DOCS_SHOTS_BASE_URL ?? "http://localhost:3000",
    actionTimeout: 15_000,
    viewport: { width: 1440, height: 900 },
    locale: "en-GB",
    colorScheme: "light",
    // A Markdown field opens in Write so a captured field shows the same view every time.
    storageState: {
      cookies: [],
      origins: [{ origin: process.env.DOCS_SHOTS_BASE_URL ?? "http://localhost:3000", localStorage: [{ name: "reqtrack.markdownEditorView", value: "write" }] }],
    },
  },
  projects: [{ name: "docs", use: { browserName: "chromium" } }],
});
