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

import { dismissAnnouncement, type Ctx } from "./context";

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
    await ctx.page.getByRole("tab", { name: "Matrix" }).click();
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
  record("future-state-detail", "Future State", /certified and contracted for populated-corridor routes/),
  record("guiding-principle-detail", "Guiding Principle", /captured once, at the point of inspection/),
  record("open-question-detail", "Open Question", /standardise on a single battery vendor/),
  record("pain-point-detail", "Pain Point", /Field inspectors re-key paper reports/),
  record("pain-point-scoring-panel", "Pain Point", /Pilots cannot tell which redundant flight controller/, {
    after: async (ctx) => ctx.scrollTo("Scoring"),
  }),
  record("engagement-detail", "Engagements", /Launch-site pilot focus group/),
  record("feedback-request-detail-full", "Enhancement requests", /Export the inspection log as a spreadsheet/),
  record("risk-detail", "Risks", /Flight controller fails in flight/),
  record("risk-treatments-reviews", "Risks", /Flight controller fails in flight/, { after: async (ctx) => ctx.scrollTo("Treatments") }),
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
      await ctx.page.getByRole("tab", { name: "Required groups" }).click();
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
      await ctx.orgAdmin("Project policies", "Governance");
      const rules = ctx.page.getByRole("checkbox", { name: /their own traceability rules/i });
      await rules.uncheck();
      await ctx.page.getByRole("button", { name: "Save" }).click();
      await ctx.page.getByRole("dialog").getByRole("button", { name: "Save change" }).click();
      await ctx.settle();
      await ctx.admin(DRONE, "Traceability rules", "Governance");
      await ctx.shot("governance-project-policy-refused");
      await ctx.orgAdmin("Project policies", "Governance");
      await ctx.page.getByRole("checkbox", { name: /their own traceability rules/i }).check();
      await ctx.page.getByRole("button", { name: "Save" }).click();
      const dialog = ctx.page.getByRole("dialog");
      if (await dialog.isVisible({ timeout: 3000 }).catch(() => false)) await dialog.getByRole("button", { name: "Save change" }).click();
      await ctx.settle();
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
    // Needs the profile the previous entry creates.
    file: "governance-own-profiles",
    run: async (ctx) => {
      await ctx.admin(DRONE, "Own profiles", "Governance");
      await ctx.shot("governance-own-profiles");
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
  adminPage("project-stages", "Workflows and statuses"),
  {
    file: "stage-workflow-editor",
    run: async (ctx) => {
      await ctx.orgAdmin("Workflow");
      await ctx.page.getByRole("button", { name: "Edit workflow Hardware design gates" }).click();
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
  adminPage("pain-point-scoring-project", "Pain Point Scoring", { parent: "Pain Points" }),
  adminPage("project-external-systems", "Fields & actions", { after: async (ctx) => ctx.scrollTo("External systems") }),
  adminPage("project-record-codes", "Project settings", { after: async (ctx) => ctx.scrollTo("Record codes") }),
];
