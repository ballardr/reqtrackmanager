import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { requiredCaptions } from "../../testing/requiredMarkers";
import { STRESS_TEXT, expectStressStable } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import type { BpmnModel } from "./bpmnModel";
import { BpmnSelectionPanel } from "./BpmnSelectionPanel";
import { buildStep } from "./workflowFixtures";

/** The model of a task joined to an end event, the task carrying `name`. */
function model(name: string, label = ""): BpmnModel {
  return {
    nodes: [
      { id: "Task_1", type: "user_task", name, x: 0, y: 0, width: 120, height: 80, container: null },
      { id: "End_1", type: "end_event", name: "", x: 200, y: 20, width: 36, height: 36, container: null },
    ],
    edges: [{ id: "Flow_1", kind: "sequence", source: "Task_1", target: "End_1", label, points: [] }],
    containers: [],
    others: [],
    placed: {},
  };
}

/** Two pools, the first with two lanes, and an element that is not a step. */
function pools(name = "Buyer", lane = "Clerk"): BpmnModel {
  const flat = model("Raise the order");
  const common = { x: 0, width: 600, horizontal: true };
  return {
    ...flat,
    nodes: flat.nodes.map((node) => ({ ...node, container: "Lane_1" })),
    containers: [
      { id: "Pool_1", kind: "pool", name, parent: null, pool: "Pool_1", y: 0, height: 300, ...common },
      { id: "Lane_1", kind: "lane", name: lane, parent: "Pool_1", pool: "Pool_1", y: 0, height: 150, ...common },
      { id: "Lane_2", kind: "lane", name: "Approver", parent: "Pool_1", pool: "Pool_1", y: 150, height: 150, ...common },
      { id: "Pool_2", kind: "pool", name: "Supplier", parent: null, pool: "Pool_2", y: 340, height: 200, ...common },
    ],
    others: [{
      id: "Store_1", tag: "dataStoreReference", name: "Order book", x: 400, y: 40, width: 50, height: 50,
      attachedTo: null, container: "Pool_1",
    }],
  };
}

/** The panel beside the BPMN canvas: choosing, changing and removing one element or connection. */
const meta: Meta<typeof BpmnSelectionPanel> = {
  title: "Modules/WorkflowCapture/BpmnSelectionPanel",
  component: BpmnSelectionPanel,
  args: {
    model: model("Raise the order"), selection: { kind: "node", id: "Task_1" }, editable: true, diagramName: "Process",
    stepOf: (id: string) => (id === "Task_1" ? buildStep() : undefined), codeOf: (code: string) => code,
    onSelect: fn(), onRename: fn(), onRetype: fn(), onConnect: fn(), onFailurePath: fn(), onLabel: fn(), onRemove: fn(), onOpenStep: fn(),
    onPlaceIn: fn(), onAddLane: fn(), onMoveLane: fn(), onResetRoute: fn(),
  },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof BpmnSelectionPanel>;

export const AnElement: Story = {
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Step STP-001")).toBeInTheDocument();
    const name = canvas.getByRole("textbox", { name: "Name" });
    await userEvent.clear(name);
    await userEvent.type(name, "Order");
    await expect(args.onRename).not.toHaveBeenCalled();
    await userEvent.tab();
    await expect(args.onRename).toHaveBeenCalledWith("Task_1", "Order");
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Type" }), "manual_task");
    await expect(args.onRetype).toHaveBeenCalledWith("Task_1", "manual_task");
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Failure path to" }), "End_1");
    await expect(args.onFailurePath).toHaveBeenCalledWith("Task_1", "End_1");
    await userEvent.click(canvas.getByRole("button", { name: "Open step" }));
    await expect(args.onOpenStep).toHaveBeenCalled();
    await userEvent.click(canvas.getByRole("button", { name: "Remove from diagram" }));
    await expect(args.onRemove).toHaveBeenCalledWith({ kind: "node", id: "Task_1" });
  },
};

