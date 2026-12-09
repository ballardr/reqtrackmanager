import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { STRESS_TEXT, expectStressStable } from "../../testing/stressFixtures";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { TextStress } from "../../testing/TextStress";
import { whenPresent } from "../../testing/whenPresent";
import { BpmnEditorPage } from "./BpmnEditorPage";
import { buildDetail, buildDrawing, buildStep, fakeWorkflowApi, mockSharedReads, PROJECT_ID, WORKFLOW_ID } from "./workflowFixtures";

const ROUTE = withRouter(
  `/projects/${PROJECT_ID}/modules/workflow_capture/${WORKFLOW_ID}/diagrams/diagram-bpmn`,
  "/projects/:projectId/modules/workflow_capture/:workflowId/diagrams/:diagramId",
);

/** The BPMN editor: the canvas, the element menu, the selection panel, undo and redo, and Save. */
const meta: Meta<typeof BpmnEditorPage> = {
  title: "Modules/WorkflowCapture/BpmnEditorPage",
  component: BpmnEditorPage,
  // Auto-save is off so that each story decides when the drawing is stored; `SavesAutomatically` turns it on.
  decorators: [ROUTE, withStatefulAuth(buildUser({ ui_preferences: { "editor-autosave": false } })), withToast()],
  beforeEach: mockSharedReads,
  parameters: { a11y: { test: "error" }, layout: "fullscreen" },
};
export default meta;

type Story = StoryObj<typeof BpmnEditorPage>;

/** Waits for the canvas to draw its six elements, which on a first, cold drawing can take more than a second. */
const drawn = (canvasElement: HTMLElement) =>
  whenPresent(canvasElement, () => (canvasElement.querySelectorAll(".react-flow__node").length === 6 ? true : null));

/** Chooses an element in the selection panel's list, the keyboard route to it. */
async function choose(canvasElement: HTMLElement, name: RegExp) {
  const select = await within(canvasElement).findByRole("combobox", { name: "Selected" });
  const option = within(select).getByRole<HTMLOptionElement>("option", { name });
  await userEvent.selectOptions(select, option.value);
}

async function add(canvasElement: HTMLElement, group: string, type: string) {
  const body = within(document.body);
  await userEvent.click(within(canvasElement).getByRole("button", { name: "Add element" }));
  // The first group is open when the menu opens.
  const parent = await body.findByRole("menuitem", { name: group });
  if (parent.getAttribute("aria-expanded") !== "true") await userEvent.click(parent);
  await userEvent.click(await body.findByRole("menuitem", { name: type }));
}

export const Drawing: Story = {
  args: { client: fakeWorkflowApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { level: 1, name: "Process" })).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /WFL-001/ })).toHaveAttribute(
      "href", `/projects/${PROJECT_ID}/modules/workflow_capture/${WORKFLOW_ID}`,
    );
    await drawn(canvasElement);
    await expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled();
    await expect(canvas.getByRole("button", { name: "Undo" })).toBeDisabled();
  },
};

/** Add, rename, connect and save from the keyboard routes; undo and redo take the changes back and forth. */
export const EditsAndSaves: Story = {
  args: { client: fakeWorkflowApi() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await drawn(canvasElement);
    await add(canvasElement, "Activities", "Service task");
    await expect(canvas.getByRole("combobox", { name: "Type" })).toHaveValue("service_task");
    const name = canvas.getByRole("textbox", { name: "Name" });
    await userEvent.clear(name);
    await userEvent.type(name, "Send the order");
    // Committed outside the event's act scope, which the canvas's later measuring passes would otherwise warn about.
    name.blur();
    await waitFor(() => expect(canvas.getByText("Unsaved changes")).toBeInTheDocument());

    await choose(canvasElement, /^Ordered \(End event\)/);
    const target = canvas.getByRole("combobox", { name: "Connect to" });
    await userEvent.selectOptions(target, within(target).getByRole<HTMLOptionElement>("option", { name: /^Send the order/ }).value);
    await expect(canvas.getByText("Ordered → Send the order")).toBeInTheDocument();

    await userEvent.click(canvas.getByRole("button", { name: "Undo" }));
    await userEvent.click(canvas.getByRole("button", { name: "Redo" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.client?.saveDrawing).toHaveBeenCalledWith(
      expect.anything(), WORKFLOW_ID, "diagram-bpmn",
      expect.objectContaining({ row_version: 3, linked_steps: null, placed: {}, xml: expect.stringContaining('name="Send the order"') }),
    ));
    await expect(await within(document.body).findByText("Diagram saved.")).toBeInTheDocument();
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled());
  },
};

