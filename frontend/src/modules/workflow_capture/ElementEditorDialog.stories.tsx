import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { ElementEditorDialog } from "./ElementEditorDialog";
import { EditorHost } from "./EditorHost";
import { expectEditorFits } from "./editorFits";
import type { WorkflowContent } from "./types";
import type { ViewSelection } from "./viewSelection";
import {
  buildBlueprintContent, buildBpmnContent, buildContent, buildDetail, buildStep, fakeWorkflowApi, PROJECT_ID,
} from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };
const body = () => within(document.body);

interface HostArgs {
  content: WorkflowContent;
  editable: boolean;
  selection: ViewSelection;
}

/** The dialog over a real editor, with the page's own selection and unsaved state shown beside it, as the views keep them. */
function Host({ content, editable, selection: first }: HostArgs) {
  const [selection, setSelection] = useState<ViewSelection | null>(first);
  const [open, setOpen] = useState(true);
  const client = fakeWorkflowApi();
  const workflow = buildDetail({ content });
  return (
    <EditorHost client={client} scope={SCOPE} workflow={workflow}>
      {(editor, edited) => (
        <>
          <p>{editor.dirty ? "Unsaved changes" : "No changes"}</p>
          <p>{open ? "Dialog open" : "Dialog closed"}</p>
          <p>{selection ? "Selected" : "Nothing selected"}</p>
          <ul aria-label="Step names">{edited.steps.map((s) => <li key={s.id}>{s.name}</li>)}</ul>
          {open && selection && (
            <ElementEditorDialog
              content={edited} editor={editor} editable={editable} client={client} scope={SCOPE} workflow={workflow}
              codeOf={(code) => code} selection={selection} onSelect={setSelection} showAreas onClose={() => setOpen(false)}
            />
          )}
        </>
      )}
    </EditorHost>
  );
}

/** The dialog that edits an element opened on a diagram: staged edits, its menu, Save and Close, and movable by its header. */
const meta: Meta<typeof Host> = {
  title: "Modules/WorkflowCapture/ElementEditorDialog",
  component: Host,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: { content: buildBpmnContent(), editable: true, selection: { kind: "step", id: "step-2" } },
  beforeEach: () => { window.sessionStorage.clear(); },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Host>;

const dialogOf = async (name: RegExp) => within(await body().findByRole("dialog", { name }));

/** A step's fields change a staged copy: the page has no change until Save, which stores them as one change and closes. */
export const AStepIsChangedAndSaved: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await dialogOf(/^Edit step: Check the record/);
    await expect(dialog.getByRole("heading", { name: /STP-002.*Check the record/ })).toBeInTheDocument();
    await expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
    const name = dialog.getByRole("textbox", { name: /^Name/ });
    await expect(name).toHaveFocus();
    await userEvent.clear(name);
    await userEvent.type(name, "Check the chart");
    await expect(canvas.getByText("No changes")).toBeInTheDocument();
    await expect(dialog.getByRole("button", { name: "Save" })).toBeEnabled();
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(await canvas.findByText("Dialog closed")).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
    await expect(within(canvas.getByRole("list", { name: "Step names" })).getByText("Check the chart")).toBeInTheDocument();
  },
};

/** Close with a change asks first; Keep editing returns to it and Discard leaves the page unchanged. */
export const ClosingWithChangesAsksFirst: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await dialogOf(/^Edit step/);
    await userEvent.type(dialog.getByRole("textbox", { name: /^Name/ }), " again");
    await userEvent.click(dialog.getByRole("button", { name: "Close" }));
    const ask = within(await body().findByRole("dialog", { name: "Discard unsaved changes?" }));
    await userEvent.click(ask.getByRole("button", { name: "Keep editing" }));
    await expect(await body().findByRole("dialog", { name: /^Edit step/ })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(await within(await body().findByRole("dialog", { name: "Discard unsaved changes?" })).findByRole("button", { name: "Discard changes" }));
    await expect(await canvas.findByText("Dialog closed")).toBeInTheDocument();
    await expect(canvas.getByText("No changes")).toBeInTheDocument();
  },
};

/** Close with nothing changed closes at once. */
export const ClosingWithNothingChangedDoesNotAsk: Story = {
  play: async ({ canvasElement }) => {
    const dialog = await dialogOf(/^Edit step/);
    await userEvent.click(dialog.getByRole("button", { name: "Close" }));
    await expect(await within(canvasElement).findByText("Dialog closed")).toBeInTheDocument();
  },
};

/** A required name that is emptied makes Save unavailable until a name is typed again. */
export const AnEmptyNameBlocksSave: Story = {
  play: async () => {
    const dialog = await dialogOf(/^Edit step/);
    const name = dialog.getByRole("textbox", { name: /^Name/ });
    await userEvent.clear(name);
    await expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.type(name, "A name");
    await expect(dialog.getByRole("button", { name: "Save" })).toBeEnabled();
  },
};

