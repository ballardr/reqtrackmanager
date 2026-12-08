import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { arrange } from "./bpmnArrange";
import {
  BPMN_SIZES, EMPTY_MODEL, addFailurePath, addNode, centreOf, connect, holds, labelEdge, linkProblem, moveNodes,
  projectedLinks, removeEdge, removeNode, renameNode, retypeNode, routeEdge, type BpmnModel, type BpmnStepType,
} from "./bpmnModel";
import cases from "./bpmnCases.json";
import {
  addLane, addPool, lanesIn, moveLane, moveToContainer, removeContainer, resizeContainer,
} from "./bpmnPools";
import { canvasEdges, canvasNodes } from "./bpmnShapes";
import { lacksShapes, readDrawing, writeDrawing } from "./bpmnXml";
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

/** The failure paths of a drawing, by the names of what they join. */
const failures = (model: BpmnModel) => projectedLinks(model)
  .filter((link) => link.kind === "failure")
  .map((link) => [link.source, link.target, link.label]);

const failureDocument = cases.documents[3].xml;

const everything = cases.documents[0].xml;

/** The browser reads each shared document as the server does. */
export const ReadsTheSharedDocuments: Story = {
  play: async () => {
    for (const found of cases.documents) {
      const model = await readDrawing(found.xml);
      // A connection to something that is not a step is drawn, and is not one of the diagram's recorded connections.
      await expect({ nodes: drawn(model).nodes, links: byId(projectedLinks(model)) })
        .toEqual({ nodes: byId(found.nodes), links: byId(found.links) });
    }
  },
};

