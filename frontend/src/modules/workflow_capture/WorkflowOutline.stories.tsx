import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { WorkflowOutline } from "./WorkflowOutline";
import {
  buildActor, buildBlueprint, buildCall, buildDiagram, buildStep, fakeWorkflowApi, LOCKED_CALL, USED_BY, WORKFLOW_ID,
} from "./workflowFixtures";

const SCOPE = { kind: "org" as const, organizationId: "org-1" };

/** The written outline of a diagram, read-only and as its editor. */
const meta: Meta<typeof WorkflowOutline> = {
  title: "Modules/WorkflowCapture/WorkflowOutline",
  component: WorkflowOutline,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: { diagram: buildDiagram(), scope: SCOPE },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof WorkflowOutline>;

/** An author's means of editing, over a fake API. */
function editing(client = fakeWorkflowApi()) {
  return { client, scope: SCOPE, workflowId: WORKFLOW_ID, structure: true, steps: true, onChanged: fn() };
}

async function choose(canvasElement: HTMLElement, menu: string, item: string) {
  await userEvent.click(within(canvasElement).getByRole("button", { name: menu }));
  await userEvent.click(within(document.body).getByRole("menuitem", { name: item }));
}

export const StepsLanesAndConnections: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = canvas.getByRole("table", { name: "Steps of Outline" });
    await expect(within(table).getByText("User task")).toBeInTheDocument();
    await expect(within(table).getByText("Manual task")).toBeInTheDocument();
    await expect(within(table).getAllByText("Pilot")).toHaveLength(2);
    await expect(canvas.getByRole("list", { name: "Connections of Outline" })).toHaveTextContent(
      "Plan the flight → Fly the pattern · Plan agreed",
    );
    await expect(canvas.getByText("Written")).toBeInTheDocument();
  },
};

/** A lane shows its actor, and its dialog changes the choice. An organisation record has no page to link to. */
export const LaneActors: Story = {
  args: {
    diagram: buildDiagram({
      lanes: [{ id: "lane-1", name: "Pilot", kind: "lane", position: 0, diagram_element_id: null, area: null, actor: buildActor() }],
    }),
    editing: editing(),
  },
  play: async ({ args, canvasElement }) => {
    const lanes = within(canvasElement).getByRole("list", { name: "Lanes of Outline" });
    await expect(within(lanes).getByText(/Persona: .*PER-001 Field pilot/)).toBeInTheDocument();
    await expect(within(lanes).queryByRole("link")).not.toBeInTheDocument();
    await choose(canvasElement, "Actions for lane Pilot", "Edit lane");
    const form = within(await within(document.body).findByRole("dialog", { name: "Edit lane" }));
    const actor = form.getByRole("combobox", { name: "Actor" });
    await waitFor(() => expect(actor).toBeEnabled());
    await expect(actor).toHaveValue("persona:persona-1");
    await userEvent.selectOptions(actor, "");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.editing?.client.setLaneActor).toHaveBeenCalledWith(
      SCOPE, WORKFLOW_ID, "diagram-1", "lane-1", null,
    ));
  },
};

/** A BPMN diagram links to its drawing, marks a step that is not on it and has no lanes. */
export const OfABpmnDiagram: Story = {
  args: {
    diagram: buildDiagram({
      kind: "bpmn", lanes: [], flows: [],
      steps: [
        buildStep({ diagram_element_id: "Task_1", lane_id: null, lane_name: null }),
        buildStep({ id: "step-2", unique_code: "STP-002", name: "Fly the pattern", lane_id: null, lane_name: null, diagram_element_id: null }),
      ],
    }),
    drawingPath: "/drawing",
    editing: editing(),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("link", { name: "Open diagram" })).toHaveAttribute("href", "/drawing");
    await expect(canvas.getAllByText("Not on the diagram")).toHaveLength(1);
    await expect(canvas.queryByRole("heading", { name: /^Lanes/ })).not.toBeInTheDocument();
  },
};

export const ExportsABpmnDiagram: Story = {
  args: { diagram: buildDiagram({ kind: "bpmn", lanes: [] }), onExport: fn() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Diagram actions for Outline" }));
    const body = within(document.body);
    await expect(body.getByRole("menuitem", { name: "Export" })).toHaveAttribute("aria-expanded", "true");
    await userEvent.click(await body.findByRole("menuitem", { name: "PNG picture" }));
    await expect(args.onExport).toHaveBeenCalledWith("png");
  },
};

export const OffersConversionOfAWrittenDiagram: Story = {
  args: { editing: editing(), onExport: fn() },
  play: async ({ canvasElement }) => {
    await choose(canvasElement, "Diagram actions for Outline", "Convert to BPMN");
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Convert to BPMN" }));
    await userEvent.click(dialog.getByRole("button", { name: "Close" }));
    // Only a BPMN diagram has files.
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Diagram actions for Outline" }));
    await expect(within(document.body).queryByRole("menuitem", { name: "Export" })).not.toBeInTheDocument();
  },
};

