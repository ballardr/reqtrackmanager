import { expect, test, type Page } from "@playwright/test";

import {
  chooseRecordAction, expectCanPromote, expectCurrentStep, expectMayNotPromote, expectRecordLocked, installCleanupHook, loginAs, logout,
  PASSWORD, promoteTo,
} from "../../e2e-workflows/helpers";
import { API_BASE_URL, setUpOrg } from "../stakeholders/helpers";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

type Setup = Awaited<ReturnType<typeof setUpOrg>>;

/** Sends a request below the project's Decisions module as the organisation administrator and returns its body. */
async function send<T = { id: string; row_version: number }>(
  page: Page, { project, adminHeaders }: Setup, method: "GET" | "POST" | "PUT", path: string, data?: unknown,
): Promise<T> {
  const response = await page.request.fetch(`${API_BASE_URL}/api/v1/projects/${project.id}/modules/decisions${path}`, {
    method, headers: adminHeaders, data,
  });
  expect(response.ok(), await response.text()).toBeTruthy();
  return (await response.json()) as T;
}

/** Gives the comparison two options, one weighted criterion and a score for each, so the first ranks above the second. */
async function addScoredOptions(page: Page, setup: Setup, comparisonId: string): Promise<void> {
  const base = `/comparisons/${comparisonId}`;
  const first = await send<{ option_id: string }>(page, setup, "POST", `${base}/options`, { label: "Managed service" });
  const second = await send<{ option_id: string }>(page, setup, "POST", `${base}/options`, { label: "Self-hosted" });
  const criterion = await send<{ criterion_id: string }>(page, setup, "POST", `${base}/criteria`, {
    label: "Running effort", kind: "weighted", weight: 3,
  });
  await send(page, setup, "PUT", `${base}/scores`, {
    scores: [first, second].map(({ option_id }, index) => ({ option_id, criterion_id: criterion.criterion_id, score: index === 0 ? 5 : 2 })),
  });
}

/** Adds a member of the project, with the given Decision Management role if any, and returns their email. */
async function addMember(
  page: Page, { org, project, suffix, adminHeaders }: Setup, key: string, display_name: string, role_key?: string,
): Promise<string> {
  const email = `e2e-cmp-${key}-${suffix}@example.com`;
  const post = async (path: string, data: unknown) => {
    const response = await page.request.post(`${API_BASE_URL}/api/v1${path}`, { headers: adminHeaders, data });
    expect(response.ok(), await response.text()).toBeTruthy();
    return response;
  };
  const created = await post(`/orgs/${org.id}/users`, { email, display_name, password: PASSWORD, role: "member" });
  const userId = (await created.json()).user_id;
  await post(`/projects/${project.id}/roles`, { user_id: userId, role: "member" });
  if (role_key) await post(`/projects/${project.id}/members/${userId}/module-roles`, { module_key: "decisions", role_key });
  return email;
}

/** Adds a member who holds the Comparison Approver role and returns their email. */
const addApprover = (page: Page, setup: Setup) => addMember(page, setup, "approver", "Avery Approver", "comparison_approver");

/** Asserts the rows of the comparison's actions menu, in order. */
async function expectActions(page: Page, rows: string[]): Promise<void> {
  const button = page.getByRole("button", { name: "Comparison actions" });
  await button.click();
  await expect(page.getByRole("menu", { name: "Comparison actions" }).getByRole("menuitem")).toHaveText(rows);
  await page.keyboard.press("Escape");
}

/**
 * Jobs to be done: a person records a comparison, concludes it with a recommendation, has a second person return or approve it,
 * takes the conclusion into a Decision, and can still read an earlier conclusion after the comparison is reopened.
 *
 * Each test builds its own disposable organisation (see `../stakeholders/helpers.ts`), so none depends on seeded state.
 */
