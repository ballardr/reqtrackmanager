import { expect, test, type Page } from "@playwright/test";

import { chooseRecordAction, installCleanupHook, loginAs, logout, promoteTo } from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";
import { addMember, send, type Setup } from "./comparisonHelpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/** Switches a module, or `<module>/subcomponents/<part>`, on for the organisation and its projects. */
async function enable(page: Page, { org, adminHeaders }: Setup, key: string): Promise<void> {
  const response = await page.request.put(`${API_BASE_URL}/api/v1/orgs/${org.id}/modules/${key}`, {
    headers: adminHeaders, data: { enabled: true, default_project_enabled: true },
  });
  expect(response.ok(), await response.text()).toBeTruthy();
}

/** Creates a record of another module and returns it. */
async function create<T = { id: string }>(page: Page, { project, adminHeaders }: Setup, path: string, data: unknown): Promise<T> {
  const response = await page.request.post(`${API_BASE_URL}/api/v1/projects/${project.id}/modules/${path}`, { headers: adminHeaders, data });
  expect(response.ok(), await response.text()).toBeTruthy();
  return (await response.json()) as T;
}

/** The first row of a list of another module. */
async function first(page: Page, { project, adminHeaders }: Setup, path: string): Promise<{ id: string }> {
  const response = await page.request.get(`${API_BASE_URL}/api/v1/projects/${project.id}/modules/${path}`, { headers: adminHeaders });
  return (await response.json())[0];
}

/** Creates a comparison in progress without its type's template and opens it. Returns its id. */
async function openComparison(page: Page, setup: Setup, title: string, scoring: Record<string, unknown> = {}): Promise<string> {
  const [type] = await send<{ id: string }[]>(page, setup, "GET", "/comparison-types");
  const made = await send(page, setup, "POST", "/comparisons", { title, comparison_type_id: type.id, apply_template: false });
  const started = await send(page, setup, "POST", `/comparisons/${made.id}/start`, { row_version: made.row_version });
  if (Object.keys(scoring).length > 0) {
    await send(page, setup, "PUT", `/comparisons/${made.id}/scoring`, {
      row_version: started.row_version, scale_min: 1, scale_max: 5, weighting_method: "direct", ...scoring,
    });
  }
  await page.goto(`/projects/${setup.project.id}/modules/decisions/comparisons/${made.id}`);
  return made.id;
}

/** Adds criteria through the API and returns their ids in order. */
async function addCriteria(page: Page, setup: Setup, comparisonId: string, labels: string[]): Promise<string[]> {
  const ids: string[] = [];
  for (const label of labels) {
    ids.push((await send<{ criterion_id: string }>(page, setup, "POST", `/comparisons/${comparisonId}/criteria`, { label })).criterion_id);
  }
  return ids;
}

const matrix = (page: Page) => page.getByRole("table", { name: "Evaluation matrix" });
const tab = (page: Page, name: string) => page.getByRole("tab", { name, exact: true }).click();

/** Types one score for each `[option, criterion, value]` and saves them together. */
async function score(page: Page, cells: [string, string, number][]): Promise<void> {
  for (const [option, criterion, value] of cells) await page.getByRole("spinbutton", { name: `Score of ${option} under ${criterion}` }).fill(String(value));
  await page.getByRole("button", { name: `Save ${cells.length} changes` }).click();
  await expect(page.getByText(`${cells.length} values saved.`)).toBeVisible();
}

/** The rows of a result table, without its heading. */
const ranks = (page: Page, name: string) => page.getByRole("table", { name }).getByRole("row");

/**
 * Jobs to be done: a person compares products, tenders and recorded elements in one matrix, tries other weights without storing
 * them, prioritises records chosen in the comparison, weights criteria in pairs, and lets several people score separately before
 * their scores are agreed.
 *
 * Each test builds its own disposable organisation (see `../stakeholders/helpers.ts`), so none depends on seeded state.
 */
