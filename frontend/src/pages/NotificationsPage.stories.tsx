import type { Meta, StoryObj } from "@storybook/react-vite";
import { useLocation } from "react-router-dom";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import { buildNotification, withRouter, withToast } from "../testing/storybook-helpers";
import { NotificationsPage } from "./NotificationsPage";

const meta: Meta<typeof NotificationsPage> = {
  title: "Pages/NotificationsPage",
  component: NotificationsPage,
  decorators: [withRouter("/notifications"), withToast()],
};
export default meta;

type Story = StoryObj<typeof NotificationsPage>;

export const UnreadAndRead: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({
      items: [
        buildNotification({ id: "n1", title: "New comment", read_at: null }),
        buildNotification({ id: "n2", title: "Change request approved", read_at: "2026-02-01T09:00:00Z" }),
      ],
      total: 2,
    });
    spyOn(api, "post").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("New comment")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Mark all read" })).toBeInTheDocument();
  },
};

export const MarkAllRead: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({ items: [buildNotification({ id: "n1", read_at: null })], total: 1 });
    spyOn(api, "post").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Mark all read" }));
    await expect(api.post).toHaveBeenCalledWith("/api/v1/notifications/read-all");
    // Principle 7 — every mutation ends with feedback (sixth-pass audit).
    await expect(within(document.body).getByText("All notifications marked as read")).toBeInTheDocument();
  },
};

function Where() {
  return <div data-testid="where">{useLocation().pathname}</div>;
}

/** A row opens the notification address, which resolves its page; the same address the email carries. */
export const RowOpensTheNotificationAddress: Story = {
  render: () => (
    <>
      <NotificationsPage />
      <Where />
    </>
  ),
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({ items: [buildNotification({ id: "n-5", title: "Password changed", read_at: null })], total: 1 });
    spyOn(api, "post").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByText("Password changed"));
    await waitFor(() => expect(canvas.getByTestId("where")).toHaveTextContent("/notifications/n-5"));
  },
};

export const LoadMore: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({
      items: Array.from({ length: 30 }, (_, i) => buildNotification({ id: `n${i}` })),
      total: 45,
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: /30\/45/ })).toBeInTheDocument();
  },
};

export const Empty: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({ items: [], total: 0 });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("No notifications yet.")).toBeInTheDocument();
  },
};

export const LightTheme: Story = { ...UnreadAndRead, globals: { theme: "light" } };
export const DarkTheme: Story = { ...UnreadAndRead, globals: { theme: "dark" } };

/** The unfiltered list answering after the search does not replace the search results. */
export const ALateEarlierAnswerIsIgnored: Story = {
  beforeEach: () => {
    let answerFirst: () => void = () => {};
    const first = new Promise<{ items: ReturnType<typeof buildNotification>[]; total: number }>((resolve) => {
      answerFirst = () => resolve({ items: [buildNotification({ id: "n-old", title: "Earlier list" })], total: 1 });
    });
    spyOn(api, "getPage").mockImplementation(async (path: string): Promise<never> => {
      if (!path.includes("search=")) return first as Promise<never>;
      // The first request answers only after the search has.
      setTimeout(answerFirst, 20);
      return { items: [buildNotification({ id: "n-new", title: "Search result" })], total: 1 } as never;
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(canvas.getByRole("textbox", { name: "Search notifications" }), "x");
    await expect(await canvas.findByText("Search result")).toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 100));
    await expect(canvas.queryByText("Earlier list")).not.toBeInTheDocument();
    await expect(canvas.getByText("Search result")).toBeInTheDocument();
  },
};
