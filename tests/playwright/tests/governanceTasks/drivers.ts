/**
 * Module: governanceTasks/drivers
 *
 * One driver per governance task of `tasks.ts`: the steps the person takes through the interface, from the project's
 * overview, using only what the screens offer. A driver returns the answer the person would give when the task asks a
 * question, read from the screen, so a message that stops naming the blocker fails here as well as in the walkthrough.
 *
 * Responsibilities: perform each task as the role that does it and return its answer. The stored result is checked by the
 * task's own `verify`.
 *
 * Dependencies: `@playwright/test`, the shared workflow helpers.
 */
import { expect, type Page } from "@playwright/test";

import {
  abandonRecord, approveRequirementFromDetail, chooseRecordAction, ensureExpanded, expectCurrentStep, selectOrgAdminGroup, selectProjectAdminGroup,
} from "../e2e-workflows/helpers";
import { openAddLinkDialog } from "../modules/linksPanel";
import type { World } from "./world.ts";

/** A driver: the steps of one task and, where the task asks a question, the answer read from the screen. */
export type Driver = (page: Page, world: World, state: Record<string, any>) => Promise<string | void>;

const requirementPath = (w: World, id: string) => `/projects/${w.project.id}/requirements/${id}`;
const decisionPath = (w: World, id: string) => `/projects/${w.project.id}/modules/decisions/${id}`;

/** Opens the project's administration from the navigation rail. */
async function openProjectAdmin(page: Page, w: World) {
  await page.goto(`/projects/${w.project.id}`);
  await page.getByRole("link", { name: "Project admin", exact: true }).click();
}

/** Opens the organisation's administration from the navigation rail. */
async function openOrgAdmin(page: Page, w: World) {
  await page.goto(`/projects/${w.project.id}`);
  await page.getByRole("link", { name: "Organisation settings", exact: true }).click();
}

/**
 * Opens the project's governance starting page and reads the row that names the Enforced profiles and the people who can
 * change them: where a person goes to find who to ask once a setting says it is locked.
 */
async function readLockedBy(page: Page): Promise<string> {
  await selectProjectAdminGroup(page, "Governance overview", "Governance");
  const row = page.getByRole("table", { name: "Governance settings of this project" }).getByRole("row", { name: /Profiles/ }).first();
  await expect(row).toContainText("Enforced part:");
  return await row.innerText();
}

