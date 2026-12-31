/**
 * Module: docs-screenshots/manifest
 *
 * The documentation screenshots, one entry per image of `docs/website/static/img/screenshots/`: the file name and the
 * steps that put the demonstration app in the state the image shows. An entry navigates and frames only; the data
 * comes from `backend/scripts/seed_demo_data.py` (project "Falcon-3 Inspection Drone" unless an entry says otherwise).
 *
 * To add an image: append an entry (or a call of one of the builders below) that ends with a `ctx.shot`, and reference
 * the file from the page of `docs/website/docs/` that shows it. `scripts/docs-screenshots.sh --list` names the images
 * that still have no entry. The images are 1440 x 900 unless the entry says `fullPage` or sets a `viewport`.
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { expect } from "@playwright/test";

import { dismissAnnouncement, OUT_DIR, type Ctx } from "./context";
import { PAGE_SHOTS } from "./manifestPages";
import { REPORT_SHOTS } from "./manifestReports";

/** One image. */
export interface Shot {
  /** The file name without `.png`. */
  file: string;
  /** The browser window, when not the default 1440 x 900. */
  viewport?: { width: number; height: number };
  /** The record-type names the image shows: the product's own (default) or the demonstration project's "Spec" and "ECR". */
  terms?: "plain" | "demo";
  /** Puts the app in the state the image shows and writes it with `ctx.shot`. */
  run: (ctx: Ctx) => Promise<void>;
}

const DRONE = "Falcon-3 Inspection Drone";
const AVIONICS = "Falcon-3 Avionics Subsystem";

/** A page of the Falcon-3 Inspection Drone project reached through the navigation rail. */
const railPage = (file: string, rail: string | RegExp, after?: (ctx: Ctx) => Promise<void>): Shot => ({
  file,
  run: async (ctx) => {
    await ctx.project(DRONE);
    await ctx.rail(rail);
    await after?.(ctx);
    await ctx.shot(file);
  },
});

/** A record opened from a rail page's list by the text of its link, then framed by `after` (scrolling, a tab). */
const record = (
  file: string, rail: string | RegExp, title: string | RegExp, options: { project?: string; before?: (ctx: Ctx) => Promise<void>; after?: (ctx: Ctx) => Promise<void>; fullPage?: boolean } = {},
): Shot => ({
  file,
  run: async (ctx) => {
    await ctx.project(options.project ?? DRONE);
    await ctx.rail(rail);
    await options.before?.(ctx);
    await ctx.open(title);
    await options.after?.(ctx);
    await ctx.shot(file, undefined, { fullPage: options.fullPage });
  },
});

/** A Project Administration group. */
const adminPage = (file: string, group: string, options: { parent?: string; after?: (ctx: Ctx) => Promise<void> } = {}): Shot => ({
  file,
  run: async (ctx) => {
    await ctx.admin(DRONE, group, options.parent);
    await options.after?.(ctx);
    await ctx.shot(file);
  },
});

/** The People page narrowed to one kind of person, through its `kind` parameter (a chip click toggles and is remembered). */
const peopleKind = async (ctx: Ctx, kind: "persona" | "stakeholder"): Promise<void> => {
  await ctx.page.goto(`${ctx.page.url().split("?")[0]}?kind=${kind}`);
  await ctx.settle();
};

/** The seeded workflow with an approved version in use and a revision pending, and the draft whose flow check finds problems. */
const INSPECT = /Inspect a wind turbine(?! with)/;
const UPLOAD = /Inspect a wind turbine with automatic upload/;
/** The seeded workflow that is Approved with no revision pending. */
const LOST_LINK = /Respond to a lost control link/;

/** Waits until a drawing's shapes are on the canvas. */
const canvasReady = async (ctx: Ctx): Promise<void> => {
  await ctx.page.locator(".react-flow__node, .blueprint").first().waitFor({ timeout: 20000 });
  await ctx.settle();
  await ctx.page.waitForTimeout(1000);
};

