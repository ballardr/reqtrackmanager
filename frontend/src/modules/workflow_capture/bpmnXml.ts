/**
 * Module: modules/workflow_capture/bpmnXml
 *
 * Reads a BPMN 2.0 document into the editor's model (`bpmnModel`) and writes an edited model back into it, with
 * `bpmn-moddle`.
 *
 * Responsibilities:
 * - `readDrawing`: the elements and connections a document draws, with their places.
 * - `writeDrawing`: the original document changed to draw the model.
 *
 * Design decisions:
 * - A model is written into the document it was read from, so content the editor does not draw (other BPMN elements,
 *   documentation, extension elements) is kept. Only what differs is touched: an unchanged name keeps its line breaks and
 *   an unmoved connection keeps its route.
 * - The elements projected are those the server projects (`backend/app/modules/workflow_capture/bpmn_xml.py`): the
 *   direct contents of a process or collaboration. `bpmnCases.json` holds documents both readers are tested against.
 *
 * External dependencies: `bpmn-moddle` (MIT).
 */
import { BpmnModdle, type ModdleElement } from "bpmn-moddle";

import {
  ACTIVITY_TYPES, BPMN_SIZES, freePosition, type BpmnEdge, type BpmnEdgeKind, type BpmnModel, type BpmnNode,
  type BpmnStepType, type Point,
} from "./bpmnModel";

const ELEMENT_BY_TYPE: Record<BpmnStepType, string> = {
  task: "bpmn:Task", user_task: "bpmn:UserTask", service_task: "bpmn:ServiceTask", manual_task: "bpmn:ManualTask",
  send_task: "bpmn:SendTask", receive_task: "bpmn:ReceiveTask", start_event: "bpmn:StartEvent",
  intermediate_event: "bpmn:IntermediateThrowEvent", end_event: "bpmn:EndEvent",
  exclusive_gateway: "bpmn:ExclusiveGateway", parallel_gateway: "bpmn:ParallelGateway",
  inclusive_gateway: "bpmn:InclusiveGateway", call_activity: "bpmn:CallActivity", sub_process: "bpmn:SubProcess",
  data_object: "bpmn:DataObjectReference", annotation: "bpmn:TextAnnotation",
};
const TYPE_BY_ELEMENT = new Map<string, BpmnStepType>([
  ...(Object.entries(ELEMENT_BY_TYPE) as [BpmnStepType, string][]).map(([type, element]) => [element, type] as const),
  ["bpmn:IntermediateCatchEvent", "intermediate_event"],
]);

/** What a change of an element's type carries over. */
const KEPT_ON_RETYPE = [
  "documentation", "extensionElements", "incoming", "outgoing", "properties", "dataInputAssociations",
  "dataOutputAssociations",
];
const PLACEHOLDER = "__targetRef_placeholder";

const list = (element: ModdleElement, property: string): ModdleElement[] => element.get<ModdleElement[]>(property);

const normalised = (text: string | undefined): string => (text ?? "").split(/\s+/).filter(Boolean).join(" ");

/** The name drawn on an element; empty when it has none. */
function nameOf(element: ModdleElement): string {
  return normalised(element.$type === "bpmn:TextAnnotation" ? element.get<string>("text") : element.name);
}

function setName(element: ModdleElement, name: string): void {
  element.set(element.$type === "bpmn:TextAnnotation" ? "text" : "name", name || undefined);
}

function containersOf(definitions: ModdleElement): ModdleElement[] {
  return list(definitions, "rootElements").filter((e) => e.$type === "bpmn:Process" || e.$type === "bpmn:Collaboration");
}

/** The collections of a process or collaboration that hold elements and connections. */
function collectionsOf(container: ModdleElement): ModdleElement[][] {
  return container.$type === "bpmn:Process"
    ? [list(container, "flowElements"), list(container, "artifacts")]
    : [list(container, "artifacts"), list(container, "messageFlows")];
}

interface Held {
  element: ModdleElement;
  /** The collection that holds it. */
  siblings: ModdleElement[];
}

