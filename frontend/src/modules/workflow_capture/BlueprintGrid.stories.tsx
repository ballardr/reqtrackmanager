import type { Meta, StoryObj } from "@storybook/react-vite";
import type { ComponentProps } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { BlueprintGrid } from "./BlueprintGrid";
import { useBlueprintZoom } from "./useBlueprintZoom";
import { buildBlueprintContent } from "./workflowFixtures";

const CONTENT = buildBlueprintContent();

/** The grid with the zoom controls the view puts on its toolbar, drawn above it. */
function WithZoomRow(args: ComponentProps<typeof BlueprintGrid>) {
  const zoom = useBlueprintZoom();
  return (
    <div className="stack" style={{ gap: "var(--space-2)" }}>
      {zoom.row}
      <BlueprintGrid {...args} controls={zoom.controls} onZoomChange={zoom.onZoomChange} />
    </div>
  );
}

/** The service blueprint grid: stages, lanes, the three lines, connections and steps. */
const meta: Meta<typeof BlueprintGrid> = {
  title: "Modules/WorkflowCapture/BlueprintGrid",
  component: BlueprintGrid,
  render: (args) => <WithZoomRow {...args} />,
  args: {
    content: CONTENT, markers: { "step-3": ["PAI-001"] }, codes: { "step-1": "STP-001" }, selection: null, editable: true,
    label: "Service blueprint Visit", onSelect: fn(), onMove: fn(), onPlace: fn(), onRemove: fn(),
  },
  parameters: { a11y: { test: "error" }, layout: "fullscreen" },
};
export default meta;

type Story = StoryObj<typeof BlueprintGrid>;

/** The zoom controls come first, then every stage, lane and step is reached with Tab in reading order and chosen with Enter. */
export const ReachedFromTheKeyboard: Story = {
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.tab();
    await expect(canvas.getByRole("button", { name: "Zoom out" })).toHaveFocus();
    await userEvent.tab({ shift: false });
    await userEvent.tab();
    await userEvent.tab();
    await userEvent.tab();
    // The implicit "No stage" name is first and focusable, so its tooltip is reached from the keyboard.
    await expect(canvas.getByRole("group", { name: /^No stage\./ })).toHaveFocus();
    await userEvent.tab();
    await expect(canvas.getByRole("button", { name: "Stage Arrive" })).toHaveFocus();
    await userEvent.tab();
    await userEvent.tab();
    await userEvent.tab();
    await expect(canvas.getByRole("group", { name: /^No lane\./ })).toHaveFocus();
    await userEvent.tab();
    await expect(canvas.getByRole("button", { name: "Lane Physical evidence" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    await expect(args.onSelect).toHaveBeenLastCalledWith({ kind: "lane", id: "lane-1" });
  },
};

export const SelectedStepIsMovedAndRemoved: Story = {
  args: { selection: { kind: "step", id: "step-1" } },
  play: async ({ args, canvasElement }) => {
    const step = within(canvasElement).getByRole("button", { name: "STP-001 Walk in, Customer actions lane, Arrive stage" });
    await expect(step).toHaveAttribute("aria-pressed", "true");
    step.focus();
    await userEvent.keyboard("{ArrowRight}{Delete}{Escape}");
    await expect(args.onMove).toHaveBeenCalledWith("step-1", "right");
    await expect(args.onRemove).toHaveBeenCalledWith("step-1");
    await expect(args.onSelect).toHaveBeenLastCalledWith(null);
  },
};

/** The implicit stage and lane are named, muted and not buttons; a tooltip says what they are when one is focused or hovered. */
export const TheImplicitHeadersExplainThemselves: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const stage = canvas.getByRole("group", { name: /^No stage\./ });
    await expect(stage).toHaveTextContent("No stage");
    await expect(canvas.queryByRole("button", { name: /^Stage No stage/ })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /^Lane No lane/ })).not.toBeInTheDocument();
    await userEvent.hover(stage);
    await expect(await within(document.body).findByText(/Steps with no stage in effect are drawn here/)).toBeInTheDocument();
    await userEvent.unhover(stage);
    canvas.getByRole("group", { name: /^No lane\./ }).focus();
    await expect(await within(document.body).findByText(/Steps with no lane in effect are drawn here/)).toBeInTheDocument();
  },
};

