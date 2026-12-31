import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { isApplePlatform } from "../utils/platform";
import { isSaveKey, useSaveShortcut, type SaveKeyEvent } from "./useSaveShortcut";

const press = (key: string, modifiers: Partial<SaveKeyEvent> = {}): SaveKeyEvent => ({
  key, ctrlKey: false, metaKey: false, shiftKey: false, altKey: false, ...modifiers,
});

function Host({ onSave, enabled }: { onSave: () => void; enabled: boolean }) {
  useSaveShortcut(onSave, enabled);
  return <input aria-label="Name" />;
}

const meta: Meta<typeof Host> = { title: "Hooks/useSaveShortcut", component: Host, args: { onSave: fn(), enabled: true } };
export default meta;

type Story = StoryObj<typeof Host>;

/** Command is the modifier on Apple devices and Control elsewhere; the other modifier, Shift and Alt are never a Save. */
export const KeyRule: Story = {
  play: async () => {
    await expect(isSaveKey(press("s", { metaKey: true }), true)).toBe(true);
    await expect(isSaveKey(press("S", { metaKey: true }), true)).toBe(true);
    await expect(isSaveKey(press("s", { ctrlKey: true }), true)).toBe(false);
    await expect(isSaveKey(press("s", { ctrlKey: true }), false)).toBe(true);
    await expect(isSaveKey(press("s", { metaKey: true }), false)).toBe(false);
    await expect(isSaveKey(press("s", { ctrlKey: true, shiftKey: true }), false)).toBe(false);
    await expect(isSaveKey(press("a", { ctrlKey: true }), false)).toBe(false);
  },
};

/** The key saves while focus is in a text field, and does nothing when the editor has nothing to save. */
export const SavesFromATextField: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("textbox", { name: "Name" }));
    await userEvent.keyboard(isApplePlatform() ? "{Meta>}s{/Meta}" : "{Control>}s{/Control}");
    await expect(args.onSave).toHaveBeenCalledTimes(1);
  },
};

export const IgnoredWhenDisabled: Story = {
  args: { enabled: false },
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("textbox", { name: "Name" }));
    await userEvent.keyboard(isApplePlatform() ? "{Meta>}s{/Meta}" : "{Control>}s{/Control}");
    await expect(args.onSave).not.toHaveBeenCalled();
  },
};
