/**
 * Module: docs-screenshots/manifestReports
 *
 * The screenshot entries of reports: the Reports dialog, the report setup list, the layout designer and the report pack
 * editor. `manifest.ts` describes how an entry is written. The layouts and the pack are those the demonstration data
 * creates under the Handover folder.
 */
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

import { type Locator } from "@playwright/test";

import { OUT_DIR, type Ctx } from "./context";
import type { Shot } from "./manifest";
import { chooseReport, openReportPicker } from "../tests/e2e-workflows/reportPicker";
import { pickReportFormat, reportDownloadButton } from "../tests/reportDownload";

const DRONE = "Falcon-3 Inspection Drone";

/** Opens the Reports dialog of the Falcon-3 Inspection Drone project, or of the organisation overview. */
const openReports = async (ctx: Ctx, where: "project" | "organisation" = "project"): Promise<void> => {
  if (where === "project") await ctx.project(DRONE);
  else {
    await ctx.page.goto(`/orgs/${await ctx.organizationId()}/overview`);
    await ctx.settle();
  }
  await ctx.page.getByRole("button", { name: "Reports", exact: true }).click();
  await ctx.page.getByRole("dialog", { name: "Reports" }).waitFor();
  await ctx.settle();
};

/** The Reports dialog with one report chosen; `tall` shows a long report whole. */
const report = (file: string, title: string, options: { tall?: number; where?: "project" | "organisation"; after?: (ctx: Ctx) => Promise<void> } = {}): Shot => ({
  file,
  viewport: options.tall ? { width: 1440, height: options.tall } : undefined,
  run: async (ctx) => {
    await openReports(ctx, options.where);
    await chooseReport(ctx.page, title);
    await ctx.settle();
    await options.after?.(ctx);
    await ctx.shot(file);
  },
});

/** The report setup list of the project, or of the organisation's resources. */
const openSetup = async (ctx: Ctx, where: "project" | "organisation" = "project"): Promise<void> => {
  if (where === "project") await ctx.admin(DRONE, "Reports");
  else {
    await ctx.page.goto(`/orgs/${await ctx.organizationId()}/resources/reports`);
    await ctx.settle();
  }
};

/** The row of a layout or pack in the setup list, found through its search. */
const setupRow = async (ctx: Ctx, name: string): Promise<Locator> => {
  await ctx.page.getByRole("textbox", { name: "Search reports" }).fill(name);
  await ctx.settle();
  return ctx.page.getByRole("treegrid", { name: "Reports, packs and tables" }).getByRole("row").filter({ hasText: name }).first();
};

/** Opens a layout or pack from the setup list. */
const openLayout = async (ctx: Ctx, name: string, where?: "project" | "organisation"): Promise<void> => {
  await openSetup(ctx, where);
  const row = await setupRow(ctx, name);
  await row.getByRole("button", { name: new RegExp(`^${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`) }).click();
  await ctx.settle();
};

/** A layout in the designer, framed by `after`. */
const designer = (file: string, name: string, where: "project" | "organisation", after?: (ctx: Ctx) => Promise<void>): Shot => ({
  file,
  run: async (ctx) => {
    await openLayout(ctx, name, where);
    await after?.(ctx);
    await ctx.shot(file);
  },
});

const tab = (ctx: Ctx, name: string) => ctx.page.getByRole("tab", { name, exact: true }).click();
const runPreview = async (ctx: Ctx): Promise<void> => {
  await tab(ctx, "Preview");
  await ctx.page.getByRole("button", { name: "Run preview" }).click();
  await ctx.settle();
};
/** Selects a block of the block view by the text drawn on it. */
const block = async (ctx: Ctx, text: RegExp): Promise<void> => {
  await ctx.page.locator(".blocklyText").filter({ hasText: text }).first().click();
};
const BY_CATEGORY = "Requirements by category (choose)";
const HANDBOOK = "Requirements handbook (with contents)";
const LOGO = "Project overview with logo";
const BACKGROUND = "Requirements by component and category";
/** A headline figure of the open report, found by its label. */
const figure = (ctx: Ctx, label: string): Locator =>
  ctx.page.getByRole("dialog").getByRole("link", { name: new RegExp(label) }).or(ctx.page.getByRole("dialog").getByRole("button", { name: new RegExp(label) })).first();

/** Ticks categories in the Categories choice of the Reports dialog. */
const categories = async (ctx: Ctx, names: string[]): Promise<void> => {
  await ctx.page.getByRole("button", { name: /Categories/ }).first().click();
  for (const name of names) await ctx.page.getByRole("checkbox", { name }).check();
};

