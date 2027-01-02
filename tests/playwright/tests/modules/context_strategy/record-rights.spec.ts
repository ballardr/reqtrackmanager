import { expect, test, type Page } from "@playwright/test";

import { expectCanPromote, expectMayNotPromote, installCleanupHook } from "../../e2e-workflows/helpers";
import {
  addProjectMember, changePerson, expectCreateOffered, expectReadOnlyRecord, openWithRights, sendToProject, type ReaderPage, type Setup,
} from "../recordRights";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

// Wide enough for the lifecycle track to draw each step.
test.use({ viewport: { width: 1600, height: 1000 } });

const API = "/modules/context_strategy";

/**
 * One record type: its address below the module, what a request creates it with, and what its page shows a reader.
 *
 * Any member may propose a Strategy, a Guiding Principle or an Open Question, and so copy one; a Pain Point is submitted by its
 * managers unless the project opens it to everyone.
 */
interface Case extends Omit<ReaderPage, "path"> {
  path: string;
  body: (page: Page, setup: Setup) => Promise<Record<string, unknown>>;
  /** The list's "New ..." control and whether any member has it. */
  create: string;
  anyoneCreates: boolean;
}

const CASES: Case[] = [
  {
    path: "strategies", noun: "Strategy", heading: "Lead the market", padlockTo: "Under review", absent: [/^Supersede/],
    create: "New Strategy", anyoneCreates: true, body: async () => ({ title: "Lead the market", objective: "Grow." }),
  },
  {
    path: "guiding-principles", noun: "Guiding Principle", heading: "Capture data once", padlockTo: "Under review", absent: [/^Supersede/],
    create: "New Guiding Principle", anyoneCreates: true,
    body: async () => ({ name: "Capture data once", principle_statement: "Record a fact in one place." }),
  },
  {
    path: "open-questions", noun: "Open Question", heading: "Which battery vendor?", padlockTo: "Investigating", mayAttach: true,
    create: "New Open Question", anyoneCreates: true, body: async () => ({ question: "Which battery vendor?" }),
  },
  {
    path: "pain-points", noun: "Pain Point", heading: "Reports are late", padlockTo: "Accepted", mayAttach: true,
    create: "New Pain Point", anyoneCreates: false,
    body: async (page, setup) => {
      const [type] = await sendToProject<{ id: string }[]>(page, setup, "GET", `${API}/pain-point-types`);
      return { title: "Reports are late", pain_point_type_id: type.id };
    },
  },
];

test.describe("Context & Strategy: a page offers only what the person may do", () => {
  for (const { path, body, create, anyoneCreates, ...view } of CASES) {
    test(`a reader sees a padlock and no control on a ${view.noun}`, async ({ page }) => {
      const setup = await setUpOrg(page, "CtxReader", false, "Context & Strategy");
      const record = await sendToProject(page, setup, "POST", `${API}/${path}`, await body(page, setup));
      const list = `/projects/${setup.project.id}/modules/context_strategy/${path}`;
      await changePerson(page, await addProjectMember(page, setup, "reader", "Riley Reader"));
      await expectReadOnlyRecord(page, { ...view, menuRows: anyoneCreates ? ["Copy"] : [], path: `${list}/${record.id}` });
      await expectCreateOffered(page, list, view.heading, create, anyoneCreates);
    });
  }

  test("a strategy approver approves and does not edit", async ({ page }) => {
    const setup = await setUpOrg(page, "CtxApprover", false, "Context & Strategy");
    const strategy = await sendToProject(page, setup, "POST", `${API}/strategies`, { title: "Lead the market", objective: "Grow." });
    const approver = await addProjectMember(page, setup, "approver", "Avery Approver", { module: "context_strategy", role: "strategy_approver" });
    const address = `/projects/${setup.project.id}/modules/context_strategy/strategies/${strategy.id}`;

    await changePerson(page, approver);
    await openWithRights(page, address);
    await expectMayNotPromote(page, "Under review");

    await sendToProject(page, setup, "POST", `${API}/strategies/${strategy.id}/propose`, { comment: "Ready." });
    await openWithRights(page, address);
    await expectCanPromote(page, "Active");
    await expect(page.getByRole("button", { name: "Edit", exact: true })).toHaveCount(0);
  });
});