/** The step's connections are edited in the dialog and stored by its Save. */
export const AStepChangesItsConnections: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await dialogOf(/^Edit step/);
    await expect(dialog.getByRole("group", { name: /^Comes from/ })).toBeInTheDocument();
    await expect(dialog.getByRole("group", { name: /^Goes to/ })).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Add a step this one goes to" }));
    const goesTo = within(dialog.getByRole("list", { name: /^Goes to/ }));
    await userEvent.selectOptions(goesTo.getAllByRole("combobox", { name: /^Step/ }).slice(-1)[0], "step-3");
    await expect(canvas.getByText("No changes")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(canvas.getByText("Unsaved changes")).toBeInTheDocument());
  },
};

/** Delete step is in the menu and asks first; confirming stores the deletion at once and closes the dialog. */
export const DeletingTheStep: Story = {
  args: { selection: { kind: "step", id: "step-6" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await dialogOf(/^Edit step/);
    await userEvent.click(dialog.getByRole("button", { name: "Actions for step Analyse the sample" }));
    await userEvent.click(body().getByRole("menuitem", { name: "Delete step" }));
    await userEvent.click(within(await body().findByRole("dialog", { name: "Delete this step?" })).getByRole("button", { name: "Delete step" }));
    await expect(await canvas.findByText("Dialog closed")).toBeInTheDocument();
    await expect(canvas.getByText("Nothing selected")).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
    await expect(within(canvas.getByRole("list", { name: "Step names" })).queryByText("Analyse the sample")).not.toBeInTheDocument();
  },
};

/** A confirmation opened from the dialog stacks above it; cancelling it leaves the dialog and what was typed in place. */
export const AConfirmationStacksAboveTheDialog: Story = {
  play: async () => {
    const dialog = await dialogOf(/^Edit step/);
    await userEvent.type(dialog.getByRole("textbox", { name: /^Name/ }), " again");
    await userEvent.click(dialog.getByRole("button", { name: "Actions for step Check the record" }));
    await userEvent.click(body().getByRole("menuitem", { name: "Delete step" }));
    await body().findByRole("dialog", { name: "Delete this step?" });
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(body().queryByRole("dialog", { name: "Delete this step?" })).not.toBeInTheDocument());
    await expect(dialog.getByRole("textbox", { name: /^Name/ })).toHaveValue("Check the record again");
  },
};