test.describe("Decisions: options comparisons", () => {
  test("a comparison is created, started, concluded, returned, approved by a second person and reopened", async ({ page }) => {
    // One record passes through its whole life with three sign-ins, so the budget grows with the number of steps.
    test.setTimeout(60_000);
    const setup = await setUpOrg(page, "CmpLife", false, "Decision Management");
    const { project } = setup;
    const approverEmail = await addApprover(page, setup);
    const title = `Which database? ${setup.suffix}`;

    await test.step("create from the list beside Decisions", async () => {
      await page.goto(`/projects/${project.id}`);
      await page.getByRole("navigation").getByRole("link", { name: "Decisions", exact: true }).click();
      await page.getByRole("tab", { name: "Options comparisons" }).click();
      await page.getByRole("button", { name: "New comparison" }).first().click();
      const dialog = page.getByRole("dialog", { name: "New comparison" });
      await dialog.getByLabel("Title").fill(title);
      await dialog.getByRole("textbox", { name: "Question" }).fill("Which database does the service use?");
      // The type's template would add criteria this test does not score.
      await dialog.getByRole("checkbox", { name: "Start with the type's template" }).uncheck();
      await dialog.getByRole("button", { name: "Save", exact: true }).click();
      await expect(dialog).toHaveCount(0);
      await page.getByRole("row", { name: title }).getByRole("link").click();
      await expect(page).toHaveURL(/\/modules\/decisions\/comparisons\/[0-9a-f-]+$/);
      await expect(page.getByText("Which database does the service use?")).toBeVisible();
    });
    const address = page.url();
    const comparisonId = address.split("/").pop()!;

    await test.step("start and read the result", async () => {
      await promoteTo(page, "In progress");
      await expect(page.getByText("Comparison started.")).toBeVisible();
      await addScoredOptions(page, setup, comparisonId);
      await page.reload();
      const result = page.getByRole("table", { name: "Options by rank" });
      await expect(result.getByRole("row").nth(1)).toContainText("Managed service");
      await expect(result.getByRole("row").nth(2)).toContainText("Self-hosted");
      await expect(page.getByRole("table", { name: "Evaluation criteria" })).toContainText("Running effort");
    });

    await test.step("conclude with a lower-ranked option, which needs a reason", async () => {
      await promoteTo(page, "Concluded");
      const dialog = page.getByRole("dialog", { name: /^Conclude .*MCA-001/ });
      await dialog.getByRole("button", { name: /^Recommended options/ }).click();
      await page.getByRole("checkbox", { name: "Recommend Self-hosted" }).check();
      await page.keyboard.press("Escape");
      await expect(dialog.getByRole("button", { name: "Conclude", exact: true })).toBeDisabled();
      await dialog.getByRole("textbox", { name: "Reason for the recommendation" }).fill("The data stays on site.");
      await dialog.getByRole("button", { name: "Conclude", exact: true }).click();
      await expect(page.getByText("Comparison concluded as version 1.")).toBeVisible();
      await expectCurrentStep(page, "Concluded");
      await expectRecordLocked(page);
      await expect(page.getByText("The data stays on site.")).toBeVisible();
    });

    await test.step("a second person returns it with a reason", async () => {
      await logout(page);
      await loginAs(page, approverEmail);
      await page.goto(address);
      await expectCanPromote(page, "Approved");
      await chooseRecordAction(page, "Comparison", "Return to work…");
      const dialog = page.getByRole("dialog", { name: "Return this comparison to work?" });
      await expect(dialog.getByRole("button", { name: "Return to work" })).toBeDisabled();
      await dialog.getByLabel("Reason").fill("Add the running cost.");
      await dialog.getByRole("button", { name: "Return to work" }).click();
      await expect(page.getByText("Comparison returned to work.")).toBeVisible();
      await expectCurrentStep(page, "In progress");
      await expect(page.getByRole("status", { name: "Why the comparison is in progress again" })).toContainText("Add the running cost.");
    });

    await test.step("it is concluded again and the second person approves it", async () => {
      const now = await send(page, setup, "GET", `/comparisons/${comparisonId}`);
      const ranking = await send<{ options: { option_id: string }[] }>(page, setup, "GET", `/comparisons/${comparisonId}/ranking`);
      await send(page, setup, "POST", `/comparisons/${comparisonId}/conclude`, {
        row_version: now.row_version, recommended_option_ids: [ranking.options[0].option_id], recommendation_reason: null,
      });
      await page.reload();
      await promoteTo(page, "Approved");
      const dialog = page.getByRole("dialog", { name: "Approve this comparison?" });
      await dialog.getByLabel("Approval comment").fill("Agreed.");
      await dialog.getByRole("button", { name: "Approve", exact: true }).click();
      await expect(page.getByText("Comparison approved.")).toBeVisible();
      await expectCurrentStep(page, "Approved");
      await expect(page.getByText(/by Avery Approver/).first()).toBeVisible();
    });

    await test.step("it is reopened and the earlier versions stay readable", async () => {
      await logout(page);
      await loginAs(page, `e2e-cmplife-admin-${setup.suffix}@example.com`);
      await page.goto(address);
      await chooseRecordAction(page, "Comparison", "Reopen…");
      const dialog = page.getByRole("dialog", { name: "Reopen this comparison?" });
      await dialog.getByLabel("Reason").fill("A new supplier.");
      await dialog.getByRole("button", { name: "Reopen", exact: true }).click();
      await expect(page.getByText("Comparison reopened.")).toBeVisible();
      await expectCurrentStep(page, "In progress");

      await page.getByRole("table", { name: "Versions" }).getByRole("link", { name: "Version 1" }).click();
      await expect(page).toHaveURL(`${address}/versions/1`);
      await expect(page.getByRole("note", { name: "Earlier version" })).toBeVisible();
      await expect(page.getByText("The data stays on site.")).toBeVisible();
      await expect(page.getByRole("table", { name: "Options by rank" }).getByRole("row", { name: /Self-hosted/ })).toContainText("Recommended");
      await page.getByRole("link", { name: "← Comparison", exact: true }).click();
      await expect(page).toHaveURL(address);
    });
  });

  test("a concluded comparison becomes a Decision that shows it", async ({ page }) => {
    const setup = await setUpOrg(page, "CmpToDec", false, "Decision Management");
    const [type] = await send<{ id: string }[]>(page, setup, "GET", "/comparison-types");
    const title = `Which supplier? ${setup.suffix}`;
    const made = await send(page, setup, "POST", "/comparisons", { title, comparison_type_id: type.id, apply_template: false });
    await addScoredOptions(page, setup, made.id);
    const now = await send(page, setup, "GET", `/comparisons/${made.id}`);
    const started = await send(page, setup, "POST", `/comparisons/${made.id}/start`, { row_version: now.row_version });
    const ranking = await send<{ options: { option_id: string }[] }>(page, setup, "GET", `/comparisons/${made.id}/ranking`);
    await send(page, setup, "POST", `/comparisons/${made.id}/conclude`, {
      row_version: started.row_version, recommended_option_ids: [ranking.options[0].option_id],
    });

    await page.goto(`/projects/${setup.project.id}/modules/decisions/comparisons/${made.id}`);
    await chooseRecordAction(page, "Comparison", "Create Decision…");
    const dialog = page.getByRole("dialog", { name: "Create a Decision from this comparison" });
    await expect(dialog.getByLabel("Decision title")).toHaveValue(title);
    await dialog.getByLabel("Decision title").fill(`Use the managed service ${setup.suffix}`);
    await dialog.getByRole("button", { name: "Create Decision" }).click();
    await expect(dialog).toHaveCount(0);

    // The link panel shows the new Decision without a reload, and leads to it.
    await page.getByRole("link", { name: new RegExp(`Use the managed service ${setup.suffix}`) }).first().click();
    await expect(page).toHaveURL(/\/modules\/decisions\/[0-9a-f-]+$/);
    const card = page.getByRole("table", { name: "Options comparisons" });
    await expect(card.getByRole("row", { name: new RegExp(title.replace("?", "\\?")) })).toContainText("Managed service");
    await card.getByRole("link", { name: title }).click();
    await expect(page).toHaveURL(new RegExp(`/comparisons/${made.id}$`));
  });

  test("a person is offered only what they may do: a reader nothing, an approver the approval alone", async ({ page }) => {
    const setup = await setUpOrg(page, "CmpRights", false, "Decision Management");
    const [type] = await send<{ id: string }[]>(page, setup, "GET", "/comparison-types");
    const made = await send(page, setup, "POST", "/comparisons", { title: "Which host?", comparison_type_id: type.id });
    const started = await send(page, setup, "POST", `/comparisons/${made.id}/start`, { row_version: made.row_version });
    await send(page, setup, "POST", `/comparisons/${made.id}/conclude`, { row_version: started.row_version });
    const reader = await addMember(page, setup, "reader", "Riley Reader");
    const approver = await addApprover(page, setup);
    const list = `/projects/${setup.project.id}/modules/decisions/comparisons`;

    await test.step("the reader sees a padlock and no control", async () => {
      await logout(page);
      await loginAs(page, reader);
      await page.goto(`${list}?open=0`);
      await expect(page.getByRole("link", { name: /MCA-001$/ })).toBeVisible();
      await expect(page.getByRole("button", { name: "New comparison" })).toHaveCount(0);
      await page.goto(`${list}/${made.id}`);
      await expectCurrentStep(page, "Concluded");
      await expectMayNotPromote(page, "Approved");
      await expectActions(page, ["Create Decision…"]);
      await expect(page.getByRole("button", { name: "Attach a file" })).toHaveCount(0);
    });

    await test.step("the approver is offered the approval and the return, and not the editor's moves", async () => {
      await logout(page);
      await loginAs(page, approver);
      await page.goto(`${list}/${made.id}`);
      await expectCanPromote(page, "Approved");
      await expectActions(page, ["Promote to Approved", "Create Decision…", "Return to work…"]);
      await chooseRecordAction(page, "Comparison", "Return to work…");
      const dialog = page.getByRole("dialog", { name: "Return this comparison to work?" });
      await dialog.getByLabel("Reason").fill("Add the running cost.");
      await dialog.getByRole("button", { name: "Return to work" }).click();
      await expectCurrentStep(page, "In progress");
      await expectMayNotPromote(page, "Concluded");
      await expect(page.getByRole("button", { name: /^Edit/ })).toHaveCount(0);
    });
  });
});
