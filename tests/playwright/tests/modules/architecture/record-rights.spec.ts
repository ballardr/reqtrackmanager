import { expect, test, type Page } from "@playwright/test";

import { expectCanPromote, installCleanupHook } from "../../e2e-workflows/helpers";
import {
  addProjectMember, changePerson, expectCreateOffered, expectReadOnlyRecord, openWithRights, sendToProject, type ReaderPage, type Setup,
} from "../recordRights";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

// Wide enough for the lifecycle track to draw each step.
test.use({ viewport: { width: 1600, height: 1000 } });

const API = "/modules/architecture";
const EDITOR_CONTROLS = ["Undo", "Redo", "Save diagram", "Add to diagram", "Arrange automatically"];

/** Creates an element of the project's first type and returns its id. */
async function createElement(page: Page, setup: Setup, name: string): Promise<string> {
  const [type] = await sendToProject<{ id: string }[]>(page, setup, "GET", `${API}/element-types`);
  return (await sendToProject(page, setup, "POST", `${API}/elements`, { name, element_type_id: type.id })).id;
}

/** One record type: its address below the module, its list tab and "New ..." control, and what its page shows a reader. */
interface Case extends Omit<ReaderPage, "path"> {
  path: string;
  tab: string;
  create: string;
  make: (page: Page, setup: Setup) => Promise<string>;
}

const CASES: Case[] = [
  {
    path: "elements", tab: "elements", create: "New element", noun: "Element", heading: /Gateway/, padlockTo: "Under review",
    absent: ["Add child", "New connection", "New state machine diagram"], make: (page, setup) => createElement(page, setup, "Gateway"),
  },
  {
    path: "connections", tab: "connections", create: "New connection", noun: "Connection", heading: /Client traffic/, padlockTo: "Under review",
    make: async (page, setup) => {
      const [type] = await sendToProject<{ id: string }[]>(page, setup, "GET", `${API}/connection-types`);
      const [source, target] = [await createElement(page, setup, "Gateway"), await createElement(page, setup, "Order service")];
      return (await sendToProject(page, setup, "POST", `${API}/connections`, {
        name: "Client traffic", connection_type_id: type.id, source_element_id: source, target_element_id: target,
      })).id;
    },
  },
  {
    path: "diagrams", tab: "diagrams", create: "New diagram", noun: "Diagram", heading: /System context/, padlockTo: "Under review",
    absent: EDITOR_CONTROLS, make: async (page, setup) => (await sendToProject(page, setup, "POST", `${API}/diagrams`, { name: "System context" })).id,
  },
  {
    path: "state-machine-diagrams", tab: "diagrams", create: "New diagram", noun: "State machine diagram", heading: /Gateway behaviour/,
    padlockTo: "Under review", absent: EDITOR_CONTROLS,
    make: async (page, setup) => {
      const element = await createElement(page, setup, "Gateway");
      return (await sendToProject(page, setup, "POST", `${API}/state-machine-diagrams`, { name: "Gateway behaviour", element_id: element })).id;
    },
  },
];

test.describe("System Architecture: a page offers only what the person may do", () => {
  for (const { path, tab, create, make, ...view } of CASES) {
    test(`a reader sees no control on a ${view.noun}`, async ({ page }) => {
      const setup = await setUpOrg(page, "ArchReader", false, "System Architecture");
      const id = await make(page, setup);
      const base = `/projects/${setup.project.id}/modules/architecture`;
      await changePerson(page, await addProjectMember(page, setup, "reader", "Riley Reader"));
      await expectReadOnlyRecord(page, { ...view, path: `${base}/${path}/${id}` });
      await expectCreateOffered(page, `${base}?tab=${tab}`, view.heading, create, false);
    });
  }

  test("an architect is offered the edit, the next step and the editor's controls", async ({ page }) => {
    const setup = await setUpOrg(page, "Architect", false, "System Architecture");
    const element = await createElement(page, setup, "Gateway");
    const diagram = await sendToProject(page, setup, "POST", `${API}/diagrams`, { name: "System context" });
    const base = `/projects/${setup.project.id}/modules/architecture`;
    await changePerson(page, await addProjectMember(page, setup, "architect", "Alex Architect", { module: "architecture", role: "architect" }));
    await openWithRights(page, `${base}/elements/${element}`);
    await expectCanPromote(page, "Under review");
    await expect(page.getByRole("button", { name: "Edit", exact: true })).toBeVisible();
    await openWithRights(page, `${base}/diagrams/${diagram.id}`);
    await expect(page.getByRole("button", { name: "Add to diagram" })).toBeVisible();
    await expectCreateOffered(page, `${base}?tab=elements`, "Gateway", "New element", true);
  });
});
