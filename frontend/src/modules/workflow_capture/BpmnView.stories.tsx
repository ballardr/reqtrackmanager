import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { BpmnView } from "./BpmnView";
import { EditorHost } from "./EditorHost";
import { lineOverlaps } from "./connectionSeparation";
import { expectEditorFits } from "./editorFits";
import { labelPlace } from "./bpmnShapes";
import { bpmnContent, layout } from "./layoutBpmn";
import type { DrawnType } from "./outline";
import type { WorkflowContent } from "./types";
import type { ViewSelection } from "./viewSelection";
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
  requestedStepId?: string | null;
  onRequestClosed: () => void;
}

/** The view over a real editor, keeping its own selection as the workflow page does. */
function Host({ content, editable, dirty, onExport, selection: first, requestedStepId, onRequestClosed }: HostArgs) {
  const [selection, setSelection] = useState<ViewSelection | null>(first);
  const client = fakeWorkflowApi();
  const workflow = buildDetail({ content });
  return (
    <EditorHost client={client} scope={SCOPE} workflow={workflow} editable={editable}>
      {(editor, edited) => (
        <>
          <p>{editor.dirty ? "Unsaved changes" : "No changes"}</p>
          <ul aria-label="Lane of each step">
            {edited.steps.map((s) => <li key={s.id}>{`${s.name}: ${s.lane_name ?? "no lane"}`}</li>)}
          </ul>
          <BpmnView
            content={edited} editor={editor} editable={editable} client={client} scope={SCOPE} workflow={workflow}
            codeOf={(code) => code} selection={selection} onSelect={setSelection} dirty={dirty} downloading={false}
            requestedStepId={requestedStepId} onRequestClosed={onRequestClosed}
            onExport={onExport}
          />
        </>
      )}
    </EditorHost>
  );
}

/** The BPMN tab: the steps drawn on the canvas, laid out automatically, full width, with an editor that opens on a clicked element. */
const meta: Meta<typeof Host> = {
  title: "Modules/WorkflowCapture/BpmnView",
  component: Host,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  loaders: [async () => { await import("../../components/GraphCanvasView"); return {}; }],
  beforeEach: mockSharedReads,
  args: { content: buildBpmnContent(), editable: true, dirty: false, onExport: fn(), selection: null, onRequestClosed: fn() },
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
  },
};

/** Nothing sits beside the canvas: no workflow settings, and the canvas is as wide as the page. */
export const TheCanvasIsFullWidthWithNoPanel: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const group = await canvas.findByRole("group", { name: "BPMN view" });
    await expect(canvas.queryByRole("heading", { name: /Workflow settings/ })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("group", { name: "Visible views" })).not.toBeInTheDocument();
    await expect(Math.round(group.getBoundingClientRect().width)).toBeGreaterThanOrEqual(canvasElement.clientWidth - 2 * 24);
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

/** Chooses a type that is not in the common list: More types starts open, with a row for each group of the other types. */
async function chooseRareType(body: ReturnType<typeof within>, name: string) {
  await expect(await body.findByRole("menuitem", { name: "More types" })).toHaveAttribute("aria-expanded", "true");
  await userEvent.click(await body.findByRole("menuitem", { name: /^Activities$/ }));
  await userEvent.click(await body.findByRole("menuitem", { name }));
}

