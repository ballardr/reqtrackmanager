import { expect, test, type Page } from "@playwright/test";

import { expectCanPromote, installCleanupHook, recordActionNames } from "../../e2e-workflows/helpers";
import {
  addProjectMember, changePerson, expectCreateOffered, expectReadOnlyRecord, openWithRights, recordFileControls, sendToProject,
} from "../recordRights";
import { createRisk, setUpOrg } from "./helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

// Wide enough for the lifecycle track to draw each step.
test.use({ viewport: { width: 1600, height: 1000 } });

/** A project with one identified risk. */
async function setUpRisk(page: Page) {
  const setup = await setUpOrg(page, "RiskRights");
  const [type] = await sendToProject<{ id: string }[]>(page, setup, "GET", "/modules/risk_management/risk-types");
  const risk = await createRisk(page, setup.project.id, setup.adminHeaders, {
    title: "Firmware may be late", statement: "If the supplier slips, then the pilot slips.", risk_type_id: type.id,
  });
  const list = `/projects/${setup.project.id}/modules/risk_management/risks`;
  return { setup, list, path: `${list}/${risk.id}` };
}

test.describe("Risk Management: a page offers only what the person may do", () => {
  // Any member may propose a risk, and so copy one.
  test("a reader sees a padlock, and only the means to propose a risk", async ({ page }) => {
    const { setup, list, path } = await setUpRisk(page);
    await changePerson(page, await addProjectMember(page, setup, "reader", "Riley Reader"));
    await expectReadOnlyRecord(page, {
      path, heading: "Firmware may be late", noun: "Risk", padlockTo: "Assessed", absent: [/^Record .*review/], menuRows: ["Copy"],
    });
    await expectCreateOffered(page, list, "Firmware may be late", "New risk", true);
  });

  test("a risk manager is offered the edit and the next step", async ({ page }) => {
    const { setup, list, path } = await setUpRisk(page);
    await changePerson(page, await addProjectMember(page, setup, "manager", "Morgan Manager", { module: "risk_management", role: "risk_manager" }));
    await openWithRights(page, path);
    await expectCanPromote(page, "Assessed");
    await expect(page.getByRole("button", { name: "Edit", exact: true })).toBeVisible();
    await expect(recordFileControls(page)).toHaveCount(1);
    expect(await recordActionNames(page, "Risk")).toContain("Promote to Assessed");
    await expectCreateOffered(page, list, "Firmware may be late", "New risk", true);
  });
});
