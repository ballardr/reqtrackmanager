import { expect, test } from "@playwright/test";

import { expectCanPromote, installCleanupHook } from "../../e2e-workflows/helpers";
import {
  addProjectMember, changePerson, expectCreateOffered, expectReadOnlyRecord, openWithRights, sendToProject, type ReaderPage,
} from "../recordRights";
import { setUpOrg } from "./helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

// Wide enough for the lifecycle track to draw each step.
test.use({ viewport: { width: 1600, height: 1000 } });

const API = "/modules/stakeholders";

/** One record type: its address below the module, its list, the "New ..." control there, and what its page shows a reader. */
interface Case extends Omit<ReaderPage, "path"> {
  path: string;
  list: string;
  create: string;
  body: Record<string, unknown>;
}

const CASES: Case[] = [
  {
    path: "personas", list: "people?kind=persona", create: "New", noun: "Persona", heading: "Field Technician", padlockTo: "Active",
    body: { name: "Field Technician" },
  },
  {
    path: "stakeholders", list: "people?kind=stakeholder", create: "New", noun: "Stakeholder", heading: "Regional Regulator", padlockTo: "Active",
    absent: ["Log contact"], body: { name: "Regional Regulator" },
  },
  {
    path: "needs", list: "needs", create: "New Stakeholder Need", noun: "Stakeholder Need", heading: "Diagnose faults quickly", padlockTo: "Active",
    body: { name: "Diagnose faults quickly" },
  },
  {
    path: "engagements", list: "engagements", create: "New Engagement", noun: "Engagement", heading: "Quarterly review", menuRows: ["Show codes"],
    absent: [/^Add finding/], body: { title: "Quarterly review", channel: "meeting", engagement_date: "2026-01-15" },
  },
];

test.describe("Stakeholders & Personas: a page offers only what the person may do", () => {
  for (const { path, list, create, body, ...view } of CASES) {
    test(`a reader sees no control on a ${view.noun}`, async ({ page }) => {
      const setup = await setUpOrg(page, "PeopleReader");
      const record = await sendToProject(page, setup, "POST", `${API}/${path}`, body);
      const base = `/projects/${setup.project.id}/modules/stakeholders`;
      await changePerson(page, await addProjectMember(page, setup, "reader", "Riley Reader"));
      await expectReadOnlyRecord(page, { ...view, path: `${base}/${path}/${record.id}` });
      await expectCreateOffered(page, `${base}/${list}`, view.heading, create, false);
    });
  }

  test("a persona owner changes a persona and reads a need", async ({ page }) => {
    const setup = await setUpOrg(page, "PersonaOwner");
    const persona = await sendToProject(page, setup, "POST", `${API}/personas`, { name: "Field Technician" });
    const need = await sendToProject(page, setup, "POST", `${API}/needs`, { name: "Diagnose faults quickly" });
    const base = `/projects/${setup.project.id}/modules/stakeholders`;
    await changePerson(page, await addProjectMember(page, setup, "owner", "Parker Owner", { module: "stakeholders", role: "persona_owner" }));
    await openWithRights(page, `${base}/personas/${persona.id}`);
    await expectCanPromote(page, "Active");
    await expect(page.getByRole("button", { name: "Edit", exact: true })).toBeVisible();
    await expectReadOnlyRecord(page, {
      path: `${base}/needs/${need.id}`, heading: "Diagnose faults quickly", noun: "Stakeholder Need", padlockTo: "Active",
    });
  });
});
