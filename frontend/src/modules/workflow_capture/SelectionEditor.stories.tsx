import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { EditorHost } from "./EditorHost";
import { SelectionEditor } from "./SelectionEditor";
import type { ViewSelection } from "./viewSelection";
import type { WorkflowContent } from "./types";
import {
  buildBlueprintContent, buildBpmnContent, buildDetail, fakeWorkflowApi, PROJECT_ID,
} from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };

interface HostArgs {
  content: WorkflowContent;
  editable: boolean;
  selection: ViewSelection;
  client?: ReturnType<typeof fakeWorkflowApi>;
  onClose: () => void;
  context?: string;
}

/** The editor over a real editor; a selection made inside it is kept, as the canvases keep one. */
function Host({ content, editable, selection: first, client = fakeWorkflowApi(), onClose, context }: HostArgs) {
  const [selection, setSelection] = useState<ViewSelection | null>(first);
  const workflow = buildDetail({ content });
  return (
    <EditorHost client={client} scope={SCOPE} workflow={workflow}>
      {(editor, edited) => (
        <>
          <p>{editor.dirty ? "Unsaved changes" : "No changes"}</p>
          {selection ? (
            <SelectionEditor
              content={edited} editor={editor} editable={editable} client={client} scope={SCOPE} workflow={workflow}
              codeOf={(code) => code} selection={selection} onSelect={setSelection} showAreas
              onClose={onClose} context={context}
            />
          ) : <p>Nothing selected</p>}
        </>
      )}
    </EditorHost>
  );
}

/** The editor that opens on a diagram element: a step, a connection, a pool or lane, or a stage. */
const meta: Meta<typeof Host> = {
  title: "Modules/WorkflowCapture/SelectionEditor",
  component: Host,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: { content: buildBpmnContent(), editable: true, selection: { kind: "step", id: "step-2" }, onClose: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Host>;

export const ASelectedStepIsEdited: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const name = canvas.getByRole("textbox", { name: /^Name/ });
    await expect(name).toHaveValue("Check the record");
    await userEvent.clear(name);
    await userEvent.type(name, "Check the chart");
    await userEvent.tab();
    await expect(await canvas.findByDisplayValue("Check the chart")).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** The step's editor holds its connections: each as a reason, a step and its words, in the group it belongs to. */
export const AStepShowsAndChangesItsConnections: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("group", { name: /^Comes from/ })).toBeInTheDocument();
    await expect(canvas.getByRole("group", { name: /^Goes to/ })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Add a step this one goes to" }));
    const goesTo = within(canvas.getByRole("list", { name: /^Goes to/ }));
    await userEvent.selectOptions(goesTo.getAllByRole("combobox", { name: /^Step/ }).slice(-1)[0], "step-3");
    await waitFor(() => expect(canvas.getByText("Unsaved changes")).toBeInTheDocument());
  },
};

export const CloseAsksTheViewToCloseTheEditor: Story = {
  play: async ({ args, canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Close" }));
    await expect(args.onClose).toHaveBeenCalled();
  },
};

export const DeletingTheSelectedStep: Story = {
  args: { selection: { kind: "step", id: "step-6" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(canvas.getByRole("button", { name: "Actions for Analyse the sample" }));
    await userEvent.click(body.getByRole("menuitem", { name: "Delete step" }));
    await userEvent.click(within(await body.findByRole("dialog")).getByRole("button", { name: "Delete step" }));
    await expect(await canvas.findByText("Nothing selected")).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** A connection's label is changed and the connection removed from its editor. */
export const ASelectedConnection: Story = {
  args: { selection: { kind: "flow", id: "flow-1" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Examine the patient")).toBeInTheDocument();
    const label = canvas.getByRole("textbox", { name: "Label" });
    await userEvent.clear(label);
    await userEvent.type(label, "Specimen");
    await userEvent.tab();
    await expect(await canvas.findByDisplayValue("Specimen")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Delete connection" }));
    await expect(await canvas.findByText("Nothing selected")).toBeInTheDocument();
  },
};

/** An implied connection is read-only until it is made explicit, which selects the new connection. */
export const AnImpliedConnectionCanBeMadeExplicit: Story = {
  args: { selection: { kind: "implied", id: "implied-step-1-step-2" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Implied")).toBeInTheDocument();
    await expect(canvas.queryByRole("textbox", { name: "Label" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Make explicit" }));
    await expect(await canvas.findByRole("textbox", { name: "Label" })).toBeInTheDocument();
    await expect(canvas.queryByText("Implied")).not.toBeInTheDocument();
  },
};

/** A pool or lane is renamed, a duplicate name is refused, and a lane is deleted from its menu. */
export const ALaneIsEdited: Story = {
  args: { selection: { kind: "lane", id: "lane-2" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await expect(canvas.getByRole("heading", { name: /Lane Doctor/ })).toBeInTheDocument();
    const name = canvas.getByRole("textbox", { name: /^Name/ });
    await userEvent.clear(name);
    await userEvent.type(name, "Nurse");
    await userEvent.tab();
    await expect(await body.findByText(/A lane named "Nurse" already exists in this pool/)).toBeInTheDocument();
    await expect(canvas.getByText("No changes")).toBeInTheDocument();
    await userEvent.clear(canvas.getByRole("textbox", { name: /^Name/ }));
    await userEvent.type(canvas.getByRole("textbox", { name: /^Name/ }), "Physician");
    await userEvent.tab();
    await expect(await canvas.findByRole("heading", { name: /Lane Physician/ })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Actions for lane Physician" }));
    await userEvent.click(body.getByRole("menuitem", { name: "Delete lane" }));
    await expect(await canvas.findByText("Nothing selected")).toBeInTheDocument();
  },
};

/** A pool's menu adds a lane to it. */
export const APoolOffersAddLane: Story = {
  args: { selection: { kind: "lane", id: "pool-1" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await expect(canvas.getByRole("heading", { name: /Pool Clinic/ })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Actions for pool Clinic" }));
    await userEvent.click(body.getByRole("menuitem", { name: "Add lane" }));
    await waitFor(() => expect(canvas.getByText("Unsaved changes")).toBeInTheDocument());
  },
};

/** A stage is renamed, moved and deleted from its editor. */
export const AStageIsEdited: Story = {
  args: { content: buildBlueprintContent(), selection: { kind: "stage", id: "stage-2" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await expect(canvas.getByRole("heading", { name: /Stage Order/ })).toBeInTheDocument();
    const name = canvas.getByRole("textbox", { name: /^Name/ });
    await userEvent.clear(name);
    await userEvent.type(name, "Choose");
    await userEvent.tab();
    await expect(await canvas.findByRole("heading", { name: /Stage Choose/ })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Actions for stage Choose" }));
    await userEvent.click(body.getByRole("menuitem", { name: "Delete stage" }));
    await expect(await canvas.findByText("Nothing selected")).toBeInTheDocument();
  },
};

export const ReadOnly: Story = {
  args: { editable: false },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: "Actions for Check the record" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("combobox", { name: "Type" })).toBeDisabled();
  },
};

export const ReadOnlyLane: Story = {
  args: { editable: false, selection: { kind: "lane", id: "lane-1" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("textbox", { name: /^Name/ })).not.toBeInTheDocument();
    await expect(canvas.getByText("Nurse")).toBeInTheDocument();
  },
};
