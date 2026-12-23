import { expect, type Page, test } from "@playwright/test";

import { installCleanupHook, deleteOrgOnCleanup, loginAs } from "./e2e-workflows/helpers";
import { DRIVERS } from "./governanceTasks/drivers.ts";
import { type Task, TASKS, startTask } from "./governanceTasks/tasks.ts";
import { PASSWORD } from "./governanceTasks/world.ts";

// Deletes this file's disposable orgs after each test (see deleteOrgOnCleanup).
installCleanupHook();

/**
 * Job to be done: the sixteen governance tasks of `governanceTasks/tasks.ts`, each driven through the interface as the
 * person who does it, from the sign-in screen, using only what the screens offer. Each task starts from the state its
 * wording describes, built through the API in a disposable organisation, and ends with the task's own machine check.
 *
 * A driver returns the answer the person would give when the task asks a question; it reads that answer from the screen, so
 * a message that stops naming the blocker fails here as well as in the walkthrough.
 */

async function run(page: Page, task: Task): Promise<void> {
  const { world, state } = await startTask(page.request, task);
  deleteOrgOnCleanup({ id: world.org.id });
  await loginAs(page, world.people[task.actor].email, PASSWORD);
  const driver = DRIVERS[task.id];
  expect(driver, `no driver for ${task.id}`).toBeTruthy();
  const answer = (await driver(page, world, state)) ?? "";
  const verdict = await task.verify(world, state, answer);
  expect(verdict.ok, verdict.detail).toBe(true);
}

test.describe("Governance tasks", () => {
  for (const task of TASKS) {
    test(`${task.id}: ${task.title}`, async ({ page }) => {
      test.setTimeout(240_000);
      await run(page, task);
    });
  }
});
