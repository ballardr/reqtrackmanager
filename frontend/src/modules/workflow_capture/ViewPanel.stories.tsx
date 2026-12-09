import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { EditorHost } from "./EditorHost";
import type { WorkflowContent } from "./types";
import { ViewPanel, type ViewSelection } from "./ViewPanel";
import { buildActor, buildBpmnContent, buildContent, buildDetail, buildLane, buildStep, fakeWorkflowApi, PROJECT_ID } from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };

interface HostArgs {
  content: WorkflowContent;
  editable: boolean;
  selection: ViewSelection | null;
  client?: ReturnType<typeof fakeWorkflowApi>;
  onConnectFrom: (stepId: string) => void;
  onViewsChanged: () => void;
  context?: string;
}

/** The panel over a real editor; a selection made inside it is kept, as the canvases keep one. */
function Host({ content, editable, selection: first, client = fakeWorkflowApi(), onConnectFrom, onViewsChanged, context }: HostArgs) {
  const [selection, setSelection] = useState<ViewSelection | null>(first);
  return (
    <EditorHost client={client} scope={SCOPE} workflow={buildDetail({ content })}>
      {(editor, edited) => (
        <>
          <p>{editor.dirty ? "Unsaved changes" : "No changes"}</p>
          <ViewPanel
            content={edited} editor={editor} editable={editable} client={client} scope={SCOPE} workflow={buildDetail({ content })}
            codeOf={(code) => code} selection={selection} onSelect={setSelection} show={{ areas: false, stages: false }}
            onConnectFrom={onConnectFrom} onViewsChanged={onViewsChanged} onEditWorkflow={fn()} context={context}
          />
        </>
      )}
    </EditorHost>
  );
}

/** The panel beside the BPMN and Blueprint canvases: what is selected, or else the workflow's own settings. */
const meta: Meta<typeof Host> = {
  title: "Modules/WorkflowCapture/ViewPanel",
  component: Host,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: { content: buildBpmnContent(), editable: true, selection: null, onConnectFrom: fn(), onViewsChanged: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Host>;

export const WorkflowSettingsWhenNothingIsSelected: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("heading", { name: /Workflow settings/ })).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Edit workflow" })).toBeInTheDocument();
    await expect(canvas.getByRole("group", { name: "Visible views" })).toBeInTheDocument();
    await expect(canvas.getByRole("list", { name: "Pools and lanes" })).toBeInTheDocument();
  },
};

/** A view is hidden at once, and the last visible view cannot be hidden. */
export const HidingAView: Story = {
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("checkbox", { name: "Show the Service blueprint view" }));
    await waitFor(() => expect(args.onViewsChanged).toHaveBeenCalled());
  },
};

export const TheLastVisibleViewStays: Story = {
  args: { content: buildContent({ hidden_views: ["bpmn", "blueprint"] }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("checkbox", { name: "Show the Outline view" })).toBeDisabled();
    await expect(canvas.getByRole("checkbox", { name: "Show the BPMN view" })).toBeEnabled();
  },
};

export const AViewThatCannotBeStoredIsReported: Story = {
  args: { client: fakeWorkflowApi({ setViews: fn(async () => { throw new Error("offline"); }) }) },
  play: async ({ args, canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("checkbox", { name: "Show the Service blueprint view" }));
    await expect(await within(document.body).findByText(/could not be changed|offline/)).toBeInTheDocument();
    await expect(args.onViewsChanged).not.toHaveBeenCalled();
  },
};

export const ASelectedStepIsEdited: Story = {
  args: { selection: { kind: "step", id: "step-2" } },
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

export const AStepConnectsFromItsMenu: Story = {
  args: { selection: { kind: "step", id: "step-2" } },
  play: async ({ args, canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Actions for Check the record" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "Connect from this step" }));
    await expect(args.onConnectFrom).toHaveBeenCalledWith("step-2");
  },
};

export const ClosingAStepShowsTheWorkflow: Story = {
  args: { selection: { kind: "step", id: "step-2" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Close" }));
    await expect(await canvas.findByRole("heading", { name: /Workflow settings/ })).toBeInTheDocument();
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
    await expect(await canvas.findByRole("heading", { name: /Workflow settings/ })).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** A connection's label is changed and the connection removed from the panel. */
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
    await expect(await canvas.findByRole("heading", { name: /Workflow settings/ })).toBeInTheDocument();
  },
};

/** An implied connection is read-only until it is made explicit. */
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

export const ReadOnly: Story = {
  args: { editable: false, selection: { kind: "step", id: "step-2" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: "Actions for Check the record" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("combobox", { name: "Type" })).toBeDisabled();
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={420}
      render={(long) => {
        const name = long ? STRESS_TEXT.name : "Check";
        const content = buildContent({
          lanes: [buildLane({ name: long ? STRESS_TEXT.word : "Pilot", actor: buildActor({ name: long ? STRESS_TEXT.word : "Field pilot" }) })],
          steps: [
            buildStep({ name, unique_code: "STP-001" }),
            buildStep({ id: "step-2", unique_code: "STP-002", name: long ? STRESS_TEXT.word : "Fly", position: 1, lane_id: null }),
          ],
          flows: [{ id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: name }],
        });
        return <Host {...args} content={content} selection={null} context={long ? "of the long one" : "of the short one"} />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