export const DRIVERS: Record<string, Driver> = {
  async M1(page, w, s) {
    await page.goto(requirementPath(w, s.dependant.id));
    const card = page.getByRole("region", { name: /Traceability/ }).first();
    await expect(card).toContainText("Not met");
    // The card names the linked record in the way and links to it: one step from the problem to its cause.
    const cause = card.getByRole("link", { name: new RegExp(s.upstream.name) });
    await expect(cause).toBeVisible();
    await expect(card).toContainText("is not approved");
    const answer = `${await card.innerText()} ${await page.locator("body").innerText()}`;
    await cause.click();
    await expect(page).toHaveURL(new RegExp(`${requirementPath(w, s.upstream.id)}$`));
    return answer;
  },

  async M2(page, w, s) {
    await page.goto(decisionPath(w, s.old.id));
    await chooseRecordAction(page, "Decision", "Withdraw");
    const dialog = page.getByRole("dialog", { name: /Withdraw this decision/i });
    await dialog.getByLabel("Reason", { exact: false }).selectOption({ label: "Superseded" });
    await dialog.getByLabel("Replaced by").fill("vendor B");
    await page.getByRole("option", { name: new RegExp(s.successor.title) }).click();
    await dialog.getByRole("button", { name: "Withdraw", exact: true }).click();
    await expect(page.getByTestId("record-outcome")).toContainText("Withdrawn (Superseded)");
    await expect(page.getByTestId("record-outcome").getByRole("link", { name: new RegExp(s.successor.title) })).toBeVisible();
    // The withdrawal also recorded the Supersedes link, so both records' Links panels show it without a reload.
    const links = page.getByRole("region", { name: "Links" });
    await expect(links.getByRole("link", { name: new RegExp(s.successor.title) })).toBeVisible();
    await page.goto(decisionPath(w, s.successor.id));
    await expect(page.getByRole("region", { name: "Links" }).getByRole("link", { name: new RegExp(s.old.title) })).toBeVisible();
  },

  async M3(page, w, s) {
    await page.goto(requirementPath(w, s.draft.id));
    await abandonRecord(page, "Requirement", "Not needed", { note: "Never going to be built." });
    await expect(page.getByTestId("record-outcome")).toContainText("Abandoned (Not needed)");
  },

  async M4(page, w, s) {
    await page.goto(requirementPath(w, s.source.id));
    const addLink = async () => {
      await openAddLinkDialog(page, page.getByRole("region", { name: "Links" }));
      const dialog = page.getByRole("dialog", { name: "Add a link" });
      await dialog.getByRole("combobox", { name: "Link to" }).selectOption({ label: "Requirement" });
      await dialog.getByRole("textbox", { name: "Search" }).fill(s.second.name);
      const record = dialog.getByLabel("Record");
      await expect(record.locator("option", { hasText: s.second.name })).toHaveCount(1);
      await record.selectOption((await record.locator("option", { hasText: s.second.name }).getAttribute("value"))!);
      await dialog.getByLabel("Relationship").selectOption({ label: "Depends on" });
      await dialog.getByRole("button", { name: "Add link", exact: true }).click();
      return dialog;
    };
    const first = await addLink();
    const refused = page.getByText(/refused by the traceability rule/).first();
    await expect(refused).toBeVisible();
    const answer = await refused.innerText();
    await page.keyboard.press("Escape");
    await page.getByRole("dialog", { name: "Discard unsaved changes?" }).getByRole("button", { name: "Discard changes" }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await page.getByRole("button", { name: new RegExp(`^Remove link: .*${s.first.name}`) }).click();
    await page.getByRole("dialog", { name: "Remove this link?" }).getByRole("button", { name: "Remove link" }).click();
    await expect(page.getByRole("link", { name: new RegExp(s.first.name) })).toHaveCount(0);
    const second = await addLink();
    await expect(second).toHaveCount(0);
    await expect(page.getByRole("link", { name: new RegExp(s.second.name) })).toBeVisible();
    return answer;
  },

  async M5(page, w, s) {
    await page.goto(requirementPath(w, s.dependant.id));
    await expect(page.getByText(/no longer in force/)).toBeVisible();
    await page.getByRole("button", { name: /^Actions for link: / }).click();
    await page.getByRole("menuitem", { name: "Remove link" }).click();
    await page.getByRole("dialog", { name: "Remove this link?" }).getByRole("button", { name: "Remove link" }).click();
    await expect(page.getByRole("link", { name: new RegExp(s.needed.name) })).toHaveCount(0);
  },

  async A1(page, w, s) {
    await page.goto(requirementPath(w, s.dependant.id));
    await approveRequirementFromDetail(page).catch(() => undefined);
    // The refusal stays on the page and lists, as links, the linked records that are not approved (not the approved one).
    const notice = page.getByRole("region", { name: "Refusal" });
    await expect(notice.getByRole("alert")).toContainText(/approval was refused/i);
    await expect(notice.getByRole("link", { name: new RegExp(s.one.name) })).toBeVisible();
    await expect(notice.getByRole("link", { name: new RegExp(s.two.name) })).toBeVisible();
    await expect(notice.getByRole("link", { name: new RegExp(s.three.name) })).toHaveCount(0);
    for (const [index, upstream] of [s.one, s.two].entries()) {
      await notice.getByRole("link", { name: new RegExp(upstream.name) }).click();
      await expect(page).toHaveURL(new RegExp(`${requirementPath(w, upstream.id)}$`));
      await approveRequirementFromDetail(page);
      await expectCurrentStep(page, "Approved");
      await page.goto(requirementPath(w, s.dependant.id));
      await approveRequirementFromDetail(page).catch(() => undefined);
      if (index === 0) {
        // What was approved is no longer in the way; what is left still is.
        await expect(notice.getByRole("link", { name: new RegExp(s.one.name) })).toHaveCount(0);
        await expect(notice.getByRole("link", { name: new RegExp(s.two.name) })).toBeVisible();
      }
    }
    await expectCurrentStep(page, "Approved");
  },

  async A2(page, w, s) {
    await page.goto(requirementPath(w, s.requirement.id));
    await chooseRecordAction(page, "Requirement", "Reinstate");
    const dialog = page.getByRole("dialog", { name: /Reinstate this requirement/ });
    await dialog.getByLabel("Comment").fill("Withdrawn in error.");
    await dialog.getByRole("button", { name: "Reinstate", exact: true }).click();
    await expect(dialog).toHaveCount(0);
  },

  async A3(page, w) {
    await openProjectAdmin(page, w);
    await selectProjectAdminGroup(page, "Baseline policy", "Governance");
    const preview = page.getByRole("region", { name: "Preview a baseline" });
    await preview.getByRole("combobox", { name: "Kind of baseline" }).selectOption({ label: "Manual baseline" });
    await preview.getByRole("button", { name: "Run preview" }).click();
    await expect(preview.getByText(/found 0, at least 1 needed/).first()).toBeVisible();
    return await preview.innerText();
  },

  async P1(page, w) {
    await page.goto("/projects");
    await page.getByRole("button", { name: "New project" }).click();
    const dialog = page.getByRole("dialog", { name: "New project" });
    await dialog.getByRole("textbox", { name: "Name", exact: true }).fill("Field Trials");
    await dialog.getByRole("button", { name: "Next" }).click();
    await dialog.getByRole("switch", { name: /Risk Management/ }).click();
    await dialog.getByRole("button", { name: "Create" }).click();
    await expect(page.getByRole("heading", { name: "Field Trials" })).toBeVisible();
  },

  async P2(page, w) {
    await openProjectAdmin(page, w);
    await selectProjectAdminGroup(page, "Traceability rules", "Governance");
    await page.getByRole("button", { name: "New rule", exact: true }).click();
    const dialog = page.getByRole("dialog", { name: "New rule" });
    await dialog.getByRole("textbox", { name: "Name" }).fill("Approved records link only to approved requirements");
    await dialog.getByRole("combobox", { name: "Record type", exact: true }).selectOption({ label: "Requirement" });
    await dialog.getByRole("button", { name: "Requires: add link requirement" }).click();
    await dialog.getByRole("button", { name: "Requires 1: record types" }).click();
    await page.getByRole("checkbox", { name: "Requirement", exact: true }).check();
    await page.keyboard.press("Escape");
    await dialog.getByRole("combobox", { name: "Requires 1: approval of linked record" }).selectOption({ label: "Approved" });
    await dialog.getByRole("button", { name: "Preview results" }).click();
    await expect(dialog.getByText("Records judged")).toBeVisible();
    const answer = await dialog.getByRole("region", { name: "Effect on today's records" }).innerText();
    await dialog.getByRole("button", { name: "Create" }).click();
    await expect(dialog).toHaveCount(0);
    return answer;
  },

  async P3(page, w) {
    await openProjectAdmin(page, w);
    await selectProjectAdminGroup(page, "Lifecycles");
    await page.getByRole("button", { name: "Add threshold" }).click();
    const dialog = page.getByRole("dialog", { name: "Add threshold" });
    await dialog.getByRole("combobox", { name: "Record type" }).selectOption({ label: "Requirement" });
    await dialog.getByRole("spinbutton", { name: "Remind after (days)" }).fill("14");
    await dialog.getByRole("spinbutton", { name: "Abandon after (days)" }).fill("30");
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("Inactivity threshold saved.")).toBeVisible();
  },

  async P4(page, w) {
    await openProjectAdmin(page, w);
    const note = page.getByText(/Terminology is locked by/);
    await expect(note).toBeVisible();
    return `${await note.innerText()}\n${await readLockedBy(page)}`;
  },

  async P5(page, w) {
    await openProjectAdmin(page, w);
    await selectProjectAdminGroup(page, "Modules");
    await expect(page.getByText(/Kept on by \d+ Enforced governance profile/).first()).toBeVisible();
    await page.locator('[role="switch"][aria-disabled="true"]').first().focus();
    const note = page.getByRole("tooltip");
    await expect(note).toBeVisible();
    return `${await note.innerText()}\n${await readLockedBy(page)}`;
  },

  async G1(page, w) {
    await openOrgAdmin(page, w);
    await selectOrgAdminGroup(page, "Profiles", "Governance");
    await page.getByRole("button", { name: "New profile" }).click();
    const dialog = page.getByRole("dialog", { name: "New profile" });
    await dialog.getByRole("textbox", { name: "Name" }).fill("Safety critical");
    await dialog.getByRole("combobox", { name: "Mode" }).selectOption({ label: "Enforced" });
    await dialog.getByRole("button", { name: "Create" }).click();
    await page.getByRole("tab", { name: "Lifecycle and review" }).click();
    await page.getByRole("button", { name: "Add threshold" }).click();
    const threshold = page.getByRole("dialog", { name: "Add threshold" });
    await threshold.getByRole("combobox", { name: "Record type" }).selectOption({ label: "Requirement" });
    await threshold.getByRole("spinbutton", { name: "Remind after (days)" }).fill("14");
    await threshold.getByRole("spinbutton", { name: "Abandon after (days)" }).fill("30");
    await threshold.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("Inactivity threshold saved.")).toBeVisible();
  },

  async G2(page, w) {
    await openOrgAdmin(page, w);
    await selectOrgAdminGroup(page, "Profiles", "Governance");
    await page.getByRole("row", { name: /Regulated work/ }).getByText("Regulated work").click();
    await page.getByRole("tab", { name: "Required setup" }).click();
    await page.getByRole("button", { name: "Add requirement" }).click();
    await page.getByRole("menuitem", { name: "Require a module" }).click();
    let dialog = page.getByRole("dialog");
    await dialog.getByRole("combobox", { name: "Module" }).selectOption({ label: "Compliance" });
    await dialog.getByRole("button", { name: "Add", exact: true }).click();
    await page.getByRole("button", { name: "Add requirement" }).click();
    await page.getByRole("menuitem", { name: "Require a check to pass" }).click();
    dialog = page.getByRole("dialog");
    await dialog.getByRole("combobox", { name: "Check" }).selectOption({ label: "A compliance standard is assigned" });
    await dialog.getByRole("button", { name: "Add", exact: true }).click();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Configuration requirements saved.")).toBeVisible();
  },

  async G3(page, w) {
    await page.goto(`/projects/${w.project.id}/modules/traceability/overview`);
    await page.getByRole("tab", { name: "Rules" }).click();
    await page.getByRole("button", { name: /^Actions for Approved requirements/ }).click();
    await page.getByRole("menuitem", { name: "Show results" }).click();
    const dialog = page.getByRole("dialog", { name: /^Results:/ });
    await dialog.getByRole("link", { name: "Show the records and their status" }).click();
    const list = page.getByRole("table", { name: "Record status" });
    const failing = list.getByRole("row", { name: /Incomplete/ });
    await expect(failing.first()).toBeVisible();
    return (await failing.allInnerTexts()).join("\n");
  },

  async G4(page, w) {
    await openOrgAdmin(page, w);
    await selectOrgAdminGroup(page, "Projects");
    await ensureExpanded(page, "End reasons");
    await page.getByRole("button", { name: "Add End reason type" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("textbox", { name: "Name" }).fill("Did not follow policy X");
    await dialog.getByRole("combobox", { name: "Kind" }).selectOption({ label: "Other" });
    await dialog.getByRole("button", { name: "Add", exact: true }).click();
    await expect(dialog).toHaveCount(0);
    await expect(page.locator('input[value="Did not follow policy X"]')).toBeVisible();
  },
};


