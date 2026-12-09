import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { withRouter } from "../../testing/storybook-helpers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import cases from "./bpmnCases.json";
import { drawingFromOutline } from "./bpmnConvert";
import { drawnForImport, readBpmnFile } from "./bpmnImport";
import { centreOf, holds, projectedLinks } from "./bpmnModel";
import { lacksShapes, readDrawing, writeDrawing } from "./bpmnXml";
import { ConvertDiagramModal, ImportDiagramModal } from "./DiagramInterchange";
import type { Diagram, DrawingConvert } from "./types";
import { buildDiagram, buildDrawing, buildStep, fakeWorkflowApi, WORKFLOW_ID } from "./workflowFixtures";

const SCOPE = { kind: "org" as const, organizationId: "org-1" };

/** The dialogs that import a BPMN file and convert a written diagram. */
const meta: Meta<typeof ImportDiagramModal> = {
  title: "Modules/WorkflowCapture/DiagramInterchange",
  component: ImportDiagramModal,
  decorators: [withRouter("/")],
  args: {
    client: fakeWorkflowApi(), scope: SCOPE, workflowId: WORKFLOW_ID, drawingPath: (id: string) => `/drawing/${id}`,
    onImported: fn(), onClose: fn(),
  },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof ImportDiagramModal>;

const file = (text: string, name = "Order process.bpmn") => new File([text], name, { type: "application/xml" });

async function chooseFile(chosen: File) {
  const dialog = within(await within(document.body).findByRole("dialog"));
  await userEvent.upload(dialog.getByLabelText("File"), chosen);
  return dialog;
}

export const ImportsAFile: Story = {
  args: { client: fakeWorkflowApi() },
  play: async ({ args }) => {
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Import BPMN file" }));
    await expect(requiredCaptions(document.body)).toEqual(["File*", "Name*"].map((c) => c.replace("*", "")));
    await expect(dialog.getByRole("button", { name: "Import" })).toBeDisabled();
    await chooseFile(file(cases.samples[0].xml));
    await expect(dialog.getByRole("textbox", { name: "Diagram name" })).toHaveValue("Order process");
    await userEvent.click(dialog.getByRole("button", { name: "Import" }));
    await waitFor(() => expect(args.client.importDiagram).toHaveBeenCalledWith(
      SCOPE, WORKFLOW_ID, "Order process", cases.samples[0].xml,
    ));
    await waitFor(() => expect(args.onClose).toHaveBeenCalled());
    await expect(args.onImported).toHaveBeenCalled();
  },
};

export const SaysWhatWasNotCarriedOver: Story = {
  args: {
    client: fakeWorkflowApi({
      importDiagram: fn(async () => ({
        ...buildDrawing({ id: "diagram-3" }), warnings: ["2 elements outside the supported set are drawn in grey and are not steps."],
      })),
    }),
  },
  play: async ({ args }) => {
    const dialog = await chooseFile(file(cases.samples[0].xml));
    await userEvent.click(dialog.getByRole("button", { name: "Import" }));
    const result = within(await within(document.body).findByRole("dialog", { name: "Diagram imported" }));
    await expect(result.getByText(/drawn in grey/)).toBeInTheDocument();
    await expect(result.getByRole("link", { name: "Open diagram" })).toHaveAttribute("href", "/drawing/diagram-3");
    await expect(args.onClose).not.toHaveBeenCalled();
  },
};

export const ShowsWhyAFileIsRefused: Story = {
  args: {
    client: fakeWorkflowApi({
      importDiagram: fn(async () => { throw new ApiError(400, "The diagram is not a BPMN 2.0 document."); }),
    }),
  },
  play: async ({ args }) => {
    const dialog = await chooseFile(file("<html/>", "page.xml"));
    await userEvent.click(dialog.getByRole("button", { name: "Import" }));
    await expect(await dialog.findByText("The diagram is not a BPMN 2.0 document.")).toBeInTheDocument();
    await expect(args.onImported).not.toHaveBeenCalled();
  },
};

/** A file is decoded as it declares, refused when too large, and laid out when it has no layout. */
export const PreparesAFile: Story = {
  render: () => <p>Tests of reading a chosen file.</p>,
  play: async () => {
    const latin = '<?xml version="1.0" encoding="ISO-8859-1"?><a name="Café"/>';
    const bytes = Uint8Array.from(latin, (c) => c.charCodeAt(0));
    await expect(await readBpmnFile(new File([bytes], "a.bpmn"))).toBe(latin);
    const wide = new Uint8Array([0xff, 0xfe, ...Array.from("<a/>").flatMap((c) => [c.charCodeAt(0), 0])]);
    await expect(await readBpmnFile(new File([wide], "a.bpmn"))).toBe("<a/>");
    await expect(readBpmnFile(file(" ".repeat(1_000_001)))).rejects.toThrow("too large");
    await expect(readBpmnFile(new File([new Uint8Array([0xc3, 0x28])], "a.bpmn"))).rejects.toThrow("could not be read");

    const bare = cases.samples[0].xml.replace(/<(\w+):BPMNDiagram[\s\S]*<\/\1:BPMNDiagram>/, "");
    await expect(await lacksShapes(await drawnForImport(bare))).toBe(false);
    await expect(await drawnForImport(cases.samples[0].xml)).toBe(cases.samples[0].xml);
    const hostile = '<!DOCTYPE d [<!ENTITY x "y">]>' + bare;
    await expect(await drawnForImport(hostile)).toBe(hostile);
  },
};

const step = (id: string, name: string, position: number, laneId: string | null) => buildStep({
  id, name, position, lane_id: laneId, unique_code: `STP-00${position + 1}`,
});

/** Two lanes with no pool, a step in no lane, a failure path, and a connection BPMN cannot draw. */
function written(name = "Plan the flight"): Diagram {
  return buildDiagram({
    lanes: [
      { id: "lane-1", name: "Pilot", kind: "lane", position: 0, diagram_element_id: null, area: null, actor: null },
      { id: "lane-2", name: "Reviewer", kind: "lane", position: 1, diagram_element_id: null, area: null, actor: null },
    ],
    steps: [step("s1", name, 0, "lane-1"), step("s2", "Review the footage", 1, "lane-2"), step("s3", "File the report", 2, null)],
    flows: [
      { id: "f1", source_step_id: "s1", target_step_id: "s2", flow_kind: "sequence", label: "Flown", diagram_element_id: null },
      { id: "f2", source_step_id: "s2", target_step_id: "s1", flow_kind: "failure", label: "", diagram_element_id: null },
      { id: "f3", source_step_id: "s1", target_step_id: "s3", flow_kind: "association", label: "", diagram_element_id: null },
    ],
  });
}

export const DrawsAnOutline: Story = {
  render: () => <p>Tests of drawing a written diagram.</p>,
  play: async () => {
    const drawing = drawingFromOutline(written());
    const { model } = drawing;
    await expect(model.containers.map((c) => [c.kind, c.name])).toEqual([["pool", "Outline"], ["lane", "Pilot"], ["lane", "Reviewer"]]);
    await expect(Object.values(drawing.placed).sort()).toEqual(["s1", "s2", "s3"]);
    await expect(Object.values(drawing.placedLanes).sort()).toEqual(["lane-1", "lane-2"]);
    await expect(drawing.moved).toBe(true);
    await expect(drawing.left).toEqual([{
      id: "f3", title: "Plan the flight → File the report",
      problem: "An association joins an annotation to a step, or a data object to a task or sub-process.",
    }]);
    await expect(model.edges.map((e) => [e.kind, e.label])).toEqual([["sequence", "Flown"], ["sequence", ""]]);
    // The failure path is drawn from an error boundary event on its activity.
    await expect(projectedLinks(model).map((link) => link.kind)).toEqual(["sequence", "failure"]);
    await expect(model.others.map((o) => o.error)).toEqual([true]);
    for (const node of model.nodes) {
      await expect(holds(model.containers.find((c) => c.id === node.container)!, centreOf(node))).toBe(true);
    }
    // The step nothing leads to follows the one before it.
    await expect(model.nodes[2].x).toBeGreaterThan(model.nodes[1].x);
    const empty = '<?xml version="1.0" encoding="UTF-8"?><bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="d" targetNamespace="x" />';
    const read = await readDrawing(await writeDrawing(empty, model));
    await expect(read.nodes.map((n) => n.name).sort()).toEqual(model.nodes.map((n) => n.name).sort());
    await expect(drawingFromOutline(buildDiagram({ lanes: [], steps: [], flows: [] })).model.containers).toEqual([]);
  },
};

export const Converts: Story = {
  render: (args) => (
    <ConvertDiagramModal client={args.client} scope={SCOPE} workflowId={WORKFLOW_ID} diagram={written()} onClose={args.onClose} onConverted={args.onImported as () => void} />
  ),
  args: { client: fakeWorkflowApi(), onImported: fn() },
  play: async ({ args }) => {
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Convert to BPMN" }));
    await expect(dialog.getByRole("list", { name: "Connections that will be removed" })).toHaveTextContent("An association joins");
    await expect(dialog.getByText("A step in no lane is drawn in the first lane.")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Convert" }));
    await waitFor(() => expect(args.client.convertDiagram).toHaveBeenCalled());
    const [, , diagramId, sent] = (args.client.convertDiagram as ReturnType<typeof fn>).mock.calls[0] as [unknown, unknown, string, DrawingConvert];
    await expect([diagramId, sent.row_version, Object.keys(sent.placed).length, Object.keys(sent.placed_lanes).length]).toEqual(["diagram-1", 3, 3, 2]);
    await expect(sent.xml).toContain("bpmn:participant");
    await waitFor(() => expect(args.onImported).toHaveBeenCalled());
  },
};

/** A connection between steps with long and unbroken names stays inside the dialog. */
export const LongText: Story = {
  render: (args) => (
    <ConvertDiagramModal
      client={args.client} scope={SCOPE} workflowId={WORKFLOW_ID} diagram={written(STRESS_TEXT.word)} onClose={args.onClose}
      onConverted={fn()}
    />
  ),
  play: async () => {
    const dialog = await within(document.body).findByRole("dialog", { name: "Convert to BPMN" });
    const list = within(dialog).getByRole("list", { name: "Connections that will be removed" });
    await expect(list.scrollWidth).toBeLessThanOrEqual(list.clientWidth);
    await expect(list.getBoundingClientRect().right).toBeLessThanOrEqual(dialog.getBoundingClientRect().right);
  },
};
