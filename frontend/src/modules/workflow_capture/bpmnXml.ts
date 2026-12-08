/**
 * Module: modules/workflow_capture/bpmnXml
 *
 * Reads a BPMN 2.0 document into the editor's model (`bpmnModel`) and writes an edited model back into it, with
 * `bpmn-moddle`.
 *
 * Responsibilities:
 * - `readDrawing`: the pools, lanes, elements and connections a document draws, with their places.
 * - `writeDrawing`: the original document changed to draw the model.
 * - `lacksShapes`: whether a document says what a process is and nothing about where it is drawn.
 *
 * Design decisions:
 * - A model is written into the document it was read from, so content the editor does not draw (other BPMN elements,
 *   documentation, extension elements) is kept. Only what differs is touched: an unchanged name keeps its line breaks and
 *   an unmoved connection keeps its route.
 * - The elements projected are those the server projects (`backend/app/modules/workflow_capture/bpmn_xml.py`): the
 *   direct contents of a process or collaboration. `bpmnCases.json` holds documents both readers are tested against.
 * - An error boundary event on an activity is read as one that draws failure paths, and is placed on its activity when
 *   the document gives it no shape.
 * - The content of a sub-process is not shown; it moves with the sub-process.
 *
 * External dependencies: `bpmn-moddle` (MIT).
 */
import { BpmnModdle, type ModdleElement } from "bpmn-moddle";

import {
  ACTIVITY_TYPES, BOUNDARY_SIZE, BPMN_SIZES, centreOf, containerAt, freePosition, routeFor, type BpmnContainer, type BpmnEdge,
  type BpmnEdgeKind, type BpmnModel, type BpmnNode, type BpmnOther, type BpmnStepType, type Box, type Point,
} from "./bpmnModel";
import { POOL_SIZE, orderContainers } from "./bpmnPools";