/** The Workflow settings page of the Falcon-3 project with exactly the named cards open (a card's state is remembered). */
const settingsCards = async (ctx: Ctx, open: string[]): Promise<void> => {
  const id = await ctx.idOf("projects", DRONE);
  await ctx.page.goto(`/projects/${id}/admin/workflow-capture-settings`);
  await ctx.settle();
  for (const card of ["Workflow types", "Workflow type", "Common step types", "Review", "Approval"]) {
    const bar = ctx.page.getByRole("button", { name: `${card} section`, exact: true });
    const expanded = (await bar.getAttribute("aria-expanded")) === "true";
    if (expanded !== open.includes(card)) await bar.click();
  }
  await ctx.settle();
};

/** A workflow of the Falcon-3 project opened from the Workflows list on one of its tabs, then framed by `after`. */
/** Gives a kind of policy its own row in the open Project policies section. */
const addPolicyKind = async (ctx: Ctx, label: string): Promise<void> => {
  await ctx.page.getByRole("button", { name: "Add kind" }).click();
  const dialog = ctx.page.getByRole("dialog", { name: "Add kind" });
  await dialog.getByRole("combobox", { name: /Kind of policy/ }).selectOption({ label });
  await dialog.getByRole("button", { name: "Add", exact: true }).click();
};

/** Removes the organisation's refusal of project-defined traceability rules, where one is saved. */
const allowProjectRules = async (ctx: Ctx): Promise<void> => {
  await ctx.orgAdmin("Project policies", "Governance");
  const actions = ctx.page.getByRole("button", { name: "Actions for traceability rules" });
  if (!(await actions.count())) return;
  await actions.click();
  await ctx.page.getByRole("menuitem", { name: "Remove kind row" }).click();
  await ctx.page.getByRole("button", { name: "Save" }).click();
  // The confirmation is shown only when the change has an effect. The later images need it saved, so the page is read again.
  const confirm = ctx.page.getByRole("dialog").getByRole("button", { name: "Save change" });
  await confirm.waitFor({ timeout: 5000 }).then(() => confirm.click(), () => undefined);
  await ctx.settle();
  await ctx.orgAdmin("Project policies", "Governance");
  await expect(actions).toHaveCount(0);
};

const workflowPage = (
  file: string, title: string | RegExp, options: { tab: string; wide?: boolean; height?: number; after?: (ctx: Ctx) => Promise<void> },
): Shot => ({
  file,
  viewport: options.wide ? { width: 1440, height: options.height ?? 1000 } : undefined,
  run: async (ctx) => {
    await ctx.project(DRONE);
    await ctx.rail("Workflows");
    await ctx.open(title);
    await ctx.page.getByRole("tab", { name: options.tab, exact: true }).click();
    // The links panel's state is remembered, so it is hidden when shown and shown again after the image.
    const hide = ctx.page.getByRole("button", { name: "Hide links panel" });
    if (options.wide && (await hide.count()) > 0) await hide.click();
    await ctx.settle();
    await options.after?.(ctx);
    await ctx.shot(file);
    if (!options.wide) return;
    await ctx.page.keyboard.press("Escape");
    const show = ctx.page.getByRole("button", { name: "Show links panel" });
    if ((await show.count()) > 0) await show.click({ timeout: 3000 }).catch(() => undefined);
  },
});

