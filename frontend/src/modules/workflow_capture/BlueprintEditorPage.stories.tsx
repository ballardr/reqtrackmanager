import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { clickThatCloses } from "../../testing/clickThatCloses";
import { STRESS_TEXT, expectStressStable } from "../../testing/stressFixtures";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { TextStress } from "../../testing/TextStress";
import { clearEditorDrafts, readEditorDraft, writeEditorDraft } from "../../utils/editorDrafts";
import { BlueprintEditorPage } from "./BlueprintEditorPage";
import { modelOfDiagram, renameStage, type BlueprintModel } from "./blueprintModel";
import { diagramDraftKey } from "./diagramEditor";
import { buildBlueprint, buildDetail, fakeWorkflowApi, mockSharedReads, PROJECT_ID, savedBlueprint, WORKFLOW_ID } from "./workflowFixtures";

const ROUTE = withRouter(
  `/projects/${PROJECT_ID}/modules/workflow_capture/${WORKFLOW_ID}/blueprints/diagram-blueprint`,
  "/projects/:projectId/modules/workflow_capture/:workflowId/blueprints/:diagramId",
);
const USER = buildUser({ ui_preferences: { "editor-autosave": false } });
const DRAFT = diagramDraftKey("diagram-blueprint");
const isModel = (value: unknown): value is BlueprintModel => typeof value === "object" && value !== null;

/** The service blueprint editor: the grid, the Add menu, the selection panel, undo and redo, export and saving. */
const meta: Meta<typeof BlueprintEditorPage> = {
  title: "Modules/WorkflowCapture/BlueprintEditorPage",
  component: BlueprintEditorPage,
  // Auto-save is off so that each story decides when the grid is stored; `SavesAutomatically` turns it on.
  decorators: [ROUTE, withStatefulAuth(USER), withToast()],
  beforeEach: () => {
    clearEditorDrafts();
    mockSharedReads();
    return clearEditorDrafts;
  },
  parameters: { a11y: { test: "error" }, layout: "fullscreen" },
};
export default meta;

type Story = StoryObj<typeof BlueprintEditorPage>;

const step = (canvas: ReturnType<typeof within>, name: string) => canvas.findByRole("button", { name: new RegExp(name) });

async function add(canvasElement: HTMLElement, what: "Step" | "Lane" | "Stage") {
  await userEvent.click(within(canvasElement).getByRole("button", { name: "Add" }));
  clickThatCloses(await within(document.body).findByRole("menuitem", { name: what }));
}

export const Grid: Story = {
  args: { client: fakeWorkflowApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { level: 1, name: "Visit" })).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /WFL-001/ })).toHaveAttribute(
      "href", `/projects/${PROJECT_ID}/modules/workflow_capture/${WORKFLOW_ID}`,
    );
    await expect(canvas.getByRole("button", { name: "Lane Frontstage actions" })).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Stage Order" })).toBeInTheDocument();
    for (const line of ["Line of interaction", "Line of visibility", "Line of internal interaction"]) {
      await expect(canvas.getByText(line)).toBeInTheDocument();
    }
    await expect(await step(canvas, "Take the order, PAI-001")).toBeInTheDocument();
    await expect(await step(canvas, "Prepare the order, fail point")).toBeInTheDocument();
    await expect(within(canvas.getByRole("list", { name: "Steps not on the grid" })).getByText(/Print a receipt/)).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled();
    await expect(canvas.getByRole("button", { name: "Undo" })).toBeDisabled();
    await expect(canvas.getByRole("status", { name: "Save status" })).toHaveTextContent("No unsaved changes");
  },
};

/** The arrow keys move a selected step from cell to cell; it keeps the focus, its code and its connections. */
export const MovesAStepFromTheKeyboard: Story = {
  args: { client: fakeWorkflowApi() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const greet = await step(canvas, "STP-002 Greet the customer, Frontstage actions lane, Arrive stage");
    greet.focus();
    // An unselected step is not moved: the arrow keys scroll.
    await userEvent.keyboard("{ArrowRight}");
    await expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.keyboard("{Enter}{ArrowRight}");
    await expect(await step(canvas, "STP-002 Greet the customer, Frontstage actions lane, Order stage")).toHaveFocus();
    await userEvent.keyboard("{ArrowDown}{ArrowDown}");
    await expect(await step(canvas, "STP-002 Greet the customer, Backstage actions lane, Order stage")).toHaveFocus();
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.client?.saveBlueprint).toHaveBeenCalledWith(
      expect.anything(), WORKFLOW_ID, "diagram-blueprint",
      expect.objectContaining({
        row_version: 3, linked_steps: null,
        steps: expect.arrayContaining([expect.objectContaining({ ref: "step-2", lane_ref: "lane-backstage_actions", stage_ref: "stage-2" })]),
        flows: expect.arrayContaining([expect.objectContaining({ ref: "flow-1", source_ref: "step-1", target_ref: "step-2" })]),
      }),
    ));
    await expect(await within(document.body).findByText("Diagram saved.")).toBeInTheDocument();
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled());
  },
};