test.describe("Decisions: the matrix of an options comparison", () => {
  test("a product, a tender and an element are compared, one is ruled out, and a lower ranked one becomes a Decision", async ({ page }) => {
    // One comparison passes from its first option to its Decision, so the budget grows with the number of steps.
    test.setTimeout(90_000);
    const setup = await setUpOrg(page, "CmpMatrix", false, "Decision Management");
    await enable(page, setup, "architecture");
    const elementType = await first(page, setup, "architecture/element-types");
    await create(page, setup, "architecture/elements", { name: "Own message bus", description: "", element_type_id: elementType.id, ports: [] });
    await openComparison(page, setup, `Which broker? ${setup.suffix}`);

    await test.step("options are added by name and from a record", async () => {
      for (const name of ["Product Q", "Tender of Example Ltd"]) {
        await page.getByRole("textbox", { name: "Name of the new option" }).fill(name);
        await page.keyboard.press("Enter");
        await expect(matrix(page).getByRole("button", { name, exact: true })).toBeVisible();
      }
      await page.getByRole("button", { name: "Add from records…" }).click();
      const picker = page.getByRole("dialog", { name: "Add options from records" });
      await picker.getByRole("combobox", { name: "Record type" }).selectOption("architecture_element");
      await picker.getByRole("row", { name: /Own message bus/ }).getByRole("checkbox").check();
      await picker.getByRole("button", { name: "Add 1 option" }).click();
      await expect(page.getByText("1 option added.")).toBeVisible();
    });

    await test.step("an option takes the details of a tender", async () => {
      await matrix(page).getByRole("button", { name: "Tender of Example Ltd", exact: true }).click();
      const dialog = page.getByRole("dialog", { name: "Tender of Example Ltd" });
      await dialog.getByRole("textbox", { name: "Supplier" }).fill("Example Ltd");
      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByText("Option updated.")).toBeVisible();
    });

    await test.step("criteria are added, one of them mandatory", async () => {
      for (const [name, type] of [["Keeps data on site", "pass_fail"], ["Fit", "scale"], ["Cost", "scale"]]) {
        await page.getByRole("button", { name: "Add criterion…" }).click();
        const dialog = page.getByRole("dialog", { name: "New evaluation criterion" });
        await dialog.getByRole("textbox", { name: "Name" }).fill(name);
        await dialog.getByRole("combobox", { name: "Type" }).selectOption(type);
        await dialog.getByRole("button", { name: "Save", exact: true }).click();
        await expect(dialog).toHaveCount(0);
      }
    });

    const element = await matrix(page).getByRole("columnheader").nth(3).getByRole("button").first().innerText();
    await test.step("scores are typed in the cells and stored together", async () => {
      for (const [option, result] of [["Product Q", "pass"], ["Tender of Example Ltd", "pass"], [element, "fail"]]) {
        await page.getByRole("combobox", { name: `Result of ${option} under Keeps data on site` }).selectOption(result);
      }
      const values: [string, string, number][] = [
        ["Product Q", "Fit", 5], ["Product Q", "Cost", 2], ["Tender of Example Ltd", "Fit", 3], ["Tender of Example Ltd", "Cost", 5],
        [element, "Fit", 5], [element, "Cost", 5],
      ];
      for (const [option, criterion, value] of values) {
        await page.getByRole("spinbutton", { name: `Score of ${option} under ${criterion}` }).fill(String(value));
      }
      await expect(page.getByText("Trial result (not saved)")).toBeVisible();
      await page.getByRole("button", { name: "Save 9 changes" }).click();
      await expect(page.getByText("9 values saved.")).toBeVisible();
      await expect(matrix(page).getByRole("columnheader").nth(3)).toContainText("Ruled out");
    });

    await test.step("a cell takes its rationale in a dialog", async () => {
      await page.getByRole("button", { name: "Details of Product Q under Fit" }).click();
      const dialog = page.getByRole("dialog", { name: "Product Q: Fit" });
      await dialog.getByRole("textbox", { name: "Rationale" }).fill("It covers every need.");
      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByText("Value saved.")).toBeVisible();
    });

    await test.step("the criteria are weighted by their order, and a trial change is discarded", async () => {
      await tab(page, "Weights");
      await page.getByRole("button", { name: "Scoring settings", exact: true }).click();
      const settings = page.getByRole("dialog", { name: "Scoring settings" });
      await settings.getByRole("combobox", { name: "Weighting" }).selectOption("ranked");
      await settings.getByRole("button", { name: "Save", exact: true }).click();
      await expect(settings).toHaveCount(0);
      const weights = page.getByRole("table", { name: "Weights" });
      const tie = weights.getByRole("checkbox", { name: "Cost is as important as Fit" });
      // The two had equal weights, so the order starts with a tie.
      await expect(tie).toBeChecked();
      await tie.uncheck();
      await page.getByRole("button", { name: "Save 1 change" }).click();
      await expect(page.getByText("1 weight saved.")).toBeVisible();
      const stored = ranks(page, "Result with these weights");
      await expect(stored.nth(1)).toContainText("Product Q");

      await tie.check();
      await expect(page.getByRole("heading", { name: "Trial result (not saved)" })).toBeVisible();
      await expect(stored.nth(1)).toContainText("Tender of Example Ltd");
      await expect(stored.nth(1)).toContainText("was 2");
      await page.getByRole("button", { name: "Discard changes" }).click();
      await expect(stored.nth(1)).toContainText("Product Q");
      await page.reload();
      await expect(ranks(page, "Result with these weights").nth(1)).toContainText("Product Q");
    });

    await test.step("the result explains the option that is ruled out", async () => {
      await tab(page, "Result");
      await page.getByRole("checkbox", { name: "Show ruled-out options (1)" }).check();
      await expect(ranks(page, "Options by rank").nth(3)).toContainText("Ruled out");
      await expect(ranks(page, "Options by rank").nth(3)).toContainText("Keeps data on site");
    });

    await test.step("the tender, ranked second, is recommended with a reason and becomes a Decision", async () => {
      await promoteTo(page, "Concluded");
      const dialog = page.getByRole("dialog", { name: /^Conclude / });
      await dialog.getByRole("button", { name: /^Recommended options/ }).click();
      await page.getByRole("checkbox", { name: "Recommend Tender of Example Ltd" }).check();
      await page.keyboard.press("Escape");
      await dialog.getByRole("textbox", { name: "Reason for the recommendation" }).fill("The budget of this year is fixed.");
      await dialog.getByRole("button", { name: "Conclude", exact: true }).click();
      await expect(page.getByText("Comparison concluded as version 1.")).toBeVisible();
      await chooseRecordAction(page, "Comparison", "Create Decision…");
      const decision = page.getByRole("dialog", { name: "Create a Decision from this comparison" });
      await decision.getByRole("button", { name: "Create Decision" }).click();
      await expect(decision).toHaveCount(0);
      await expect(page.getByRole("link", { name: /DEC-001/ }).first()).toBeVisible();
    });
  });

  test("a comparison uses every type of criterion, and a score below the minimum rules an option out", async ({ page }) => {
    const setup = await setUpOrg(page, "CmpTypes", false, "Decision Management");
    const comparisonId = await openComparison(page, setup, "Which hall?");
    for (const label of ["Hall North", "Hall South"]) await send(page, setup, "POST", `/comparisons/${comparisonId}/options`, { label });
    await page.reload();

    await test.step("a criterion of each type is added with its settings", async () => {
      for (const [name, type] of [["Access", "scale"], ["Insured", "pass_fail"], ["Restrictions", "text"], ["Rent", "number"]]) {
        await page.getByRole("button", { name: "Add criterion…" }).click();
        const dialog = page.getByRole("dialog", { name: "New evaluation criterion" });
        await dialog.getByRole("textbox", { name: "Name" }).fill(name);
        await dialog.getByRole("combobox", { name: "Type" }).selectOption(type);
        if (type === "scale") {
          await dialog.getByRole("checkbox", { name: "Every option has to meet it" }).check();
          await expect(dialog.getByRole("button", { name: "Save", exact: true })).toBeDisabled();
          await dialog.getByRole("spinbutton", { name: /^Minimum score/ }).fill("3");
        }
        if (type === "number") await dialog.getByRole("textbox", { name: "Unit" }).fill("EUR per day");
        await dialog.getByRole("button", { name: "Save", exact: true }).click();
        await expect(dialog).toHaveCount(0);
      }
      await expect(matrix(page).getByText("At least 3 · 100% of the weight")).toBeVisible();
      await expect(matrix(page).getByText("EUR per day")).toBeVisible();
    });

    await test.step("each value is given in its own way", async () => {
      for (const [option, access] of [["Hall North", "4"], ["Hall South", "2"]]) {
        await page.getByRole("spinbutton", { name: `Score of ${option} under Access` }).fill(access);
        await page.getByRole("combobox", { name: `Result of ${option} under Insured` }).selectOption("pass");
      }
      await page.getByRole("spinbutton", { name: "Number of Hall North under Rent" }).fill("1250.5");
      await page.getByRole("button", { name: "Save 5 changes" }).click();
      await expect(page.getByText("5 values saved.")).toBeVisible();
      await page.getByRole("button", { name: "Details of Hall North under Restrictions" }).click();
      const dialog = page.getByRole("dialog", { name: "Hall North: Restrictions" });
      await dialog.getByRole("textbox", { name: "Text" }).fill("No music after **22:00**.");
      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      await expect(dialog).toHaveCount(0);
      await expect(matrix(page).getByText("No music after 22:00.")).toBeVisible();
    });

    await test.step("the minimum rules an option out, and the facts change no total", async () => {
      await expect(matrix(page).getByRole("columnheader", { name: /Hall South/ })).toContainText("Ruled out");
      await tab(page, "Result");
      await page.getByRole("checkbox", { name: "Show ruled-out options (1)" }).check();
      await expect(ranks(page, "Options by rank").nth(1)).toContainText("Hall North");
      await expect(ranks(page, "Options by rank").nth(2)).toContainText('Does not meet "Access"');
    });

    await test.step("a new type asks before the values it cannot hold are deleted", async () => {
      await tab(page, "Matrix");
      await matrix(page).getByRole("button", { name: "Rent", exact: true }).click();
      const dialog = page.getByRole("dialog", { name: "Edit Rent" });
      await dialog.getByRole("combobox", { name: "Type" }).selectOption("text");
      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      await page.getByRole("button", { name: "Delete values and save" }).click();
      await expect(page.getByRole("dialog")).toHaveCount(0);
      await expect(page.getByRole("spinbutton", { name: /under Rent/ })).toHaveCount(0);
    });
  });

  test("records of several types become options from inside the comparison", async ({ page }) => {
    const setup = await setUpOrg(page, "CmpPick", false, "Decision Management");
    for (const key of ["context_strategy", "product_feedback", "stakeholders", "stakeholders/subcomponents/research_extras"]) await enable(page, setup, key);
    const type = await first(page, setup, "context_strategy/pain-point-types");
    await create(page, setup, "context_strategy/pain-points", { title: "Reports arrive late", description: "d", pain_point_type_id: type.id });
    await create(page, setup, "product_feedback/requests", { title: "Export the list", description: "d", references: [] });
    const engagement = await create(page, setup, "stakeholders/engagements", { title: "Interview", channel: "meeting", engagement_date: "2026-01-15" });
    await create(page, setup, `stakeholders/engagements/${engagement.id}/findings`, { title: "Crews print the list" });
    await openComparison(page, setup, "What next?");

    await page.getByRole("button", { name: "Add from records…" }).click();
    const picker = page.getByRole("dialog", { name: "Add options from records" });
    for (const [recordType, title] of [["pain_point", /Reports arrive late/], ["enhancement_request", /Export the list/], ["research_finding", /Crews print the list/]] as const) {
      await picker.getByRole("combobox", { name: "Record type" }).selectOption(recordType);
      await picker.getByRole("row", { name: title }).getByRole("checkbox").check();
    }
    await picker.getByRole("button", { name: "Add 3 options" }).click();
    await expect(page.getByText("3 options added.")).toBeVisible();
    // Each is named by its record's code with the project code, as its link is.
    const { code } = await (await page.request.get(`${API_BASE_URL}/api/v1/projects/${setup.project.id}`, { headers: setup.adminHeaders })).json();
    for (const title of ["Reports arrive late", "Export the list", "Crews print the list"]) {
      await expect(matrix(page).getByRole("button", { name: new RegExp(`^${code}-[A-Z]+-\\d+ ${title}$`) }).first()).toBeVisible();
    }

    // A record that is an option already is offered as present and cannot be chosen again.
    await page.getByRole("button", { name: "Add from records…" }).click();
    await picker.getByRole("combobox", { name: "Record type" }).selectOption("research_finding");
    await expect(picker.getByRole("row", { name: /Crews print the list/ }).getByRole("checkbox")).toBeDisabled();
  });

  test("criteria are weighted in pairs and an answer that contradicts the others is named", async ({ page }) => {
    const setup = await setUpOrg(page, "CmpPairs", false, "Decision Management");
    const comparisonId = await openComparison(page, setup, "Which site?", { weighting_method: "pairwise" });
    await addCriteria(page, setup, comparisonId, ["Access", "Cost", "Noise"]);
    await page.goto(`${page.url().split("?")[0]}?view=weights`);
    await page.getByRole("button", { name: "Compare in pairs…" }).click();
    const dialog = page.getByRole("dialog", { name: "Compare the criteria in pairs" });

    // A circle: Access over Cost, Cost over Noise, Noise over Access.
    const winner: Record<string, string> = { "Access|Cost": "Access", "Cost|Noise": "Cost", "Access|Noise": "Noise" };
    for (let answered = 1; answered <= 3; answered += 1) {
      const question = dialog.getByRole("radiogroup", { name: "Which criterion matters more?" });
      await expect(question).toBeVisible();
      const asked: string[] = [];
      for (const name of ["Access", "Cost", "Noise"]) if (await question.getByRole("radio", { name, exact: true }).count() > 0) asked.push(name);
      await question.getByRole("radio", { name: winner[asked.join("|")], exact: true }).check();
      await dialog.getByLabel("How much more").selectOption("5");
      await dialog.getByRole("button", { name: "Record answer" }).click();
      await expect(dialog.getByText(new RegExp(`${answered} of 3 pairs`))).toBeVisible();
    }
    await expect(dialog.getByRole("status").filter({ hasText: /Noise/ }).first()).toBeVisible();
    await dialog.getByRole("textbox", { name: "Reason for the changed answers" }).fill("Each was answered by another team.");
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Comparisons saved.")).toBeVisible();
    const kept = await send<{ judgements: unknown[]; conflicts: unknown[] }>(page, setup, "GET", `/comparisons/${comparisonId}/weight-judgements`);
    expect(kept.judgements).toHaveLength(3);
    expect(kept.conflicts.length).toBeGreaterThan(0);
  });

  test("Pain Points added at once are prioritised and the first three are recommended", async ({ page }) => {
    const setup = await setUpOrg(page, "CmpPrio", false, "Decision Management");
    await enable(page, setup, "context_strategy");
    const type = await first(page, setup, "context_strategy/pain-point-types");
    const titles = ["Slow start", "Lost reports", "Unclear errors", "Small text"];
    for (const title of titles) await create(page, setup, "context_strategy/pain-points", { title, description: "d", pain_point_type_id: type.id });
    const comparisonId = await openComparison(page, setup, "Which first?");
    await addCriteria(page, setup, comparisonId, ["Effect"]);
    await page.reload();

    await page.getByRole("button", { name: "Add from records…" }).click();
    const picker = page.getByRole("dialog", { name: "Add options from records" });
    await picker.getByRole("combobox", { name: "Record type" }).selectOption("pain_point");
    for (const title of titles) await picker.getByRole("row", { name: new RegExp(title) }).getByRole("checkbox").check();
    await picker.getByRole("button", { name: "Add 4 options" }).click();
    await expect(page.getByText("4 options added.")).toBeVisible();

    const fields = matrix(page).getByRole("spinbutton");
    await expect(fields).toHaveCount(4);
    for (const [index, value] of ["2", "5", "4", "3"].entries()) await fields.nth(index).fill(value);
    await page.getByRole("button", { name: "Save 4 changes" }).click();
    await expect(page.getByText("4 values saved.")).toBeVisible();

    await tab(page, "Result");
    await page.getByRole("button", { name: "Recommend options…" }).click();
    const dialog = page.getByRole("dialog", { name: "Recommend options" });
    await dialog.getByRole("button", { name: /^Recommended options/ }).click();
    const names = await ranks(page, "Options by rank").nth(4).innerText();
    for (const title of titles.filter((t) => !names.includes(t))) await page.getByRole("checkbox", { name: new RegExp(`Recommend .*${title}`) }).check();
    await page.keyboard.press("Escape");
    // The first three are the highest ranked three, so no reason is asked for.
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await expect(dialog).toHaveCount(0);
    await expect(page.getByRole("table", { name: "Options by rank" }).getByText("Recommended", { exact: true })).toHaveCount(3);
  });

  test("two evaluators score without seeing each other's scores, and a moderator agrees the result", async ({ page }) => {
    // Four sign-ins in one test, so the budget grows with the number of people.
    test.setTimeout(120_000);
    const setup = await setUpOrg(page, "CmpEval", false, "Decision Management");
    const one = await addMember(page, setup, "one", "Robin One");
    const two = await addMember(page, setup, "two", "Jamie Two");
    const comparisonId = await openComparison(page, setup, "Which tender?", { scoring_mode: "independent", spread_threshold: 2 });
    const [criterionId] = await addCriteria(page, setup, comparisonId, ["Quality"]);
    for (const label of ["Tender A", "Tender B"]) await send(page, setup, "POST", `/comparisons/${comparisonId}/options`, { label });
    const address = page.url().split("?")[0];

    await test.step("the evaluators are added", async () => {
      await page.goto(`${address}?view=evaluators`);
      for (const name of ["Robin One", "Jamie Two"]) {
        await page.getByRole("button", { name: "Add evaluator…" }).click();
        const dialog = page.getByRole("dialog", { name: "Add evaluator" });
        await dialog.getByRole("combobox", { name: "Evaluator", exact: true }).fill(name);
        await dialog.getByRole("option", { name: new RegExp(name) }).click();
        await dialog.getByRole("button", { name: "Add", exact: true }).click();
        await expect(dialog).toHaveCount(0);
        await expect(page.getByRole("table", { name: "Evaluators" }).getByRole("row", { name: new RegExp(name) })).toBeVisible();
      }
    });

    for (const [email, name, other, values] of [[one, "Robin One", "Jamie Two", [5, 2]], [two, "Jamie Two", "Robin One", [2, 3]]] as const) {
      await test.step(`${name} scores and submits`, async () => {
        await logout(page);
        await loginAs(page, email);
        await page.goto(`${address}?view=evaluators`);
        const own = page.getByRole("table", { name: `Scores of ${name}` });
        await expect(own).toBeVisible();
        for (const field of await own.getByRole("spinbutton").all()) await expect(field).toHaveValue("");
        await expect(page.getByRole("table", { name: `Scores of ${other}` })).toHaveCount(0);
        await score(page, [["Tender A", "Quality", values[0]], ["Tender B", "Quality", values[1]]]);
        await page.getByRole("button", { name: "Submit scores" }).click();
        await expect(page.getByText("Scores submitted.")).toBeVisible();
        // Nothing about the scores of the other evaluator is shown anywhere while they are sealed.
        await tab(page, "Moderation");
        await expect(page.getByRole("table", { name: "Scores to agree" })).toHaveCount(0);
        await tab(page, "Matrix");
        await expect(page.getByText(/The evaluators' scores are sealed/)).toBeVisible();
      });
    }

    await test.step("the moderator opens the scores and agrees them", async () => {
      await logout(page);
      await loginAs(page, `e2e-cmpeval-admin-${setup.suffix}@example.com`);
      await page.goto(`${address}?view=evaluators`);
      await page.getByRole("button", { name: "Open scores…" }).click();
      await page.getByRole("dialog", { name: /^Open the evaluators' scores/ }).getByRole("button", { name: "Open scores" }).click();
      await expect(page.getByText(/in moderation|opened/i).first()).toBeVisible();
      await tab(page, "Moderation");
      const cells = page.getByRole("table", { name: "Scores to agree" });
      await expect(cells.getByRole("row", { name: /Tender A/ })).toContainText("To discuss");
      for (const [option, value, rationale] of [["Tender A", "4", "The references were checked together."], ["Tender B", "3", ""]]) {
        await cells.getByRole("row", { name: new RegExp(option) }).getByRole("button").first().click();
        const dialog = page.getByRole("dialog", { name: `${option}: Quality` });
        await dialog.getByRole("spinbutton").fill(value);
        if (rationale) await dialog.getByRole("textbox", { name: "Rationale" }).fill(rationale);
        await dialog.getByRole("button", { name: "Agree", exact: true }).click();
        await expect(dialog).toHaveCount(0);
      }
      await tab(page, "Result");
      await expect(ranks(page, "Options by rank").nth(1)).toContainText("Tender A");
      await expect(ranks(page, "Options by rank").nth(2)).toContainText("Tender B");
    });
    const grid = await send<{ values: (number | null)[][]; criteria: { id: string }[] }>(page, setup, "GET", `/comparisons/${comparisonId}/scores`);
    expect(grid.criteria.map((c) => c.id)).toEqual([criterionId]);
    expect(grid.values).toEqual([[4], [3]]);
  });
});