export const FollowsTheSharedRules: Story = {
  play: async () => {
    type Rule = [FlowKind, StepType | "pool", StepType | "pool", string, boolean, boolean?];
    for (const [kind, source, target, label, allowed, samePool = true] of cases.rules as Rule[]) {
      await expect([kind, source, target, label, samePool, linkProblem(kind, source, target, label, samePool) === null])
        .toEqual([kind, source, target, label, samePool, allowed]);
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
    for (const text of ["implicitThrowEvent", "How to check.", 'value="red"', "Inner_1", "boundaryEvent", "Flow_1"]) {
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
    await expect(again.edges.find((e) => e.id === "Flow_2")?.points.slice(1, -1)).toEqual([{ x: 350, y: 60 }]);
    await expect(written).toContain("__targetRef_placeholder");
  },
};

export const DrawsAndRemovesFailurePaths: Story = {
  play: async () => {
    const read = await readDrawing(failureDocument);
    await expect(failures(read)).toEqual([["Task_1", "End_2", "Card declined"]]);
    await expect(read.others.map((o) => [o.id, o.error ?? false])).toEqual([["Boundary_1", true], ["Boundary_2", false]]);

    const added = addFailurePath(read, "Task_1", "End_1");
    await expect(added.problem).toBeNull();
    const written = await writeDrawing(failureDocument, added.model);
    await expect(written).toContain("errorEventDefinition");
    const again = await readDrawing(written);
    await expect(byId(projectedLinks(again))).toEqual(byId(projectedLinks(added.model)));
    await expect(byId(again.others)).toEqual(byId(added.model.others));

    // The event goes with its last path, and not before.
    const emptied = removeEdge(added.model, "Flow_2");
    await expect(emptied.others.some((o) => o.id === "Boundary_1")).toBe(false);
    await expect(failures(emptied)).toEqual([["Task_1", "End_1", ""]]);
    const cleared = await writeDrawing(failureDocument, emptied);
    await expect(cleared).not.toContain("Boundary_1");
    await expect(cleared).not.toContain("Flow_2");
    // A removed target takes the event whose only path led there.
    await expect(removeNode(read, "End_2").others.map((o) => o.id)).toEqual(["Boundary_2"]);
    await expect(removeNode(read, "Task_1").others).toEqual([]);

    await expect(addFailurePath(read, "End_1", "End_2").problem).toBe("A failure path starts at a task or sub-process.");
    await expect(addFailurePath(read, "Task_1", "Task_1").problem).toBe("A failure path leads to another step.");
    await expect(connect(read, "End_1", "Boundary_1").problem).toBe("A connection cannot lead into a boundary event.");
    await expect(retypeNode(read, "Task_1", "end_event").problem).toContain("stays a task or sub-process");
    await expect(retypeNode(read, "End_2", "start_event").problem).toContain("cannot lead to a start event");
    // A second path from the same event is a failure path too.
    await expect(failures(connect(read, "Boundary_1", "End_1").model)).toContainEqual(["Task_1", "End_1", ""]);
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
    const types = new Set(canvasNodes(model).map((n) => n.marker));
    await expect([...types]).toEqual([true]);
    await expect(canvasEdges(model).find((e) => e.id === "Association_1")?.direction).toBe("none");
    await expect(canvasEdges(model).find((e) => e.id === "In_1")?.direction).toBe("forward");
    const unnamed: BpmnStepType = "exclusive_gateway";
    await expect(canvasNodes(model).find((n) => n.id === "Gateway_1")?.label).toBe("Exclusive gateway");
    await expect(model.nodes.find((n) => n.id === "Gateway_1")?.type).toBe(unnamed);
  },
};

/** What a drawing holds, in an order that does not depend on the document's. */
const whole = (model: BpmnModel) => ({
  nodes: byId(model.nodes), edges: byId(model.edges), containers: byId(model.containers), others: byId(model.others),
});

/** Writes a model into a document and checks that reading it gives the model back. */
async function roundTrip(xml: string, model: BpmnModel): Promise<string> {
  const written = await writeDrawing(xml, model);
  await expect(whole(await readDrawing(written))).toEqual(whole(model));
  return written;
}

const EMPTY_DOCUMENT = '<?xml version="1.0" encoding="UTF-8"?><bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="d" targetNamespace="x" />';

export const ReadsAndKeepsSamplesFromOtherTools: Story = {
  play: async () => {
    for (const sample of cases.samples) {
      const model = await readDrawing(sample.xml);
      const lane = (id: string | null) => (model.containers.find((c) => c.id === id)?.kind === "lane" ? id : null);
      await expect(byId(model.nodes).map((n) => ({ id: n.id, type: n.type, name: n.name, lane: lane(n.container) })))
        .toEqual(byId(sample.nodes as { id: string; type: string; name: string; lane: string | null }[]));
      await expect(byId(model.containers).map(({ id, kind, name, parent }) => ({ id, kind, name, parent })))
        .toEqual(byId(sample.containers as { id: string; kind: string; name: string; parent: string | null }[]));
      await expect(drawn(model).links).toEqual(byId(sample.links));
      await expect(byId(model.others).map(({ id, tag, name }) => ({ id, tag, name }))).toEqual(byId(sample.others));
      const written = await roundTrip(sample.xml, model);
      for (const kept of sample.kept) await expect(written).toContain(kept);
    }
  },
};

/** Pools, lanes and a message connection, made from nothing, written and read back. */
export const WritesPoolsAndLanes: Story = {
  play: async () => {
    const order = addNode(EMPTY_MODEL, "task", undefined, "Order");
    const receive = addNode(order.model, "receive_task", undefined, "Receive");
    let model = connect(receive.model, order.id, receive.id).model;
    const shop = addPool(model, "Shop");
    const buyer = addLane(shop.model, shop.id!, "Buyer");
    const clerk = addLane(buyer.model, shop.id!, "Clerk");
    const supplier = addPool(clerk.model, "Supplier");
    model = supplier.model;
    await expect(model.nodes.map((n) => n.container)).toEqual([buyer.id, buyer.id]);
    let written = await roundTrip(EMPTY_DOCUMENT, model);

    // Moving a step to the other pool turns its sequence connection into a message connection under the same id.
    const moved = moveToContainer(model, receive.id, supplier.id!);
    await expect(moved.problem).toBeNull();
    await expect(moved.model.edges.map((e) => [e.id, e.kind])).toEqual([[model.edges[0].id, "message"]]);
    written = await roundTrip(written, moved.model);
    await expect(written).toContain("bpmn:messageFlow");

    model = moveLane(moved.model, clerk.id!, -1);
    await expect(lanesIn(model, shop.id!).map((c) => c.id)).toEqual([clerk.id, buyer.id]);
    model = resizeContainer(model, shop.id!, { ...model.containers.find((c) => c.id === shop.id)!, width: 900 });
    await expect(model.containers.filter((c) => c.pool === shop.id).map((c) => c.x + c.width))
      .toEqual(Array(3).fill(model.containers[0].x + 900));
    written = await roundTrip(written, model);

    // A pool that holds a step stays while there is another pool.
    await expect(removeContainer(model, supplier.id!).problem).toContain("Move or delete the steps");
    model = removeContainer(model, clerk.id!).model;
    written = await roundTrip(written, model);
    model = removeContainer(removeNode(model, receive.id), supplier.id!).model;
    written = await roundTrip(written, model);
    model = removeContainer(model, shop.id!).model;
    written = await roundTrip(written, model);
    await expect(written).not.toContain("collaboration");
  },
};

export const ArrangesWithoutChangingLanes: Story = {
  play: async () => {
    const sample = cases.samples[0];
    // The same document with no shapes at all, as a tool that records only the process writes it.
    const bare = sample.xml.replace(/<(\w+):BPMNDiagram[\s\S]*<\/\1:BPMNDiagram>/, "");
    await expect(await lacksShapes(bare)).toBe(true);
    await expect(await lacksShapes(sample.xml)).toBe(false);
    const read = await readDrawing(bare);
    const model = arrange(read);
    await expect(model.nodes.map((n) => [n.id, n.container])).toEqual(read.nodes.map((n) => [n.id, n.container]));
    for (const node of model.nodes) {
      const holder = model.containers.find((c) => c.id === node.container)!;
      await expect([node.id, holds(holder, centreOf(node))]).toEqual([node.id, true]);
    }
    const [start, check] = ["Start", "Check"].map((id) => model.nodes.find((n) => n.id === id)!);
    await expect(check.x).toBeGreaterThan(start.x + start.width);
    const pools = model.containers.filter((c) => c.kind === "pool");
    await expect(pools[1].y).toBeGreaterThan(pools[0].y + pools[0].height);
    const written = await writeDrawing(bare, model);
    await expect(await lacksShapes(written)).toBe(false);
    await expect(drawn(await readDrawing(written))).toEqual(drawn(model));
  },
};

export const DrawsPoolsAndConnectionKinds: Story = {
  play: async () => {
    const model = await readDrawing(cases.samples[0].xml);
    const nodes = canvasNodes(model);
    const lane = nodes.find((n) => n.id === "Buyer")!;
    await expect([lane.container, lane.movable, lane.resizable, lane.parentId]).toEqual([true, false, true, "Shop"]);
    await expect(nodes.find((n) => n.id === "Check")?.parentId).toBe("Shop");
    await expect(nodes.find((n) => n.id === "Late")?.label).toBe("Two days (Boundary event), not a step");
    const message = canvasEdges(model).find((e) => e.id === "Order_msg")!;
    await expect([message.startDecoration, message.endDecoration, message.dashPattern]).toEqual(["circle", "open-arrow", "6 4"]);
  },
};