function nodesOf(definitions: ModdleElement): Map<string, Held & { type: BpmnStepType }> {
  const found = new Map<string, Held & { type: BpmnStepType }>();
  for (const container of containersOf(definitions)) {
    for (const siblings of collectionsOf(container)) {
      for (const element of siblings) {
        const type = TYPE_BY_ELEMENT.get(element.$type);
        if (type && element.id) found.set(element.id, { element, siblings, type });
      }
    }
  }
  return found;
}

interface HeldEdge extends Held {
  kind: BpmnEdgeKind;
  source: string | undefined;
  target: string | undefined;
}

/** Every connection of the document, including those that reach something the editor does not draw. */
function edgesOf(definitions: ModdleElement): Map<string, HeldEdge> {
  const found = new Map<string, HeldEdge>();
  const ref = (element: ModdleElement, property: string) => element.get<ModdleElement | undefined>(property)?.id;
  for (const container of containersOf(definitions)) {
    for (const siblings of collectionsOf(container)) {
      for (const element of siblings) {
        const kind = element.$type === "bpmn:SequenceFlow" ? "sequence" : element.$type === "bpmn:Association" ? "association" : null;
        if (kind && element.id) {
          found.set(element.id, { element, siblings, kind, source: ref(element, "sourceRef"), target: ref(element, "targetRef") });
        }
      }
    }
  }
  for (const [nodeId, node] of nodesOf(definitions)) {
    if (!ACTIVITY_TYPES.includes(node.type)) continue;
    for (const element of list(node.element, "dataInputAssociations")) {
      const source = element.get<ModdleElement[] | undefined>("sourceRef")?.[0]?.id;
      if (element.id) {
        found.set(element.id, { element, siblings: list(node.element, "dataInputAssociations"), kind: "association", source, target: nodeId });
      }
    }
    for (const element of list(node.element, "dataOutputAssociations")) {
      if (element.id) {
        found.set(element.id, {
          element, siblings: list(node.element, "dataOutputAssociations"), kind: "association", source: nodeId,
          target: ref(element, "targetRef"),
        });
      }
    }
  }
  return found;
}

function planeOf(definitions: ModdleElement): ModdleElement | undefined {
  return list(definitions, "diagrams")[0]?.get<ModdleElement | undefined>("plane");
}

/** `{model element id: shape or edge}` of the first plane. */
function drawingOf(definitions: ModdleElement): Map<string, ModdleElement> {
  const plane = planeOf(definitions);
  const found = new Map<string, ModdleElement>();
  if (!plane) return found;
  for (const part of list(plane, "planeElement")) {
    const id = part.get<ModdleElement | undefined>("bpmnElement")?.id;
    if (id) found.set(id, part);
  }
  return found;
}

function boundsOf(shape: ModdleElement | undefined): { x: number; y: number; width: number; height: number } | null {
  const bounds = shape?.get<ModdleElement | undefined>("bounds");
  if (!bounds) return null;
  const value = (property: string) => Math.round(Number(bounds.get(property)) || 0);
  return { x: value("x"), y: value("y"), width: value("width"), height: value("height") };
}

function waypointsOf(edge: ModdleElement | undefined): Point[] {
  if (!edge) return [];
  return list(edge, "waypoint").map((p) => ({ x: Math.round(Number(p.get("x")) || 0), y: Math.round(Number(p.get("y")) || 0) }));
}

function modelOf(definitions: ModdleElement): BpmnModel {
  const drawing = drawingOf(definitions);
  const nodes: BpmnNode[] = [];
  for (const [id, { element, type }] of nodesOf(definitions)) {
    const size = BPMN_SIZES[type];
    const bounds = boundsOf(drawing.get(id)) ?? { ...freePosition(nodes, size), ...size };
    nodes.push({ id, type, name: nameOf(element), ...bounds });
  }
  const known = new Set(nodes.map((n) => n.id));
  const edges: BpmnEdge[] = [];
  for (const [id, held] of edgesOf(definitions)) {
    if (!held.source || !held.target || !known.has(held.source) || !known.has(held.target)) continue;
    edges.push({
      id, kind: held.kind, source: held.source, target: held.target, label: normalised(held.element.name),
      points: waypointsOf(drawing.get(id)).slice(1, -1),
    });
  }
  return { nodes, edges, placed: {} };
}