export const AConnection: Story = {
  args: { selection: { kind: "edge", id: "Flow_1" } },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(canvas.getByRole("textbox", { name: "Label" }), "Agreed{Enter}");
    await expect(args.onLabel).toHaveBeenCalledWith("Flow_1", "Agreed");
    await userEvent.click(canvas.getByRole("button", { name: "Reset route" }));
    await expect(args.onResetRoute).toHaveBeenCalledWith("Flow_1");
    await expect(canvas.getByRole("button", { name: "Remove connection" })).toBeInTheDocument();
  },
};

export const APool: Story = {
  args: { model: pools(), selection: { kind: "node", id: "Pool_1" } },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(requiredCaptions(canvasElement)).toEqual(["Name"]);
    const name = canvas.getByRole("textbox", { name: "Name" });
    // An emptied name returns to what it was.
    await userEvent.clear(name);
    await userEvent.tab();
    await expect(name).toHaveValue("Buyer");
    await expect(args.onRename).not.toHaveBeenCalled();
    await userEvent.click(canvas.getByRole("button", { name: "Add lane" }));
    await expect(args.onAddLane).toHaveBeenCalledWith("Pool_1");
    // A message connection joins this pool to the other.
    const target = canvas.getByRole("combobox", { name: "Connect to" });
    await userEvent.selectOptions(target, "Pool_2");
    await expect(args.onConnect).toHaveBeenCalledWith("Pool_1", "Pool_2");
    await userEvent.click(canvas.getByRole("button", { name: "Remove pool" }));
    await expect(args.onRemove).toHaveBeenCalledWith({ kind: "node", id: "Pool_1" });
  },
};

export const ALane: Story = {
  args: { model: pools(), selection: { kind: "node", id: "Lane_1" } },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: "Move up" })).toBeDisabled();
    await userEvent.click(canvas.getByRole("button", { name: "Move down" }));
    await expect(args.onMoveLane).toHaveBeenCalledWith("Lane_1", 1);
    await expect(canvas.queryByRole("combobox", { name: "Connect to" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Remove lane" })).toBeInTheDocument();
  },
};

export const AnElementInALane: Story = {
  args: { model: pools(), selection: { kind: "node", id: "Task_1" } },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const place = canvas.getByRole("combobox", { name: "Pool or lane" });
    await expect(place).toHaveValue("Lane_1");
    await userEvent.selectOptions(place, "Lane_2");
    await expect(args.onPlaceIn).toHaveBeenCalledWith("Task_1", "Lane_2");
  },
};

export const NotAStep: Story = {
  args: { model: pools(), selection: { kind: "node", id: "Store_1" } },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText(/Order book · Data store reference, not a step/)).toBeInTheDocument();
    await expect(canvas.queryByRole("textbox")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Remove from diagram" }));
    await expect(args.onRemove).toHaveBeenCalledWith({ kind: "node", id: "Store_1" });
  },
};

export const NothingSelected: Story = {
  args: { selection: null },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("textbox")).not.toBeInTheDocument();
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Selected" }), "node:End_1");
    await expect(args.onSelect).toHaveBeenCalledWith({ kind: "node", id: "End_1" });
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={320}
      render={(long) => (
        <BpmnSelectionPanel
          {...args}
          diagramName={long ? STRESS_TEXT.word : "Process"}
          model={model(long ? STRESS_TEXT.name : "Order", long ? STRESS_TEXT.word : "Yes")}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

export const LongPoolNames: Story = {
  args: { selection: { kind: "node", id: "Lane_1" } },
  render: (args) => (
    <TextStress
      width={320}
      render={(long) => (
        <BpmnSelectionPanel
          {...args}
          diagramName={long ? "Long names" : "Process"}
          model={long ? pools(STRESS_TEXT.name, STRESS_TEXT.word) : pools()}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

/** A pool or lane shows its actor below its name; an element has none. */
export const ALaneShowsItsActor: Story = {
  args: { model: pools(), selection: { kind: "node", id: "Lane_1" }, renderActor: fn((id: string) => <p>{`Actor of ${id}`}</p>) },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("Actor of Lane_1")).toBeInTheDocument();
  },
};

export const AnElementHasNoActor: Story = {
  args: { model: pools(), selection: { kind: "node", id: "Task_1" }, renderActor: fn(() => <p>Actor</p>) },
  play: async ({ args }) => {
    await expect(args.renderActor).not.toHaveBeenCalled();
  },
};
