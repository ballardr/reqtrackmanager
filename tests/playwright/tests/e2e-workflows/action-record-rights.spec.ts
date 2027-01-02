import { expect, test } from "@playwright/test";

import {
  addProjectMember, changePerson, expectCreateOffered, expectReadOnlyRecord, openWithRights, recordFileControls, sendToProject,
} from "../modules/recordRights";
import { setUpOrg } from "../modules/stakeholders/helpers";
import { installCleanupHook } from "./helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

test.describe("Actions: a page offers only what the person may do", () => {
  test("a member without an editing role reads an action and changes nothing; the manager edits it", async ({ page }) => {
    const setup = await setUpOrg(page, "ActionRights");
    const [type] = await sendToProject<{ id: string }[]>(page, setup, "GET", "/action-types");
    const action = await sendToProject(page, setup, "POST", "/actions", { title: "Review the reset flow", action_type_id: type.id });
    const reader = await addProjectMember(page, setup, "reader", "Riley Reader");
    const list = `/projects/${setup.project.id}/actions`;

    await openWithRights(page, `${list}/${action.id}`);
    await expect(recordFileControls(page)).toHaveCount(1);

    await changePerson(page, reader);
    await expectReadOnlyRecord(page, { path: `${list}/${action.id}`, heading: /Review the reset flow/, noun: "Action", absent: ["Save"] });
    await expectCreateOffered(page, list, "Review the reset flow", "New action", false);
  });
});
