/**
 * Module: docs-screenshots/manifestPages
 *
 * The screenshot entries of the pages outside a project (organisation, server, preferences, sign-in), of the dialogs
 * the documentation shows, and of traceability and governance health. `manifest.ts` describes how an entry is written.
 *
 * An entry that needs another account, or none, opens a browser context of its own, so the shared sign-in is kept.
 */
import { expect, type Page } from "@playwright/test";

import { type Ctx, makeContext, SERVER_ADMIN, signIn } from "./context";
import type { Shot } from "./manifest";

const DRONE = "Falcon-3 Inspection Drone";
const CONTROLLER = /Adopt dual-redundant flight controller architecture/;

/** An address of the application, given the organisation's id. */
const orgPath = (file: string, path: (orgId: string) => string, after?: (ctx: Ctx) => Promise<void>): Shot => ({
  file,
  run: async (ctx) => {
    await ctx.page.goto(path(await ctx.organizationId()));
    await ctx.settle();
    await after?.(ctx);
    await ctx.shot(file);
  },
});

/** A group of Organisation Administration. */
const orgAdmin = (file: string, group: string, parent?: string, after?: (ctx: Ctx) => Promise<void>): Shot => ({
  file,
  run: async (ctx) => {
    await ctx.orgAdmin(group, parent);
    await after?.(ctx);
    await ctx.shot(file);
  },
});

/** A page of the Falcon-3 Inspection Drone project by its address. */
const projectPath = (file: string, path: string, after?: (ctx: Ctx) => Promise<void>, terms?: Shot["terms"]): Shot => ({
  file,
  terms,
  run: async (ctx) => {
    await ctx.project(DRONE, path);
    await after?.(ctx);
    await ctx.shot(file);
  },
});

/** A page seen by another account, or signed out when `account` is null, in a browser context of its own. */
const otherAccount = (file: string, account: typeof SERVER_ADMIN | null, path: string, after?: (page: Page) => Promise<void>): Shot => ({
  file,
  run: async (ctx) => {
    const browser = ctx.page.context().browser();
    if (!browser) throw new Error("The page has no browser");
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    try {
      const page = await context.newPage();
      const own = makeContext(page, account ? await signIn(page, account) : "");
      await page.goto(path);
      await own.settle();
      await after?.(page);
      await own.shot(file);
    } finally {
      await context.close();
    }
  },
});

/** A decision of the project, opened from the Decisions list. */
const decision = (file: string, title: RegExp, after: (ctx: Ctx) => Promise<void>): Shot => ({
  file,
  run: async (ctx) => {
    await ctx.project(DRONE, "/modules/decisions");
    await ctx.open(title);
    await after(ctx);
    await ctx.shot(file);
    await ctx.page.keyboard.press("Escape");
  },
});

/** The trace window of the controller decision, on one of its views. */
const trace = (file: string, view: "Tree" | "Map"): Shot => decision(file, CONTROLLER, async (ctx) => {
  await ctx.page.getByRole("button", { name: /^(Open trace|Trace)/ }).first().click();
  const dialog = ctx.page.getByRole("dialog");
  await dialog.getByRole("tab", { name: view }).or(dialog.getByRole("button", { name: `${view} view` })).first().click();
  await ctx.settle();
  await ctx.page.waitForTimeout(800);
});

const TRACEABILITY = "/modules/traceability/overview";
const traceTab = (tab: string, then?: (ctx: Ctx) => Promise<void>) => async (ctx: Ctx): Promise<void> => {
  await ctx.page.getByRole("tab", { name: tab }).click();
  await ctx.settle();
  await then?.(ctx);
};

/** Opens the demonstration's draft Decision. */
const openDraftDecision = async (ctx: Ctx): Promise<void> => {
  await ctx.project(DRONE);
  await ctx.rail("Decisions");
  await ctx.open(/Migrate firmware OTA update channel/);
};

