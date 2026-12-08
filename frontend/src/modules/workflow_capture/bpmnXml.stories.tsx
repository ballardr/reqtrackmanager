import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import {
  BPMN_SIZES, EMPTY_MODEL, addNode, connect, labelEdge, linkProblem, moveNodes, removeNode, renameNode, retypeNode,
  routeEdge, type BpmnModel, type BpmnStepType,
} from "./bpmnModel";
import cases from "./bpmnCases.json";
import { canvasEdges, canvasNodes, wrapLabel } from "./bpmnShapes";
import { readDrawing, writeDrawing } from "./bpmnXml";
import type { FlowKind, StepType } from "./types";

/** The BPMN document rules, which have no screen of their own: each story's play is a test. */
const meta: Meta = {
  title: "Modules/WorkflowCapture/BpmnDocument",
  render: () => <p>Tests of reading, editing and writing BPMN documents.</p>,
};
export default meta;

type Story = StoryObj;

const byId = <T extends { id: string }>(items: readonly T[]) => [...items].sort((a, b) => a.id.localeCompare(b.id));

const drawn = (model: BpmnModel) => ({
  nodes: byId(model.nodes).map(({ id, type, name }) => ({ id, type, name })),
  links: byId(model.edges).map(({ id, kind, source, target, label }) => ({ id, kind, source, target, label })),
});

const everything = cases.documents[0].xml;

/** The browser reads each shared document as the server does. */
export const ReadsTheSharedDocuments: Story = {
  play: async () => {
    for (const found of cases.documents) {
      const model = await readDrawing(found.xml);
      await expect(drawn(model)).toEqual({ nodes: byId(found.nodes), links: byId(found.links) });
    }
  },
};

export const FollowsTheSharedRules: Story = {
  play: async () => {
    for (const [kind, source, target, label, allowed] of cases.rules as [FlowKind, StepType, StepType, string, boolean][]) {
      await expect([kind, source, target, label, linkProblem(kind, source, target, label) === null])
        .toEqual([kind, source, target, label, allowed]);
    }
    await expect(Object.fromEntries(Object.entries(BPMN_SIZES).map(([type, size]) => [type, [size.width, size.height]])))
      .toEqual(cases.sizes);
  },
};

export const WritingAnUnchangedDrawingKeepsEverything: Story = {
  play: async () => {
    for (const found of cases.documents) {
      const model = await readDrawing(found.xml);
      const written = await writeDrawing(found.xml, model);
      await expect(await readDrawing(written)).toEqual(model);
    }
    const kept = cases.documents[1].xml;
    const written = await writeDrawing(kept, await readDrawing(kept));
    for (const text of ["complexGateway", "How to check.", 'value="red"', "Inner_1", "boundaryEvent", "Flow_1"]) {
      await expect(written).toContain(text);
    }
    // A name written over two lines by another tool stays so until it is changed.
    const lines = cases.documents[2].xml;
    await expect(await writeDrawing(lines, await readDrawing(lines))).toContain("Raise&#10;the   order");
  },
};

export const WritesEveryKindOfChange: Story = {
  play: async () => {
    let model = await readDrawing(everything);
    model = renameNode(model, "Task_1", "Order the goods");
    model = retypeNode(model, "Task_1", "manual_task").model;
    model = retypeNode(model, "Gateway_1", "parallel_gateway").model;
    model = labelEdge(model, "Flow_3", "Agreed");
    model = moveNodes(model, [{ id: "End_1", x: 640, y: 300 }]);
    model = routeEdge(model, "Flow_2", [{ x: 350, y: 60 }]);
    const added = addNode(model, "service_task", { x: 800, y: 140 }, "Send it");
    model = connect(added.model, "End_1", added.id).model;
    const data = addNode(model, "data_object", { x: 800, y: 300 }, "Receipt");
    model = connect(data.model, added.id, data.id).model;
    model = connect(model, data.id, "Task_1").model;
    const note = addNode(model, "annotation", { x: 800, y: 20 }, "By post");
    model = connect(note.model, note.id, added.id).model;

    const written = await writeDrawing(everything, model);
    const again = await readDrawing(written);
    await expect(drawn(again)).toEqual(drawn(model));
    await expect(byId(again.nodes)).toEqual(byId(model.nodes));
    await expect(again.edges.find((e) => e.id === "Flow_2")?.points).toEqual([{ x: 350, y: 60 }]);
    await expect(written).toContain("__targetRef_placeholder");
  },
};

export const RemovingTakesConnectionsAndReferences: Story = {
  play: async () => {
    const model = removeNode(removeNode(await readDrawing(everything), "Task_1"), "Data_1");
    const written = await writeDrawing(everything, model);
    await expect(drawn(await readDrawing(written))).toEqual(drawn(model));
    for (const gone of ["Task_1", "Flow_1", "Flow_2", "In_1", "Out_1", "Association_1", "Data_1", "DataObject_1", "Property_1"]) {
      await expect(written).not.toContain(gone);
    }
  },
};

/** The document the server gives a new diagram has no shapes yet. */
export const DrawsOnAnEmptyDocument: Story = {
  play: async () => {
    const empty = '<?xml version="1.0" encoding="UTF-8"?><bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="d" targetNamespace="x" />';
    await expect(await readDrawing(empty)).toEqual(EMPTY_MODEL);
    const first = addNode(EMPTY_MODEL, "start_event");
    const second = addNode(first.model, "task");
    const model = connect(second.model, first.id, second.id).model;
    await expect(drawn(await readDrawing(await writeDrawing(empty, model)))).toEqual(drawn(model));
  },
};

export const EditRules: Story = {
  play: async () => {
    const model = await readDrawing(everything);
    await expect(retypeNode(model, "Note_1", "task").problem).toContain("Remove that connection first.");
    // The notation allows two connections between the same elements, such as two conditions with one outcome.
    await expect(connect(model, "Start_1", "Task_1").problem).toBeNull();
    await expect(connect(model, "Data_1", "End_1").problem).toContain("An association joins");
    const noted = connect(model, "Note_1", "End_1").model.edges;
    await expect(noted[noted.length - 1]?.kind).toBe("association");
    await expect(wrapLabel("one two three four", 8, 2)).toEqual(["one two", "three…"]);
    await expect(wrapLabel("x".repeat(20), 8, 5)).toEqual(["xxxxxxxx", "xxxxxxxx", "xxxx"]);
    const types = new Set(canvasNodes(model).map((n) => n.marker));
    await expect([...types]).toEqual([true]);
    await expect(canvasEdges(model).find((e) => e.id === "Association_1")?.direction).toBe("none");
    await expect(canvasEdges(model).find((e) => e.id === "In_1")?.direction).toBe("forward");
    const unnamed: BpmnStepType = "exclusive_gateway";
    await expect(canvasNodes(model).find((n) => n.id === "Gateway_1")?.label).toBe("Exclusive gateway");
    await expect(model.nodes.find((n) => n.id === "Gateway_1")?.type).toBe(unnamed);
  },
};