/** The implicit "No stage" column is the first column, left of every named stage, and "No lane" the first row, above the first lane. */
export const TheImplicitColumnAndRowComeFirst: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const noStage = canvas.getByRole("group", { name: /^No stage\./ }).getBoundingClientRect();
    const noLane = canvas.getByRole("group", { name: /^No lane\./ }).getBoundingClientRect();
    for (const name of ["Arrive", "Order", "Pay"]) {
      await expect(canvas.getByRole("button", { name: `Stage ${name}` }).getBoundingClientRect().x).toBeGreaterThan(noStage.right - 1);
    }
    await expect(canvas.getByRole("button", { name: "Lane Physical evidence" }).getBoundingClientRect().y).toBeGreaterThan(noLane.bottom - 1);
    const stages = [...canvasElement.querySelectorAll<HTMLElement>(".blueprint__stage")].map((element) => element.getBoundingClientRect().x);
    await expect(stages).toEqual([...stages].sort((a, b) => a - b));
    await expect(noStage.x).toBe(Math.min(...stages));
  },
};

/** A step dropped on the implicit row and column is reported with their ids, which the view turns into an unset lane and stage. */
export const DraggedToTheImplicitCells: Story = {
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const step = canvas.getByRole("button", { name: /Walk in/ });
    const lane = canvas.getByRole("group", { name: /^No lane\./ }).getBoundingClientRect();
    const stage = canvas.getByRole("group", { name: /^No stage\./ }).getBoundingClientRect();
    const dataTransfer = new DataTransfer();
    const at = { bubbles: true, cancelable: true, dataTransfer, clientX: stage.x + stage.width / 2, clientY: lane.y + lane.height / 2 };
    step.dispatchEvent(new DragEvent("dragstart", at));
    const surface = canvasElement.querySelector(".blueprint");
    surface?.dispatchEvent(new DragEvent("dragover", at));
    surface?.dispatchEvent(new DragEvent("drop", at));
    await expect(args.onPlace).toHaveBeenCalledWith("step-1", "implicit-lane", "implicit-stage");
  },
};

/** A step dragged onto another cell is placed in that cell's lane and stage. */
export const DraggedToAnotherCell: Story = {
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const step = canvas.getByRole("button", { name: /Walk in/ });
    const lane = canvas.getByRole("button", { name: "Lane Backstage actions" }).getBoundingClientRect();
    const stage = canvas.getByRole("button", { name: "Stage Pay" }).getBoundingClientRect();
    const dataTransfer = new DataTransfer();
    const at = { bubbles: true, cancelable: true, dataTransfer, clientX: stage.x + stage.width / 2, clientY: lane.y + lane.height / 2 };
    step.dispatchEvent(new DragEvent("dragstart", at));
    const surface = canvasElement.querySelector(".blueprint");
    surface?.dispatchEvent(new DragEvent("dragover", at));
    surface?.dispatchEvent(new DragEvent("drop", at));
    await expect(args.onPlace).toHaveBeenCalledWith("step-1", "lane-4", "stage-3");
  },
};

export const ReadOnly: Story = {
  args: { editable: false, selection: { kind: "step", id: "step-1" } },
  play: async ({ args, canvasElement }) => {
    const step = within(canvasElement).getByRole("button", { name: /Walk in/ });
    await expect(step).toHaveAttribute("draggable", "false");
    step.focus();
    await userEvent.keyboard("{ArrowRight}{Delete}");
    await expect(args.onMove).not.toHaveBeenCalled();
    await expect(args.onRemove).not.toHaveBeenCalled();
  },
};

