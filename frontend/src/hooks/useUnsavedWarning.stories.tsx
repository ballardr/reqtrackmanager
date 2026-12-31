import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { useUnsavedWarning } from "./useUnsavedWarning";

function Host({ active, unsaved }: { active: boolean; unsaved?: () => boolean }) {
  useUnsavedWarning(active, unsaved);
  return <p>Editor</p>;
}

/** Fires the event the browser sends before a tab closes and reports whether the page asked to keep the tab open. */
function closeAttemptIsPrevented(): boolean {
  const event = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(event);
  return event.defaultPrevented;
}

const meta: Meta<typeof Host> = { title: "Hooks/useUnsavedWarning", component: Host, args: { active: true } };
export default meta;

type Story = StoryObj<typeof Host>;

/** While changes are at risk the browser is asked to confirm closing the tab. */
export const WarnsWhileActive: Story = {
  play: async () => { await expect(closeAttemptIsPrevented()).toBe(true); },
};

/** With nothing at risk the tab closes without a prompt. */
export const SilentWhenInactive: Story = {
  args: { active: false },
  play: async () => { await expect(closeAttemptIsPrevented()).toBe(false); },
};

/** A caller whose answer depends on the moment (a dialog measured from its fields) is asked when the tab closes. */
export const AsksTheCallerAtTheMoment: Story = {
  args: { unsaved: () => false },
  play: async () => { await expect(closeAttemptIsPrevented()).toBe(false); },
};
