import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { BlueprintGrid } from "./BlueprintGrid";
import { modelOfDiagram } from "./blueprintModel";
import { buildBlueprint } from "./workflowFixtures";

const MODEL = modelOfDiagram(buildBlueprint().diagram);

/** The service blueprint grid: stages, lanes, the three lines, connections and steps. */
const meta: Meta<typeof BlueprintGrid> = {
  title: "Modules/WorkflowCapture/BlueprintGrid",
  component: BlueprintGrid,
  args: {
    model: MODEL, markers: { "step-3": ["PAI-001"] }, codes: { "step-1": "STP-001" }, selection: null, editable: true,
    label: "Service blueprint Visit", onSelect: fn(), onMove: fn(), onPlace: fn(), onRemove: fn(),
  },
  parameters: { a11y: { test: "error" }, layout: "fullscreen" },
};
export default meta;

type Story = StoryObj<typeof BlueprintGrid>;

/** Every stage, lane and step is reached with Tab, in reading order, and chosen with Enter. */
export const ReachedFromTheKeyboard: Story = {
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.tab();
    await expect(canvas.getByRole("button", { name: "Stage Arrive" })).toHaveFocus();
    await userEvent.tab();
    await userEvent.tab();
    await userEvent.tab();
    await expect(canvas.getByRole("button", { name: "Lane Physical evidence" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    await expect(args.onSelect).toHaveBeenLastCalledWith({ kind: "lane", id: "lane-physical_evidence" });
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
    await expect(args.onPlace).toHaveBeenCalledWith("step-1", "lane-backstage_actions", "stage-3");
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
  args: { laneLabelOf: (lane) => (lane.area === "frontstage_actions" ? `${lane.name} (Barista)` : lane.name) },
  play: async ({ canvasElement }) => {
    const lane = within(canvasElement).getByRole("button", { name: "Lane Frontstage actions (Barista)" });
    await expect(lane).toHaveTextContent("(Barista)");
  },
};