async function parse(xml: string): Promise<{ moddle: BpmnModdle; definitions: ModdleElement }> {
  const moddle = new BpmnModdle();
  const { rootElement } = await moddle.fromXML(xml);
  return { moddle, definitions: rootElement };
}

/**
 * @param xml A BPMN 2.0 document.
 * @returns What it draws.
 * @throws When the text is not a BPMN document.
 */
export async function readDrawing(xml: string): Promise<BpmnModel> {
  return modelOf((await parse(xml)).definitions);
}

/** The middles of the sides of two boxes that face the next point of the line between them. */
function endOf(box: BpmnNode, towards: Point): Point {
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;
  if (Math.abs(towards.x - cx) >= Math.abs(towards.y - cy)) {
    return { x: Math.round(towards.x >= cx ? box.x + box.width : box.x), y: Math.round(cy) };
  }
  return { x: Math.round(cx), y: Math.round(towards.y >= cy ? box.y + box.height : box.y) };
}

const centreOf = (box: BpmnNode): Point => ({ x: box.x + box.width / 2, y: box.y + box.height / 2 });

/** Changes one parsed document so that it draws a model. */
class Writer {
  private readonly process: ModdleElement;
  private readonly plane: ModdleElement;
  private readonly moddle: BpmnModdle;
  private readonly definitions: ModdleElement;

  constructor(moddle: BpmnModdle, definitions: ModdleElement) {
    this.moddle = moddle;
    this.definitions = definitions;
    this.process = this.findProcess();
    this.plane = this.findPlane();
  }

  private create(type: string, attributes: Record<string, unknown>, parent: ModdleElement): ModdleElement {
    const element = this.moddle.create(type, attributes);
    element.$parent = parent;
    return element;
  }

  private add(parent: ModdleElement, property: string, type: string, attributes: Record<string, unknown>): ModdleElement {
    const element = this.create(type, attributes, parent);
    list(parent, property).push(element);
    return element;
  }

  private findProcess(): ModdleElement {
    return list(this.definitions, "rootElements").find((e) => e.$type === "bpmn:Process")
      ?? this.add(this.definitions, "rootElements", "bpmn:Process", { id: "Process_1", isExecutable: false });
  }

  private findPlane(): ModdleElement {
    const found = planeOf(this.definitions);
    if (found) return found;
    const diagram = this.add(this.definitions, "diagrams", "bpmndi:BPMNDiagram", { id: "BPMNDiagram_1" });
    const plane = this.create("bpmndi:BPMNPlane", { id: "BPMNPlane_1", bpmnElement: this.process }, diagram);
    diagram.set("plane", plane);
    return plane;
  }

  private drop(collection: ModdleElement[], element: ModdleElement): void {
    const at = collection.indexOf(element);
    if (at >= 0) collection.splice(at, 1);
  }

  private dropDrawing(elementId: string): void {
    const part = drawingOf(this.definitions).get(elementId);
    if (part) this.drop(list(this.plane, "planeElement"), part);
  }

  /** Removes a connection with its line and every reference to it. */
  removeEdge(id: string): void {
    const held = edgesOf(this.definitions).get(id);
    if (!held) return;
    const { element, siblings } = held;
    if (element.$type === "bpmn:DataInputAssociation") {
      const activity = element.$parent;
      const placeholder = element.get<ModdleElement | undefined>("targetRef");
      if (activity && placeholder?.name === PLACEHOLDER) this.drop(list(activity, "properties"), placeholder);
    }
    this.drop(siblings, element);
    for (const node of nodesOf(this.definitions).values()) {
      if (node.type === "data_object" || node.type === "annotation") continue;
      for (const property of ["incoming", "outgoing"]) this.drop(list(node.element, property), element);
    }
    this.dropDrawing(id);
  }