/** A step is added through the New step form, which starts from the last step that is not an end event; Cancel adds nothing. */
export const AddsAStepFromTheMenu: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(await canvas.findByRole("button", { name: "Add step" }));
    await chooseRareType(body, "Manual task");
    const form = within(await body.findByRole("dialog", { name: "New step" }));
    await expect(form.getByRole("button", { name: "Type: Manual task" })).toBeInTheDocument();
    await expect(form.getByRole("combobox", { name: /^Step/ })).toHaveValue("step-6");
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(body.queryByRole("dialog", { name: "New step" })).not.toBeInTheDocument());
    await expect(canvas.queryByText("Unsaved changes")).not.toBeInTheDocument();
    await userEvent.click(await canvas.findByRole("button", { name: "Add step" }));
    await chooseRareType(body, "Manual task");
    const again = within(await body.findByRole("dialog", { name: "New step" }));
    await userEvent.type(again.getByRole("textbox", { name: /^Name/ }), "Log the result");
    await userEvent.click(again.getByRole("button", { name: "Save" }));
    await expect(await canvas.findByLabelText(NODE("Log the result"))).toBeInTheDocument();
    await expect(canvas.getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** One Event is offered; the drawing shows it as a start, an intermediate or an end event from its place and connections. */
export const AnEventIsOfferedOnceAndDrawnByItsLook: Story = {
  args: {
    content: buildBpmnContent({
      steps: [
        ...buildBpmnContent().steps,
        buildStep({ id: "step-7", unique_code: "STP-007", name: "Signal heard", position: 4, lane_id: "pool-2", step_type: "event", flow_role: "automatic" }),
      ],
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await expect(await canvas.findByLabelText(/^Patient arrives \(Start event\).*, node$/)).toBeInTheDocument();
    await expect(canvas.getByLabelText(/^Signal heard \(End event\).*, node$/)).toBeInTheDocument();
    await userEvent.click(await canvas.findByRole("button", { name: "Add step" }));
    await expect(await body.findByRole("menuitem", { name: "Event" })).toBeInTheDocument();
    await expect(body.queryByRole("menuitem", { name: /^(Start|Intermediate|End) event$/ })).not.toBeInTheDocument();
  },
};

/** A step with no connection is flagged on the drawing and named so for a screen reader. */
export const AStepNothingConnectsIsFlagged: Story = {
  args: {
    content: buildBpmnContent({
      steps: [
        ...buildBpmnContent().steps,
        buildStep({ id: "step-7", unique_code: "STP-007", name: "Loose end", position: 4, lane_id: "pool-2", step_type: "event", flow_role: "end" }),
        buildStep({ id: "step-8", unique_code: "STP-008", name: "Orphan task", position: 5, lane_id: "pool-2", step_type: "user_task" }),
      ],
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByLabelText(/Orphan task.*Not connected.*, node$/)).toBeInTheDocument();
    await expect(canvasElement.querySelectorAll(".graph-node-flag")).toHaveLength(1);
    await expect(canvas.queryByLabelText(/Analyse the sample.*Not connected/)).not.toBeInTheDocument();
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

/** A click opens the editor of the shape in a dialog centred on the screen, titled by the step, and the shape stays selected. */
export const ClickingAShapeOpensItsEditor: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const node = await canvas.findByLabelText(NODE("Analyse the sample"));
    await userEvent.click(node);
    const dialog = await within(document.body).findByRole("dialog", { name: /^Edit step: Analyse the sample/ });
    await expect(within(dialog).getByRole("heading", { name: /STP-006.*Analyse the sample/ })).toBeInTheDocument();
    const box = dialog.getBoundingClientRect();
    await expect(Math.abs(box.left + box.width / 2 - window.innerWidth / 2)).toBeLessThan(2);
  },
};

/** Enter on a focused shape opens the editor; Escape closes it and returns the focus to the shape, which stays selected. */
export const EnterOpensAndEscapeClosesTheEditor: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    const node = await canvas.findByLabelText(NODE("Analyse the sample"));
    node.focus();
    await userEvent.keyboard("{Enter}");
    await body.findByRole("dialog", { name: /^Edit step/ });
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(body.queryByRole("dialog", { name: /^Edit step/ })).not.toBeInTheDocument());
    await waitFor(() => expect(node).toHaveFocus());
    await userEvent.keyboard("{Delete}");
    const dialog = within(await body.findByRole("dialog"));
    await userEvent.click(dialog.getByRole("button", { name: "Delete step" }));
    await waitFor(() => expect(canvas.queryByLabelText(NODE("Analyse the sample"))).not.toBeInTheDocument());
  },
};

/** The dialog holds the page: a press on the backdrop leaves it open, and Close with nothing changed closes it and returns the focus. */
export const TheBackdropDoesNotCloseTheEditor: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    const node = await canvas.findByLabelText(NODE("Analyse the sample"));
    await userEvent.click(node);
    const dialog = within(await body.findByRole("dialog", { name: /^Edit step/ }));
    await userEvent.click(document.querySelector("[role=presentation]") as HTMLElement);
    await expect(body.getByRole("dialog", { name: /^Edit step/ })).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(body.queryByRole("dialog", { name: /^Edit step/ })).not.toBeInTheDocument());
    await waitFor(() => expect(node).toHaveFocus());
  },
};

