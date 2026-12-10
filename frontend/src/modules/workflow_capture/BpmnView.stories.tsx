import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { BpmnView } from "./BpmnView";
import { EditorHost } from "./EditorHost";
import type { WorkflowContent } from "./types";
import type { ViewSelection } from "./ViewPanel";
import { buildBpmnContent, buildContent, buildDetail, buildStep, fakeWorkflowApi, mockSharedReads, PROJECT_ID } from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };

/** The label of a shape on the canvas: its name, then "node"; a connection's label also names its ends. */
const NODE = (name: string) => new RegExp(`^${name}.*, node$`);

interface HostArgs {
  content: WorkflowContent;
  editable: boolean;
  dirty: boolean;
  onExport: (format: "bpmn" | "svg" | "png") => void;
  selection: ViewSelection | null;
}

/** The view over a real editor, keeping its own selection as the workflow page does. */
function Host({ content, editable, dirty, onExport, selection: first }: HostArgs) {
  const [selection, setSelection] = useState<ViewSelection | null>(first);
  const client = fakeWorkflowApi();
  const workflow = buildDetail({ content });
  return (
    <EditorHost client={client} scope={SCOPE} workflow={workflow} editable={editable}>
      {(editor, edited) => (
        <>
          <p>{editor.dirty ? "Unsaved changes" : "No changes"}</p>
          <BpmnView
            content={edited} editor={editor} editable={editable} client={client} scope={SCOPE} workflow={workflow}
            codeOf={(code) => code} selection={selection} onSelect={setSelection} dirty={dirty} downloading={false}
            onExport={onExport} onViewsChanged={fn()}
          />
        </>
      )}
    </EditorHost>
  );
}

/** The BPMN tab: the steps drawn on the canvas, laid out automatically, with the panel beside it. */
const meta: Meta<typeof Host> = {
  title: "Modules/WorkflowCapture/BpmnView",
  component: Host,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  beforeEach: mockSharedReads,
  args: { content: buildBpmnContent(), editable: true, dirty: false, onExport: fn(), selection: null },
  parameters: { a11y: { test: "error" }, layout: "fullscreen" },
};
export default meta;

type Story = StoryObj<typeof Host>;

export const DrawsEveryStep: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByLabelText(NODE("Examine the patient"))).toBeInTheDocument();
    await expect(canvas.getByLabelText(NODE("Analyse the sample"))).toBeInTheDocument();
    await expect(canvas.getByRole("group", { name: "BPMN view" })).toBeInTheDocument();
    await expect(canvas.getByRole("heading", { name: /Workflow settings/ })).toBeInTheDocument();
  },
};

/** The canvas is at least seven tenths of the window tall, so the page scrolls to a canvas that starts low. */
export const TheCanvasIsTall: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const group = await canvas.findByRole("group", { name: "BPMN view" });
    await expect(group.getBoundingClientRect().height).toBeGreaterThanOrEqual(Math.floor(window.innerHeight * 0.7));
  },
};

/** A sideways two-finger swipe pans the canvas and a pinch zooms it, and neither is left to scroll or zoom the page. */
export const SwipeAndPinchMoveTheCanvas: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText(NODE("Examine the patient"));
    const viewport = () => (canvasElement.querySelector(".react-flow__viewport") as HTMLElement).style.transform;
    await waitFor(() => expect(viewport()).not.toBe(""));
    await new Promise((resolve) => setTimeout(resolve, 400));
    const pane = canvasElement.querySelector(".react-flow__pane") as HTMLElement;
    const start = viewport();
    const swipe = pane.dispatchEvent(new WheelEvent("wheel", { bubbles: true, cancelable: true, deltaX: 80, deltaY: 2 }));
    await expect(swipe).toBe(false);
    await waitFor(() => expect(viewport()).not.toBe(start));
    const panned = viewport();
    const pinch = pane.dispatchEvent(new WheelEvent("wheel", { bubbles: true, cancelable: true, ctrlKey: true, deltaY: -10, clientX: 300, clientY: 200 }));
    await expect(pinch).toBe(false);
    await waitFor(() => expect(viewport()).not.toBe(panned));
  },
};

/** A step is added from the menu, named for its type, and selected so its panel opens. */
export const AddsAStepFromTheMenu: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(await canvas.findByRole("button", { name: "Add step" }));
    await userEvent.click(await body.findByRole("menuitem", { name: "Manual task" }));
    await waitFor(() => expect(canvas.getByRole("heading", { name: /New step/ })).toBeInTheDocument());
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
    await expect(canvas.getByRole("textbox", { name: /^Name/ })).toHaveValue("Manual task");
  },
};

/** A sub-process opens in place and the way up names the step it came from. */
export const OpensASubProcess: Story = {
  args: { selection: { kind: "step", id: "step-3" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Open sub-process" }));
    await expect(await canvas.findByRole("group", { name: "BPMN view of Examine the patient" })).toBeInTheDocument();
    await expect(canvas.getByLabelText(NODE("Take a sample"))).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Up from Examine the patient" }));
    await expect(await canvas.findByRole("group", { name: "BPMN view" })).toBeInTheDocument();
  },
};

/** Arrange clears the saved positions, and is available only where some exist. */
export const ArrangeClearsSavedPositions: Story = {
  args: {
    content: buildContent({
      steps: [buildStep({ bpmn_x: 120, bpmn_y: 40 }), buildStep({ id: "step-2", unique_code: "STP-002", name: "Fly the pattern", position: 1, lane_id: null })],
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const arrange = await canvas.findByRole("button", { name: "Arrange" });
    await expect(arrange).toBeEnabled();
    await userEvent.click(arrange);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Arrange" })).toBeDisabled());
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

export const SelectingAShapeOpensItsPanel: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const node = await canvas.findByLabelText(NODE("Analyse the sample"));
    node.focus();
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(canvas.getByRole("heading", { name: /Step STP-006/ })).toBeInTheDocument());
    await userEvent.keyboard("{Delete}");
    const dialog = within(await within(document.body).findByRole("dialog"));
    await userEvent.click(dialog.getByRole("button", { name: "Delete step" }));
    await waitFor(() => expect(canvas.queryByLabelText(NODE("Analyse the sample"))).not.toBeInTheDocument());
  },
};

export const ExportsTheStoredWorkflow: Story = {
  play: async ({ args, canvasElement }) => {
    const body = within(document.body);
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Export" }));
    await userEvent.click(await body.findByRole("menuitem", { name: "Export BPMN file" }));
    await expect(args.onExport).toHaveBeenCalledWith("bpmn");
  },
};

export const UnsavedChangesDisableTheFiles: Story = {
  args: { dirty: true },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Export" }));
    await expect(await within(document.body).findByRole("menuitem", { name: /Export BPMN file/ })).toBeDisabled();
  },
};

export const ReadOnly: Story = {
  args: { editable: false },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText(NODE("Examine the patient"));
    await expect(canvas.queryByRole("button", { name: "Add step" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Arrange" })).not.toBeInTheDocument();
  },
};