/** A lane is written, and named to assistive technology, by the label it is given. */
export const LanesWrittenWithTheirActors: Story = {
  args: { words: new Map([["lane-3", "Frontstage actions (Barista)"]]) },
  play: async ({ canvasElement }) => {
    const lane = within(canvasElement).getByRole("button", { name: "Lane Frontstage actions (Barista)" });
    await expect(lane).toHaveTextContent("(Barista)");
  },
};

/** The scale the grid is drawn at, read from its transform. */
const scaleOf = (root: HTMLElement): number => Number(/scale\(([\d.]+)\)/.exec((root.querySelector(".blueprint") as HTMLElement).style.transform)?.[1]);

/** The zoom controls change the scale in steps, return to 100% and fit the whole grid in its box. */
export const ZoomControlsScaleTheGrid: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(scaleOf(canvasElement)).toBe(1);
    await userEvent.click(canvas.getByRole("button", { name: "Zoom in" }));
    await waitFor(() => expect(scaleOf(canvasElement)).toBe(1.25));
    await expect(canvas.getByRole("button", { name: "Zoom 125%, reset to 100%" })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Zoom out" }));
    await userEvent.click(canvas.getByRole("button", { name: "Zoom out" }));
    await waitFor(() => expect(scaleOf(canvasElement)).toBe(0.8));
    await userEvent.click(canvas.getByRole("button", { name: /reset to 100%/ }));
    await waitFor(() => expect(scaleOf(canvasElement)).toBe(1));
    await userEvent.click(canvas.getByRole("button", { name: "Fit to view" }));
    const box = canvasElement.querySelector(".blueprint-scroll") as HTMLElement;
    const grid = canvasElement.querySelector(".blueprint") as HTMLElement;
    await waitFor(() => expect(grid.getBoundingClientRect().right).toBeLessThanOrEqual(box.getBoundingClientRect().right));
    await expect(grid.getBoundingClientRect().bottom).toBeLessThanOrEqual(box.getBoundingClientRect().bottom);
    await expect(box.scrollWidth).toBeLessThanOrEqual(box.clientWidth);
  },
};

/** The limits are reached: Zoom out is unavailable at the smallest zoom and Zoom in at the largest. */
export const ZoomStopsAtTheLimits: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    for (let n = 0; n < 10 && !(canvas.getByRole("button", { name: "Zoom out" }) as HTMLButtonElement).disabled; n += 1) {
      await userEvent.click(canvas.getByRole("button", { name: "Zoom out" }));
    }
    await waitFor(() => expect(canvas.getByRole("button", { name: "Zoom out" })).toBeDisabled());
    await expect(scaleOf(canvasElement)).toBe(0.25);
    await userEvent.click(canvas.getByRole("button", { name: /reset to 100%/ }));
    for (let n = 0; n < 10 && !(canvas.getByRole("button", { name: "Zoom in" }) as HTMLButtonElement).disabled; n += 1) {
      await userEvent.click(canvas.getByRole("button", { name: "Zoom in" }));
    }
    await waitFor(() => expect(canvas.getByRole("button", { name: "Zoom in" })).toBeDisabled());
    await expect(scaleOf(canvasElement)).toBe(2);
  },
};

/** The keys + and - step the zoom, 0 returns to 100% and F fits the grid, from a focused step; arrows still move a step. */
export const KeysZoomTheGrid: Story = {
  args: { selection: { kind: "step", id: "step-1" } },
  play: async ({ args, canvasElement }) => {
    const step = within(canvasElement).getByRole("button", { name: /Walk in/ });
    step.focus();
    await userEvent.keyboard("+");
    await waitFor(() => expect(scaleOf(canvasElement)).toBe(1.25));
    await userEvent.keyboard("-{-}");
    await waitFor(() => expect(scaleOf(canvasElement)).toBe(0.8));
    await userEvent.keyboard("0");
    await waitFor(() => expect(scaleOf(canvasElement)).toBe(1));
    await userEvent.keyboard("f");
    const box = canvasElement.querySelector(".blueprint-scroll") as HTMLElement;
    await waitFor(() => expect(box.scrollWidth).toBeLessThanOrEqual(box.clientWidth));
    await userEvent.keyboard("{ArrowRight}");
    await expect(args.onMove).toHaveBeenCalledWith("step-1", "right");
  },
};

