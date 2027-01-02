import { expect, test, type Page } from "@playwright/test";

import { installCleanupHook } from "../../e2e-workflows/helpers";
import { setUpOrg } from "../stakeholders/helpers";
import { send, type Setup } from "./comparisonHelpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

const matrix = (page: Page) => page.getByRole("table", { name: "Evaluation matrix" });
const tab = (page: Page, name: string) => page.getByRole("tab", { name, exact: true }).click();
const result = (page: Page) => page.getByRole("table", { name: "Options by rank" });
const newCriterion = (page: Page) => page.getByRole("dialog", { name: "New evaluation criterion" });

/** Creates a comparison in progress, on the scale 1 to 5, with these options, and opens it. Returns its id. */
async function openComparison(page: Page, setup: Setup, title: string, options: string[]): Promise<string> {
  const [type] = await send<{ id: string }[]>(page, setup, "GET", "/comparison-types");
  const made = await send(page, setup, "POST", "/comparisons", { title, comparison_type_id: type.id, apply_template: false });
  await send(page, setup, "POST", `/comparisons/${made.id}/start`, { row_version: made.row_version });
  for (const label of options) await send(page, setup, "POST", `/comparisons/${made.id}/options`, { label });
  await page.goto(`/projects/${setup.project.id}/modules/decisions/comparisons/${made.id}`);
  return made.id;
}

/** Opens the form of a new criterion and gives it a name and a type. */
async function startCriterion(page: Page, name: string, type: string): Promise<void> {
  await page.getByRole("button", { name: "Add criterion…" }).click();
  await newCriterion(page).getByRole("textbox", { name: "Name" }).fill(name);
  await newCriterion(page).getByRole("combobox", { name: "Type" }).selectOption(type);
}

/** Saves the form of a new criterion and waits until it closes. */
async function saveCriterion(page: Page): Promise<void> {
  await newCriterion(page).getByRole("button", { name: "Save", exact: true }).click();
  await expect(newCriterion(page)).toHaveCount(0);
}

/**
 * Jobs to be done: a person scores one criterion on a scale of its own, decides what becomes of scores when a scale changes, lets a
 * price or a pass count as a score, and sees when an option that is ruled out still sets the scores of the others.
 *
 * Each test builds its own disposable organisation (see `../stakeholders/helpers.ts`), so none depends on seeded state.
 */