export const AsksAboutLinkedSteps: Story = {
  args: {
    client: fakeWorkflowApi({
      saveDrawing: fn(async (_scope, _workflow, _diagram, values) => {
        if (!values.linked_steps) {
          throw new ApiError(409, "Steps have links.", { code: "steps_in_use", steps: ["STP-002"] });
        }
        return { ...buildDrawing({ row_version: 4 }), xml: values.xml };
      }),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await choose(canvasElement, /^Raise the order \(User task\)/);
    await userEvent.click(canvas.getByRole("button", { name: "Remove from diagram" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    const dialog = within(await body.findByRole("dialog", { name: "Steps with links or comments" }));
    await expect(dialog.getByText(/STP-002/)).toBeInTheDocument();
    await expect(dialog.getByRole("combobox", { name: "Those steps" })).toHaveValue("keep");
    await userEvent.click(dialog.getByRole("button", { name: "Save diagram" }));
    await waitFor(() => expect(args.client?.saveDrawing).toHaveBeenLastCalledWith(
      expect.anything(), WORKFLOW_ID, "diagram-bpmn", expect.objectContaining({ linked_steps: "keep" }),
    ));
  },
};

export const OffersAReloadAfterAConflict: Story = {
  args: {
    client: fakeWorkflowApi({
      saveDrawing: fn(async () => { throw new ApiError(409, "This record was changed by someone else."); }),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("button", { name: "Add element" });
    await add(canvasElement, "Events", "End event");
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await userEvent.click(await canvas.findByRole("button", { name: "Reload diagram" }));
    await waitFor(() => expect(args.client?.drawing).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(canvas.queryByText("Unsaved changes")).not.toBeInTheDocument());
  },
};

export const PlacesAStepThatIsNotDrawn: Story = {
  args: {
    client: fakeWorkflowApi({
      drawing: async () => {
        const base = buildDrawing();
        const off = buildStep({ id: "step-off", unique_code: "STP-009", name: "Chase the supplier", diagram_element_id: null });
        return { ...base, diagram: { ...base.diagram, steps: [...base.diagram.steps, off] } };
      },
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Place STP-009" }));
    await expect(canvas.queryByRole("list", { name: "Steps not on the diagram" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.client?.saveDrawing).toHaveBeenCalledWith(
      expect.anything(), WORKFLOW_ID, "diagram-bpmn",
      expect.objectContaining({ placed: expect.objectContaining({}) }),
    ));
    const [, , , sent] = (args.client?.saveDrawing as ReturnType<typeof fn>).mock.calls[0];
    await expect(Object.values((sent as { placed: Record<string, string> }).placed)).toEqual(["step-off"]);
  },
};

/** A pool and a lane from the element menu, Arrange, and a file once the diagram is saved. */
export const AddsPoolsAndExports: Story = {
  args: { client: fakeWorkflowApi() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    // The file is asked for, not saved to the machine running the test.
    spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    await drawn(canvasElement);
    await add(canvasElement, "Pools and lanes", "Pool");
    await expect(canvas.getByRole("button", { name: "Remove pool" })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Add lane" }));
    await expect(canvas.getByRole("button", { name: "Remove lane" })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Arrange" }));
    await userEvent.click(canvas.getByRole("button", { name: "Export" }));
    await expect(await body.findByRole("menuitem", { name: /Export BPMN file/ })).toBeDisabled();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.client?.saveDrawing).toHaveBeenCalledWith(
      expect.anything(), WORKFLOW_ID, "diagram-bpmn",
      expect.objectContaining({ xml: expect.stringContaining("bpmn:participant") }),
    ));
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled());
    await userEvent.click(canvas.getByRole("button", { name: "Export" }));
    await userEvent.click(await body.findByRole("menuitem", { name: "Export SVG picture" }));
    await waitFor(() => expect(args.client?.diagramFile).toHaveBeenCalledWith(
      expect.anything(), WORKFLOW_ID, "diagram-bpmn", "svg", undefined,
    ));
  },
};

export const ReadOnly: Story = {
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({ revision: { active_version_no: 2, showing: "active" } }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Read-only")).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Add element" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Arrange" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Export" })).toBeEnabled();
    await choose(canvasElement, /^Raise the order \(User task\)/);
    await expect(canvas.queryByRole("textbox", { name: "Name" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Open step" })).toBeInTheDocument();
  },
};

/** With Auto-save on, a change is stored after a pause without a message each time. */
export const SavesAutomatically: Story = {
  decorators: [withStatefulAuth(buildUser({ ui_preferences: { "editor-autosave": true } }))],
  args: { client: fakeWorkflowApi(), autoSaveDelayMs: 50 },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("button", { name: "Add element" });
    await add(canvasElement, "Events", "End event");
    await waitFor(() => expect(args.client?.saveDrawing).toHaveBeenCalledWith(
      expect.anything(), WORKFLOW_ID, "diagram-bpmn", expect.objectContaining({ row_version: 3 }),
    ));
    await waitFor(() => expect(canvas.getByRole("status", { name: "Save status" })).toHaveTextContent(/^Saved /));
    await expect(within(document.body).queryByText("Diagram saved.")).not.toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress
      width={900}
      render={(long) => (
        <BpmnEditorPage
          client={fakeWorkflowApi({
            get: async () => buildDetail({ title: long ? STRESS_TEXT.name : "Order goods" }),
            drawing: async () => {
              const base = buildDrawing({ name: long ? STRESS_TEXT.word : "Process" });
              const off = [1, 2].map((n) => buildStep({
                id: `off-${n}`, unique_code: `STP-01${n}`, name: long ? STRESS_TEXT.name : "Chase", diagram_element_id: null,
              }));
              return { ...base, diagram: { ...base.diagram, steps: [...base.diagram.steps, ...off] } };
            },
          })}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("list", { name: "Steps not on the diagram" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};

/** A lane drawn since the last save has no stored lane yet to hold an actor. */
export const ANewLaneIsSavedBeforeItsActor: Story = {
  args: { client: fakeWorkflowApi() },
  play: async ({ canvasElement }) => {
    await drawn(canvasElement);
    await add(canvasElement, "Pools and lanes", "Lane");
    await expect(await within(canvasElement).findByText("Save the diagram to choose an actor.")).toBeInTheDocument();
  },
};
