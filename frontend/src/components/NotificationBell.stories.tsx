import type { Meta, StoryObj } from "@storybook/react-vite";
import { useLocation } from "react-router-dom";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { ApiError, NETWORK_FAILURE_MESSAGE, api } from "../api/client";
import { buildNotification, withRouter } from "../testing/storybook-helpers";
import { NotificationBell } from "./NotificationBell";

const meta: Meta<typeof NotificationBell> = {
  title: "Components/NotificationBell",
  component: NotificationBell,
  decorators: [withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof NotificationBell>;

export const UnreadNotifications: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([
      buildNotification({ id: "n1", title: "New comment", read_at: null }),
      buildNotification({ id: "n2", title: "Change request approved", read_at: "2026-02-01T09:00:00Z" }),
    ]);
    spyOn(api, "post").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const bell = canvas.getByRole("button", { name: "Notifications" });
    await expect(canvas.getByText("1")).toBeInTheDocument();
    await userEvent.click(bell);
    await expect(canvas.getByText("New comment")).toBeInTheDocument();
    await expect(canvas.getByText("Change request approved")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Mark all read" })).toBeInTheDocument();
  },
};

function Where() {
  return <div data-testid="where">{useLocation().pathname}</div>;
}

/** Every notification, whatever its type, opens the one notification address that resolves its page. */
export const ClickOpensTheNotificationAddress: Story = {
  render: () => (
    <>
      <NotificationBell />
      <Where />
    </>
  ),
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([
      buildNotification({ id: "n-77", title: "Status overdue", type: "stage_phase_overdue", target_kinds: ["delivery_status"], read_at: null }),
    ]);
    spyOn(api, "post").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Notifications" }));
    await userEvent.click(canvas.getByText("Status overdue"));
    await waitFor(() => expect(canvas.getByTestId("where")).toHaveTextContent("/notifications/n-77"));
  },
};

export const Empty: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([]);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Notifications" }));
    await expect(canvas.getByText("No notifications yet.")).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Mark all read" })).not.toBeInTheDocument();
  },
};

export const NinetyNinePlusUnread: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(
      Array.from({ length: 120 }, (_, i) => buildNotification({ id: `n${i}`, read_at: null }))
    );
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("99+")).toBeInTheDocument();
  },
};

export const LightTheme: Story = { ...UnreadNotifications, globals: { theme: "light" } };
export const DarkTheme: Story = { ...UnreadNotifications, globals: { theme: "dark" } };

/** A failed read leaves the last list in place and raises no unhandled failure for the application to announce. */
export const AFailedPollKeepsTheLastList: Story = {
  beforeEach: () => {
    const get = spyOn(api, "get");
    get.mockResolvedValueOnce([buildNotification({ id: "n1", title: "New comment", read_at: null })]);
    get.mockRejectedValue(new ApiError(0, NETWORK_FAILURE_MESSAGE));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const unhandled = fn();
    window.addEventListener("unhandledrejection", unhandled);
    try {
      await expect(await canvas.findByText("1")).toBeInTheDocument();
      await userEvent.click(canvas.getByRole("button", { name: "Notifications" }));
      await userEvent.click(canvas.getByRole("button", { name: "Mark all read" }));
      await new Promise((resolve) => setTimeout(resolve, 200));
      await expect(canvas.getByText("New comment")).toBeInTheDocument();
      await expect(unhandled).not.toHaveBeenCalled();
    } finally {
      window.removeEventListener("unhandledrejection", unhandled);
    }
  },
};