export const MarksTheSelectedStep: Story = {
  args: { highlightStepId: "step-2" },
  play: async ({ canvasElement }) => {
    const row = within(canvasElement).getByText("Fly the pattern", { selector: ".cell-text" }).closest("tr")!;
    await expect(within(row).getByText("Selected step")).toBeInTheDocument();
  },
};

export const NoSteps: Story = {
  args: { diagram: buildDiagram({ steps: [], flows: [] }) },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("This diagram has no steps.")).toBeInTheDocument();
    await expect(within(canvasElement).queryByRole("heading", { name: "Connections" })).not.toBeInTheDocument();
  },
};

/** A service blueprint lists its stages, marks a step off the grid and exports pictures only. */
export const OfAServiceBlueprint: Story = {
  args: { diagram: buildBlueprint().diagram, drawingPath: "/blueprint", editing: editing(), onExport: fn() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await expect(canvas.getByRole("link", { name: "Open diagram" })).toHaveAttribute("href", "/blueprint");
    await expect(canvas.getAllByText("Not on the grid")).toHaveLength(1);
    await expect(canvas.getByRole("heading", { name: /^Stages/ })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Diagram actions for Visit" }));
    await expect(body.queryByRole("menuitem", { name: "Convert to BPMN" })).not.toBeInTheDocument();
    await expect(body.queryByRole("menuitem", { name: /BPMN XML/ })).not.toBeInTheDocument();
    await userEvent.click(await body.findByRole("menuitem", { name: "SVG picture" }));
    await expect(args.onExport).toHaveBeenCalledWith("svg");
    await userEvent.click(canvas.getByRole("button", { name: "New stage" }));
    const form = within(await body.findByRole("dialog", { name: "New stage" }));
    await userEvent.type(form.getByRole("textbox", { name: "Stage name" }), "Leave");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.editing!.client.addStage).toHaveBeenCalledWith(SCOPE, WORKFLOW_ID, "diagram-blueprint", "Leave"));
    await choose(canvasElement, "Actions for stage Arrive", "Move right");
    await waitFor(() => expect(args.editing!.client.updateStage).toHaveBeenCalled());
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress
      width={900}
      render={(long) => (
        <WorkflowOutline
          scope={SCOPE}
          editing={editing()}
          diagram={buildDiagram({
            id: long ? "diagram-long" : "diagram-short", name: long ? "Long text outline" : "Outline",
            lanes: [{ id: "lane-1", name: long ? STRESS_TEXT.word : "Pilot", kind: "lane", position: 0, diagram_element_id: null, area: null, actor: buildActor({ name: long ? STRESS_TEXT.word : "Field pilot" }) }],
            steps: [1, 2].map((n) => buildStep({
              id: `step-${n}`, unique_code: `STP-00${n}`, position: n - 1,
              name: long ? STRESS_TEXT.name : "Plan", lane_name: long ? STRESS_TEXT.word : "Pilot",
              step_type: "blueprint_step",
              call: buildCall({ title: long ? STRESS_TEXT.name : "Check", diagram_name: long ? STRESS_TEXT.word : "Main" }),
            })),
            used_by: {
              hidden: 1,
              callers: [1, 2].map((n) => ({
                ...USED_BY.callers[0], step_id: `caller-${n}`, title: long ? STRESS_TEXT.word : "Check",
                step_name: long ? STRESS_TEXT.name : "Inspect",
              })),
            },
            flows: [{
              id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence",
              label: long ? STRESS_TEXT.word : "Agreed", diagram_element_id: null,
            }],
            kind: "service_blueprint",
            stages: [1, 2].map((n) => ({ id: `stage-${n}`, name: long ? STRESS_TEXT.name : "Arrive", position: n - 1 })),
          })}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

export const AddsAStep: Story = {
  args: { editing: editing() },
  play: async ({ args, canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "New step" }));
    const form = within(await within(document.body).findByRole("dialog", { name: "New step" }));
    await userEvent.type(form.getByRole("textbox", { name: "Step name" }), "Land");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.editing!.client.addStep).toHaveBeenCalledWith(
      SCOPE, WORKFLOW_ID, "diagram-1", expect.objectContaining({ name: "Land" }), undefined,
    ));
    await expect(args.editing!.onChanged).toHaveBeenCalled();
  },
};