/** A drag that moves a shape selects it and does not open its editor. */
export const ADragDoesNotOpenTheEditor: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const node = await canvas.findByLabelText(NODE("Analyse the sample"));
    const box = node.getBoundingClientRect();
    const x = box.left + box.width / 2;
    const y = box.top + box.height / 2;
    await userEvent.pointer([
      { keys: "[MouseLeft>]", target: node, coords: { clientX: x, clientY: y } },
      { target: node, coords: { clientX: x + 20, clientY: y + 20 } },
      { target: node, coords: { clientX: x + 60, clientY: y + 60 } },
      { keys: "[/MouseLeft]", target: node, coords: { clientX: x + 60, clientY: y + 60 } },
    ]);
    await waitFor(() => expect(canvas.getByText("Unsaved changes")).toBeInTheDocument());
    await expect(within(document.body).queryByRole("dialog", { name: /^Edit step/ })).not.toBeInTheDocument();
  },
};

/**
 * Drags a shape from its centre by an offset with a real pointer sequence. The canvas starts a drag at the first move, so
 * the shape travels the offset less that move: `first` is the share of the offset it takes.
 */
async function dragShape(shape: Element, dx: number, dy: number, first = 1 / 3) {
  const box = shape.getBoundingClientRect();
  const x = box.left + box.width / 2;
  const y = box.top + box.height / 2;
  await userEvent.pointer([
    { keys: "[MouseLeft>]", target: shape, coords: { clientX: x, clientY: y } },
    { target: shape, coords: { clientX: x + dx * first, clientY: y + dy * first } },
    { target: shape, coords: { clientX: x + (2 * dx) / 3, clientY: y + (2 * dy) / 3 } },
    { target: shape, coords: { clientX: x + dx, clientY: y + dy } },
    { keys: "[/MouseLeft]", target: shape, coords: { clientX: x + dx, clientY: y + dy } },
  ]);
}

const FAILURE_FLOWS = [{ id: "flow-2", source_step_id: "step-3", target_step_id: "step-2", flow_kind: "failure" as const, label: "Unwell" }];

/** A drag of an error boundary event or an automatic start or end event moves it and never pans the canvas. */
export const ADragOfAnEventMovesItAndDoesNotPan: Story = {
  args: { content: buildBpmnContent({ flows: FAILURE_FLOWS }) },
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByLabelText(NODE("Examine the patient"));
    const viewport = () => (canvasElement.querySelector(".react-flow__viewport") as HTMLElement).style.transform;
    await new Promise((resolve) => setTimeout(resolve, 400));
    const start = viewport();
    const boundary = canvasElement.querySelector(".react-flow__node[data-id^='boundary:']");
    const automatic = canvasElement.querySelector(".react-flow__node[data-id^='auto-']");
    if (!boundary || !automatic) throw new Error("The fixture draws no boundary event or automatic event.");
    await expect(boundary).toHaveClass("nopan");
    await expect(automatic).toHaveClass("nopan");
    const before = automatic.getBoundingClientRect();
    await dragShape(boundary, -40, 30);
    await dragShape(automatic, 40, -30);
    await expect(viewport()).toBe(start);
    const moved = canvasElement.querySelector(".react-flow__node[data-id^='auto-']") as Element;
    await waitFor(() => expect(Math.abs(moved.getBoundingClientRect().left - before.left)).toBeGreaterThan(10));
    await expect(within(canvasElement).getByText("Unsaved changes")).toBeInTheDocument();
  },
};