export const REPORT_SHOTS: Shot[] = [
  // The Reports dialog
  report("reports-page", "Requirements report"),
  {
    file: "report-picker",
    run: async (ctx) => {
      await openReports(ctx);
      await openReportPicker(ctx.page);
      await ctx.shot("report-picker");
    },
  },
  report("custom-reports-variables", BY_CATEGORY, { after: (ctx) => categories(ctx, ["Functional", "Performance"]) }),
  report("custom-reports-picker", BY_CATEGORY, {
    after: async (ctx) => {
      await categories(ctx, ["Functional", "Performance"]);
      await ctx.page.keyboard.press("Escape");
    },
  }),
  report("report-org-run", BY_CATEGORY, {
    where: "organisation",
    after: async (ctx) => {
      await categories(ctx, ["Functional"]);
      await ctx.page.keyboard.press("Escape");
    },
  }),
  report("report-pack-preview", "Programme handover", {
    after: async (ctx) => {
      await ctx.page.getByLabel("Saved choices").selectOption("Safety only");
    },
  }),

  // Reports of the modules
  report("cs-reports-picker", "Pain Point prioritisation", { tall: 1100 }),
  report("cs-org-reports", "Pain Point prioritisation", { tall: 1400, where: "organisation" }),
  report("cs-report-r1-matrix", "Pain Point prioritisation", { tall: 1500 }),
  report("cs-report-r2-cascade", "Strategy cascade and alignment", { tall: 1500 }),
  report("cs-report-r3-coverage", "Pain Point coverage and ageing", { tall: 1500 }),
  report("cs-report-r4-register", "Open Question register", { tall: 1500 }),
  report("cs-report-r5-roadmap", "Future State roadmap", { tall: 1700 }),
  report("cs-report-r6-usage", "Guiding Principle register and usage", { tall: 1500 }),
  report("cs-report-r7-history", "Strategy change history", { tall: 1500 }),
  report("cs-report-r8-summary", "Context & Strategy summary", { tall: 1500 }),
  report("cs-report-r9-upgrade-drivers", "Upgrade drivers", { tall: 1500 }),
  {
    file: "cs-report-figure-hover",
    run: async (ctx) => {
      await openReports(ctx);
      await chooseReport(ctx.page, "Context & Strategy summary");
      await ctx.settle();
      await figure(ctx, "Blockers").hover();
      await ctx.page.getByRole("tooltip").first().waitFor();
      await ctx.shot("cs-report-figure-hover", undefined, { asIs: true });
    },
  },
  {
    file: "cs-figure-filtered-list",
    run: async (ctx) => {
      await openReports(ctx);
      await chooseReport(ctx.page, "Context & Strategy summary");
      await ctx.settle();
      await figure(ctx, "Blockers").click();
      await ctx.page.waitForURL(/pain-points/);
      await ctx.shot("cs-figure-filtered-list");
    },
  },
  report("cs-org-figure-projects", "Pain Point prioritisation", {
    where: "organisation",
    after: async (ctx) => {
      await figure(ctx, "Blockers").click();
      await ctx.page.getByRole("dialog", { name: /Blockers/ }).waitFor();
    },
  }),
  {
    // The second page of the downloaded file, drawn by the stack's own converter so the host needs no PDF tool.
    file: "cs-report-pdf-export",
    run: async (ctx) => {
      await openReports(ctx);
      await chooseReport(ctx.page, "Pain Point prioritisation");
      await ctx.settle();
      await pickReportFormat(ctx.page, "PDF");
      const [download] = await Promise.all([ctx.page.waitForEvent("download"), reportDownloadButton(ctx.page).click()]);
      const image = execFileSync("docker", ["exec", "-i", "docs-shots-converter-1", "pdftoppm", "-f", "2", "-l", "2", "-r", "120", "-png", "-"], {
        input: fs.readFileSync(await download.path()), maxBuffer: 32 * 1024 * 1024,
      });
      fs.mkdirSync(OUT_DIR, { recursive: true });
      fs.writeFileSync(path.join(OUT_DIR, "cs-report-pdf-export.png"), image);
    },
  },
  {
    // The demonstration project is far below the size a download is prepared in the background for, so the run is
    // answered as the server answers a report that is too big; the queueing and everything after it are real.
    file: "report-background-queued",
    run: async (ctx) => {
      const run = /\/custom-reports\/[^/]+\/run\?.*format=pdf/;
      await ctx.page.route(run, (route) => route.fulfill({
        status: 409, contentType: "application/json",
        body: JSON.stringify({ detail: { code: "async_required", message: "Too big to produce while you wait." } }),
      }));
      await openReports(ctx);
      await chooseReport(ctx.page, BACKGROUND);
      await ctx.settle();
      await pickReportFormat(ctx.page, "PDF");
      await reportDownloadButton(ctx.page).click();
      await ctx.page.getByText(/being prepared in the background/).first().waitFor();
      await ctx.shot("report-background-queued", undefined, { asIs: true });
      await ctx.page.unroute(run);
    },
  },
  {
    // Follows the entry above: opens its report from the notification that says it is ready.
    file: "report-background-ready",
    run: async (ctx) => {
      const ready = ctx.main().getByRole("link", { name: `Report ready: ${BACKGROUND}` }).first();
      for (let tries = 0; tries < 20 && !(await ready.isVisible()); tries++) {
        await ctx.page.goto("/notifications");
        await ctx.settle();
      }
      await ready.click();
      await ctx.page.getByRole("dialog").waitFor();
      await ctx.shot("report-background-ready");
    },
  },
  report("risk-report-coverage", "Treatment coverage", { tall: 1400 }),
  report("stakeholder-report-grid", "Power/interest grid", { tall: 1500 }),
  report("stakeholder-report-staleness", "Engagement staleness", { tall: 1500 }),
  report("feedback-report-close-the-loop", "Close the loop", { tall: 1400 }),
  report("feedback-report-demand-ranking", "Demand ranking", { tall: 1500 }),

  // Report setup
  {
    file: "report-setup-list",
    run: async (ctx) => {
      await openSetup(ctx);
      await ctx.shot("report-setup-list");
    },
  },
  {
    file: "report-file-name-default",
    run: async (ctx) => {
      await openSetup(ctx, "organisation");
      await ctx.page.getByRole("button", { name: "Configuration section" }).click();
      await ctx.scrollTo("Configuration");
      await ctx.shot("report-file-name-default");
    },
  },
  {
    file: "report-new-from-starter",
    run: async (ctx) => {
      await openSetup(ctx);
      await ctx.page.getByRole("button", { name: "New", exact: true }).click();
      await ctx.page.getByRole("menuitem", { name: "New from a starter…" }).click();
      await ctx.page.getByRole("combobox", { name: "Starter" }).selectOption({ label: "Review Package" });
      await ctx.shot("report-new-from-starter");
    },
  },
  {
    file: "report-duplicate",
    run: async (ctx) => {
      await openSetup(ctx);
      const row = await setupRow(ctx, HANDBOOK);
      await row.getByRole("button", { name: /^Actions for/ }).click();
      await ctx.page.getByRole("menuitem", { name: "Duplicate…" }).click();
      await ctx.shot("report-duplicate");
    },
  },
  {
    file: "report-copy-dialog",
    run: async (ctx) => {
      await openSetup(ctx);
      await ctx.page.getByRole("button", { name: "Copy to another project…" }).click();
      for (const name of [HANDBOOK, "Requirements by component and category"]) {
        await ctx.page.getByRole("textbox", { name: "Search reports" }).fill(name);
        await ctx.page.getByRole("checkbox", { name: `Select ${name}` }).check();
      }
      await ctx.page.getByRole("button", { name: "Copy…", exact: true }).click();
      await ctx.page.getByRole("combobox", { name: /Copy into/ }).selectOption({ label: "Solstice Cloud Platform" });
      await ctx.page.getByRole("button", { name: "Preview" }).click();
      await ctx.shot("report-copy-dialog");
    },
  },
  {
    file: "report-file-export",
    run: async (ctx) => {
      await openSetup(ctx);
      const row = await setupRow(ctx, HANDBOOK);
      await row.getByRole("button", { name: /^Actions for/ }).click();
      await ctx.page.getByRole("menuitem", { name: "Export as file…" }).click();
      await ctx.shot("report-file-export");
    },
  },
  {
    // The file is the handbook's own export, imported into the same project.
    file: "report-file-import",
    run: async (ctx) => {
      await openSetup(ctx);
      const row = await setupRow(ctx, HANDBOOK);
      await row.getByRole("button", { name: /^Actions for/ }).click();
      await ctx.page.getByRole("menuitem", { name: "Export as file…" }).click();
      const [download] = await Promise.all([ctx.page.waitForEvent("download"), ctx.page.getByRole("dialog").getByRole("button", { name: "Export" }).click()]);
      const file = { name: download.suggestedFilename(), mimeType: "application/zip", buffer: fs.readFileSync(await download.path()) };
      await openSetup(ctx);
      await ctx.page.getByRole("button", { name: "New", exact: true }).click();
      await ctx.page.getByRole("menuitem", { name: "Import from file…" }).click();
      await ctx.page.getByLabel("Report file").setInputFiles(file);
      await ctx.page.getByRole("button", { name: "Preview" }).click();
      await ctx.shot("report-file-import");
    },
  },
  designer("report-packs-editor", "Programme handover", "project"),

  // The layout designer
  designer("layout-designer-text", "Falcon-3 requirements", "project", async (ctx) => {
    await tab(ctx, "Text");
    await runPreview(ctx);
  }),
  designer("layout-designer-fields", "Falcon-3 requirements", "project", async (ctx) => {
    await tab(ctx, "Text");
    await tab(ctx, "Fields");
  }),
  designer("layout-designer-widgets", "Falcon-3 requirements", "project", async (ctx) => {
    await tab(ctx, "Text");
    await tab(ctx, "Widgets");
    await ctx.page.getByRole("button", { name: /^(Expand )?Decision Management/ }).click();
    await ctx.page.getByRole("button", { name: /^(Expand )?Decision register/ }).click();
  }),
  designer("layout-designer-block-editor", "Falcon-3 requirements", "project", async (ctx) => {
    await block(ctx, /comp\.value/);
  }),
  designer("layout-designer-history", "Falcon-3 requirements", "project", async (ctx) => tab(ctx, "History")),
  designer("layout-designer-draft", "Falcon-3 requirements", "project", async (ctx) => {
    await tab(ctx, "Text");
    const text = ctx.page.getByRole("textbox", { name: "Layout text" });
    await text.fill(`${await text.inputValue()}\nA closing note, not yet saved as a version.\n`);
    await ctx.page.getByText(/^Draft saved/).first().waitFor({ timeout: 20_000 });
  }),
  designer("layout-designer-preview-logo", LOGO, "organisation", async (ctx) => {
    await tab(ctx, "Text");
    await runPreview(ctx);
  }),
  designer("layout-designer-layout-look", LOGO, "organisation", async (ctx) => {
    await block(ctx, /^Layout$/);
    await ctx.page.getByRole("button", { name: /^Look/ }).first().click();
  }),
  designer("page-setup", LOGO, "organisation", async (ctx) => {
    await tab(ctx, "Text");
    await ctx.page.getByRole("button", { name: "Page setup" }).click();
    for (const group of [/^Page( section)?$/, /^Margins/]) {
      const bar = ctx.page.getByRole("dialog").getByRole("button", { name: group }).first();
      if ((await bar.getAttribute("aria-expanded")) !== "true") await bar.click();
    }
  }),
  designer("page-setup-header-footer", LOGO, "organisation", async (ctx) => {
    await tab(ctx, "Text");
    await ctx.page.getByRole("button", { name: "Page setup" }).click();
    await ctx.page.getByRole("dialog").getByRole("button", { name: /^Header/ }).first().click();
  }),
  designer("page-setup-look", LOGO, "organisation", async (ctx) => {
    await tab(ctx, "Text");
    await ctx.page.getByRole("button", { name: "Page setup" }).click();
    await ctx.page.getByRole("dialog").getByRole("button", { name: /^Look/ }).first().click();
  }),
  designer("report-contents-preview", HANDBOOK, "project", async (ctx) => {
    await tab(ctx, "Text");
    await runPreview(ctx);
  }),
  designer("report-grid-editor", LOGO, "organisation", async (ctx) => {
    await ctx.page.locator(".blocklyText.rl-block-title", { hasText: /^Table.\(custom\)/ }).last().click();
    await ctx.page.getByRole("button", { name: "Edit table" }).click();
  }),
  designer("report-group-name-field", "Requirements by component and category", "organisation", async (ctx) => {
    await block(ctx, /cat\.value/);
    await ctx.page.getByRole("button", { name: "Insert a field into Heading" }).click();
    await ctx.page.getByRole("textbox", { name: /Find a field/ }).last().fill("Group");
  }),
  designer("report-snippet-picker", LOGO, "organisation", async (ctx) => {
    await ctx.page.getByRole("button", { name: "Snippets" }).click();
    await ctx.page.getByRole("menuitem", { name: "Insert snippet" }).click();
  }),
];
