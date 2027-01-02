/**
 * Module: testing/readerView
 *
 * What a record page and a record list must look like to a person who may read and not change (the style guide's "No
 * permission, no item" and the padlock on the next step), so every page's story asserts the same thing. Used with
 * `asReader` (`recordAccessFixtures`).
 */
import { expect, mocked, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import { recordActionNames } from "./recordActions";

/** Resolves once the page has asked what the reader may do, so an absent control is a decision and not a page still loading. */
async function accessWasAsked(address: RegExp) {
  await waitFor(() => expect(mocked(api.get).mock.calls.some(([path]) => address.test(path))).toBe(true));
}

/**
 * Asserts that a record page offers no change: no Edit, no actions menu (or one without a move), no file control, and a
 * padlock with the reason where the record has a next step.
 *
 * @param canvasElement The story's element.
 * @param view `heading` names the record; `noun` is the record label of its actions menu; `padlockTo` is the next step's
 *   label, omitted for a state with none; `absent` names further controls of the page that must not be drawn; `menuRows` are
 *   the rows of the actions menu that change nothing (none by default, so there is no menu); `mayAttach` states that any
 *   reader may add a file to the record, so the file control is expected.
 */
export async function expectReaderPage(
  canvasElement: HTMLElement, view: { heading: string | RegExp; noun: string; padlockTo?: string; absent?: (string | RegExp)[]; menuRows?: string[]; mayAttach?: boolean },
) {
  const canvas = within(canvasElement);
  await expect(await canvas.findByRole("heading", { name: view.heading, level: 1 })).toBeInTheDocument();
  await accessWasAsked(/\/rights$/);
  if (view.padlockTo !== undefined) {
    await expect(await canvas.findByRole("img", { name: new RegExp(`You do not have permission to promote this record to ${view.padlockTo}`) })).toBeInTheDocument();
  }
  for (const name of [/^Next step/, "Edit", ...(view.absent ?? [])]) {
    const offered = canvas.queryAllByRole("button", { name }).map((b) => b.getAttribute("aria-label") ?? b.textContent);
    await expect(offered).toEqual([]);
  }
  // The file control is a label around its input, not a button, and the comment field keeps its own.
  const fileControls = [...canvasElement.querySelectorAll('input[type="file"]')].filter((input) => !input.closest('[aria-label="Comments"]'));
  await expect(fileControls.length > 0).toBe(view.mayAttach ?? false);
  await expect(await recordActionNames(canvas, view.noun)).toEqual(view.menuRows ?? []);
}

/**
 * Asserts that a list shows its records and offers no way to create one.
 *
 * @param canvasElement The story's element.
 * @param shown Text of a listed record.
 * @param create The name of the control that would create one.
 */
export async function expectReaderList(canvasElement: HTMLElement, shown: string | RegExp, create: string | RegExp) {
  const canvas = within(canvasElement);
  await expect((await canvas.findAllByText(shown)).length).toBeGreaterThan(0);
  await accessWasAsked(/\/columns$/);
  await expect(canvas.queryByRole("button", { name: create })).toBeNull();
}