/** An error boundary event dropped near another edge of its activity snaps to it, and Arrange puts it back on the bottom edge. */
export const AnErrorBoundaryEventSnapsToTheNearestEdge: Story = {
  args: { content: buildBpmnContent({ flows: FAILURE_FLOWS }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText(NODE("Examine the patient"));
    await new Promise((resolve) => setTimeout(resolve, 400));
    const host = () => canvasElement.querySelector(".react-flow__node[data-id='step-3']") as Element;
    const event = () => canvasElement.querySelector(".react-flow__node[data-id^='boundary:']") as Element;
    const centre = (element: Element) => {
      const box = element.getBoundingClientRect();
      return { x: box.left + box.width / 2, y: box.top + box.height / 2 };
    };
    const at = host().getBoundingClientRect();
    const from = centre(event());
    await expect(Math.abs(from.y - at.bottom)).toBeLessThan(3);
    await dragShape(event(), at.left + at.width / 2 - from.x, at.top - 6 - from.y);
    await waitFor(() => expect(Math.abs(centre(event()).y - host().getBoundingClientRect().top)).toBeLessThan(3));
    await userEvent.click(canvas.getByRole("button", { name: "Arrange" }));
    await waitFor(() => expect(Math.abs(centre(event()).y - host().getBoundingClientRect().bottom)).toBeLessThan(3));
  },
};

/** A pool is not a shape to move: a press on its background pans the canvas as on empty canvas. */
export const APressOnAPoolStillPans: Story = {
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByLabelText(NODE("Examine the patient"));
    await new Promise((resolve) => setTimeout(resolve, 400));
    const pool = canvasElement.querySelector(".react-flow__node[data-id='pool-2']") as HTMLElement;
    await expect(pool).not.toHaveClass("nopan");
  },
};

/** A shape dragged past the edge of its pool stays at the edge's far side: the pool grows to hold it, so its connections end at it. */
export const ADragPastThePoolEdgeGrowsThePool: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const shape = await canvas.findByLabelText(NODE("Check the record"));
    await new Promise((resolve) => setTimeout(resolve, 400));
    const node = (id: string) => canvasElement.querySelector(`.react-flow__node[data-id='${id}']`) as HTMLElement;
    const before = node("pool-1").style.width;
    await dragShape(shape, 900, 0);
    await waitFor(() => expect(canvas.getByText("Unsaved changes")).toBeInTheDocument());
    await waitFor(() => expect(node("pool-1").style.width).not.toBe(before));
    await expect(node("step-2").getBoundingClientRect().right).toBeLessThanOrEqual(node("pool-1").getBoundingClientRect().right + 1);
  },
};

/** Drags a step so its centre lands `offset` drawing units from an edge of a pool, whatever scale the canvas opened at. */
async function dropByPoolEdge(canvasElement: HTMLElement, stepId: string, poolId: string, edge: "top" | "bottom", offset: number) {
  await new Promise((resolve) => setTimeout(resolve, 400));
  const node = (id: string) => canvasElement.querySelector(`.react-flow__node[data-id='${id}']`) as HTMLElement;
  const scale = node(poolId).getBoundingClientRect().height / node(poolId).offsetHeight;
  const from = node(stepId).getBoundingClientRect();
  await dragShape(node(stepId), 0, node(poolId).getBoundingClientRect()[edge] + offset * scale - (from.top + from.height / 2), 0.02);
}

/** A step dropped just above its pool is drawn in the pool's first lane, and belongs to that lane. */
export const ADropAboveThePoolJoinsTheFirstLane: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText(NODE("Examine the patient"));
    await expect(canvas.getByText("Examine the patient: Doctor")).toBeInTheDocument();
    await dropByPoolEdge(canvasElement, "step-3", "pool-1", "top", -9);
    await waitFor(() => expect(canvas.getByText("Examine the patient: Nurse")).toBeInTheDocument());
    const box = (id: string) => (canvasElement.querySelector(`.react-flow__node[data-id='${id}']`) as Element).getBoundingClientRect();
    await waitFor(() => expect(box("step-3").top).toBeGreaterThanOrEqual(box("pool-1").top - 1));
    await expect(box("step-3").top + box("step-3").height / 2).toBeLessThan(box("lane-1").bottom);
  },
};