/** A connection's label is changed and saved; the connection is titled by its two ends. */
export const AConnectionIsChangedAndSaved: Story = {
  args: { selection: { kind: "flow", id: "flow-1" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await dialogOf(/^Edit connection: Examine the patient/);
    await expect(dialog.getByRole("heading", { name: /Connection.*Examine the patient.*Analyse the sample/ })).toBeInTheDocument();
    const label = dialog.getByRole("textbox", { name: "Label" });
    await userEvent.clear(label);
    await userEvent.type(label, "Specimen");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(await canvas.findByText("Dialog closed")).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** A connection is deleted from the menu, after a confirmation. */
export const AConnectionIsDeleted: Story = {
  args: { selection: { kind: "flow", id: "flow-1" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await dialogOf(/^Edit connection/);
    await userEvent.click(dialog.getByRole("button", { name: /^Actions for connection/ }));
    await userEvent.click(body().getByRole("menuitem", { name: "Delete connection" }));
    await userEvent.click(within(await body().findByRole("dialog", { name: "Delete this connection?" })).getByRole("button", { name: "Delete connection" }));
    await expect(await canvas.findByText("Dialog closed")).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** An implied connection is read-only until it is made explicit, which stores it and opens the new connection. */
export const AnImpliedConnectionCanBeMadeExplicit: Story = {
  args: { selection: { kind: "implied", id: "implied-step-1-step-2" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await dialogOf(/^Edit connection/);
    await expect(dialog.getByText("Implied")).toBeInTheDocument();
    await expect(dialog.queryByRole("textbox", { name: "Label" })).not.toBeInTheDocument();
    await expect(dialog.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Make explicit" }));
    await waitFor(() => expect(canvas.getByText("Unsaved changes")).toBeInTheDocument());
    const next = await dialogOf(/^Edit connection/);
    await expect(await next.findByRole("textbox", { name: "Label" })).toBeInTheDocument();
    await expect(next.queryByText("Implied")).not.toBeInTheDocument();
  },
};

/** A lane is renamed; a name its pool already has is explained and blocks Save. */
export const ALaneNameThatRepeatsBlocksSave: Story = {
  args: { selection: { kind: "lane", id: "lane-2" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await dialogOf(/^Edit lane: Doctor/);
    const name = dialog.getByRole("textbox", { name: /^Name/ });
    await userEvent.clear(name);
    await userEvent.type(name, "Nurse");
    await expect(await dialog.findByText(/A lane named "Nurse" already exists in this pool/)).toBeInTheDocument();
    await expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.clear(name);
    await userEvent.type(name, "Physician");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(await canvas.findByText("Dialog closed")).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** A lane is deleted from the menu, after a confirmation that says what happens to its steps. */
export const ALaneIsDeleted: Story = {
  args: { selection: { kind: "lane", id: "lane-2" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await dialogOf(/^Edit lane/);
    await userEvent.click(dialog.getByRole("button", { name: "Actions for lane Doctor" }));
    await expect(body().queryByRole("menuitem", { name: "Add lane" })).not.toBeInTheDocument();
    await expect(body().queryByRole("menuitem", { name: /Move (up|down)/ })).not.toBeInTheDocument();
    await userEvent.click(body().getByRole("menuitem", { name: "Delete lane" }));
    const confirm = within(await body().findByRole("dialog", { name: "Delete this lane?" }));
    await expect(confirm.getByText(/continue from the step above/)).toBeInTheDocument();
    await userEvent.click(confirm.getByRole("button", { name: "Delete lane" }));
    await expect(await canvas.findByText("Dialog closed")).toBeInTheDocument();
  },
};

/** A pool's menu adds a lane to it at once and says so; the dialog stays open. */
export const APoolOffersAddLane: Story = {
  args: { selection: { kind: "lane", id: "pool-1" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await dialogOf(/^Edit pool: Clinic/);
    await userEvent.click(dialog.getByRole("button", { name: "Actions for pool Clinic" }));
    await userEvent.click(body().getByRole("menuitem", { name: "Add lane" }));
    await waitFor(() => expect(canvas.getByText("Unsaved changes")).toBeInTheDocument());
    await expect(await body().findByText("A lane was added to Clinic.")).toBeInTheDocument();
    await expect(canvas.getByText("Dialog open")).toBeInTheDocument();
  },
};

/** A stage is renamed and saved. */
export const AStageIsRenamedAndSaved: Story = {
  args: { content: buildBlueprintContent(), selection: { kind: "stage", id: "stage-2" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await dialogOf(/^Edit stage: Order/);
    await expect(dialog.getByRole("heading", { name: /Stage.*Order/ })).toBeInTheDocument();
    const name = dialog.getByRole("textbox", { name: /^Name/ });
    await userEvent.clear(name);
    await userEvent.type(name, "Choose");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(await canvas.findByText("Dialog closed")).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** A stage is deleted from the menu, after a confirmation. */
export const AStageIsDeleted: Story = {
  args: { content: buildBlueprintContent(), selection: { kind: "stage", id: "stage-2" } },
  play: async ({ canvasElement }) => {
    const dialog = await dialogOf(/^Edit stage/);
    await userEvent.click(dialog.getByRole("button", { name: "Actions for stage Order" }));
    await userEvent.click(body().getByRole("menuitem", { name: "Delete stage" }));
    await userEvent.click(within(await body().findByRole("dialog", { name: "Delete this stage?" })).getByRole("button", { name: "Delete stage" }));
    await expect(await within(canvasElement).findByText("Dialog closed")).toBeInTheDocument();
  },
};

/** A viewer sees the same fields unavailable, with Close only: no Save and no menu. */
export const ReadOnlyStep: Story = {
  args: { editable: false },
  play: async () => {
    const dialog = await dialogOf(/^Edit step/);
    await expect(dialog.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
    await expect(dialog.queryByRole("button", { name: /^Actions for/ })).not.toBeInTheDocument();
    await expect(dialog.getByRole("combobox", { name: "Type" })).toBeDisabled();
    await expect(dialog.getByRole("button", { name: "Close" })).toBeInTheDocument();
  },
};

export const ReadOnlyLane: Story = {
  args: { editable: false, selection: { kind: "lane", id: "lane-1" } },
  play: async () => {
    const dialog = await dialogOf(/^Edit lane/);
    await expect(dialog.queryByRole("textbox", { name: /^Name/ })).not.toBeInTheDocument();
    await expect(dialog.getAllByText("Nurse").length).toBeGreaterThan(0);
  },
};

/** The dialog opens centred and wider than a popover would be; the step's fields share rows. */
export const OpensCentredAndWide: Story = {
  play: async () => {
    const card = await body().findByRole("dialog", { name: /^Edit step/ });
    const box = card.getBoundingClientRect();
    await expect(Math.abs(box.left + box.width / 2 - window.innerWidth / 2)).toBeLessThan(2);
    await expect(box.width).toBeGreaterThan(28 * 16 + 40);
  },
};

/** The arrow keys on the move button move the dialog; Shift moves further, Home returns it to the centre. */
export const TheKeyboardMovesTheDialog: Story = {
  play: async () => {
    const card = await body().findByRole("dialog", { name: /^Edit step/ });
    const start = card.getBoundingClientRect();
    const handle = within(card).getByRole("button", { name: /^Move dialog/ });
    handle.focus();
    await userEvent.keyboard("{ArrowRight}{ArrowRight}{ArrowDown}");
    await waitFor(() => expect(Math.round(card.getBoundingClientRect().left - start.left)).toBe(48));
    await expect(Math.round(card.getBoundingClientRect().top - start.top)).toBe(24);
    await userEvent.keyboard("{Shift>}{ArrowLeft}{/Shift}");
    await waitFor(() => expect(Math.round(card.getBoundingClientRect().left - start.left)).toBe(48 - 96));
    await userEvent.keyboard("{Home}");
    await waitFor(() => expect(Math.round(card.getBoundingClientRect().left - start.left)).toBe(0));
  },
};

/** A drag on the header moves the dialog; a press on a control in the header does not. */
export const TheHeaderDragsTheDialog: Story = {
  play: async () => {
    const card = await body().findByRole("dialog", { name: /^Edit step/ });
    const start = card.getBoundingClientRect();
    const title = within(card).getByRole("heading", { name: /Check the record/ });
    const at = title.getBoundingClientRect();
    const x = at.left + 4;
    const y = at.top + at.height / 2;
    await userEvent.pointer([
      { keys: "[MouseLeft>]", target: title, coords: { clientX: x, clientY: y } },
      { target: title, coords: { clientX: x + 60, clientY: y + 40 } },
      { keys: "[/MouseLeft]", target: title, coords: { clientX: x + 60, clientY: y + 40 } },
    ]);
    await waitFor(() => expect(Math.round(card.getBoundingClientRect().left - start.left)).toBe(60));
    await expect(Math.round(card.getBoundingClientRect().top - start.top)).toBe(40);
  },
};

/** The dialog cannot be dragged out of view: the card stays inside the window and its header stays reachable. */
export const TheDialogStaysInsideTheWindow: Story = {
  play: async () => {
    const card = await body().findByRole("dialog", { name: /^Edit step/ });
    const handle = within(card).getByRole("button", { name: /^Move dialog/ });
    handle.focus();
    await userEvent.keyboard("{Shift>}{ArrowRight>20/}{ArrowDown>20/}{/Shift}");
    await waitFor(() => expect(card.getBoundingClientRect().right).toBeLessThanOrEqual(window.innerWidth + 1));
    const box = card.getBoundingClientRect();
    await expect(box.top).toBeLessThanOrEqual(window.innerHeight - 40);
    await userEvent.keyboard("{Shift>}{ArrowLeft>40/}{ArrowUp>40/}{/Shift}");
    await waitFor(() => expect(card.getBoundingClientRect().left).toBeGreaterThanOrEqual(-1));
    await expect(card.getBoundingClientRect().top).toBeGreaterThanOrEqual(-1);
  },
};

/** The place a dialog was left in is kept: after Close the next dialog opens there. */
export const ThePlaceIsKeptForTheSession: Story = {
  play: async ({ canvasElement }) => {
    const card = await body().findByRole("dialog", { name: /^Edit step/ });
    const start = card.getBoundingClientRect();
    within(card).getByRole("button", { name: /^Move dialog/ }).focus();
    await userEvent.keyboard("{ArrowRight}{ArrowRight}");
    await waitFor(() => expect(Math.round(card.getBoundingClientRect().left - start.left)).toBe(48));
    await userEvent.click(within(card).getByRole("button", { name: "Close" }));
    await within(canvasElement).findByText("Dialog closed");
    expect(JSON.parse(window.sessionStorage.getItem("reqtrack.dialogPlace.workflow-element") ?? "null")).toEqual({ x: 48, y: 0 });
  },
};

/** Long and unbroken text in a step, a connection and a lane does not widen the dialog or push a field out of it. */
export const LongText: Story = {
  args: {
    content: buildContent({
      steps: [
        buildStep({ name: STRESS_TEXT.name, unique_code: "STP-001", lane_id: null }),
        buildStep({ id: "step-2", unique_code: "STP-002", name: STRESS_TEXT.word, position: 1, lane_id: null }),
      ],
      flows: [{ id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: STRESS_TEXT.name }],
    }),
    selection: { kind: "step", id: "step-1" },
  },
  play: async () => {
    await expectEditorFits(await body().findByRole("dialog", { name: /^Edit step/ }));
  },
};

export const LongConnection: Story = {
  args: { ...LongText.args, selection: { kind: "flow", id: "flow-1" } },
  play: async () => {
    await expectEditorFits(await body().findByRole("dialog", { name: /^Edit connection/ }));
  },
};