/** Reordering is by menu, so it needs no pointer; the first step cannot move up. */
export const ReordersSteps: Story = {
  args: { editing: editing() },
  play: async ({ args, canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Actions for STP-001" }));
    const menu = within(document.body).getByRole("menu");
    await expect(within(menu).queryByRole("menuitem", { name: "Move up" })).not.toBeInTheDocument();
    await userEvent.click(within(menu).getByRole("menuitem", { name: "Move down" }));
    await waitFor(() => expect(args.editing!.client.updateStep).toHaveBeenCalledWith(SCOPE, "step-1", 1, { position: 1 }));
  },
};

/** A table sorted by another column offers no move: the row would not go where it appears to. */
export const NoMoveWhileSortedByName: Story = {
  args: { editing: editing() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(within(canvas.getByRole("table")).getByRole("button", { name: "Name" }));
    await userEvent.click(canvas.getByRole("button", { name: "Actions for STP-001" }));
    await expect(within(document.body).queryByRole("menuitem", { name: /Move/ })).not.toBeInTheDocument();
  },
};

export const DeletingALinkedStepAsksAgain: Story = {
  args: {
    editing: editing(fakeWorkflowApi({
      removeStep: fn(async (_scope, _id, deleteLinks) => {
        if (!deleteLinks) {
          throw new ApiError(409, "Steps in use", { code: "steps_in_use", message: "Steps in use", steps: ["STP-002"] });
        }
      }),
    })),
  },
  play: async ({ args, canvasElement }) => {
    const body = within(document.body);
    await choose(canvasElement, "Actions for STP-002", "Delete step");
    await userEvent.click(within(await body.findByRole("dialog")).getByRole("button", { name: "Delete step" }));
    await userEvent.click(await body.findByRole("button", { name: "Delete and remove links" }));
    await waitFor(() => expect(args.editing!.client.removeStep).toHaveBeenLastCalledWith(SCOPE, "step-2", true));
  },
};

export const AddsAndRemovesLanesAndConnections: Story = {
  args: { editing: editing() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(canvas.getByRole("button", { name: "New lane" }));
    const lane = within(await body.findByRole("dialog", { name: "New lane" }));
    await userEvent.type(lane.getByRole("textbox", { name: "Lane name" }), "Reviewer");
    await userEvent.click(lane.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.editing!.client.addLane).toHaveBeenCalledWith(
      SCOPE, WORKFLOW_ID, "diagram-1", { name: "Reviewer", kind: "lane" },
    ));
    await choose(canvasElement, "Actions for connection Plan the flight → Fly the pattern", "Delete connection");
    await userEvent.click(within(await body.findByRole("dialog")).getByRole("button", { name: "Delete connection" }));
    await waitFor(() => expect(args.editing!.client.removeFlow).toHaveBeenCalledWith(
      SCOPE, WORKFLOW_ID, "diagram-1", "flow-1",
    ));
  },
};

export const OpensAStep: Story = {
  args: { onOpenStep: fn() },
  play: async ({ args, canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: /STP-002/ }));
    await expect(args.onOpenStep).toHaveBeenCalledWith("step-2");
  },
};

/** What each step calls and which steps call the diagram; a diagram the viewer cannot open is not named. */
export const CallsAndCallers: Story = {
  args: {
    diagram: buildDiagram({
      steps: [
        buildStep({ step_type: "call_activity", call: buildCall() }),
        buildStep({ id: "step-2", unique_code: "STP-002", position: 1, step_type: "call_activity", call: LOCKED_CALL }),
      ],
      used_by: USED_BY,
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("link", { name: /Check the aircraft · Pre-flight checks/ })).toHaveAttribute(
      "href", `/projects/project-1/modules/workflow_capture/workflow-2?diagram=diagram-called&from=${WORKFLOW_ID}`,
    );
    await expect(canvas.getByText("A diagram that is not available to you")).toBeInTheDocument();
    const callers = canvas.getByRole("list", { name: "Callers of Outline" });
    await expect(within(callers).getByRole("link", { name: /Inspect before flight/ })).toHaveAttribute(
      "href", "/projects/project-1/modules/workflow_capture/workflow-2?step=step-9",
    );
    await expect(canvas.getByText(/1 step in workflows you cannot open calls this diagram/)).toBeInTheDocument();
  },
};

/** A call activity is given a diagram to call in its own form. */
export const ChoosesWhatAStepCalls: Story = {
  args: { editing: editing(), diagram: buildDiagram({ steps: [buildStep({ step_type: "call_activity" })] }) },
  play: async ({ args, canvasElement }) => {
    await choose(canvasElement, "Actions for STP-001", "Edit step");
    const form = within(await within(document.body).findByRole("dialog", { name: /^Edit / }));
    const calls = form.getByRole("combobox", { name: "Calls" });
    await waitFor(() => expect(calls).toBeEnabled());
    await userEvent.selectOptions(calls, "diagram-called");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.editing!.client.updateStep).toHaveBeenCalledWith(
      SCOPE, "step-1", 1, expect.objectContaining({ called_diagram_id: "diagram-called" }),
    ));
  },
};
