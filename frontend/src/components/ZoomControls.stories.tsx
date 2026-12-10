import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { ZoomControls } from "./ZoomControls";

/** The zoom toolbar of a drawing made of plain markup: Zoom out, the zoom (pressed to reset), Zoom in and Fit. */
const meta: Meta<typeof ZoomControls> = {
  title: "Components/ZoomControls",
  component: ZoomControls,
  args: {
    zoom: 1, canZoomIn: true, canZoomOut: true, label: "Zoom the drawing",
    onZoomIn: fn(), onZoomOut: fn(), onReset: fn(), onFit: fn(),
  },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof ZoomControls>;

/** Each control is named, reached with Tab and pressed with Enter; the zoom's button names the value it shows. */
export const EachControlIsNamedAndWorks: Story = {
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("toolbar", { name: "Zoom the drawing" })).toBeInTheDocument();
    await userEvent.tab();
    await expect(canvas.getByRole("button", { name: "Zoom out" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    await userEvent.tab();
    await expect(canvas.getByRole("button", { name: "Zoom 100%, reset to 100%" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    await userEvent.tab();
    await userEvent.keyboard("{Enter}");
    await userEvent.tab();
    await userEvent.keyboard("{Enter}");
    await expect(args.onZoomOut).toHaveBeenCalledTimes(1);
    await expect(args.onReset).toHaveBeenCalledTimes(1);
    await expect(args.onZoomIn).toHaveBeenCalledTimes(1);
    await expect(args.onFit).toHaveBeenCalledTimes(1);
  },
};

/** At a limit the control that would pass it is unavailable. */
export const LimitsDisableTheirControl: Story = {
  args: { zoom: 2, canZoomIn: false },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: "Zoom in" })).toBeDisabled();
    await expect(canvas.getByRole("button", { name: "Zoom out" })).toBeEnabled();
    await expect(canvas.getByRole("button", { name: "Zoom 200%, reset to 100%" })).toBeInTheDocument();
  },
};