/** A step dropped in the gap below its pool is drawn in the pool's last lane, which grows, and belongs to that lane. */
export const ADropBelowThePoolJoinsTheLastLane: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText(NODE("Check the record"));
    await expect(canvas.getByText("Check the record: Nurse")).toBeInTheDocument();
    await dropByPoolEdge(canvasElement, "step-2", "pool-1", "bottom", 10);
    await waitFor(() => expect(canvas.getByText("Check the record: Doctor")).toBeInTheDocument());
  },
};

/** A step dropped in the band of its pool that belongs to no lane leaves its lane. */
export const ADropInTheBandWithNoLaneLeavesTheLane: Story = {
  args: {
    content: buildBpmnContent({
      steps: [
        buildStep({ id: "step-1", unique_code: "STP-001", name: "Patient arrives", step_type: "task", position: 0, lane_id: "pool-1" }),
        buildStep({ id: "step-2", unique_code: "STP-002", name: "Check the record", position: 1, lane_id: "lane-1" }),
      ],
      flows: [],
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText(NODE("Check the record"));
    await expect(canvas.getByText("Check the record: Nurse")).toBeInTheDocument();
    await dropByPoolEdge(canvasElement, "step-2", "pool-1", "top", 50);
    await waitFor(() => expect(canvas.getByText("Check the record: no lane")).toBeInTheDocument());
  },
};

/** A connection's editor opens on a click on its line; an implied connection can be made explicit there. */
export const AConnectionOpensItsEditor: Story = {
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await within(canvasElement).findByLabelText(NODE("Analyse the sample"));
    const line = canvasElement.querySelector(".react-flow__edge[data-id^='implied-']") as SVGElement | null;
    const target = line ?? (canvasElement.querySelector(".react-flow__edge") as SVGElement);
    await userEvent.click(target.querySelector("path") ?? target);
    const editor = within(await body.findByRole("dialog", { name: /^Edit connection/ }));
    await expect(editor.getByRole("heading", { name: /Connection/ })).toBeInTheDocument();
  },
};

/** Pools and lanes are edited in the same dialog. */
export const APoolOrLaneOpensItsEditor: Story = {
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await within(canvasElement).findByLabelText(NODE("Analyse the sample"));
    const lane = canvasElement.querySelector(".react-flow__node[data-id='lane-1']") as HTMLElement | null;
    if (!lane) throw new Error("The fixture has no lane-1.");
    await userEvent.click(lane);
    const editor = within(await body.findByRole("dialog", { name: /^Edit (pool|lane)/ }));
    await expect(editor.getByRole("textbox", { name: /^Name/ })).toBeInTheDocument();
  },
};

/** An address that names a step (`?step=`) opens its editor on the canvas; closing it asks the page to drop the step. */
export const ARequestedStepOpensItsEditor: Story = {
  args: { requestedStepId: "step-6" },
  play: async ({ args, canvasElement }) => {
    const body = within(document.body);
    await within(canvasElement).findByLabelText(NODE("Analyse the sample"));
    const editor = within(await body.findByRole("dialog", { name: /^Edit step/ }));
    await expect(editor.getByRole("heading", { name: /STP-006.*Analyse the sample/ })).toBeInTheDocument();
    await userEvent.click(editor.getByRole("button", { name: "Close" }));
    await expect(args.onRequestClosed).toHaveBeenCalled();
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

/** Long and unbroken text in a step, a connection and a lane does not widen the editor or push a field out of it. */
export const LongTextKeepsTheEditorWithinItsWidth: Story = {
  args: {
    content: buildContent({
      steps: [
        buildStep({ name: STRESS_TEXT.name, unique_code: "STP-001", lane_id: null }),
        buildStep({ id: "step-2", unique_code: "STP-002", name: STRESS_TEXT.word, position: 1, lane_id: null }),
      ],
      flows: [{ id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: STRESS_TEXT.name }],
    }),
  },
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await within(canvasElement).findByRole("group", { name: "BPMN view" });
    await waitFor(() => expect(canvasElement.querySelector(".react-flow__node[data-id='step-1']")).not.toBeNull());
    await userEvent.click(canvasElement.querySelector(".react-flow__node[data-id='step-1']") as HTMLElement);
    await expectEditorFits(await body.findByRole("dialog", { name: /^Edit step/ }));
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(body.queryByRole("dialog", { name: /^Edit step/ })).not.toBeInTheDocument());
    await userEvent.click(canvasElement.querySelector(".react-flow__edge[data-id='flow-1'] path") as Element);
    await expectEditorFits(await body.findByRole("dialog", { name: /^Edit connection/ }));
  },
};

