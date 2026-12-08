import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { STRESS_TEXT, expectStressStable } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import type { BpmnModel } from "./bpmnModel";
import { BpmnSelectionPanel } from "./BpmnSelectionPanel";
import { buildStep } from "./workflowFixtures";

/** The model of a task joined to an end event, the task carrying `name`. */
function model(name: string, label = ""): BpmnModel {
  return {
    nodes: [
      { id: "Task_1", type: "user_task", name, x: 0, y: 0, width: 120, height: 80 },
      { id: "End_1", type: "end_event", name: "", x: 200, y: 20, width: 36, height: 36 },
    ],
    edges: [{ id: "Flow_1", kind: "sequence", source: "Task_1", target: "End_1", label, points: [] }],
    placed: {},
  };
}

/** The panel beside the BPMN canvas: choosing, changing and removing one element or connection. */
const meta: Meta<typeof BpmnSelectionPanel> = {
  title: "Modules/WorkflowCapture/BpmnSelectionPanel",
  component: BpmnSelectionPanel,
  args: {
    model: model("Raise the order"), selection: { kind: "node", id: "Task_1" }, editable: true, diagramName: "Process",
    stepOf: (id: string) => (id === "Task_1" ? buildStep() : undefined), codeOf: (code: string) => code,
    onSelect: fn(), onRename: fn(), onRetype: fn(), onConnect: fn(), onLabel: fn(), onRemove: fn(), onOpenStep: fn(),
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
    await expect(canvas.getByRole("button", { name: "Remove connection" })).toBeInTheDocument();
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
