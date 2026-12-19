/**
 * Module: testing/saveShortcut
 *
 * Story helper: presses the platform's Save key (Cmd+S on Apple devices, Ctrl+S elsewhere) so a story passes on the
 * machine that runs it.
 */
import { userEvent } from "storybook/test";

import { isApplePlatform } from "../utils/platform";

/** Presses the Save key with whatever has focus. */
export async function pressSaveKey(): Promise<void> {
  const modifier = isApplePlatform() ? "Meta" : "Control";
  await userEvent.keyboard(`{${modifier}>}s{/${modifier}}`);
}
