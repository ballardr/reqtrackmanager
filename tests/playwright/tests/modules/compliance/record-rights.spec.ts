import { expect, test, type Page } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import {
  addProjectMember, changePerson, expectCreateOffered, expectReadOnlyRecord, openWithRights, recordFileControls, sendToProject,
} from "../recordRights";
import { setUpOrg } from "../stakeholders/helpers";
import { createPublishedStandardViaApi } from "./helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/** A project with a standard, which opens its Compliance pages, and one piece of evidence. */
async function setUpEvidence(page: Page) {
  const setup = await setUpOrg(page, "EvidenceRights", false, "Compliance");
  const { standardId, versionId } = await createPublishedStandardViaApi(page, {
    orgName: setup.org.name, reference: `E2E-RGT-${setup.suffix}`, name: `E2E Rights Standard ${setup.suffix}`,
    requirementName: `E2E Rights Requirement ${setup.suffix}`,
  });
  await sendToProject(page, setup, "POST", "/modules/compliance/project-compliance", { standard_id: standardId, standard_version_id: versionId });
  const evidence = await sendToProject(page, setup, "POST", "/modules/compliance/evidence", { title: "Ingress test certificate" });
  const base = `/projects/${setup.project.id}/modules/compliance`;
  return { setup, list: `${base}?tab=evidence`, path: `${base}/evidence/${evidence.id}` };
}

test.describe("Compliance evidence: a page offers only what the person may do", () => {
  test("a reader sees no control", async ({ page }) => {
    const { setup, list, path } = await setUpEvidence(page);
    await changePerson(page, await addProjectMember(page, setup, "reader", "Riley Reader"));
    await expectReadOnlyRecord(page, { path, heading: "Ingress test certificate", noun: "Evidence", absent: [/revalidat/i] });
    await expectCreateOffered(page, list, "Ingress test certificate", "Add evidence", false);
  });

  test("a compliance officer edits, and attaches files", async ({ page }) => {
    const { setup, list, path } = await setUpEvidence(page);
    await changePerson(page, await addProjectMember(page, setup, "officer", "Casey Officer", { module: "compliance", role: "compliance_officer" }));
    await openWithRights(page, path);
    await expect(page.getByRole("button", { name: "Edit", exact: true })).toBeVisible();
    await expect(recordFileControls(page)).toHaveCount(1);
    await expectCreateOffered(page, list, "Ingress test certificate", "Add evidence", true);
  });
});