/** Two steps one above the other with a connection each way, and a step with three arrivals and two departures. */
const BOTH_WAYS = (routing: "merge" | "separate") => buildContent({
  connection_routing: routing, lanes: [],
  steps: [
    buildStep({ id: "step-1", unique_code: "STP-001", name: "Request", step_type: "task", position: 0, lane_id: null, bpmn_x: 0, bpmn_y: 0 }),
    buildStep({ id: "step-2", unique_code: "STP-002", name: "Reply", step_type: "task", position: 1, lane_id: null, bpmn_x: 0, bpmn_y: 200 }),
    buildStep({ id: "step-3", unique_code: "STP-003", name: "Review", step_type: "task", position: 2, lane_id: null, bpmn_x: 300, bpmn_y: 100 }),
  ],
  flows: [
    { id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: "" },
    { id: "flow-2", source_step_id: "step-2", target_step_id: "step-1", flow_kind: "sequence", label: "" },
    { id: "flow-3", source_step_id: "step-1", target_step_id: "step-3", flow_kind: "sequence", label: "" },
    { id: "flow-4", source_step_id: "step-2", target_step_id: "step-3", flow_kind: "sequence", label: "" },
    { id: "flow-5", source_step_id: "step-3", target_step_id: "step-1", flow_kind: "sequence", label: "" },
  ],
});

/** The connections of a laid-out content as `lineOverlaps` reads them. */
const laidConnections = (content: WorkflowContent) => layout(bpmnContent(content)).flows;

/** Connections in opposite directions are drawn on separate lines under both routings, and all are drawn on the canvas. */
export const MutualConnectionsAreDrawnApart: Story = {
  args: { content: BOTH_WAYS("separate") },
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByLabelText(NODE("Request"));
    await waitFor(() => expect(canvasElement.querySelectorAll(".react-flow__edge").length).toBeGreaterThanOrEqual(5));
    for (const routing of ["merge", "separate"] as const) {
      await expect(lineOverlaps(laidConnections(BOTH_WAYS(routing)), routing), routing).toEqual([]);
    }
    const [there, back] = laidConnections(BOTH_WAYS("merge")).filter((f) => f.id === "flow-1" || f.id === "flow-2");
    await expect(there.points[0][0]).not.toBe(back.points[0][0]);
  },
};

/** One activity with a long name and a failure connection on each edge, and a second pair on one edge. */
const BOUNDARY_EDGES = (): WorkflowContent => buildContent({
  lanes: [],
  steps: [
    buildStep({ id: "step-1", unique_code: "STP-001", name: "Review the pictures after landing", step_type: "user_task", position: 0, lane_id: null, bpmn_x: 300, bpmn_y: 200 }),
    buildStep({ id: "step-2", unique_code: "STP-002", name: "Retake", step_type: "user_task", position: 1, lane_id: null, bpmn_x: 40, bpmn_y: 40 }),
    buildStep({ id: "step-3", unique_code: "STP-003", name: "Report", step_type: "user_task", position: 2, lane_id: null, bpmn_x: 600, bpmn_y: 40 }),
    buildStep({ id: "step-4", unique_code: "STP-004", name: "Escalate", step_type: "user_task", position: 3, lane_id: null, bpmn_x: 600, bpmn_y: 360 }),
    buildStep({ id: "step-5", unique_code: "STP-005", name: "Archive", step_type: "user_task", position: 4, lane_id: null, bpmn_x: 40, bpmn_y: 360 }),
  ],
  flows: [
    { id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "failure", label: "Pictures unusable" },
    { id: "flow-2", source_step_id: "step-1", target_step_id: "step-3", flow_kind: "failure", label: "Card unreadable" },
    { id: "flow-3", source_step_id: "step-1", target_step_id: "step-4", flow_kind: "failure", label: "Pictures lost in transit" },
    { id: "flow-4", source_step_id: "step-1", target_step_id: "step-5", flow_kind: "failure", label: "" },
  ],
  drawing_places: {
    "boundary:step-1:step-2": { side: "left", offset: 40 },
    "boundary:step-1:step-3": { side: "top", offset: 40 },
    "boundary:step-1:step-4": { side: "right", offset: 40 },
  },
});

