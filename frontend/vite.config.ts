/// <reference types="vitest/config" />
import { availableParallelism } from "node:os";
import path from "node:path";

import { storybookTest } from "@storybook/addon-vitest/vitest-plugin";
import react from "@vitejs/plugin-react";
import { playwright } from "@vitest/browser-playwright";
import { defineConfig, type Plugin } from "vite";

import { blocklyMedia } from "./vite-plugins/blocklyMedia.ts";
import { budgetProblems, CHUNK_EXEMPTIONS } from "./vite-plugins/bundleBudget.ts";

// Frontend is loosely coupled to the backend (I-A-01): the API base URL is
// injected at runtime via VITE_API_BASE_URL rather than hardcoded, so the
// same build artifact works across environments.
const dirname = import.meta.dirname;

/** Fails the application build on a chunk size breach (`vite-plugins/bundleBudget`). */
function bundleBudget(): Plugin {
  return {
    name: "bundle-budget",
    apply: "build",
    generateBundle(_options, bundle) {
      const chunks = Object.values(bundle).filter((output) => output.type === "chunk");
      // Storybook builds through this file too; the budget is the application's, whose entry is index.html.
      const entry = chunks.find((c) => c.isEntry && c.facadeModuleId?.endsWith("/index.html"));
      if (!entry) return;
      const initial = new Set<string>();
      const follow = (fileName: string) => {
        if (initial.has(fileName)) return;
        initial.add(fileName);
        chunks.find((c) => c.fileName === fileName)?.imports.forEach(follow);
      };
      follow(entry.fileName);
      const problems = budgetProblems(chunks.map((c) => ({
        fileName: c.fileName,
        size: new TextEncoder().encode(c.code).length,
        moduleIds: c.moduleIds,
        initial: initial.has(c.fileName),
      })));
      if (problems.length > 0) this.error(`Chunk size budget:\n${problems.join("\n")}`);
    },
  };
}

// Tier C ("federated") frontend modules declare no Module Federation host plugin here: remote URLs arrive from the
// backend's manifest endpoint at runtime, and `frontend/src/modules/federatedLoader.ts` implements the container
// contract (`init(sharedScope)`/`get(exposedModuleName)`) with native dynamic `import()`, so no federation package
// is a dependency. It does not negotiate shared-dependency versions (see docs/modules.md, "Tier C").

export default defineConfig({
  plugins: [react(), bundleBudget(), blocklyMedia()],
  build: {
    // Vite's warning has one limit for every chunk, so it is set above the largest exempt library;
    // `bundleBudget` holds each other chunk to its own, lower limit and fails the build instead of warning.
    chunkSizeWarningLimit: Math.max(...CHUNK_EXEMPTIONS.map((e) => e.cap)) / 1000,
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            // Changes only with a dependency upgrade, so a browser keeps it across releases.
            { name: "vendor-react", test: /node_modules[\\/](react|react-dom|react-router|react-router-dom|scheduler)[\\/]/ },
            // Apart from the report designer's own code, which the budget then holds to the ordinary limit.
            { name: "vendor-blockly", test: /node_modules[\\/]blockly[\\/]/ },
          ],
        },
      },
    },
  },
  server: {
    host: true,
    port: 3000,
  },
  preview: {
    host: true,
    port: 3000,
  },
  // Runs each Storybook story as a Vitest browser test (real Chromium via Playwright), so
  // `npm run test-storybook` fails a story that does not render or fails its play function.
  test: {
    // Root-level, not per-project: Vitest's workspace ("projects") mode applies reporters globally.
    reporters: ["default", "junit"],
    outputFile: { junit: "./vitest-report.xml" },
    coverage: {
      provider: "v8",
      reporter: ["text", "html", "json-summary"],
      // Every component/page/hook under src/ counts, even ones with zero
      // stories yet — a coverage % that only reflects the ~handful of files
      // with a `.stories.tsx` would be a misleading number to badge.
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/**/*.stories.tsx", "src/**/*.d.ts", "src/main.tsx", "src/vite-env.d.ts"],
    },
    projects: [
      {
        extends: true,
        plugins: [storybookTest({ configDir: path.join(dirname, ".storybook") })],
        test: {
          name: "storybook",
          // Each file runs in its own browser page and every page shares one rendering pipeline. With a page per core
          // (12 on a 12-core Mac) pages were starved of frames for one to twenty seconds, so a state that arrives with the next
          // frame (a ResizeObserver notification, a canvas drawing its lines) came late and a story timed out; six pages left
          // one or two stalls of under three seconds and finished sooner. A host with four or fewer cores keeps one per core.
          maxWorkers: Math.min(6, availableParallelism()),
          browser: {
            enabled: true,
            headless: true,
            provider: playwright({}),
            instances: [{ browser: "chromium" }],
          },
        },
      },
    ],
  },
});
