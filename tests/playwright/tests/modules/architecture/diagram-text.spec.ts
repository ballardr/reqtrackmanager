import { expect, test, type Page } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const API = "http://localhost:8000";

/**
 * Job to be done: an architect or an agent changes a diagram in bulk by typing. The Text tab shows the diagram as one line per
 * record; Preview lists the problems by line or every change, Apply stores them in one transaction, and deletions are named
 * and confirmed first. Unsaved drawing changes are settled before the tab opens.
 *
 * Disposable org, admin and project via `setUpOrg` with System Architecture on; all data is created through the API.
 */

/** A project with two placed elements and a block diagram; returns what the tests read back. */
async function openBlockDiagram(page: Page, label: string) {
  const { suffix, project, adminHeaders } = await setUpOrg(page, label, true, "System Architecture");
  const arch = `${API}/api/v1/projects/${project.id}/modules/architecture`;
  const types = await (await page.request.get(`${arch}/element-types`, { headers: adminHeaders })).json();
  for (const name of [`Alpha ${suffix}`, `Bravo ${suffix}`]) {
    const created = await page.request.post(`${arch}/elements`, { headers: adminHeaders, data: { name, element_type_id: types[0].id, activate: true } });
    expect(created.ok(), await created.text()).toBeTruthy();
  }
  const made = await page.request.post(`${arch}/diagrams`, { headers: adminHeaders, data: { name: `Main ${suffix}`, activate: true, populate: true } });
  expect(made.ok(), await made.text()).toBeTruthy();
  const diagram = await made.json();
  await page.goto(`/projects/${project.id}/modules/architecture/diagrams/${diagram.id}`);
  await expect(page.getByLabel(`Alpha ${suffix}, node`, { exact: true })).toBeVisible();
  const elements = async (): Promise<{ name: string; unique_code: string }[]> => (
    await (await page.request.get(`${arch}/elements`, { headers: adminHeaders })).json()
  );
  return { suffix, typeName: types[0].name as string, elements };
}

const textbox = (page: Page) => page.getByRole("textbox", { name: "Diagram text" });