  private removeNode(id: string): void {
    const node = nodesOf(this.definitions).get(id);
    if (!node) return;
    for (const [edgeId, edge] of edgesOf(this.definitions)) {
      if (edge.source === id || edge.target === id) this.removeEdge(edgeId);
    }
    // A boundary event cannot stay without the activity it is attached to.
    const attached = node.siblings.filter(
      (e) => e.$type === "bpmn:BoundaryEvent" && e.get<ModdleElement | undefined>("attachedToRef")?.id === id,
    );
    for (const boundary of attached) {
      for (const [edgeId, edge] of edgesOf(this.definitions)) {
        if (edge.source === boundary.id || edge.target === boundary.id) this.removeEdge(edgeId);
      }
      this.dropDrawing(boundary.id!);
      this.drop(node.siblings, boundary);
    }
    this.dropDataObject(node.element);
    this.dropDrawing(id);
    this.drop(node.siblings, node.element);
  }

  private dropDataObject(element: ModdleElement): void {
    if (element.$type !== "bpmn:DataObjectReference") return;
    const data = element.get<ModdleElement | undefined>("dataObjectRef");
    if (!data) return;
    const shared = [...nodesOf(this.definitions).values()].some(
      (other) => other.element !== element && other.element.$type === "bpmn:DataObjectReference"
        && other.element.get("dataObjectRef") === data,
    );
    if (!shared && data.$parent) this.drop(list(data.$parent, "flowElements"), data);
  }

  private createNode(node: BpmnNode): void {
    const type = ELEMENT_BY_TYPE[node.type];
    const element = node.type === "annotation"
      ? this.add(this.process, "artifacts", type, { id: node.id })
      : this.add(this.process, "flowElements", type, { id: node.id });
    setName(element, node.name);
    if (node.type === "data_object") this.giveData(element);
  }

  private giveData(element: ModdleElement): void {
    const data = this.add(element.$parent!, "flowElements", "bpmn:DataObject", { id: `DataObject_${element.id}` });
    element.set("dataObjectRef", data);
  }

  /** Replaces an element with one of another type under the same id, so references to it stay true. */
  private retype(held: Held & { type: BpmnStepType }, type: BpmnStepType): ModdleElement {
    const { element, siblings } = held;
    const next = this.create(ELEMENT_BY_TYPE[type], { id: element.id }, element.$parent!);
    for (const property of KEPT_ON_RETYPE) {
      const value = (element as unknown as Record<string, unknown>)[property];
      if (value === undefined) continue;
      next.set(property, value);
      for (const child of Array.isArray(value) ? value : [value]) {
        // `incoming` and `outgoing` are references to connections held elsewhere.
        if (property !== "incoming" && property !== "outgoing") (child as ModdleElement).$parent = next;
      }
    }
    setName(next, nameOf(element));
    this.dropDataObject(element);
    siblings.splice(siblings.indexOf(element), 1, next);
    if (type === "data_object") this.giveData(next);
    const shape = drawingOf(this.definitions).get(element.id!);
    shape?.set("bpmnElement", next);
    return next;
  }

  private place(element: ModdleElement, node: BpmnNode): void {
    const shape = drawingOf(this.definitions).get(node.id)
      ?? this.add(this.plane, "planeElement", "bpmndi:BPMNShape", { id: `${node.id}_di`, bpmnElement: element });
    const current = boundsOf(shape);
    const { x, y, width, height } = node;
    if (current && current.x === x && current.y === y && current.width === width && current.height === height) return;
    shape.set("bounds", this.create("dc:Bounds", { x, y, width, height }, shape));
  }

