import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ActionMenu } from "./ActionMenu";
import { useConfirmedAction } from "./useConfirmedAction";

function Harness({ onErase }: { onErase: () => void }) {
  const erase = useConfirmedAction({
    label: "Delete permanently", danger: true, title: "Permanently delete Ada?", message: "This cannot be undone.",
    requireTypedText: "Ada", onConfirm: onErase,
  });
  const hidden = useConfirmedAction({
    label: "Hidden", hidden: true, title: "x", message: "x", onConfirm: () => undefined,
  });
  const items = [erase.item, hidden.item].filter((i) => i !== null);
  return (
    <>
      <ActionMenu triggerLabel="Persona actions" items={items} />
      {erase.dialog}
    </>
  );
}

const meta: Meta<typeof Harness> = {
  title: "Components/useConfirmedAction",
  component: Harness,
  args: { onErase: fn() },
};
export default meta;
type Story = StoryObj<typeof Harness>;

const body = () => within(document.body);

export const HiddenActionIsNotOffered: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Persona actions" }));
    await expect(body().queryByRole("menuitem", { name: "Hidden" })).not.toBeInTheDocument();
    await expect(body().getByRole("menuitem", { name: "Delete permanently" })).toBeInTheDocument();
  },
};

export const DeleteNeedsTheTypedName: Story = {
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Persona actions" }));
    await userEvent.click(body().getByRole("menuitem", { name: "Delete permanently" }));
    const dialog = within(body().getByRole("dialog", { name: "Permanently delete Ada?" }));
    const confirm = dialog.getByRole("button", { name: "Delete permanently" });
    await expect(confirm).toBeDisabled();
    await userEvent.type(dialog.getByRole("textbox"), "Ada");
    await userEvent.click(confirm);
    await waitFor(() => expect(args.onErase).toHaveBeenCalled());
  },
};