/** A pinch (a wheel event with the Control key) zooms the grid and is cancelled, so the page does not zoom; a plain wheel scrolls. */
export const APinchZoomsTheGridNotThePage: Story = {
  play: async ({ canvasElement }) => {
    const box = canvasElement.querySelector(".blueprint-scroll") as HTMLElement;
    const pinch = box.dispatchEvent(new WheelEvent("wheel", { bubbles: true, cancelable: true, ctrlKey: true, deltaY: -20, clientX: 400, clientY: 200 }));
    await expect(pinch).toBe(false);
    await waitFor(() => expect(scaleOf(canvasElement)).toBeGreaterThan(1));
    const plain = box.dispatchEvent(new WheelEvent("wheel", { bubbles: true, cancelable: true, deltaY: 30 }));
    await expect(plain).toBe(true);
  },
};

/** A zoom keeps the point under the pointer where it was, once the grid is larger than its box. */
export const ZoomKeepsThePointUnderThePointer: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    for (let n = 0; n < 3; n += 1) await userEvent.click(canvas.getByRole("button", { name: "Zoom in" }));
    await waitFor(() => expect(scaleOf(canvasElement)).toBe(1.95));
    const stage = canvas.getByRole("button", { name: "Stage Order" });
    const box = canvasElement.querySelector(".blueprint-scroll") as HTMLElement;
    // Scrolled into the grid, so the view has room to move either way.
    box.scrollLeft = 100;
    const before = stage.getBoundingClientRect();
    const at = { clientX: before.x + before.width / 2, clientY: before.y + 2 };
    box.dispatchEvent(new WheelEvent("wheel", { bubbles: true, cancelable: true, ctrlKey: true, deltaY: 8, ...at }));
    await waitFor(() => expect(scaleOf(canvasElement)).toBeLessThan(1.95));
    const after = stage.getBoundingClientRect();
    // The pointer stays over the same point of the stage: its middle, within a pixel or two of rounding.
    await expect(Math.abs(after.x + after.width / 2 - at.clientX)).toBeLessThan(3);
  },
};

/** A step dragged to another cell while zoomed is placed by the cell under the pointer, not by the screen distance. */
export const DraggedToAnotherCellWhileZoomed: Story = {
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Zoom out" }));
    await userEvent.click(canvas.getByRole("button", { name: "Zoom out" }));
    await waitFor(() => expect(scaleOf(canvasElement)).toBe(0.64));
    const step = canvas.getByRole("button", { name: /Walk in/ });
    const lane = canvas.getByRole("button", { name: "Lane Backstage actions" }).getBoundingClientRect();
    const stage = canvas.getByRole("button", { name: "Stage Pay" }).getBoundingClientRect();
    const dataTransfer = new DataTransfer();
    const at = { bubbles: true, cancelable: true, dataTransfer, clientX: stage.x + stage.width / 2, clientY: lane.y + lane.height / 2 };
    step.dispatchEvent(new DragEvent("dragstart", at));
    const surface = canvasElement.querySelector(".blueprint");
    surface?.dispatchEvent(new DragEvent("dragover", at));
    surface?.dispatchEvent(new DragEvent("drop", at));
    await expect(args.onPlace).toHaveBeenCalledWith("step-1", "lane-4", "stage-3");
  },
};

/** The grid sits in a box no taller than the window that scrolls inside itself, so a tall grid never pushes the page down. */
export const TheBoxIsNoTallerThanTheWindow: Story = {
  play: async ({ canvasElement }) => {
    const box = canvasElement.querySelector(".blueprint-scroll") as HTMLElement;
    await expect(box.getBoundingClientRect().height).toBeLessThanOrEqual(window.innerHeight);
    await expect(getComputedStyle(box).overflow).toBe("auto");
  },
};
