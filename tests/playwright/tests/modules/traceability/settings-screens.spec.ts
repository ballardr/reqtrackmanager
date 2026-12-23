import { test } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { expectScreenOpens } from "../moduleScreens";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: every administration and organisation resource screen the Traceability & Governance module registers opens for an
 * organisation administrator, shows its own menu entry as the current page and loads without a server error, so a screen
 * that is moved, renamed or broken is caught (`scripts/check_route_specs.py` lists a registered screen no specification opens).
 *
 * Builds its own disposable organisation with the module on (see `../stakeholders/helpers.ts`), so it depends on no seeded state.
 */
test.describe("Traceability & Governance: settings and organisation screens", () => {
  test("every registered administration and resource screen opens", async ({ page }) => {
    // One organisation is set up once and every screen of the module is opened in turn, so the budget grows with the screen count.
    test.setTimeout(120_000);
    const { org, project } = await setUpOrg(page, "TraceScreens", false, "Traceability & Governance");
    await test.step("Organisation administration", async () => {
      await expectScreenOpens(page, `/orgs/${org.id}/admin/governance/governance-profiles`, "Profiles");
      await expectScreenOpens(page, `/orgs/${org.id}/admin/governance/governance-project-policies`, "Project policies");
      await expectScreenOpens(page, `/orgs/${org.id}/admin/governance/governance-required-groups`, "Required groups");
      await expectScreenOpens(page, `/orgs/${org.id}/admin/governance/traceability-cross-project`, "Cross-project traceability");
      await expectScreenOpens(page, `/orgs/${org.id}/admin/governance/governance-health`, "Health");
    });
    await test.step("Project administration", async () => {
      await expectScreenOpens(page, `/projects/${project.id}/admin/governance/governance-overview`, "Governance overview");
      await expectScreenOpens(page, `/projects/${project.id}/admin/governance/governance-profiles`, "Profiles");
      await expectScreenOpens(page, `/projects/${project.id}/admin/governance/governance-own-profiles`, "Own profiles");
      await expectScreenOpens(page, `/projects/${project.id}/admin/governance/governance-approval`, "Approval policy");
      await expectScreenOpens(page, `/projects/${project.id}/admin/governance/governance-review`, "Review policy");
      await expectScreenOpens(page, `/projects/${project.id}/admin/governance/governance-link-review`, "Link review policy");
      await expectScreenOpens(page, `/projects/${project.id}/admin/governance/governance-baseline`, "Baseline policy");
      await expectScreenOpens(page, `/projects/${project.id}/admin/governance/governance-configuration`, "Configuration requirements");
      await expectScreenOpens(page, `/projects/${project.id}/admin/governance/traceability-rules`, "Traceability rules");
      await expectScreenOpens(page, `/projects/${project.id}/admin/governance/governance-health`, "Health");
    });
  });
});
