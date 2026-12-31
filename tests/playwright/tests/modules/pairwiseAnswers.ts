import { expect, type Locator } from "@playwright/test";

const STRENGTH: Record<number, string> = { 2: "Equal to moderately more", 3: "Moderately more", 4: "Moderately to strongly more", 5: "Strongly more" };

/**
 * Answers the pair that a scoring model's pairwise comparison asks about, from how much each criterion matters. The
 * form chooses which pair comes next, so the answer is derived from the pair shown.
 *
 * @param dialog The open scoring model dialog.
 * @param worth How much each criterion matters; the ratio of the greater to the smaller is a whole number from 2 to 5.
 */
export async function answerSuggestedPair(dialog: Locator, worth: Record<string, number>): Promise<void> {
  const answers = dialog.getByRole("table", { name: "Answers" }).getByRole("row");
  const before = await answers.count();
  const question = dialog.getByRole("radiogroup", { name: "Which matters more?" });
  await expect(question).toBeVisible();
  const asked: string[] = [];
  for (const name of Object.keys(worth)) {
    if (await question.getByRole("radio", { name, exact: true }).count() > 0) asked.push(name);
  }
  expect(asked, "the question names two of the criteria").toHaveLength(2);
  const [more, less] = asked.sort((a, b) => worth[b] - worth[a]);
  const strength = worth[more] / worth[less];
  await question.getByRole("radio", { name: more, exact: true }).check();
  await dialog.getByLabel("How much more").selectOption({ label: `${STRENGTH[strength]} (${strength})` });
  await dialog.getByRole("button", { name: "Record answer" }).click();
  // The first answer adds the table with its heading row; each later one adds a row.
  await expect(answers).toHaveCount(before === 0 ? 2 : before + 1);
}