  private createEdge(edge: BpmnEdge, types: Map<string, BpmnStepType>): void {
    const nodes = nodesOf(this.definitions);
    const source = nodes.get(edge.source)!.element;
    const target = nodes.get(edge.target)!.element;
    const from = types.get(edge.source)!;
    const to = types.get(edge.target)!;
    if (edge.kind === "sequence") {
      const flow = this.add(source.$parent!, "flowElements", "bpmn:SequenceFlow", { id: edge.id, sourceRef: source, targetRef: target });
      list(source, "outgoing").push(flow);
      list(target, "incoming").push(flow);
    } else if (from === "data_object" && ACTIVITY_TYPES.includes(to)) {
      // The schema requires a target; a placeholder property of the activity stands for it, as other tools write it.
      const placeholder = this.add(target, "properties", "bpmn:Property", { id: `Property_${edge.id}`, name: PLACEHOLDER });
      this.add(target, "dataInputAssociations", "bpmn:DataInputAssociation", { id: edge.id, sourceRef: [source], targetRef: placeholder });
    } else if (to === "data_object" && ACTIVITY_TYPES.includes(from)) {
      this.add(source, "dataOutputAssociations", "bpmn:DataOutputAssociation", { id: edge.id, targetRef: target });
    } else {
      this.add(this.process, "artifacts", "bpmn:Association", { id: edge.id, sourceRef: source, targetRef: target });
    }
  }

  private route(edge: BpmnEdge, from: BpmnNode, to: BpmnNode): void {
    const element = edgesOf(this.definitions).get(edge.id)!.element;
    const line = drawingOf(this.definitions).get(edge.id)
      ?? this.add(this.plane, "planeElement", "bpmndi:BPMNEdge", { id: `${edge.id}_di`, bpmnElement: element });
    const points = [
      endOf(from, edge.points[0] ?? centreOf(to)), ...edge.points,
      endOf(to, edge.points[edge.points.length - 1] ?? centreOf(from)),
    ];
    line.set("waypoint", points.map((p) => this.create("dc:Point", { x: p.x, y: p.y }, line)));
  }

  write(model: BpmnModel): void {
    const before = modelOf(this.definitions);
    const wantedNodes = new Set(model.nodes.map((n) => n.id));
    const wantedEdges = new Map(model.edges.map((e) => [e.id, e]));
    for (const edge of before.edges) {
      const wanted = wantedEdges.get(edge.id);
      if (!wanted || wanted.source !== edge.source || wanted.target !== edge.target || wanted.kind !== edge.kind) {
        this.removeEdge(edge.id);
      }
    }
    for (const node of before.nodes) {
      if (!wantedNodes.has(node.id)) this.removeNode(node.id);
    }

    for (const node of model.nodes) {
      const held = nodesOf(this.definitions).get(node.id);
      if (!held) this.createNode(node);
      let element = held ? held.element : nodesOf(this.definitions).get(node.id)!.element;
      if (held && held.type !== node.type) element = this.retype(held, node.type);
      const old = before.nodes.find((n) => n.id === node.id);
      if (old && old.name !== node.name) setName(element, node.name);
      this.place(element, node);
    }

    const types = new Map(model.nodes.map((n) => [n.id, n.type]));
    const boxes = new Map(model.nodes.map((n) => [n.id, n]));
    const oldBoxes = new Map(before.nodes.map((n) => [n.id, n]));
    const moved = (id: string) => {
      const old = oldBoxes.get(id);
      const now = boxes.get(id)!;
      return !old || old.x !== now.x || old.y !== now.y || old.width !== now.width || old.height !== now.height;
    };
    for (const edge of model.edges) {
      const old = before.edges.find((e) => e.id === edge.id);
      const present = edgesOf(this.definitions).has(edge.id);
      if (!present) this.createEdge(edge, types);
      const element = edgesOf(this.definitions).get(edge.id)!.element;
      if (edge.kind === "sequence" && (!present || old?.label !== edge.label)) element.set("name", edge.label || undefined);
      const rerouted = JSON.stringify(old?.points) !== JSON.stringify(edge.points);
      if (!present || rerouted || moved(edge.source) || moved(edge.target)) {
        this.route(edge, boxes.get(edge.source)!, boxes.get(edge.target)!);
      }
    }
  }
}

/**
 * @param xml The document the model was read from.
 * @param model What it should draw.
 * @returns The changed document.
 */
export async function writeDrawing(xml: string, model: BpmnModel): Promise<string> {
  const { moddle, definitions } = await parse(xml);
  new Writer(moddle, definitions).write(model);
  return (await moddle.toXML(definitions)).xml;
}