test.describe("Diagram text", () => {
  test("a block diagram is read as text, a line is added, previewed and applied", async ({ page }) => {
    const { suffix, typeName, elements } = await openBlockDiagram(page, "TextBlock");
    await page.getByRole("tab", { name: "Text" }).click();
    await expect(textbox(page)).toHaveValue(new RegExp(`Alpha ${suffix}`));
    await expect(page.getByRole("button", { name: "Apply" })).toBeDisabled();

    await textbox(page).fill(`${await textbox(page).inputValue()}+cache "Cache ${suffix}" [${typeName}]\n`);
    await page.getByRole("button", { name: "Preview changes" }).click();
    await expect(page.getByText(/This text will create 1 element/)).toBeVisible();
    await expect(page.getByRole("list", { name: "Changes this text makes" })).toContainText(`new Cache ${suffix}`);

    await page.getByRole("button", { name: "Apply" }).click();
    await expect(page.getByText(/Text applied: created 1 element/)).toBeVisible();
    // The text is read again with the new element's code, and the element exists.
    await expect(textbox(page)).toHaveValue(new RegExp(`ELM-\\d+ "Cache ${suffix}"`));
    expect((await elements()).map((e) => e.name)).toContain(`Cache ${suffix}`);

    await page.getByRole("tab", { name: "Drawing" }).click();
    await expect(page.getByLabel(`Cache ${suffix}, node`, { exact: true })).toBeVisible();
  });

  test("a problem is listed by line and column and nothing can be applied", async ({ page }) => {
    const { suffix } = await openBlockDiagram(page, "TextProblems");
    await page.getByRole("tab", { name: "Text" }).click();
    await expect(textbox(page)).toHaveValue(new RegExp(`Alpha ${suffix}`));
    await textbox(page).fill(`${await textbox(page).inputValue()}+x "Broken" [No such type]\n`);
    await page.getByRole("button", { name: "Preview changes" }).click();
    const problem = page.getByRole("list", { name: /problems? to fix/ }).getByRole("button");
    await expect(problem).toContainText(/Line \d+/);
    await expect(page.getByRole("button", { name: "Apply" })).toBeDisabled();
    await problem.click();
    await expect(textbox(page)).toBeFocused();
  });

  test("unsaved drawing changes are saved or discarded before the Text tab opens", async ({ page }) => {
    const { suffix } = await openBlockDiagram(page, "TextGate");
    const alpha = page.getByLabel(`Alpha ${suffix}, node`, { exact: true });
    await alpha.focus();
    await page.keyboard.press("Enter");
    await page.keyboard.press("ArrowRight");
    await expect(page.getByRole("button", { name: "Save diagram", exact: true })).toBeEnabled();

    await page.getByRole("tab", { name: "Text" }).click();
    const dialog = page.getByRole("dialog", { name: "Unsaved drawing changes" });
    await expect(dialog).toBeVisible();
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await expect(textbox(page)).toHaveCount(0);

    await page.getByRole("tab", { name: "Text" }).click();
    const saved = page.waitForResponse((r) => r.url().includes("/layout") && r.request().method() === "PUT");
    await page.getByRole("dialog", { name: "Unsaved drawing changes" }).getByRole("button", { name: "Save drawing" }).click();
    expect((await saved).ok()).toBeTruthy();
    await expect(textbox(page)).toBeVisible();
  });

  test("a state machine is built from text and a removed state is deleted after confirmation", async ({ page }) => {
    const { suffix, project, adminHeaders } = await setUpOrg(page, "TextStates", true, "System Architecture");
    const arch = `${API}/api/v1/projects/${project.id}/modules/architecture`;
    const types = await (await page.request.get(`${arch}/element-types`, { headers: adminHeaders })).json();
    const element = await (await page.request.post(`${arch}/elements`, {
      headers: adminHeaders, data: { name: `Pump ${suffix}`, element_type_id: types[0].id, activate: true },
    })).json();
    const machine = await (await page.request.post(`${arch}/state-machine-diagrams`, {
      headers: adminHeaders, data: { name: `Modes ${suffix}`, element_id: element.id },
    })).json();
    await page.goto(`/projects/${project.id}/modules/architecture/state-machine-diagrams/${machine.id}`);
    await page.getByRole("tab", { name: "Text" }).click();
    await expect(textbox(page)).toHaveValue(/@diagram state/);

    await textbox(page).fill('@diagram state\n+start [initial]\n+idle "Idle"\n+run "Running"\n+start -> +idle\n+idle -> +run : go [ready] / spin\n');
    await page.getByRole("button", { name: "Preview changes" }).click();
    await expect(page.getByText(/This text will create/)).toBeVisible();
    await page.getByRole("button", { name: "Apply" }).click();
    await expect(page.getByText(/Text applied: created/)).toBeVisible();
    await expect(textbox(page)).toHaveValue(/STE-\d+ "Running"/);

    // Removing the Running state (and its transition) deletes them, after the person confirms.
    const kept = (await textbox(page).inputValue()).split("\n").filter((line) => !line.includes("Running") && !line.includes("go [ready]")).join("\n");
    await textbox(page).fill(kept);
    await page.getByRole("button", { name: "Preview changes" }).click();
    await expect(page.getByText(/delete 1 transition, 1 state/)).toBeVisible();
    await page.getByRole("button", { name: "Apply" }).click();
    const confirm = page.getByRole("dialog", { name: "Delete records?" });
    await expect(confirm).toContainText("Running");
    await confirm.getByRole("button", { name: "Apply and delete" }).click();
    await expect(page.getByText(/Text applied: .*deleted/)).toBeVisible();
    await expect(textbox(page)).not.toHaveValue(/Running/);
  });

  test("a pasted Mermaid flowchart is converted, its unread statements are listed, and it is previewed and applied like any text", async ({ page }) => {
    const { suffix, elements } = await openBlockDiagram(page, "TextMermaid");
    await page.getByRole("tab", { name: "Text" }).click();
    await expect(textbox(page)).toHaveValue(new RegExp(`Alpha ${suffix}`));

    await page.getByRole("button", { name: "Diagram text actions" }).click();
    await page.getByRole("menuitem", { name: "Import from Mermaid…" }).click();
    const dialog = page.getByRole("dialog", { name: "Import from Mermaid" });
    await expect(dialog.getByRole("button", { name: "Convert" })).toBeDisabled();
    await dialog.getByRole("textbox", { name: "Mermaid text" }).fill(
      `flowchart LR\n  G["Gateway ${suffix}"] -->|Uplink| R(Router ${suffix})\n  style G fill:#f00\n`,
    );
    await dialog.getByRole("button", { name: "Convert" }).click();

    // Every statement that is not imported is listed, and the draft already holds the new lines.
    await expect(dialog.getByRole("list", { name: "1 statement not imported" })).toContainText("style G fill:#f00");
    await expect(dialog.getByRole("status")).toContainText("Added 2 elements and 1 connection");
    await dialog.getByRole("button", { name: "Done" }).click();
    await expect(textbox(page)).toHaveValue(/# Imported from Mermaid/);

    await page.getByRole("button", { name: "Preview changes" }).click();
    await expect(page.getByText(/This text will create 2 elements, 2 placements, 1 connection/)).toBeVisible();
    await page.getByRole("button", { name: "Apply" }).click();
    await expect(page.getByText(/Text applied: created 2 elements, 2 placements, 1 connection/)).toBeVisible();
    const names = (await elements()).map((e) => e.name);
    expect(names).toContain(`Gateway ${suffix}`);
    expect(names).toContain(`Router ${suffix}`);
  });

  test("a Mermaid state diagram becomes states and transitions, and another kind is refused with a reason", async ({ page }) => {
    const { suffix, project, adminHeaders } = await setUpOrg(page, "TextMermaidStates", true, "System Architecture");
    const arch = `${API}/api/v1/projects/${project.id}/modules/architecture`;
    const types = await (await page.request.get(`${arch}/element-types`, { headers: adminHeaders })).json();
    const element = await (await page.request.post(`${arch}/elements`, {
      headers: adminHeaders, data: { name: `Pump ${suffix}`, element_type_id: types[0].id, activate: true },
    })).json();
    const machine = await (await page.request.post(`${arch}/state-machine-diagrams`, {
      headers: adminHeaders, data: { name: `Modes ${suffix}`, element_id: element.id },
    })).json();
    await page.goto(`/projects/${project.id}/modules/architecture/state-machine-diagrams/${machine.id}`);
    await page.getByRole("tab", { name: "Text" }).click();
    await expect(textbox(page)).toHaveValue(/@diagram state/);

    await page.getByRole("button", { name: "Diagram text actions" }).click();
    await page.getByRole("menuitem", { name: "Import from Mermaid…" }).click();
    const dialog = page.getByRole("dialog", { name: "Import from Mermaid" });
    await dialog.getByRole("textbox", { name: "Mermaid text" }).fill("flowchart LR\n  A --> B\n");
    await dialog.getByRole("button", { name: "Convert" }).click();
    await expect(dialog).toContainText("A flowchart imports into a block diagram");

    await dialog.getByRole("textbox", { name: "Mermaid text" }).fill(
      "stateDiagram-v2\n  [*] --> Idle\n  Idle --> Running : go [ready] / spin\n  Running --> [*]\n",
    );
    await dialog.getByRole("button", { name: "Convert" }).click();
    await expect(dialog).toBeHidden();
    await page.getByRole("button", { name: "Preview changes" }).click();
    await expect(page.getByText(/This text will create .*4 states/)).toBeVisible();
    await page.getByRole("button", { name: "Apply" }).click();
    await expect(page.getByText(/Text applied: created/)).toBeVisible();
    await expect(textbox(page)).toHaveValue(/STE-\d+ "Running"/);
    await expect(textbox(page)).toHaveValue(/go \[ready\] \/ spin/);
  });
});
