import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { notificationOpenPath } from "../modules/notificationTargets";
import { buildNotification, withRouter } from "../testing/storybook-helpers";
import { NotificationRow } from "./NotificationRow";

const meta: Meta<typeof NotificationRow> = {
  title: "Components/NotificationRow",
  component: NotificationRow,
  decorators: [withRouter("/notifications")],
  args: { notification: buildNotification({ id: "n1", title: "New comment", read_at: null }), onOpen: fn() },
};
export default meta;

type Story = StoryObj<typeof NotificationRow>;

/** The title is a link to the notification, reached and opened from the keyboard. */
export const OpensFromTheKeyboard: Story = {
  play: async ({ canvasElement, args }) => {
    const link = within(canvasElement).getByRole("link", { name: "New comment" });
    await expect(link).toHaveAttribute("href", notificationOpenPath(args.notification));
    await userEvent.tab();
    await expect(link).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    await expect(args.onOpen).toHaveBeenCalledOnce();
  },
};

export const Read: Story = {
  args: { notification: buildNotification({ id: "n2", title: "Change request approved", read_at: "2026-02-01T09:00:00Z" }) },
};

/** A long title and text wrap inside the card. */
export const LongText: Story = {
  args: {
    notification: buildNotification({
      id: "n3", read_at: null, title: `Approval requested: ${"Unbroken".repeat(30)} ${"and a long name ".repeat(12)}`, body: "A long explanation. ".repeat(30),
    }),
  },
  decorators: [(Story) => <div style={{ width: 320 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const card = canvasElement.querySelector(".card") as HTMLElement;
    await expect(card.scrollWidth).toBeLessThanOrEqual(card.clientWidth);
  },
};
