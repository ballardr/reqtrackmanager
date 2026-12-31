import { test } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { expectScreenOpens } from "../moduleScreens";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: every administration and organisation resource screen the Context & Strategy module registers opens for an
 * organisation administrator, shows its own menu entry as the current page and loads without a server error, so a screen
 * that is moved, renamed or broken is caught (`scripts/check_route_specs.py` lists a registered screen no specification opens).
 *
 * Builds its own disposable organisation with the module on (see `../stakeholders/helpers.ts`), so it depends on no seeded state.
 */
test.describe("Context & Strategy: settings and organisation screens", () => {
  test("every registered administration and resource screen opens", async ({ page }) => {
    // One organisation is set up once and every screen of the module is opened in turn, so the budget grows with the screen count.
    test.setTimeout(120_000);
    const { org, project } = await setUpOrg(page, "CsScreens", false, "Context & Strategy");
    await test.step("Organisation administration", async () => {
      await expectScreenOpens(page, `/orgs/${org.id}/admin/context-strategy-strategy-types`, "Strategy types");
      await expectScreenOpens(page, `/orgs/${org.id}/admin/pain-points/context-strategy-pain-point-types`, "Pain point types");
      await expectScreenOpens(page, `/orgs/${org.id}/admin/pain-points/context-strategy-pain-point-submission`, "Pain point submission");
      await expectScreenOpens(page, `/orgs/${org.id}/admin/pain-points/context-strategy-pain-point-scoring`, "Pain point scoring");
    });
    await test.step("Project administration", async () => {
      await expectScreenOpens(page, `/projects/${project.id}/admin/context-strategy-strategy-types`, "Strategy types");
      await expectScreenOpens(page, `/projects/${project.id}/admin/pain-points/context-strategy-pain-point-types`, "Pain point types");
      await expectScreenOpens(page, `/projects/${project.id}/admin/pain-points/context-strategy-pain-point-submission`, "Pain point submission");
      await expectScreenOpens(page, `/projects/${project.id}/admin/pain-points/context-strategy-pain-point-scoring`, "Pain point scoring");
    });
    await test.step("Organisation resources", async () => {
      await expectScreenOpens(page, `/orgs/${org.id}/resources/context-strategy-org-strategies`, "Strategies");
      await expectScreenOpens(page, `/orgs/${org.id}/resources/context-strategy-org-guiding-principles`, "Guiding principles");
    });
  });
});