export const SHOTS: Shot[] = [
  // Project pages
  {
    file: "project-overview",
    run: async (ctx) => {
      await ctx.project(DRONE);
      await ctx.shot("project-overview", undefined, { fullPage: true });
    },
  },
  railPage("requirements-list", "Requirements"),
  railPage("project-history", "Project history"),
  railPage("project-files", "Files"),
  railPage("reviews-due", /Scheduled reviews|Requirements due for review/),
  railPage("decision-list", "Decisions", async (ctx) => {
    await ctx.page.getByRole("checkbox", { name: "Open only" }).uncheck();
  }),
  railPage("pain-point-list", "Pain Point", async (ctx) => {
    await ctx.page.getByRole("checkbox", { name: "Open only" }).uncheck();
  }),
  railPage("engagement-list", "Engagements"),
  railPage("feedback-request-list", "Enhancement requests"),
  railPage("risk-register", "Risks"),
  railPage("risk-matrix", "Risks", async (ctx) => {
    await ctx.page.getByRole("button", { name: "Matrix view" }).click();
  }),
  railPage("architecture-elements", "System Architecture", async (ctx) => {
    await ctx.page.getByRole("tab", { name: "Elements" }).click();
  }),
  railPage("persona-list", "People", (ctx) => peopleKind(ctx, "persona")),
  railPage("stakeholder-list", "People", (ctx) => peopleKind(ctx, "stakeholder")),
  railPage("need-list", "People", async (ctx) => {
    await ctx.page.getByRole("tab", { name: "Needs" }).click();
  }),
  railPage("compliance-report-export", "Compliance", async (ctx) => {
    await ctx.page.getByRole("button", { name: "Export" }).first().click();
  }),

  // Records
  record("requirement-detail", "Requirements", /minimum flight time of 42 minutes/),
  record("links-panel-requirement", "Requirements", /Autonomously return to launch point/),
  record("action-detail", "Actions", /Wind tunnel stability test/),
  record("change-request-detail", /Change requests|ECRs/, /minimum flight time of 38 minutes/, { fullPage: true }),
  record("decision-detail", "Decisions", /Adopt dual-redundant flight controller architecture/),
  record("links-trace-open", "Decisions", /Adopt dual-redundant flight controller architecture/),
  record("markdown-diagram", "Decisions", /Migrate firmware OTA update channel/),
  record("links-cross-project", "Decisions", /Fuse IMU and GPS/, { project: AVIONICS }),
  record("strategy-detail", "Strategy", /win the populated-corridor inspection contract/),
  record("future-state-detail", "Strategy", /certified and contracted for populated-corridor routes/),
  record("guiding-principle-detail", "Strategy", /captured once, at the point of inspection/, {
    before: async (ctx) => ctx.page.getByRole("tab", { name: "Guiding principles" }).click(),
  }),
  record("open-question-detail", "Decisions", /standardise on a single battery vendor/, {
    before: async (ctx) => ctx.page.getByRole("tab", { name: "Open questions" }).click(),
  }),
  record("pain-point-detail", "Pain Point", /Field inspectors re-key paper reports/),
  record("pain-point-scoring-panel", "Pain Point", /Pilots cannot tell which redundant flight controller/, {
    after: async (ctx) => ctx.scrollTo("Scoring"),
  }),
  record("engagement-detail", "Engagements", /Launch-site pilot focus group/),
  record("feedback-request-detail-full", "Enhancement requests", /Export the inspection log as a spreadsheet/),
  // The Risks page keeps the view used last, which the matrix entry changes.
  record("risk-detail", "Risks", /Flight controller fails in flight/, {
    before: async (ctx) => ctx.page.getByRole("button", { name: "List view" }).click(),
  }),
  record("risk-treatments-reviews", "Risks", /Flight controller fails in flight/, {
    before: async (ctx) => ctx.page.getByRole("button", { name: "List view" }).click(),
    after: async (ctx) => ctx.scrollTo("Treatments"),
  }),
  record("architecture-block-diagram", "System Architecture", /Airframe data flow/, {
    before: async (ctx) => ctx.page.getByRole("tab", { name: "Diagrams" }).click(),
    after: async (ctx) => ctx.settle(),
  }),
  record("architecture-state-machine", "System Architecture", /Flight controller modes/, {
    before: async (ctx) => ctx.page.getByRole("tab", { name: "Diagrams" }).click(),
    after: async (ctx) => ctx.settle(),
  }),
  {
    file: "persona-detail",
    run: async (ctx) => {
      await ctx.project(DRONE);
      await ctx.rail("People");
      await peopleKind(ctx, "persona");
      await ctx.open(/Field Inspector/);
      await ctx.shot("persona-detail");
    },
  },
  {
    file: "stakeholder-detail",
    run: async (ctx) => {
      await ctx.project(DRONE);
      await ctx.rail("People");
      await peopleKind(ctx, "stakeholder");
      await ctx.open(/Dana Whitfield/);
      await ctx.shot("stakeholder-detail");
    },
  },
  {
    file: "compliance-assessment-view",
    run: async (ctx) => {
      await ctx.project(DRONE);
      await ctx.rail("Compliance");
      await ctx.open(/Aerospace Safety/);
      await ctx.shot("compliance-assessment-view");
    },
  },

  // Governance (the demonstration project's own terms are part of what these images show)
  {
    file: "governance-profile",
    terms: "demo",
    run: async (ctx) => {
      await ctx.orgAdmin("Profiles", "Governance");
      await ctx.open(/Regulated programmes/);
      await ctx.shot("governance-profile");
    },
  },
  {
    file: "governance-required-groups",
    terms: "demo",
    run: async (ctx) => {
      await ctx.orgAdmin("Profiles", "Governance");
      await ctx.open(/Regulated programmes/);
      await ctx.page.getByRole("tab", { name: "Required setup" }).click();
      await ctx.shot("governance-required-groups");
    },
  },
  {
    file: "governance-required-group-project",
    terms: "demo",
    run: async (ctx) => {
      await ctx.admin(DRONE, "Groups");
      await ctx.shot("governance-required-group-project");
    },
  },
  {
    file: "governance-baseline-policy",
    terms: "demo",
    run: async (ctx) => {
      await ctx.admin(DRONE, "Baseline policy", "Governance");
      await ctx.shot("governance-baseline-policy");
    },
  },
  {
    file: "org-admin-lifecycles",
    run: async (ctx) => {
      await ctx.orgAdmin("Lifecycles");
      await ctx.shot("org-admin-lifecycles");
    },
  },

  // Governance configuration (organisation level)
  {
    file: "governance-project-policies",
    run: async (ctx) => {
      await ctx.orgAdmin("Project policies", "Governance");
      await ctx.shot("governance-project-policies");
    },
  },
  {
    file: "governance-project-policies-exemption",
    run: async (ctx) => {
      await ctx.orgAdmin("Project policies", "Governance");
      await ctx.page.getByRole("button", { name: "Add exemption" }).click();
      await ctx.shot("governance-project-policies-exemption");
    },
  },
  {
    file: "governance-project-policies-confirm",
    run: async (ctx) => {
      await ctx.orgAdmin("Project policies", "Governance");
      await addPolicyKind(ctx, "Traceability rules");
      await ctx.page.getByRole("checkbox", { name: /their own traceability rules/i }).uncheck();
      await ctx.page.getByRole("button", { name: "Save" }).click();
      await ctx.page.getByRole("dialog").waitFor();
      await ctx.shot("governance-project-policies-confirm");
    },
  },
  {
    // Runs after the entry above has left the change unsaved; this one saves it, captures the project's screen and puts it back.
    file: "governance-project-policy-refused",
    run: async (ctx) => {
      await allowProjectRules(ctx);
      await ctx.orgAdmin("Project policies", "Governance");
      await addPolicyKind(ctx, "Traceability rules");
      await ctx.page.getByRole("checkbox", { name: /their own traceability rules/i }).uncheck();
      await ctx.page.getByRole("button", { name: "Save" }).click();
      await ctx.page.getByRole("dialog").getByRole("button", { name: "Save change" }).click();
      await ctx.settle();
      await ctx.admin(DRONE, "Traceability rules", "Governance");
      await ctx.shot("governance-project-policy-refused");
      await allowProjectRules(ctx);
    },
  },
  {
    file: "governance-setup-export",
    run: async (ctx) => {
      await ctx.orgAdmin("Profiles", "Governance");
      await ctx.page.getByRole("button", { name: "List actions" }).click();
      await ctx.page.getByRole("menuitem", { name: /Export setup/ }).click();
      await ctx.page.getByRole("dialog", { name: "Export setup" }).waitFor();
      await ctx.shot("governance-setup-export");
    },
  },
  {
    // The file is the organisation's own export with one profile changed and one removed, imported in Replace mode,
    // so the plan shows a changed row and a removal.
    file: "governance-setup-import",
    viewport: { width: 1440, height: 1800 },
    run: async (ctx) => {
      await ctx.orgAdmin("Profiles", "Governance");
      await ctx.page.getByRole("button", { name: "List actions" }).click();
      await ctx.page.getByRole("menuitem", { name: /Export setup/ }).click();
      const exporting = ctx.page.getByRole("dialog", { name: "Export setup" });
      const [download] = await Promise.all([ctx.page.waitForEvent("download"), exporting.getByRole("button", { name: "Export" }).click()]);
      const file = JSON.parse(fs.readFileSync(await download.path(), "utf8"));
      const profiles = file.sections["traceability:policy"].profiles as { name: string; description: string }[];
      profiles[0].description = "Edited in the file before it was imported.";
      profiles.pop();
      const edited = path.join(os.tmpdir(), "governance-setup-demo.json");
      fs.writeFileSync(edited, JSON.stringify(file));
      await ctx.page.locator(".toast").first().waitFor({ state: "hidden", timeout: 20_000 }).catch(() => undefined);
      await ctx.settle();
      await ctx.page.getByRole("button", { name: "List actions" }).click();
      await ctx.page.getByRole("menuitem", { name: /Import setup/ }).click();
      const dialog = ctx.page.getByRole("dialog", { name: "Import setup" });
      await dialog.locator('input[type="file"]').setInputFiles(edited);
      await dialog.getByRole("combobox", { name: "Import mode" }).selectOption({ label: "Replace" });
      await expect(dialog.getByRole("button", { name: "Import", exact: true })).toBeEnabled({ timeout: 60_000 });
      await ctx.shot("governance-setup-import");
    },
  },
  {
    file: "governance-grant-authority",
    run: async (ctx) => {
      await ctx.orgAdmin("Required groups", "Governance");
      await ctx.shot("governance-grant-authority");
    },
  },
  {
    file: "governance-audit-log",
    run: async (ctx) => {
      await ctx.orgAdmin("Audit log");
      await ctx.shot("governance-audit-log");
    },
  },
  {
    file: "governance-profile-approval",
    run: async (ctx) => {
      await ctx.orgAdmin("Profiles", "Governance");
      await ctx.open(/Regulated programmes/);
      await ctx.page.getByRole("tab", { name: "Approval" }).click();
      await ctx.shot("governance-profile-approval");
    },
  },
  {
    file: "governance-project-approval",
    terms: "demo",
    run: async (ctx) => {
      await ctx.admin(DRONE, "Approval policy", "Governance");
      await ctx.shot("governance-project-approval");
    },
  },

  // Governance configuration (project level)
  {
    file: "governance-own-profile-new",
    run: async (ctx) => {
      await ctx.admin(DRONE, "Own profiles", "Governance");
      await ctx.page.getByRole("button", { name: "New profile" }).click();
      const dialog = ctx.page.getByRole("dialog", { name: "New profile" });
      await dialog.getByLabel("Name").fill("Drone programme standards");
      await ctx.shot("governance-own-profile-new");
      await dialog.getByRole("button", { name: "Create" }).click();
      await ctx.settle();
    },
  },
  {
    file: "governance-project-profiles",
    run: async (ctx) => {
      await ctx.admin(DRONE, "Profiles", "Governance");
      await ctx.shot("governance-project-profiles");
    },
  },

  // Organisation pages
  {
    file: "projects-page",
    run: async (ctx) => {
      await ctx.page.goto("/projects");
      await ctx.settle();
      await ctx.shot("projects-page");
    },
  },
  {
    file: "org-admin-modules",
    run: async (ctx) => {
      await ctx.orgAdmin("Modules");
      await ctx.shot("org-admin-modules");
    },
  },

  // Project status, workflows and People
  railPage("project-status", "Project status"),
  {
    file: "project-status-calendar",
    run: async (ctx) => {
      await ctx.project(DRONE);
      await ctx.rail("Project status");
      await ctx.page.getByRole("button", { name: "Calendar view" }).click();
      await ctx.settle();
      await ctx.shot("project-status-calendar");
    },
  },
  {
    file: "scoring-model-pairwise",
    viewport: { width: 1440, height: 1100 },
    run: async (ctx) => {
      await ctx.admin(DRONE, "Request scoring", "Product Feedback");
      await ctx.page.getByRole("button", { name: "Edit Impact, demand and safety" }).click();
      await ctx.page.getByRole("dialog").getByRole("table", { name: "Answers" }).scrollIntoViewIfNeeded();
      await ctx.shot("scoring-model-pairwise");
    },
  },
  adminPage("project-stages", "Workflows and statuses"),
  {
    file: "stage-workflow-editor",
    run: async (ctx) => {
      await ctx.orgAdmin("Workflow");
      await ctx.page.getByRole("button", { name: "Edit workflow Safety-critical delivery" }).click();
      await ctx.settle();
      await ctx.shot("stage-workflow-editor");
    },
  },
  {
    file: "org-admin-users",
    run: async (ctx) => {
      await ctx.orgAdmin("Users");
      await ctx.shot("org-admin-users");
    },
  },
  {
    file: "org-group-history",
    run: async (ctx) => {
      await ctx.orgAdmin("Groups");
      await ctx.page.getByRole("link", { name: "Architecture Board" }).first().click();
      await ctx.settle();
      await ctx.scrollTo("History");
      await ctx.shot("org-group-history");
    },
  },

  // Diagram text and preview
  record("architecture-diagram-text", "System Architecture", /Airframe data flow/, {
    before: async (ctx) => ctx.page.getByRole("tab", { name: "Diagrams" }).click(),
    after: async (ctx) => {
      await ctx.page.getByRole("tab", { name: "Text" }).click();
      await ctx.settle();
    },
  }),
  record("architecture-diagram-peek", "System Architecture", /Airframe data flow/, {
    before: async (ctx) => ctx.page.getByRole("tab", { name: "Diagrams" }).click(),
    after: async (ctx) => {
      await ctx.settle();
      await dismissAnnouncement(ctx.page);
      await ctx.page.getByRole("button", { name: /Preview what is inside/ }).first().click();
      await ctx.page.getByRole("button", { name: /Flight controller modes/ }).first().click().catch(() => undefined);
      await ctx.page.getByRole("dialog").locator(".react-flow__node").first().waitFor({ timeout: 20000 });
      await ctx.settle();
      await ctx.page.waitForTimeout(1000);
    },
  }),

  // Project Administration
  adminPage("project-admin-settings", "Project settings"),
  adminPage("project-admin-structure", "Structure"),
  adminPage("project-admin-lifecycles", "Lifecycles"),
  adminPage("project-admin-modules", "Modules"),
  adminPage("pain-point-scoring-project", "Pain point scoring", { parent: "Pain points" }),
  adminPage("project-external-systems", "Fields & actions", { after: async (ctx) => ctx.scrollTo("External systems") }),
  adminPage("project-record-codes", "Project settings", { after: async (ctx) => ctx.scrollTo("Record codes") }),
  // Workflow Capture
  railPage("workflow-list", "Workflows", async (ctx) => {
    await ctx.page.getByRole("button", { name: /^Show the \d+ kept versions? of WFL-/ }).first().click();
    await ctx.settle();
  }),
  workflowPage("workflow-details", LOST_LINK, { tab: "Details" }),
  workflowPage("workflow-outline", INSPECT, { tab: "Outline", wide: true }),
  workflowPage("workflow-step-panel", INSPECT, {
    tab: "Outline", wide: true, height: 1500,
    after: async (ctx) => {
      await ctx.page.getByRole("table", { name: "Steps" }).getByText("Fly the pattern", { exact: true }).first().click();
      await ctx.page.getByRole("dialog", { name: /Step/ }).waitFor();
      await ctx.settle();
    },
  }),
  workflowPage("workflow-bpmn", INSPECT, { tab: "BPMN", wide: true, height: 820, after: canvasReady }),
  workflowPage("workflow-child-peek", INSPECT, {
    tab: "BPMN", wide: true, height: 820,
    after: async (ctx) => {
      await canvasReady(ctx);
      await ctx.page.getByRole("button", { name: /child steps?/i }).first().click();
      await ctx.settle();
      await ctx.page.waitForTimeout(800);
    },
  }),
  workflowPage("workflow-blueprint", INSPECT, { tab: "Service blueprint", wide: true, height: 820, after: canvasReady }),
  workflowPage("workflow-configuration", INSPECT, { tab: "Configuration", wide: true, height: 1700 }),
  {
    file: "workflow-flow-check",
    run: async (ctx) => {
      await ctx.project(DRONE);
      await ctx.rail("Workflows");
      await ctx.open(UPLOAD);
      await ctx.page.getByRole("tab", { name: "Outline", exact: true }).click();
      await ctx.settle();
      await ctx.page.getByRole("button", { name: /^Flow check/ }).click();
      await ctx.page.getByRole("dialog", { name: "Flow check" }).getByRole("button", { name: "Check workflow" }).click();
      await ctx.page.getByText(/no failure path/i).first().waitFor({ timeout: 20000 });
      // The list is a popover, so the image is taken without the blur the other images start with.
      await ctx.page.mouse.move(1438, 898);
      fs.mkdirSync(OUT_DIR, { recursive: true });
      await ctx.page.screenshot({ path: path.join(OUT_DIR, "workflow-flow-check.png") });
    },
  },
  {
    file: "workflow-new",
    viewport: { width: 1440, height: 1500 },
    run: async (ctx) => {
      await ctx.project(DRONE);
      await ctx.rail("Workflows");
      await ctx.page.getByRole("button", { name: "New workflow" }).click();
      const form = ctx.page.getByRole("dialog", { name: "New workflow" });
      const advanced = form.getByRole("button", { name: "Advanced options section" });
      if ((await advanced.getAttribute("aria-expanded")) !== "true") await advanced.click();
      await ctx.settle();
      await ctx.shot("workflow-new");
    },
  },
  {
    file: "workflow-compare",
    run: async (ctx) => {
      await ctx.project(DRONE);
      await ctx.rail("Workflows");
      await ctx.open(INSPECT);
      await ctx.page.getByRole("button", { name: "Workflow actions" }).click();
      await ctx.page.getByRole("menuitem", { name: "Compare" }).click();
      await ctx.settle();
      await ctx.page.getByRole("checkbox", { name: /WFL-002/ }).click();
      await ctx.settle();
      await ctx.shot("workflow-compare");
    },
  },
  {
    file: "workflow-settings-project",
    run: async (ctx) => {
      await settingsCards(ctx, ["Workflow types"]);
      await ctx.shot("workflow-settings-project");
    },
  },
  {
    file: "workflow-settings-step-types",
    viewport: { width: 1440, height: 1800 },
    run: async (ctx) => {
      await settingsCards(ctx, ["Common step types"]);
      await ctx.shot("workflow-settings-step-types", ctx.page.locator(".card").filter({ has: ctx.page.getByRole("button", { name: "Common step types section" }) }));
    },
  },

  // Pages outside a project, preferences, dialogs and traceability
  ...PAGE_SHOTS,
  // Reports, layouts and packs
  ...REPORT_SHOTS,
];