export const AddsConnectsAndUndoes: Story = {
  args: { client: fakeWorkflowApi() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await step(canvas, "Walk in");
    await add(canvasElement, "Stage");
    await add(canvasElement, "Lane");
    await add(canvasElement, "Step");
    const name = canvas.getByRole("textbox", { name: "Name" });
    await userEvent.clear(name);
    await userEvent.type(name, "Wipe the table{Enter}");
    // The field keeps the focus after Enter, so the keyboard carries on from where it was.
    await expect(canvas.getByRole("textbox", { name: "Name" })).toHaveFocus();
    const target = canvas.getByRole("combobox", { name: "Connect to" });
    await userEvent.selectOptions(target, within(target).getByRole<HTMLOptionElement>("option", { name: /Walk in/ }).value);
    await expect(within(canvas.getByRole("list", { name: "Connections" })).getByText("To STP-001 Walk in")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Undo" }));
    await expect(canvas.queryByRole("list", { name: "Connections" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Redo" }));
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.client?.saveBlueprint).toHaveBeenCalled());
    const sent = (args.client?.saveBlueprint as ReturnType<typeof fn>).mock.calls[0][3];
    await expect(sent.stages).toHaveLength(4);
    await expect(sent.lanes).toHaveLength(6);
    await expect(sent.steps.find((s: { name: string }) => s.name === "Wipe the table").ref).toMatch(/^new:/);
  },
};

/** A step taken off the grid is listed beside it and can be placed again. */
export const PlacesAStepThatIsOffTheGrid: Story = {
  args: { client: fakeWorkflowApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Place STP-005" }));
    await expect(await step(canvas, "Print a receipt, Physical evidence lane, Arrive stage")).toBeInTheDocument();
    await expect(canvas.queryByRole("list", { name: "Steps not on the grid" })).not.toBeInTheDocument();
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Lane" }), "");
    await expect(canvas.getByRole("list", { name: "Steps not on the grid" })).toBeInTheDocument();
  },
};

/** With Auto-save on the grid is stored after a pause, and what is selected and focused stays so under its real id. */
export const SavesAutomatically: Story = {
  decorators: [withStatefulAuth(buildUser({ ui_preferences: { "editor-autosave": true } }))],
  args: { client: fakeWorkflowApi(), autoSaveDelayMs: 50 },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await step(canvas, "Walk in");
    await add(canvasElement, "Step");
    await waitFor(() => expect(args.client?.saveBlueprint).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(canvas.getByRole("status", { name: "Save status" })).toHaveTextContent(/^Saved /));
    await expect(canvas.getByRole("button", { name: /Step 6/ })).toHaveAttribute("aria-pressed", "true");
    await expect(canvas.queryByRole("button", { name: "Discard changes" })).not.toBeInTheDocument();
    await expect(within(document.body).queryByText("Diagram saved.")).not.toBeInTheDocument();
    await expect(readEditorDraft(USER.id, DRAFT, isModel)).toBeNull();
  },
};

/** With Auto-save off, changes are kept in the browser until Save, and Discard changes puts the saved content back. */
export const KeepsADraftAndDiscardsIt: Story = {
  args: { client: fakeWorkflowApi() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await step(canvas, "Walk in");
    await add(canvasElement, "Stage");
    await expect(canvas.getByRole("status", { name: "Save status" })).toHaveTextContent("Unsaved changes kept in this browser");
    await waitFor(() => expect(readEditorDraft(USER.id, DRAFT, isModel)?.value.stages).toHaveLength(4));
    await expect(args.client?.saveBlueprint).not.toHaveBeenCalled();
    await userEvent.click(canvas.getByRole("button", { name: "Discard changes" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Discard your changes?" }));
    clickThatCloses(dialog.getByRole("button", { name: "Discard changes" }));
    await waitFor(() => expect(canvas.queryByRole("button", { name: "Stage Stage 4" })).not.toBeInTheDocument());
    await waitFor(() => expect(readEditorDraft(USER.id, DRAFT, isModel)).toBeNull());
  },
};

const renamedDraft = (baseVersion: number) => () => {
  const value = renameStage(modelOfDiagram(buildBlueprint().diagram), "stage-1", "Queue");
  writeEditorDraft(USER.id, DRAFT, { baseVersion, value });
};

export const RestoresABrowserDraft: Story = {
  args: { client: fakeWorkflowApi() },
  beforeEach: renamedDraft(3),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("button", { name: "Stage Queue" })).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Save" })).toBeEnabled();
  },
};

/** A draft made against an earlier version is shown but not saved over the newer one. */
export const ADraftBehindTheStoredVersion: Story = {
  args: { client: fakeWorkflowApi() },
  beforeEach: renamedDraft(1),
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("button", { name: "Stage Queue" })).toBeInTheDocument();
    await expect(canvas.getByRole("status", { name: "Save status" })).toHaveTextContent("Not saved: the diagram was changed by someone else");
    await expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.click(canvas.getByRole("button", { name: "Reload diagram" }));
    await expect(await canvas.findByRole("button", { name: "Stage Arrive" })).toBeInTheDocument();
    await expect(args.client?.saveBlueprint).not.toHaveBeenCalled();
    await expect(readEditorDraft(USER.id, DRAFT, isModel)).toBeNull();
  },
};