const ELEMENT_BY_TYPE: Record<BpmnStepType, string> = {
  task: "bpmn:Task", user_task: "bpmn:UserTask", service_task: "bpmn:ServiceTask", manual_task: "bpmn:ManualTask",
  send_task: "bpmn:SendTask", receive_task: "bpmn:ReceiveTask", script_task: "bpmn:ScriptTask",
  business_rule_task: "bpmn:BusinessRuleTask", start_event: "bpmn:StartEvent",
  intermediate_event: "bpmn:IntermediateThrowEvent", end_event: "bpmn:EndEvent",
  exclusive_gateway: "bpmn:ExclusiveGateway", parallel_gateway: "bpmn:ParallelGateway",
  inclusive_gateway: "bpmn:InclusiveGateway", event_based_gateway: "bpmn:EventBasedGateway",
  complex_gateway: "bpmn:ComplexGateway", call_activity: "bpmn:CallActivity", sub_process: "bpmn:SubProcess",
  transaction: "bpmn:Transaction", adhoc_sub_process: "bpmn:AdHocSubProcess",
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

const rootsOf = (definitions: ModdleElement, type: string) => list(definitions, "rootElements").filter((e) => e.$type === type);
const collaborationOf = (definitions: ModdleElement): ModdleElement | undefined => rootsOf(definitions, "bpmn:Collaboration")[0];
const participantsOf = (definitions: ModdleElement): ModdleElement[] => {
  const found = collaborationOf(definitions);
  return found ? list(found, "participants").filter((p) => p.id) : [];
};
const processOf = (participant: ModdleElement) => participant.get<ModdleElement | undefined>("processRef");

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

/** Every element directly in a process or collaboration, by id. */
function directOf(definitions: ModdleElement): Map<string, Held> {
  const found = new Map<string, Held>();
  for (const container of containersOf(definitions)) {
    for (const siblings of collectionsOf(container)) {
      for (const element of siblings) {
        if (element.id) found.set(element.id, { element, siblings });
      }
    }
  }
  return found;
}

function nodesOf(definitions: ModdleElement): Map<string, Held & { type: BpmnStepType }> {
  const found = new Map<string, Held & { type: BpmnStepType }>();
  for (const [id, held] of directOf(definitions)) {
    const type = TYPE_BY_ELEMENT.get(held.element.$type);
    if (type) found.set(id, { ...held, type });
  }
  return found;
}

interface HeldEdge extends Held {
  kind: BpmnEdgeKind;
  source: string | undefined;
  target: string | undefined;
}

const KIND_BY_ELEMENT: Record<string, BpmnEdgeKind> = {
  "bpmn:SequenceFlow": "sequence", "bpmn:MessageFlow": "message", "bpmn:Association": "association",
};

/** Every connection of the document, including those that reach something the editor does not draw. */
function edgesOf(definitions: ModdleElement): Map<string, HeldEdge> {
  const found = new Map<string, HeldEdge>();
  const ref = (element: ModdleElement, property: string) => element.get<ModdleElement | undefined>(property)?.id;
  const direct = directOf(definitions);
  for (const [id, { element, siblings }] of direct) {
    const kind = KIND_BY_ELEMENT[element.$type];
    if (kind) found.set(id, { element, siblings, kind, source: ref(element, "sourceRef"), target: ref(element, "targetRef") });
  }
  for (const [nodeId, { element: activity }] of direct) {
    const type = TYPE_BY_ELEMENT.get(activity.$type);
    if (!type || !ACTIVITY_TYPES.includes(type)) continue;
    for (const element of list(activity, "dataInputAssociations")) {
      const source = element.get<ModdleElement[] | undefined>("sourceRef")?.[0]?.id;
      if (element.id) {
        found.set(element.id, { element, siblings: list(activity, "dataInputAssociations"), kind: "association", source, target: nodeId });
      }
    }
    for (const element of list(activity, "dataOutputAssociations")) {
      if (element.id) {
        found.set(element.id, {
          element, siblings: list(activity, "dataOutputAssociations"), kind: "association", source: nodeId,
          target: ref(element, "targetRef"),
        });
      }
    }
  }
  return found;
}

interface HeldLane {
  element: ModdleElement;
  /** The lane it sits in. */
  parent: ModdleElement | null;
  /** The lane set that holds it. */
  set: ModdleElement;
  process: ModdleElement;
}

function lanesOf(definitions: ModdleElement): Map<string, HeldLane> {
  const found = new Map<string, HeldLane>();
  for (const process of rootsOf(definitions, "bpmn:Process")) {
    const walk = (sets: ModdleElement[], parent: ModdleElement | null) => {
      for (const set of sets) {
        for (const lane of list(set, "lanes")) {
          if (lane.id) found.set(lane.id, { element: lane, parent, set, process });
          const child = lane.get<ModdleElement | undefined>("childLaneSet");
          if (child) walk([child], lane);
        }
      }
    };
    walk(list(process, "laneSets"), null);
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

function boundsOf(shape: ModdleElement | undefined): Box | null {
  const bounds = shape?.get<ModdleElement | undefined>("bounds");
  if (!bounds) return null;
  const value = (property: string) => Math.round(Number(bounds.get(property)) || 0);
  return { x: value("x"), y: value("y"), width: value("width"), height: value("height") };
}

function waypointsOf(edge: ModdleElement | undefined): Point[] {
  if (!edge || edge.$type !== "bpmndi:BPMNEdge") return [];
  return list(edge, "waypoint").map((p) => ({ x: Math.round(Number(p.get("x")) || 0), y: Math.round(Number(p.get("y")) || 0) }));
}

/** The pool that shows an element's process. */
function poolOfElement(definitions: ModdleElement, element: ModdleElement): string | null {
  const process = element.$parent;
  if (process?.$type !== "bpmn:Process") return null;
  return participantsOf(definitions).find((p) => processOf(p) === process)?.id ?? null;
}

function containerModel(definitions: ModdleElement, drawing: Map<string, ModdleElement>): BpmnContainer[] {
  const found: BpmnContainer[] = [];
  const horizontal = (id: string) => drawing.get(id)?.get<boolean | undefined>("isHorizontal") !== false;
  let foot = 80;
  for (const participant of participantsOf(definitions)) {
    const id = participant.id!;
    const box = boundsOf(drawing.get(id)) ?? { x: 130, y: foot, ...POOL_SIZE };
    foot = Math.max(foot, box.y + box.height + 40);
    found.push({ id, kind: "pool", name: normalised(participant.name) || "Pool", parent: null, pool: id, horizontal: horizontal(id), ...box });
  }
  for (const [id, { element, parent, process }] of lanesOf(definitions)) {
    const pool = participantsOf(definitions).find((p) => processOf(p) === process)?.id ?? null;
    const holder = found.find((c) => c.id === (parent?.id ?? pool));
    const box = boundsOf(drawing.get(id))
      ?? (holder ? { x: holder.x + 30, y: holder.y, width: holder.width - 30, height: holder.height } : { x: 130, y: foot, ...POOL_SIZE });
    found.push({
      id, kind: "lane", name: normalised(element.name) || "Lane", parent: parent?.id ?? pool, pool,
      horizontal: horizontal(id), ...box,
    });
  }
  return orderContainers(found);
}

/** `{flow node id: deepest lane that names it}`. */
function referencedLanes(definitions: ModdleElement): Map<string, string> {
  const found = new Map<string, string>();
  for (const [laneId, { element }] of lanesOf(definitions)) {
    for (const node of list(element, "flowNodeRef")) {
      if (node?.id) found.set(node.id, laneId);
    }
  }
  return found;
}

function modelOf(definitions: ModdleElement): BpmnModel {
  const drawing = drawingOf(definitions);
  const model: BpmnModel = { nodes: [], edges: [], containers: containerModel(definitions, drawing), others: [], placed: {} };
  const referenced = referencedLanes(definitions);
  for (const [id, { element, type }] of nodesOf(definitions)) {
    const size = BPMN_SIZES[type];
    const bounds = boundsOf(drawing.get(id)) ?? { ...freePosition(model.nodes, size), ...size };
    const pool = poolOfElement(definitions, element);
    let container: string | null = referenced.get(id) ?? null;
    // An annotation or data object is no flow node, so a lane holds it by where it is drawn.
    if (!container && (type === "annotation" || type === "data_object") && drawing.has(id)) {
      const inProcess = element.$parent?.$type === "bpmn:Process";
      container = containerAt(model, centreOf(bounds), inProcess ? pool : undefined)?.id ?? null;
    }
    model.nodes.push({ id, type, name: nameOf(element), ...bounds, container: container ?? pool });
  }

  const drawn = new Set([...model.nodes.map((n) => n.id), ...model.containers.map((c) => c.id)]);
  for (const [id, { element }] of directOf(definitions)) {
    if (drawn.has(id)) continue;
    const attachedTo = element.get<ModdleElement | undefined>("attachedToRef")?.id ?? null;
    const host = model.nodes.find((n) => n.id === attachedTo);
    const error = element.$type === "bpmn:BoundaryEvent" && host !== undefined && ACTIVITY_TYPES.includes(host.type)
      && list(element, "eventDefinitions").some((definition) => definition.$type === "bpmn:ErrorEventDefinition");
    const box = boundsOf(drawing.get(id)) ?? (error ? {
      x: host.x + host.width - BOUNDARY_SIZE.width - 8, y: host.y + host.height - BOUNDARY_SIZE.height / 2, ...BOUNDARY_SIZE,
    } : undefined);
    if (!box) continue;
    const inProcess = element.$parent?.$type === "bpmn:Process";
    const tag = element.$type.replace("bpmn:", "");
    const other: BpmnOther = {
      id, tag: tag.charAt(0).toLowerCase() + tag.slice(1), name: normalised(element.name),
      attachedTo,
      ...(error ? { error: true as const } : {}),
      container: inProcess ? poolOfElement(definitions, element) : containerAt(model, centreOf(box))?.pool ?? null,
      ...box,
    };
    model.others.push(other);
  }

  const known = new Set([
    ...model.nodes.map((n) => n.id), ...model.containers.filter((c) => c.kind === "pool").map((c) => c.id),
    ...model.others.map((o) => o.id),
  ]);
  for (const [id, held] of edgesOf(definitions)) {
    if (!held.source || !held.target || !known.has(held.source) || !known.has(held.target)) continue;
    const edge: BpmnEdge = {
      id, kind: held.kind, source: held.source, target: held.target, label: normalised(held.element.name),
      points: waypointsOf(drawing.get(id)),
    };
    if (edge.points.length < 2) edge.points = routeFor(model, edge);
    model.edges.push(edge);
  }
  return model;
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

/**
 * @param xml A BPMN 2.0 document.
 * @returns True when it has steps and none of them has a place.
 * @throws When the text is not a BPMN document.
 */
export async function lacksShapes(xml: string): Promise<boolean> {
  const { definitions } = await parse(xml);
  const nodes = [...nodesOf(definitions).keys()];
  const drawing = drawingOf(definitions);
  return nodes.length > 0 && nodes.every((id) => !drawing.has(id));
}

/** Changes one parsed document so that it draws a model. */
class Writer {
  private readonly moddle: BpmnModdle;
  private readonly definitions: ModdleElement;

  constructor(moddle: BpmnModdle, definitions: ModdleElement) {
    this.moddle = moddle;
    this.definitions = definitions;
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

  private newId(prefix: string): string {
    const bytes = crypto.getRandomValues(new Uint8Array(6));
    return `${prefix}_${Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("")}`;
  }

  private mainProcess(): ModdleElement {
    return rootsOf(this.definitions, "bpmn:Process")[0]
      ?? this.add(this.definitions, "rootElements", "bpmn:Process", { id: "Process_1", isExecutable: false });
  }

  private plane(): ModdleElement {
    const found = planeOf(this.definitions);
    if (found) return found;
    const diagram = this.add(this.definitions, "diagrams", "bpmndi:BPMNDiagram", { id: "BPMNDiagram_1" });
    const shown = collaborationOf(this.definitions) ?? this.mainProcess();
    const plane = this.create("bpmndi:BPMNPlane", { id: "BPMNPlane_1", bpmnElement: shown }, diagram);
    diagram.set("plane", plane);
    return plane;
  }

  private drop(collection: ModdleElement[], element: ModdleElement): void {
    const at = collection.indexOf(element);
    if (at >= 0) collection.splice(at, 1);
  }

  private dropDrawing(elementId: string): void {
    const part = drawingOf(this.definitions).get(elementId);
    if (part) this.drop(list(this.plane(), "planeElement"), part);
  }

  /** Removes a connection with its line and every reference to it. */
  private removeEdge(id: string): void {
    const held = edgesOf(this.definitions).get(id);
    if (!held) return;
    const { element, siblings } = held;
    if (element.$type === "bpmn:DataInputAssociation") {
      const activity = element.$parent;
      const placeholder = element.get<ModdleElement | undefined>("targetRef");
      if (activity && placeholder?.name === PLACEHOLDER) this.drop(list(activity, "properties"), placeholder);
    }
    this.drop(siblings, element);
    for (const { element: node } of directOf(this.definitions).values()) {
      if (!TYPE_BY_ELEMENT.has(node.$type) && node.$type !== "bpmn:BoundaryEvent") continue;
      if (node.$type === "bpmn:TextAnnotation" || node.$type === "bpmn:DataObjectReference") continue;
      for (const property of ["incoming", "outgoing"]) this.drop(list(node, property), element);
    }
    this.dropDrawing(id);
  }

  private dropFromLanes(id: string): void {
    for (const { element } of lanesOf(this.definitions).values()) {
      const refs = list(element, "flowNodeRef");
      for (let at = refs.length - 1; at >= 0; at -= 1) {
        if (refs[at]?.id === id) refs.splice(at, 1);
      }
    }
  }

  /** Removes an element with the connections and lane references that name it. */
  private removeElement(id: string): void {
    const held = directOf(this.definitions).get(id);
    if (!held) return;
    for (const [edgeId, edge] of edgesOf(this.definitions)) {
      if (edge.source === id || edge.target === id) this.removeEdge(edgeId);
    }
    // A boundary event cannot stay without the activity it is attached to.
    for (const boundary of this.attachedTo(id)) this.removeElement(boundary.id!);
    this.dropFromLanes(id);
    this.dropDataObject(held.element);
    this.dropDrawing(id);
    this.drop(held.siblings, held.element);
  }

  private attachedTo(id: string): ModdleElement[] {
    return [...directOf(this.definitions).values()].map((h) => h.element).filter(
      (e) => e.$type === "bpmn:BoundaryEvent" && e.get<ModdleElement | undefined>("attachedToRef")?.id === id,
    );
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

  // --- Pools and lanes ---------------------------------------------------

  private processOfPool(poolId: string): ModdleElement {
    const participant = participantsOf(this.definitions).find((p) => p.id === poolId)!;
    const found = processOf(participant);
    if (found) return found;
    const process = this.add(this.definitions, "rootElements", "bpmn:Process", { id: this.newId("Process"), isExecutable: false });
    participant.set("processRef", process);
    return process;
  }

  private addPool(pool: BpmnContainer): void {
    let collaboration = collaborationOf(this.definitions);
    let process: ModdleElement;
    if (!collaboration) {
      process = this.mainProcess();
      const plane = this.plane();
      collaboration = this.create("bpmn:Collaboration", { id: this.newId("Collaboration") }, this.definitions);
      const roots = list(this.definitions, "rootElements");
      roots.splice(roots.indexOf(process), 0, collaboration);
      plane.set("bpmnElement", collaboration);
    } else {
      process = this.add(this.definitions, "rootElements", "bpmn:Process", { id: this.newId("Process"), isExecutable: false });
    }
    this.add(collaboration, "participants", "bpmn:Participant", { id: pool.id, name: pool.name, processRef: process });
  }

  private addLane(lane: BpmnContainer): void {
    let set: ModdleElement;
    const parent = lane.parent && lane.parent !== lane.pool ? lanesOf(this.definitions).get(lane.parent)?.element : undefined;
    if (parent) {
      let child = parent.get<ModdleElement | undefined>("childLaneSet");
      if (!child) {
        child = this.create("bpmn:LaneSet", { id: this.newId("LaneSet") }, parent);
        parent.set("childLaneSet", child);
      }
      set = child;
    } else {
      const process = lane.pool ? this.processOfPool(lane.pool) : this.mainProcess();
      set = list(process, "laneSets")[0] ?? this.add(process, "laneSets", "bpmn:LaneSet", { id: this.newId("LaneSet") });
    }
    this.add(set, "lanes", "bpmn:Lane", { id: lane.id, name: lane.name });
  }

  private removeLane(id: string): void {
    const held = lanesOf(this.definitions).get(id);
    if (!held) return;
    this.drop(list(held.set, "lanes"), held.element);
    if (list(held.set, "lanes").length === 0) {
      if (held.parent) held.parent.set("childLaneSet", undefined);
      else this.drop(list(held.process, "laneSets"), held.set);
    }
    this.dropDrawing(id);
  }

  private removePool(id: string): void {
    const collaboration = collaborationOf(this.definitions);
    const participant = participantsOf(this.definitions).find((p) => p.id === id);
    if (!collaboration || !participant) return;
    const alone = participantsOf(this.definitions).length === 1;
    const process = processOf(participant);
    this.drop(list(collaboration, "participants"), participant);
    this.dropDrawing(id);
    if (!alone && process) this.drop(list(this.definitions, "rootElements"), process);
    if (alone) {
      const main = process ?? this.mainProcess();
      for (const artifact of [...list(collaboration, "artifacts")]) {
        artifact.$parent = main;
        list(main, "artifacts").push(artifact);
      }
      this.drop(list(this.definitions, "rootElements"), collaboration);
      this.plane().set("bpmnElement", main);
    }
  }

  private place(element: ModdleElement, box: Box, extra: Record<string, unknown> = {}): ModdleElement {
    const shape = drawingOf(this.definitions).get(element.id!)
      ?? this.add(this.plane(), "planeElement", "bpmndi:BPMNShape", { id: `${element.id}_di`, bpmnElement: element, ...extra });
    const current = boundsOf(shape);
    const { x, y, width, height } = box;
    if (current && current.x === x && current.y === y && current.width === width && current.height === height) return shape;
    shape.set("bounds", this.create("dc:Bounds", { x, y, width, height }, shape));
    // A label placed beside the shape moves with it.
    const label = shape.get<ModdleElement | undefined>("label")?.get<ModdleElement | undefined>("bounds");
    if (current && label) {
      label.set("x", Number(label.get("x")) + x - current.x);
      label.set("y", Number(label.get("y")) + y - current.y);
    }
    return shape;
  }

  /** Moves the shapes and lines of everything inside an element. */
  private moveInner(element: ModdleElement, dx: number, dy: number): void {
    if (!dx && !dy) return;
    const drawing = drawingOf(this.definitions);
    const walk = (parent: ModdleElement) => {
      for (const property of ["flowElements", "artifacts"]) {
        for (const child of (parent as unknown as Record<string, ModdleElement[] | undefined>)[property] ?? []) {
          const part = child.id ? drawing.get(child.id) : undefined;
          const box = boundsOf(part);
          if (box) this.place(child, { ...box, x: box.x + dx, y: box.y + dy });
          else if (part) {
            for (const point of list(part, "waypoint")) {
              point.set("x", Number(point.get("x")) + dx);
              point.set("y", Number(point.get("y")) + dy);
            }
          }
          walk(child);
        }
      }
    };
    walk(element);
  }

  // --- Elements -----------------------------------------------------------

  private createNode(node: BpmnNode, process: ModdleElement): void {
    const type = ELEMENT_BY_TYPE[node.type];
    const element = node.type === "annotation"
      ? this.add(process, "artifacts", type, { id: node.id })
      : this.add(process, "flowElements", type, { id: node.id });
    setName(element, node.name);
    if (node.type === "data_object") this.giveData(element);
  }

  private giveData(element: ModdleElement): void {
    const data = this.add(element.$parent!, "flowElements", "bpmn:DataObject", { id: `DataObject_${element.id}` });
    element.set("dataObjectRef", data);
  }

  /** Moves an element held by a process into another one. */
  private moveTo(element: ModdleElement, process: ModdleElement): void {
    const from = element.$parent;
    if (!from || from === process || from.$type !== "bpmn:Process") return;
    const property = list(from, "artifacts").includes(element) ? "artifacts" : "flowElements";
    this.drop(list(from, property), element);
    element.$parent = process;
    list(process, property).push(element);
    const data = element.$type === "bpmn:DataObjectReference" ? element.get<ModdleElement | undefined>("dataObjectRef") : undefined;
    if (data) this.moveTo(data, process);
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
    drawingOf(this.definitions).get(element.id!)?.set("bpmnElement", next);
    for (const { element: lane } of lanesOf(this.definitions).values()) {
      const refs = list(lane, "flowNodeRef");
      const at = refs.indexOf(element);
      if (at >= 0) refs.splice(at, 1, next);
    }
    for (const boundary of this.attachedTo(element.id!)) boundary.set("attachedToRef", next);
    for (const edge of edgesOf(this.definitions).values()) {
      for (const property of ["sourceRef", "targetRef"]) {
        if (edge.element.get(property) === element) edge.element.set(property, next);
      }
    }
    return next;
  }

  private writeNode(node: BpmnNode, model: BpmnModel, before: BpmnModel): void {
    const pool = model.containers.find((c) => c.id === node.container)?.pool ?? null;
    const process = () => (pool ? this.processOfPool(pool) : this.mainProcess());
    const held = nodesOf(this.definitions).get(node.id);
    if (!held) this.createNode(node, process());
    let element = held ? held.element : nodesOf(this.definitions).get(node.id)!.element;
    if (held && held.type !== node.type) element = this.retype(held, node.type);
    const old = before.nodes.find((n) => n.id === node.id);
    if (old && old.name !== node.name) setName(element, node.name);
    if (!old || old.container !== node.container) {
      if (pool && element.$parent?.$type === "bpmn:Process") {
        this.moveTo(element, process());
        for (const boundary of this.attachedTo(node.id)) this.moveTo(boundary, process());
      }
      this.dropFromLanes(node.id);
      const lane = lanesOf(this.definitions).get(node.container ?? "")?.element;
      // Only a flow node is named by a lane.
      if (lane && node.type !== "annotation" && node.type !== "data_object") list(lane, "flowNodeRef").push(element);
    }
    this.place(element, node);
    if (old) this.moveInner(element, node.x - old.x, node.y - old.y);
  }

  /** Adds an error boundary event to the process of the activity it is on. */
  private createBoundary(other: BpmnOther): void {
    const host = directOf(this.definitions).get(other.attachedTo ?? "")?.element;
    if (!host) return;
    const event = this.add(host.$parent!, "flowElements", "bpmn:BoundaryEvent", { id: other.id, attachedToRef: host });
    setName(event, other.name);
    this.add(event, "eventDefinitions", "bpmn:ErrorEventDefinition", { id: this.newId("ErrorEventDefinition") });
  }

  // --- Connections --------------------------------------------------------

  private createEdge(edge: BpmnEdge): void {
    const element = (id: string) => directOf(this.definitions).get(id)?.element
      ?? participantsOf(this.definitions).find((p) => p.id === id)!;
    const source = element(edge.source);
    const target = element(edge.target);
    const from = TYPE_BY_ELEMENT.get(source.$type);
    const to = TYPE_BY_ELEMENT.get(target.$type);
    if (edge.kind === "message") {
      this.add(collaborationOf(this.definitions)!, "messageFlows", "bpmn:MessageFlow", {
        id: edge.id, sourceRef: source, targetRef: target,
      });
    } else if (edge.kind === "sequence") {
      const flow = this.add(source.$parent!, "flowElements", "bpmn:SequenceFlow", { id: edge.id, sourceRef: source, targetRef: target });
      list(source, "outgoing").push(flow);
      list(target, "incoming").push(flow);
    } else if (from === "data_object" && to && ACTIVITY_TYPES.includes(to)) {
      // The schema requires a target; a placeholder property of the activity stands for it, as other tools write it.
      const placeholder = this.add(target, "properties", "bpmn:Property", { id: `Property_${edge.id}`, name: PLACEHOLDER });
      this.add(target, "dataInputAssociations", "bpmn:DataInputAssociation", { id: edge.id, sourceRef: [source], targetRef: placeholder });
    } else if (to === "data_object" && from && ACTIVITY_TYPES.includes(from)) {
      this.add(source, "dataOutputAssociations", "bpmn:DataOutputAssociation", { id: edge.id, targetRef: target });
    } else {
      const holder = source.$parent?.$type === "bpmn:Process" ? source.$parent : this.mainProcess();
      this.add(holder, "artifacts", "bpmn:Association", { id: edge.id, sourceRef: source, targetRef: target });
    }
  }

  private writeEdge(edge: BpmnEdge, old: BpmnEdge | undefined): void {
    const present = edgesOf(this.definitions).has(edge.id);
    if (!present) this.createEdge(edge);
    const element = edgesOf(this.definitions).get(edge.id)!.element;
    if (edge.kind !== "association" && (!present || old?.label !== edge.label)) element.set("name", edge.label || undefined);
    if (edge.kind === "sequence") {
      const source = element.get<ModdleElement>("sourceRef");
      if (source.$parent && element.$parent !== source.$parent) this.moveTo(element, source.$parent);
    }
    const drawn = drawingOf(this.definitions).get(edge.id);
    if (drawn && JSON.stringify(old?.points) === JSON.stringify(edge.points)) return;
    const line = drawn ?? this.add(this.plane(), "planeElement", "bpmndi:BPMNEdge", { id: `${edge.id}_di`, bpmnElement: element });
    line.set("waypoint", edge.points.map((p) => this.create("dc:Point", { x: p.x, y: p.y }, line)));
  }

  write(model: BpmnModel): void {
    const before = modelOf(this.definitions);
    const edges = new Map(model.edges.map((e) => [e.id, e]));
    for (const edge of before.edges) {
      const wanted = edges.get(edge.id);
      if (!wanted || wanted.source !== edge.source || wanted.target !== edge.target || wanted.kind !== edge.kind) {
        this.removeEdge(edge.id);
      }
    }
    const kept = new Set([...model.nodes, ...model.others, ...model.containers].map((item) => item.id));
    for (const item of [...before.nodes, ...before.others]) {
      if (!kept.has(item.id)) this.removeElement(item.id);
    }

    const existing = new Set(before.containers.map((c) => c.id));
    for (const container of model.containers) {
      if (existing.has(container.id)) continue;
      if (container.kind === "pool") this.addPool(container);
      else this.addLane(container);
    }
    for (const node of model.nodes) this.writeNode(node, model, before);
    for (const other of model.others) {
      if (other.error && !directOf(this.definitions).has(other.id)) this.createBoundary(other);
    }
    for (const old of before.containers) {
      if (kept.has(old.id)) continue;
      if (old.kind === "lane") this.removeLane(old.id);
      else this.removePool(old.id);
    }

    for (const container of model.containers) {
      const element = container.kind === "pool"
        ? participantsOf(this.definitions).find((p) => p.id === container.id)!
        : lanesOf(this.definitions).get(container.id)!.element;
      const old = before.containers.find((c) => c.id === container.id);
      if (old && old.name !== container.name) element.set("name", container.name);
      const shape = this.place(element, container, { isHorizontal: container.horizontal });
      if (old && old.horizontal !== container.horizontal) shape.set("isHorizontal", container.horizontal);
    }
    for (const other of model.others) {
      const old = before.others.find((o) => o.id === other.id);
      const held = directOf(this.definitions).get(other.id);
      const moved = old !== undefined && (old.x !== other.x || old.y !== other.y);
      const unplaced = other.error === true && !drawingOf(this.definitions).has(other.id);
      if (held && (moved || unplaced)) this.place(held.element, other);
    }
    for (const edge of model.edges) this.writeEdge(edge, before.edges.find((e) => e.id === edge.id));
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