test.describe("Decisions: the scales of an options comparison", () => {
  test("a criterion has its own scale, and a change of scale asks what becomes of its scores", async ({ page }) => {
    const setup = await setUpOrg(page, "CmpScale", false, "Decision Management");
    const comparisonId = await openComparison(page, setup, "Which pump?", ["Pump A", "Pump B"]);
    const values = async () => (await send<{ values: (number | null)[][] }>(page, setup, "GET", `/comparisons/${comparisonId}/scores`)).values.map((row) => row[0]);
    const edit = page.getByRole("dialog", { name: "Edit Noise" });
    const question = page.getByRole("dialog", { name: "Keep or convert the scores?" });

    /** Gives the criterion these ends and presses Save. */
    const rescale = async (min: string, max: string) => {
      await matrix(page).getByRole("button", { name: "Noise", exact: true }).click();
      await edit.getByRole("spinbutton", { name: "Lowest score of the criterion" }).fill(min);
      await edit.getByRole("spinbutton", { name: "Highest score of the criterion" }).fill(max);
      await edit.getByRole("button", { name: "Save", exact: true }).click();
    };

    await test.step("the criterion takes scores that the comparison's scale does not reach", async () => {
      await startCriterion(page, "Noise", "scale");
      await newCriterion(page).getByRole("checkbox", { name: "Has a scale of its own" }).check();
      await newCriterion(page).getByRole("spinbutton", { name: "Highest score of the criterion" }).fill("10");
      await saveCriterion(page);
      await expect(matrix(page).getByText(/1 to 10/)).toBeVisible();
      await page.getByRole("spinbutton", { name: "Score of Pump A under Noise" }).fill("10");
      await page.getByRole("spinbutton", { name: "Score of Pump B under Noise" }).fill("5.5");
      await page.getByRole("button", { name: "Save 2 changes" }).click();
      await expect(page.getByText("2 values saved.")).toBeVisible();
    });

    await test.step("the total is on the comparison's scale, with the highest possible score and a percentage", async () => {
      await tab(page, "Result");
      await expect(result(page).getByRole("row", { name: /Pump A/ })).toContainText("5 / 5 (100%)");
      await expect(result(page).getByRole("row", { name: /Pump B/ })).toContainText("3 / 5 (60%)");
      await tab(page, "Matrix");
    });

    await test.step("the scores are converted only after the person chooses it", async () => {
      await rescale("0", "100");
      await expect(question.getByRole("button", { name: "Save", exact: true })).toBeDisabled();
      await question.getByRole("radio", { name: /^Convert the scores/ }).check();
      await question.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByRole("dialog")).toHaveCount(0);
      expect(await values()).toEqual([100, 50]);
    });

    await test.step("keeping them is refused while one is outside the new scale", async () => {
      await rescale("0", "60");
      await question.getByRole("radio", { name: /^Keep the scores/ }).check();
      await question.getByRole("button", { name: "Save", exact: true }).click();
      await expect(page.getByText(/Pump A/).filter({ hasText: /scale/ }).first()).toBeVisible();
      expect(await values()).toEqual([100, 50]);
    });
  });

  test("a price is scored by order, and a ruled-out option that holds the best price is hidden but named", async ({ page }) => {
    const setup = await setUpOrg(page, "CmpOrder", false, "Decision Management");
    await openComparison(page, setup, "Which tender?", ["Tender A", "Tender B", "Tender C"]);

    await test.step("a mandatory pass or fail and a weighted price are added", async () => {
      await startCriterion(page, "Insured", "pass_fail");
      await saveCriterion(page);
      await startCriterion(page, "Price", "number");
      const dialog = newCriterion(page);
      await dialog.getByRole("checkbox", { name: "Adds to the total" }).check();
      await dialog.getByRole("radio", { name: /order/i }).check();
      await dialog.getByRole("combobox", { name: "Best number" }).selectOption("lowest");
      await dialog.getByRole("spinbutton", { name: "Score of the best number" }).fill("5");
      await dialog.getByRole("spinbutton", { name: "Score of the others" }).fill("3");
      await dialog.getByRole("spinbutton", { name: "Score of the worst number" }).fill("1");
      await saveCriterion(page);
    });

    await test.step("the prices become scores", async () => {
      for (const [name, insured, price] of [["Tender A", "fail", "100"], ["Tender B", "pass", "200"], ["Tender C", "pass", "300"]]) {
        await page.getByRole("combobox", { name: `Result of ${name} under Insured` }).selectOption(insured);
        await page.getByRole("spinbutton", { name: `Number of ${name} under Price` }).fill(price);
      }
      await page.getByRole("button", { name: "Save 6 changes" }).click();
      await expect(page.getByText("6 values saved.")).toBeVisible();
      await expect(matrix(page).getByText("Scores 3")).toBeVisible();
      await expect(matrix(page).getByRole("columnheader", { name: /Tender A/ })).toContainText("Ruled out");
    });

    await test.step("the result leaves the ruled-out option out until it is asked for, and says that it sets the best price", async () => {
      await tab(page, "Result");
      await expect(result(page).getByRole("row", { name: /Tender B/ })).toContainText("3 / 5 (60%)");
      await expect(result(page).getByRole("row", { name: /Tender C/ })).toContainText("1 / 5 (20%)");
      await expect(result(page).getByRole("row", { name: /Tender A/ })).toHaveCount(0);
      await expect(page.getByText("Scored against a ruled-out option: Price")).toBeVisible();
      await page.getByRole("checkbox", { name: "Show ruled-out options (1)" }).check();
      await expect(result(page).getByRole("row", { name: /Tender A/ })).toContainText("Ruled out");
    });
  });

  test("ranges score a number, and a fail scores what the criterion says", async ({ page }) => {
    const setup = await setUpOrg(page, "CmpRange", false, "Decision Management");
    await openComparison(page, setup, "Which site?", ["Site A", "Site B"]);

    await startCriterion(page, "Distance", "number");
    const dialog = newCriterion(page);
    await dialog.getByRole("textbox", { name: "Unit" }).fill("km");
    await dialog.getByRole("checkbox", { name: "Adds to the total" }).check();
    await dialog.getByRole("radio", { name: /range/i }).check();
    await dialog.getByRole("button", { name: "Add range" }).click();
    for (const [index, limit, points] of [[1, "10", "5"], [2, "100", "2"], [3, null, "1"]] as const) {
      if (limit) await dialog.getByRole("spinbutton", { name: `Upper limit of range ${index}` }).fill(limit);
      await dialog.getByRole("spinbutton", { name: `Score of range ${index}` }).fill(points);
    }
    await saveCriterion(page);

    await startCriterion(page, "Parking", "pass_fail");
    await dialog.getByRole("checkbox", { name: "Every option has to meet it" }).uncheck();
    await dialog.getByRole("checkbox", { name: "Adds to the total" }).check();
    await dialog.getByRole("spinbutton", { name: "Score of a fail" }).fill("3");
    await saveCriterion(page);

    for (const [name, distance, parking] of [["Site A", "10", "fail"], ["Site B", "10.5", "pass"]]) {
      await page.getByRole("spinbutton", { name: `Number of ${name} under Distance` }).fill(distance);
      await page.getByRole("combobox", { name: `Result of ${name} under Parking` }).selectOption(parking);
    }
    await page.getByRole("button", { name: "Save 4 changes" }).click();
    await expect(page.getByText("4 values saved.")).toBeVisible();
    await tab(page, "Result");
    // Equal weights: (5 + 3) / 2 and (2 + 5) / 2.
    await expect(result(page).getByRole("row", { name: /Site A/ })).toContainText("4 / 5 (80%)");
    await expect(result(page).getByRole("row", { name: /Site B/ })).toContainText("3.5 / 5 (70%)");
  });
});