/** Runs `run` with the draft Decision open for editing and its statement field in use, in the Visual view. */
const inVisualStatement = async (ctx: Ctx, run: () => Promise<void>): Promise<void> => {
  const view = (value: string) => ctx.page.evaluate((v) => localStorage.setItem("reqtrack.markdownEditorView", v), value);
  await view("visual");
  await openDraftDecision(ctx);
  await ctx.main().getByRole("button", { name: /^Edit/ }).first().click();
  await ctx.page.getByRole("dialog").getByRole("textbox", { name: /Decision statement/ }).first().click();
  await ctx.settle();
  await run();
  await view("write");
};

export const PAGE_SHOTS: Shot[] = [
  // Sign-in pages
  otherAccount("login-page", null, "/login"),
  {
    // Public sign-up is off by default: the entry turns it on for the image and puts the setting back.
    file: "signup-page",
    run: async (ctx) => {
      const api = process.env.DOCS_SHOTS_API_URL ?? "http://localhost:8000";
      const { request } = ctx.page;
      const signedIn = await request.post(`${api}/api/v1/auth/login`, { data: SERVER_ADMIN });
      const headers = { Authorization: `Bearer ${((await signedIn.json()) as { access_token: string }).access_token}` };
      const setMode = async (mode: string) => {
        const saved = await request.put(`${api}/api/v1/system/signup-config`, { headers, data: { signup_mode: mode } });
        expect(saved.ok(), await saved.text()).toBeTruthy();
      };
      await setMode("always_on");
      try {
        await otherAccount("signup-page", null, "/signup").run(ctx);
      } finally {
        await setMode("disabled");
      }
    },
  },

  // Server administration
  otherAccount("server-management", SERVER_ADMIN, "/server/management"),
  otherAccount("server-organisations", SERVER_ADMIN, "/server/organisations"),
  otherAccount("server-organisation-limits", SERVER_ADMIN, "/server/organisations", async (page) => {
    await page.getByRole("link", { name: "Solstice Robotics" }).click();
    await page.getByRole("button", { name: "Server administration" }).click();
    await page.getByRole("link", { name: "Limits" }).click();
  }),

  {
    // The stack's row threshold (docker-compose.override.yml) makes this export run in the background.
    file: "export-recent",
    run: async (ctx) => {
      await ctx.project(DRONE, "/admin");
      await ctx.page.getByRole("button", { name: "Export project bundle" }).click();
      await ctx.page.getByRole("dialog").getByText(/still being prepared|export is ready/).waitFor();
      await ctx.page.keyboard.press("Escape");
      const exports = ctx.page.getByRole("table", { name: "Recent exports" });
      await exports.getByText("Ready", { exact: true }).waitFor({ timeout: 120_000 });
      await exports.scrollIntoViewIfNeeded();
      await ctx.shot("export-recent");
    },
  },

  // Organisation
  orgPath("org-admin", (id) => `/orgs/${id}/admin`),
  orgAdmin("org-details", "Organisation details"),
  orgAdmin("org-record-codes", "Projects", undefined, async (ctx) => ctx.scrollTo("Record codes")),
  orgPath("org-files", (id) => `/orgs/${id}/files`),
  orgPath("org-resources", (id) => `/orgs/${id}/resources/stakeholders-org-personas`),
  orgPath("org-resources-tags", (id) => `/orgs/${id}/resources/tags`),
  orgPath("decision-templates", (id) => `/orgs/${id}/resources/decision-templates`),
  orgPath("feedback-org-inbox", (id) => `/orgs/${id}/resources/product-feedback-inbox`),
  orgPath("compliance-standards-list", () => "/standards"),
  orgAdmin("pain-point-scoring-org", "Pain point scoring", "Pain points"),
  orgAdmin("pain-point-types-org", "Pain point types", "Pain points"),
  orgAdmin("risk-scoring-org", "Risk scoring", "Risk Management"),
  orgAdmin("role-management", "Role management", undefined, async (ctx) => {
    await ctx.page.getByRole("button", { name: "New role" }).or(ctx.page.getByRole("button", { name: "New custom role" })).first().click();
    const dialog = ctx.page.getByRole("dialog");
    await dialog.getByLabel(/^Name/).fill("Requirements reviewer");
    await dialog.getByRole("checkbox").first().check();
  }),
  orgAdmin("traceability-cross-project", "Cross-project traceability", "Governance"),

  // Preferences and notifications
  orgPath("preferences-page", () => "/preferences"),
  orgPath("notification-preferences", () => "/preferences/notifications"),
  orgPath("notifications-page", () => "/notifications"),
  orgPath("pat-create-dialog", () => "/preferences/pats", async (ctx) => {
    await ctx.page.getByRole("button", { name: "New personal access token" }).click();
    await ctx.page.getByRole("dialog").getByLabel(/^Name/).fill("Release dashboard");
  }),
  orgPath("two-factor-setup", () => "/preferences/security", async (ctx) => {
    await ctx.page.getByRole("switch", { name: "Enable 2FA" }).click();
    await ctx.page.getByRole("img", { name: /QR/ }).waitFor();
  }),

  // Dialogs of a project
  {
    file: "structure-add-component",
    run: async (ctx) => {
      await ctx.admin(DRONE, "Structure");
      await ctx.page.getByRole("button", { name: "Add component" }).click();
      await ctx.page.getByRole("dialog").getByLabel(/^Name/).fill("Software Design");
      await ctx.shot("structure-add-component");
    },
  },
  projectPath("csv-import-mapping", "/requirements", async (ctx) => {
    await ctx.page.locator('input[type="file"][accept*="csv"]').setInputFiles({
      name: "requirements.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(
        "Title,Comp,Cat,Why\n"
        + "Report battery state of charge every second,AV,FN,Pilots plan the return leg from the remaining charge.\n"
        + "Fold for transport in under two minutes,AF,PERF,Crews move between turbines several times a day.\n",
      ),
    });
    const dialog = ctx.page.getByRole("dialog", { name: /^Import/ });
    for (const [field, column] of [["Name", "Title"], ["Component", "Comp"], ["Category", "Cat"], ["Reasoning", "Why"]]) {
      await dialog.getByLabel(`Map ${field}`).selectOption(column);
    }
    await ctx.settle();
  }),
  projectPath("decision-create-template", "/modules/decisions", async (ctx) => {
    await ctx.page.getByRole("button", { name: "New decision" }).click();
    const template = ctx.page.getByRole("dialog").getByLabel("Start from a template", { exact: true });
    const madr = await template.locator("option").filter({ hasText: "MADR" }).first().getAttribute("value");
    await template.selectOption(madr ?? "");
  }),
  decision("links-add-dialog", CONTROLLER, async (ctx) => {
    await ctx.page.getByRole("button", { name: "Add link" }).first().click();
    await ctx.page.getByRole("menuitem", { name: "Link an existing record" }).click();
    await ctx.page.getByRole("dialog", { name: "Add a link" }).waitFor();
  }),
  trace("links-trace-tree", "Tree"),
  trace("links-trace-map", "Map"),
  decision("external-reference-add", CONTROLLER, async (ctx) => {
    await ctx.page.getByRole("button", { name: /^Add tag, component/ }).click();
    await ctx.page.getByRole("menuitem", { name: "Add external reference" }).click();
    const dialog = ctx.page.getByRole("dialog");
    await dialog.getByLabel(/^System/).selectOption({ label: "ServiceNow" });
    await dialog.getByLabel(/^Key/).fill("INC0012345");
  }),
  {
    file: "risk-record-review",
    run: async (ctx) => {
      await ctx.project(DRONE, "/modules/risk_management/risks");
      await ctx.page.getByRole("button", { name: "List view" }).click();
      await ctx.open(/Flight controller fails in flight/);
      await ctx.page.getByRole("button", { name: "Record review" }).first().click();
      await ctx.page.getByRole("dialog").waitFor();
      await ctx.shot("risk-record-review");
    },
  },

  // Traceability and governance health
  projectPath("traceability-coverage", TRACEABILITY, traceTab("Coverage"), "demo"),
  projectPath("traceability-matrix", TRACEABILITY, traceTab("Matrices", async (ctx) => {
    await ctx.main().getByRole("button", { name: "Business to project requirements", exact: true }).click();
  }), "demo"),
  projectPath("traceability-exceptions", TRACEABILITY, traceTab("Exceptions"), "demo"),
  projectPath("traceability-exception", TRACEABILITY, traceTab("Exceptions", async (ctx) => {
    await ctx.main().getByRole("row").filter({ hasText: "Approved" }).getByRole("link").first().click();
  }), "demo"),
  projectPath("traceability-hierarchy", TRACEABILITY, traceTab("Rules", async (ctx) => {
    await ctx.page.getByRole("button", { name: "Tree", exact: true }).click();
  }), "demo"),
  projectPath("traceability-rules-diagram", TRACEABILITY, traceTab("Rules", async (ctx) => {
    await ctx.page.getByRole("button", { name: "Diagram", exact: true }).click();
    await ctx.page.locator(".react-flow__node").first().waitFor({ timeout: 20_000 });
    // Fitted whole, a dozen rules are too small to read in a page: the image shows the middle of the diagram.
    for (let i = 0; i < 4; i++) await ctx.page.getByRole("button", { name: "Zoom in" }).click();
    await ctx.page.waitForTimeout(800);
  }), "demo"),
  {
    // Wide enough for the Traceability column, the last of the list's columns.
    file: "traceability-list-column",
    terms: "demo",
    viewport: { width: 1800, height: 900 },
    run: async (ctx) => {
      await ctx.project(DRONE, "/requirements");
      await ctx.page.getByRole("button", { name: "List view" }).click();
      await ctx.page.getByRole("columnheader", { name: /Traceability/ }).scrollIntoViewIfNeeded();
      await ctx.shot("traceability-list-column");
    },
  },
  {
    file: "traceability-record-status",
    terms: "demo",
    run: async (ctx) => {
      await ctx.project(DRONE, "/requirements");
      await ctx.page.getByRole("button", { name: "List view" }).click();
      await ctx.main().getByRole("row").filter({ hasText: "Excepted" }).getByRole("link").first().click();
      await ctx.settle();
      await ctx.scrollTo("Traceability");
      await ctx.shot("traceability-record-status");
    },
  },
  {
    file: "traceability-rules",
    terms: "demo",
    run: async (ctx) => {
      await ctx.admin(DRONE, "Traceability rules", "Governance");
      await ctx.shot("traceability-rules");
    },
  },
  {
    file: "traceability-rule-template",
    terms: "demo",
    run: async (ctx) => {
      await ctx.admin(DRONE, "Traceability rules", "Governance");
      await ctx.page.getByRole("button", { name: "More ways to add a rule" }).click();
      await ctx.page.getByRole("menuitem", { name: "New rule from template" }).click();
      const dialog = ctx.page.getByRole("dialog");
      await dialog.getByRole("combobox").first().selectOption({ label: "Project requirement derives from a Stakeholder requirement" });
      await ctx.shot("traceability-rule-template");
    },
  },
  {
    file: "governance-health",
    terms: "demo",
    run: async (ctx) => {
      await ctx.project(DRONE, "/stage-phases");
      await ctx.page.getByRole("tab", { name: "Governance health" }).click();
      await ctx.shot("governance-health");
    },
  },
  {
    file: "governance-health-checks",
    terms: "demo",
    run: async (ctx) => {
      await ctx.project(DRONE, "/stage-phases");
      await ctx.page.getByRole("tab", { name: "Governance health" }).click();
      await ctx.settle();
      await ctx.scrollTo("Baseline checks");
      await ctx.shot("governance-health-checks");
    },
  },
  {
    file: "governance-baseline-preview",
    terms: "demo",
    run: async (ctx) => {
      await ctx.admin(DRONE, "Baseline policy", "Governance");
      await ctx.scrollTo("Preview a baseline");
      await ctx.page.getByRole("combobox", { name: "Stage", exact: true }).selectOption({ label: "Detailed Design" });
      await ctx.page.getByRole("button", { name: /^(Preview|Run preview)/ }).first().click();
      await ctx.settle();
      await ctx.scrollTo("Preview a baseline");
      await ctx.shot("governance-baseline-preview");
    },
  },

  // A record and its fields
  {
    file: "lifecycle-promote",
    run: async (ctx) => {
      await openDraftDecision(ctx);
      await ctx.main().getByRole("button", { name: "Next step: Under review" }).click();
      await ctx.page.getByRole("button", { name: "Promote to Under review" }).waitFor();
      await ctx.shot("lifecycle-promote", undefined, { asIs: true });
    },
  },
  {
    file: "markdown-visual-editor",
    run: (ctx) => inVisualStatement(ctx, () => ctx.shot("markdown-visual-editor", undefined, { asIs: true })),
  },
  {
    file: "markdown-equation-panel",
    run: (ctx) => inVisualStatement(ctx, async () => {
      await ctx.page.getByRole("button", { name: "Inline equation" }).first().click();
      await ctx.page.getByRole("textbox", { name: /TeX/ }).fill("E = m c^2");
      await ctx.page.getByTestId("math-preview").waitFor();
      await ctx.shot("markdown-equation-panel", undefined, { asIs: true });
    }),
  },
  {
    file: "picture-preview",
    run: async (ctx) => {
      // The demonstration's own project picture is a white logo; a Decision's drawing is lent to the Files page for the image.
      await openDraftDecision(ctx);
      const name = "flight-controller-architecture.svg";
      const address = await ctx.main().getByRole("link", { name }).getAttribute("href");
      const { request } = ctx.page;
      const headers = { Authorization: `Bearer ${ctx.token}` };
      const drawing = await (await request.get(address ?? "", { headers })).body();
      const api = process.env.DOCS_SHOTS_API_URL ?? "http://localhost:8000";
      const library = `${api}/api/v1/projects/${await ctx.idOf("projects", DRONE)}/report-images`;
      const lent = await request.post(library, { headers, multipart: { file: { name, mimeType: "image/svg+xml", buffer: drawing } } });
      expect(lent.ok(), await lent.text()).toBeTruthy();
      try {
        await ctx.project(DRONE, "/files");
        await ctx.main().getByRole("row").filter({ hasText: name }).getByRole("button", { name: /[Pp]review/ }).click();
        await ctx.page.getByRole("dialog").getByRole("img").first().waitFor();
        await ctx.shot("picture-preview");
      } finally {
        const { id } = (await lent.json()) as { id: string };
        await request.delete(`${library}/${id}`, { headers });
      }
    },
  },
  {
    // The access token is replaced in the command shown, as a reader replaces it with their own.
    file: "api-swagger-try-it-out",
    run: async (ctx) => {
      const { page } = ctx;
      const api = process.env.DOCS_SHOTS_API_URL ?? "http://localhost:8000";
      // The address opens the operation. Swagger UI draws only what is in view, so the page returns to it after authorising.
      await page.goto(`${api}/docs#/requirements-core/list_requirements_api_v1_projects__project_id__requirements_get`);
      const operation = page.locator(".opblock-get").filter({ has: page.locator('[data-path="/api/v1/projects/{project_id}/requirements"]') });
      await operation.getByRole("button", { name: "Try it out" }).waitFor({ timeout: 60_000 });
      const position = await page.evaluate(() => window.scrollY);
      await page.getByRole("button", { name: "Authorize" }).first().click({ timeout: 60_000 });
      await page.locator(".modal-ux input").first().fill(ctx.token);
      await page.locator(".modal-ux .auth-btn-wrapper button.authorize").first().click();
      await page.locator(".modal-ux .auth-btn-wrapper button.btn-done").first().click();
      await page.evaluate((top) => window.scrollTo(0, top), position);
      await operation.getByRole("button", { name: "Try it out" }).click();
      await operation.locator('tr[data-param-name="project_id"] input').fill(await ctx.idOf("projects", DRONE));
      await operation.locator('tr[data-param-name="limit"] input').fill("3");
      await operation.getByRole("button", { name: "Execute" }).click();
      const responses = operation.locator(".responses-wrapper");
      await responses.locator(".live-responses-table").waitFor();
      await responses.locator(".curl-command span").filter({ hasText: "Bearer" }).evaluateAll((spans) => {
        for (const span of spans) span.textContent = (span.textContent ?? "").replace(/Bearer [^']+/, "Bearer $TOKEN");
      });
      await responses.evaluate((el) => el.scrollIntoView({ block: "start" }));
      await ctx.shot("api-swagger-try-it-out");
    },
  },
];