export const AsksAboutLinkedSteps: Story = {
  args: {
    client: fakeWorkflowApi({
      saveBlueprint: fn(async (_scope, _workflow, _diagram, values) => {
        if (!values.linked_steps) throw new ApiError(409, "Steps have links.", { code: "steps_in_use", steps: ["STP-003"] });
        return savedBlueprint(values, values.row_version + 1);
      }),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const take = await step(canvas, "Take the order");
    take.focus();
    await userEvent.keyboard("{Enter}{Delete}");
    await expect(canvas.queryByRole("button", { name: /Take the order/ })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Steps with links or comments" }));
    await expect(dialog.getByText(/STP-003/)).toBeInTheDocument();
    clickThatCloses(dialog.getByRole("button", { name: "Save diagram" }));
    await waitFor(() => expect(args.client?.saveBlueprint).toHaveBeenLastCalledWith(
      expect.anything(), WORKFLOW_ID, "diagram-blueprint", expect.objectContaining({ linked_steps: "keep" }),
    ));
  },
};

export const ReadOnly: Story = {
  args: {
    client: fakeWorkflowApi({
      capabilities: async () => ({
        manage_workflows: false, manage_steps: false, approve_workflows: false, approval_required: false, publish_workflows: false,
      }),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Read-only")).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Add" })).not.toBeInTheDocument();
    const take = await step(canvas, "Take the order");
    take.focus();
    await userEvent.keyboard("{Enter}{ArrowRight}{Delete}");
    await expect(canvas.getByRole("button", { name: /Take the order, PAI-001, Frontstage actions lane, Order stage/ })).toBeInTheDocument();
    await expect(canvas.queryByRole("textbox", { name: "Name" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Open step" })).toBeInTheDocument();
    await expect(args.client?.saveBlueprint).not.toHaveBeenCalled();
  },
};

export const ExportsThePicture: Story = {
  args: { client: fakeWorkflowApi() },
  beforeEach: () => {
    spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await step(canvas, "Walk in");
    await userEvent.click(canvas.getByRole("button", { name: "Export" }));
    await expect(await body.findByRole("menuitem", { name: /PNG/ })).toBeInTheDocument();
    await expect(body.queryByRole("menuitem", { name: /BPMN/ })).not.toBeInTheDocument();
    clickThatCloses(body.getByRole("menuitem", { name: /SVG/ }));
    await waitFor(() => expect(args.client?.diagramFile).toHaveBeenCalled());
  },
};

export const LongText: Story = {
  // A word wrapped over two lines, or cut short with an ellipsis, cannot equal the words of the accessible name,
  // which carries the whole text; the rule reports that as a mismatch.
  parameters: { a11y: { config: { rules: [{ id: "label-content-name-mismatch", enabled: false }] } } },
  render: () => (
    <TextStress
      width={900}
      render={(long) => (
        <BlueprintEditorPage
          client={fakeWorkflowApi({
            get: async () => buildDetail({ title: long ? STRESS_TEXT.name : "Order goods" }),
            blueprint: async () => {
              const base = buildBlueprint({ name: long ? STRESS_TEXT.word : "Visit" });
              const diagram = base.diagram;
              return {
                ...base,
                diagram: {
                  ...diagram,
                  lanes: diagram.lanes.map((lane, at) => ({ ...lane, name: long && at < 2 ? STRESS_TEXT.name : lane.name })),
                  stages: diagram.stages.map((stage, at) => ({ ...stage, name: long && at < 2 ? STRESS_TEXT.word : stage.name })),
                  steps: [
                    ...diagram.steps.map((s) => ({ ...s, name: long ? STRESS_TEXT.name : s.name })),
                    { ...diagram.steps[4], id: "step-6", unique_code: "STP-006", name: long ? STRESS_TEXT.word : "File it" },
                  ],
                },
              };
            },
          })}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("list", { name: "Steps not on the grid" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};

/** A stored lane's actor is saved as it is chosen, and the grid writes it as the workflow's setting says. */
export const NamesALanesActor: Story = {
  args: {
    client: fakeWorkflowApi({ blueprint: fn(async () => buildBlueprint({ lane_label: "name_and_actor" })) }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Lane Frontstage actions" }));
    const actor = await canvas.findByRole("combobox", { name: "Actor" });
    await waitFor(() => expect(actor).toBeEnabled());
    await userEvent.selectOptions(actor, "persona:persona-1");
    await waitFor(() => expect(args.client?.setLaneActor).toHaveBeenCalled());
    await expect(await canvas.findByRole("button", { name: "Lane Frontstage actions (Field pilot)" })).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /Field pilot/ })).toBeInTheDocument();
  },
};