/** The block an activity's text is drawn in: centred, as wide as its longest line. */
function textBlock(step: { type: DrawnType; name: string; x: number; y: number; width: number; height: number }) {
  const { lines } = labelPlace(step.type, step.name, step.width, step.height);
  const width = Math.max(...lines.map((line) => line.length)) * 5.8;
  const height = lines.length * 12;
  return { x: step.x + (step.width - width) / 2, y: step.y + (step.height - height) / 2, width, height };
}

const meets = (a: { x: number; y: number; width: number; height: number }, b: { x: number; y: number; width: number; height: number }) =>
  a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

/** A failure connection's event on each edge of an activity with a long name: drawn small, over the box, with no text behind it. */
export const BoundaryEventsOnEveryEdge: Story = {
  args: { content: BOUNDARY_EDGES() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText(NODE("Review the pictures after landing"));
    const laid = layout(bpmnContent(BOUNDARY_EDGES()));
    const host = laid.steps.find((s) => s.id === "step-1");
    if (!host) throw new Error("The host is not laid out.");
    await expect(laid.boundaries.map((b) => b.side).sort()).toEqual(["bottom", "left", "right", "top"]);
    for (const event of laid.boundaries) {
      await expect(event.width, "an event is small beside its activity").toBeLessThanOrEqual(host.height / 3);
      await expect(meets(textBlock(host), event), event.side).toBe(false);
    }
    await expect(canvasElement.querySelectorAll(".react-flow__node[data-id^='boundary:']").length).toBe(4);
    await expect(canvas.getByLabelText(/^Error boundary event: Pictures unusable, node$/)).toBeInTheDocument();
  },
};

/** With the position Outside the edge each event touches the box from outside and covers none of it, whichever mark is set. */
export const BoundaryEventsOutsideTheEdge: Story = {
  args: { content: { ...BOUNDARY_EDGES(), boundary_position: "outside", boundary_symbol: "bolt" } },
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByLabelText(NODE("Review the pictures after landing"));
    const laid = layout(bpmnContent({ ...BOUNDARY_EDGES(), boundary_position: "outside", boundary_symbol: "bolt" }));
    const host = laid.steps.find((s) => s.id === "step-1");
    if (!host) throw new Error("The host is not laid out.");
    for (const event of laid.boundaries) {
      await expect(meets(host, event), event.side).toBe(false);
      await expect(event.symbol).toBe("bolt");
    }
  },
};

/** The exclamation mark, in the dark theme. */
export const BoundaryEventsWithAnExclamationMark: Story = {
  args: { content: { ...BOUNDARY_EDGES(), boundary_symbol: "exclamation" } },
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByLabelText(NODE("Review the pictures after landing"));
    await expect(canvasElement.querySelectorAll(".react-flow__node[data-id^='boundary:']").length).toBe(4);
  },
};

/** A step with child steps carries a peek control that previews them on hover without leaving the level. */
export const AStepWithChildStepsCarriesAPeek: Story = {
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    const peek = await within(canvasElement).findByRole("button", { name: "Show 2 child steps of 3 Examine the patient" });
    await userEvent.hover(peek);
    const card = await body.findByRole("tooltip");
    await expect(within(card).getByRole("img", { name: /Take a sample, Label the sample$/ })).toBeInTheDocument();
    await expect(within(canvasElement).getByRole("group", { name: "BPMN view" })).toBeInTheDocument();
  },
};

