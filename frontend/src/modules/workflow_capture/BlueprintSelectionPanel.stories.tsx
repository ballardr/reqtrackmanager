import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, within } from "storybook/test";

import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { requiredCaptions } from "../../testing/requiredMarkers";
import type { BlueprintSelection } from "./BlueprintGrid";
import { modelOfDiagram, type BlueprintModel } from "./blueprintModel";
import { BlueprintSelectionPanel } from "./BlueprintSelectionPanel";
import { buildBlueprint } from "./workflowFixtures";

const MODEL = modelOfDiagram(buildBlueprint().diagram);
const CODES = { "step-1": "STP-001", "step-2": "STP-002", "step-3": "STP-003", "step-4": "STP-004", "step-5": "STP-005" };

/** The panel holding its own grid and selection, as the editor page does. */
function Panel({
  initial, selected, editable = true, diagramName = "Visit",
}: { initial: BlueprintModel; selected: BlueprintSelection; editable?: boolean; diagramName?: string }) {
  const [model, setModel] = useState(initial);
  const [selection, setSelection] = useState<BlueprintSelection | null>(selected);
  return (
    <BlueprintSelectionPanel
      model={model} selection={selection} editable={editable} codes={CODES} markers={{ "step-3": ["PAI-001"] }}
      diagramName={diagramName} onSelect={setSelection} onEdit={(change) => setModel(change)} onRemoveStep={fn()} onOpenStep={fn()}
      renderActor={(id) => <p>{`Actor of ${id}`}</p>}
    />
  );
}

/** Choosing, changing, moving, connecting and removing a stage, lane or step without a pointer. */
const meta: Meta<typeof Panel> = {
  title: "Modules/WorkflowCapture/BlueprintSelectionPanel",
  component: Panel,
  args: { initial: MODEL, selected: { kind: "step", id: "step-3" } },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Panel>;

export const Step: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Marked: PAI-001")).toBeInTheDocument();
    await expect(requiredCaptions(canvasElement)).toEqual(["Name"]);
    const connections = canvas.getByRole("list", { name: "Connections" });
    await expect(within(connections).getByText("To STP-004 Prepare the order")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Remove the connection To STP-004 Prepare the order" }));
    await expect(canvas.queryByRole("list", { name: "Connections" })).not.toBeInTheDocument();
  },
};

export const LaneMovesWithinItsArea: Story = {
  args: { selected: { kind: "lane", id: "lane-backstage_actions" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: "Move up" })).toBeDisabled();
    await expect(canvas.getByRole("button", { name: "Move down" })).toBeDisabled();
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Area" }), "frontstage_actions");
    await expect(canvas.getByRole("button", { name: "Move up" })).toBeEnabled();
  },
};

export const StageMovesAndIsRemoved: Story = {
  args: { selected: { kind: "stage", id: "stage-1" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: "Move left" })).toBeDisabled();
    await userEvent.click(canvas.getByRole("button", { name: "Move right" }));
    await expect(canvas.getByRole("button", { name: "Move left" })).toBeEnabled();
    await userEvent.click(canvas.getByRole("button", { name: "Remove stage" }));
    await expect(canvas.getByRole("combobox", { name: "Selected" })).toHaveValue("");
  },
};

export const ReadOnly: Story = {
  args: { editable: false },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("textbox", { name: "Name" })).not.toBeInTheDocument();
    await expect(canvas.getByText("Message: Order slip")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress
      width={380}
      render={(long) => (
        <Panel
          selected={{ kind: "step", id: "step-3" }} editable={false} diagramName={long ? "Long visit" : "Visit"}
          initial={{
            ...MODEL,
            steps: MODEL.steps.map((s) => ({ ...s, name: long ? STRESS_TEXT.name : s.name })),
            lanes: MODEL.lanes.map((l) => ({ ...l, name: long ? STRESS_TEXT.word : l.name })),
            flows: MODEL.flows.map((f) => ({ ...f, label: long ? STRESS_TEXT.word : f.label })),
          }}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

export const ALaneShowsItsActor: Story = {
  args: { selected: { kind: "lane", id: "lane-backstage_actions" } },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("Actor of lane-backstage_actions")).toBeInTheDocument();
  },
};
