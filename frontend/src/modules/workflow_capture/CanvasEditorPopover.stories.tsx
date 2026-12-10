import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { CanvasEditorPopover, type AnchorPoint } from "./CanvasEditorPopover";

interface HostArgs {
  selector: string;
  point?: AnchorPoint;
  onClose: () => void;
}

/** A diagram stand-in: a box with two shapes, one far larger than a popover, and the popover opened on one of them. */
function Host({ selector, point, onClose }: HostArgs) {
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  return (
    <div ref={setRoot} style={{ position: "relative", height: 420, width: 700 }}>
      <button type="button" data-element="small" style={{ position: "absolute", left: 40, top: 40, width: 120, height: 48 }}>Small shape</button>
      <div data-element="large" tabIndex={0} style={{ position: "absolute", left: 0, top: 120, width: 700, height: 300 }}>Large shape</div>
      <CanvasEditorPopover root={root} selectors={[selector]} point={point} title="Edit shape" onClose={onClose}>
        <p style={{ margin: 0 }}>The editor</p>
        <button type="button" className="btn btn-sm">A field</button>
      </CanvasEditorPopover>
    </div>
  );
}

/** The popover an editor opens in on a diagram element: anchored to the element, found a few frames late, closed with the element. */
const meta: Meta<typeof Host> = {
  title: "Modules/WorkflowCapture/CanvasEditorPopover",
  component: Host,
  args: { selector: "[data-element='small']", onClose: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Host>;

/** A shape is pointed at by its box: the popover is just below it, with the left edges level. */
export const PointsAtTheBoxOfAShape: Story = {
  play: async ({ canvasElement }) => {
    const dialog = await within(document.body).findByRole("dialog", { name: "Edit shape" });
    const shape = within(canvasElement).getByRole("button", { name: "Small shape" }).getBoundingClientRect();
    await waitFor(() => expect(Math.abs(dialog.getBoundingClientRect().left - shape.left)).toBeLessThan(2));
    await expect(dialog.getBoundingClientRect().top).toBeGreaterThanOrEqual(shape.bottom);
  },
};

/** A shape too large to point at is pointed at by a point inside it, so the popover sits where the person pressed. */
export const PointsAtAPointInALargeShape: Story = {
  args: { selector: "[data-element='large']", point: { dx: 300, dy: 30 } },
  play: async ({ canvasElement }) => {
    const dialog = await within(document.body).findByRole("dialog", { name: "Edit shape" });
    const large = canvasElement.querySelector("[data-element='large']") as HTMLElement;
    const box = large.getBoundingClientRect();
    await waitFor(() => expect(Math.abs(dialog.getBoundingClientRect().left - (box.left + 300))).toBeLessThan(2));
    await expect(dialog.getBoundingClientRect().top).toBeGreaterThan(box.top + 30);
  },
};

/** Escape closes it and returns the focus to the shape. */
export const EscapeClosesAndReturnsTheFocus: Story = {
  play: async ({ args, canvasElement }) => {
    await within(document.body).findByRole("dialog", { name: "Edit shape" });
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(args.onClose).toHaveBeenCalled());
    await expect(within(canvasElement).getByRole("button", { name: "Small shape" })).toHaveFocus();
  },
};

/** A shape that is never drawn closes the editor instead of leaving one that points at nothing. */
export const AShapeThatNeverAppearsClosesTheEditor: Story = {
  args: { selector: "[data-element='missing']" },
  play: async ({ args }) => {
    await waitFor(() => expect(args.onClose).toHaveBeenCalled(), { timeout: 3000 });
    await expect(within(document.body).queryByRole("dialog", { name: "Edit shape" })).not.toBeInTheDocument();
  },
};