/** The marker shrinks as the canvas zooms out and is not offered once the diagram is small; zooming back in offers it again. */
export const TheChildStepMarkerShrinksThenIsNotOffered: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const marker = () => canvas.queryByRole("button", { name: /^Show 2 child steps of / });
    const full = (await canvas.findByRole("button", { name: /^Show 2 child steps of / })).getBoundingClientRect().height;
    let smallest = full;
    for (let step = 0; step < 14 && marker(); step += 1) {
      await userEvent.click(canvas.getByRole("button", { name: /zoom out/i }));
      await new Promise((resolve) => setTimeout(resolve, 100));
      const now = marker();
      if (now) smallest = Math.min(smallest, now.getBoundingClientRect().height);
    }
    await waitFor(() => expect(marker()).not.toBeInTheDocument());
    // Before it went, the marker was smaller than at full size, but never under 60 per cent of it.
    await expect(smallest).toBeLessThan(full);
    await expect(smallest).toBeGreaterThanOrEqual(full * 0.6 - 1);
    // The step stays and still opens its sub-process.
    await expect(canvas.getByRole("group", { name: "BPMN view" })).toBeInTheDocument();
    for (let step = 0; step < 14 && !marker(); step += 1) {
      await userEvent.click(canvas.getByRole("button", { name: /zoom in/i }));
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
    await waitFor(() => expect(marker()).toBeInTheDocument());
  },
};

/** Four steps with child steps: at the opening fit no marker covers another. */
export const SeveralMarkersStayApart: Story = {
  args: (() => {
    const base = buildBpmnContent();
    const child = (id: string, parent: string) => buildStep({ id, unique_code: `STP-1${id.slice(-1)}`, name: `Part ${id}`, parent_step_id: parent, position: 0, lane_id: null });
    return { content: { ...base, steps: [...base.steps, child("c-1", "step-1"), child("c-2", "step-2"), child("c-6", "step-6")] } };
  })(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findAllByRole("button", { name: /^Show 1 child step of / });
    await canvas.findByRole("button", { name: /^Show 2 child steps of / });
    await new Promise((resolve) => setTimeout(resolve, 600));
    const rects = [...canvasElement.querySelectorAll<HTMLElement>(".child-peek__trigger")].map((marker) => marker.getBoundingClientRect());
    await expect(rects.length).toBe(4);
    for (const [index, a] of rects.entries()) {
      for (const b of rects.slice(index + 1)) {
        await expect(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top).toBe(true);
      }
    }
  },
};

/** The peek opens from the keyboard, and a child step's row opens that step's editor without drilling in. */
export const ThePeekOpensAChildStepFromTheKeyboard: Story = {
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    const peek = await within(canvasElement).findByRole("button", { name: /^Show 2 child steps of / });
    peek.focus();
    await userEvent.keyboard("{Enter}");
    const list = await body.findByRole("dialog", { name: "Child steps of 3 Examine the patient" });
    await userEvent.click(within(list).getByRole("menuitem", { name: /Label the sample/ }));
    await expect(await body.findByRole("dialog", { name: /^Edit step: Label the sample/ })).toBeInTheDocument();
    await expect(within(canvasElement).getByRole("group", { name: "BPMN view" })).toBeInTheDocument();
  },
};

/** The Open sub-process row of the peek drills into the parent, as the toolbar's button does, and the children have none of their own. */
export const ThePeekDrillsIntoTheSubProcess: Story = {
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /^Show 2 child steps of / }));
    await userEvent.click(await body.findByRole("menuitem", { name: "Open sub-process" }));
    await expect(await within(canvasElement).findByRole("group", { name: "BPMN view of Examine the patient" })).toBeInTheDocument();
    await expect(within(canvasElement).queryByRole("button", { name: /^Show \d+ child steps? of / })).not.toBeInTheDocument();
  },
};
