import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { lazyComponent } from "../utils/lazyComponent";
import { LoadFailure } from "./LoadFailure";

const meta: Meta<typeof LoadFailure> = {
  title: "Components/LoadFailure",
  component: LoadFailure,
};
export default meta;
type Story = StoryObj<typeof LoadFailure>;

export const Default: Story = {
  args: { onReload: fn() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("alert")).toHaveTextContent("could not be loaded");
    await userEvent.click(canvas.getByRole("button", { name: "Reload" }));
    await expect(args.onReload).toHaveBeenCalledOnce();
  },
};

const Unfetchable = lazyComponent(
  (): Promise<{ Part: () => null }> => Promise.reject(new TypeError("Failed to fetch dynamically imported module")),
  "Part",
);

/** A component whose code cannot be fetched is replaced by the failure message, and the page around it stays. */
export const FetchFails: Story = {
  render: () => (
    <div>
      <h1>Page title</h1>
      <Unfetchable />
    </div>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("alert")).toHaveTextContent("could not be loaded");
    await expect(canvas.getByRole("heading", { name: "Page title" })).toBeVisible();
  },
};
