/**
 * Module: modules/traceability/rulesGraph
 *
 * Turns traceability rules into the boxes and arrows of their diagram, as a pure function placed by a layered layout.
 *
 * Responsibilities:
 * - A box per record type and sub-type; an arrow from the records a rule judges to each record it asks for.
 * - An OR junction where one of several parts is enough and an AND junction where every part must hold, nested as the rule
 *   nests them. A requirement that names several record types counts any of them, so it is an OR.
 * - The condition of a rule on the arrow that leaves its box, and what is particular about a link (its link types, its
 *   count, the state of the linked record) on the arrow that reaches the linked record.
 * - Which rule each arrow and junction belongs to.
 *
 * Design decisions:
 * - An arrow points from the record that needs the link to the record it needs, whichever of the two authors the link, as a
 *   policy is drawn. A Blocking rule is a solid line and any other level a dashed one.
 * - The drawing runs from right to left: what is needed stands left of what needs it, so the context a project starts from is
 *   on the left and an arrow points back to it.
 * - A sub-type a rule is limited to by a condition gives the same box as one it is limited to by its own field, so two rules
 *   on the same records meet in one box.
 * - The layout is given the size of each line's text and lays out every line of a pair of boxes on its own path, so parallel
 *   rules and their texts do not cover one another. It is deterministic: the same rules give the same drawing.
 *
 * Dependencies: `@dagrejs/dagre`, `components/GraphCanvas` (types only), `ruleTree`.
 */
import dagre from "@dagrejs/dagre";

import type { GraphCanvasEdge, GraphCanvasNode } from "../../components/GraphCanvas";
import { conditionsText, describeNode, sharedCondition } from "./ruleTree";
import {
  APPROVAL_CONDITION_LABEL, LINK_PROJECT_LABEL, OWNER_SCOPE_LABEL, type EditorOptions, type Rule, type RuleNode, type TypeTarget,
} from "./ruleTypes";

/** The drawing: what the canvas takes, and the rule of each line and junction by its id. */
export interface RulesGraph {
  nodes: GraphCanvasNode[];
  edges: GraphCanvasEdge[];
  ruleOf: Map<string, string>;
}

const BOX_WIDTH = 168;
const BOX_LINE_CHARS = 20;
/** Canvas units a character of a box's name takes: the width of a wide letter, so no name passes its box. */
const BOX_CHAR = 9;
const JUNCTION = { width: 76, height: 52 };
/** A mid grey that reads on the light and the dark surface: the drawing is an image, so it cannot follow the theme. */
const JUNCTION_LINE = "#7d8794";
const DIAMOND = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${JUNCTION.width} ${JUNCTION.height}"><path d="M${JUNCTION.width / 2} 1L${JUNCTION.width - 1} ${JUNCTION.height / 2}L${JUNCTION.width / 2} ${JUNCTION.height - 1}L1 ${JUNCTION.height / 2}Z" fill="none" stroke="${JUNCTION_LINE}" stroke-width="1.5"/></svg>`;
/** Canvas units a character of a line's text takes, and the height of one line of it. */
const CHAR_WIDTH = 7;
const TEXT_LINE = 18;
const EDGE_LINE_CHARS = 26;

/** `text` over several lines of at most about `limit` characters, broken between words only. */
export function wrapWords(text: string, limit: number): string {
  const lines: string[] = [];
  for (const word of text.split(" ")) {
    const last: string | undefined = lines[lines.length - 1];
    if (last !== undefined && last.length + 1 + word.length <= limit) lines[lines.length - 1] = `${last} ${word}`;
    else lines.push(word);
  }
  return lines.join("\n");
}

/** The sub-type a rule's condition limits it to, and what is left of the condition once the box says it. */
function splitCondition(rule: Rule): { subtype: string | null; rest: RuleNode | null } {
  const names = (node: RuleNode) => node.op === "condition" && node.field === "subtype" && node.operator === "equals" && typeof node.value === "string";
  const node = rule.applies_when;
  if (rule.source_subtype || !node) return { subtype: rule.source_subtype, rest: node };
  if (names(node)) return { subtype: node.value as string, rest: null };
  if (node.op !== "all") return { subtype: null, rest: node };
  const children = node.children ?? [];
  const named = children.filter(names);
  if (named.length !== 1) return { subtype: null, rest: node };
  const others = children.filter((child) => child !== named[0]);
  return { subtype: named[0].value as string, rest: others.length === 0 ? null : others.length === 1 ? others[0] : { ...node, children: others } };
}

/** `text` with its first letter a capital, as the first word on a line. */
const sentenceCase = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/**
 * What is particular about a link requirement: its link types, count, linked record's owner and state, and projects. A
 * condition of one record type is on that type's own line instead (`conditionsText`).
 */
function linkText(node: RuleNode, options: EditorOptions): string {
  const parts: string[] = [];
  if (node.link_types?.mode === "untyped") parts.push("Untyped link");
  if (node.link_types?.mode === "types") {
    parts.push((node.link_types.ids ?? []).map((id) => {
      const type = options.link_types.find((l) => l.id === id);
      return (node.direction === "incoming" ? type?.reverse_name : type?.forward_name) ?? "Removed link type";
    }).join(" or "));
  }
  const min = node.min ?? 1;
  const max = node.max ?? null;
  if (max !== null) parts.push(min === max ? `exactly ${min}` : min === 0 ? `at most ${max}` : `${min} to ${max}`);
  else if (min > 1) parts.push(`at least ${min}`);
  const approval = sharedCondition(node.targets ?? [], "approval");
  if (approval && approval !== "any") parts.push(APPROVAL_CONDITION_LABEL[approval].toLowerCase());
  const owner = sharedCondition(node.targets ?? [], "owner_scope");
  if (owner && owner !== "any") parts.push(`owned by the ${OWNER_SCOPE_LABEL[owner].toLowerCase()}`);
  if (node.projects && node.projects.length > 0) parts.push(`in: ${node.projects.map((p) => LINK_PROJECT_LABEL[p].toLowerCase()).join(", ")}`);
  return sentenceCase(parts.join(", "));
}

/** Collects the boxes and lines of the rules, before they are placed. */
class Builder {
  readonly nodes = new Map<string, GraphCanvasNode>();
  readonly edges: GraphCanvasEdge[] = [];
  readonly ruleOf = new Map<string, string>();
  private readonly options: EditorOptions;

  constructor(options: EditorOptions) {
    this.options = options;
  }

  /** The box of a record type and sub-type, added once however many rules name it. */
  box(type: string, subtype: string | null | undefined): string {
    const id = `type:${type}|${(subtype ?? "").trim().toLowerCase()}`;
    if (!this.nodes.has(id)) {
      const name = this.options.types.find((t) => t.artefact_type === type)?.label ?? type;
      const label = [wrapWords(name, BOX_LINE_CHARS), ...(subtype ? [wrapWords(`(${subtype})`, BOX_LINE_CHARS)] : [])].join("\n");
      const lines = label.split("\n");
      const width = Math.max(BOX_WIDTH, Math.max(...lines.map((line) => line.length)) * BOX_CHAR + 24);
      this.nodes.set(id, { id, label, x: 0, y: 0, width, height: 28 + lines.length * 20 });
    }
    return id;
  }

  /** A box that is not a record type: a junction or a condition on the judged record itself. */
  private part(rule: Rule, look: Partial<GraphCanvasNode> & { label: string }): string {
    const id = `part:${rule.id}:${this.nodes.size}`;
    this.nodes.set(id, { id, x: 0, y: 0, ...JUNCTION, ...look });
    this.ruleOf.set(id, rule.id);
    return id;
  }

  private line(rule: Rule, source: string, target: string, texts: string[]): void {
    const id = `line:${rule.id}:${this.edges.length}`;
    const label = texts.filter(Boolean).map((text) => wrapWords(text, EDGE_LINE_CHARS)).join("\n");
    this.edges.push({
      id, source, target, dashed: rule.level !== "required", ...(label ? { label } : {}),
      direction: this.nodes.get(target)?.marker ? "none" : "forward",
    });
    this.ruleOf.set(id, rule.id);
  }

  /** A diamond where the lines of a group part. */
  private diamond(rule: Rule, text: string): string {
    return this.part(rule, { label: text, marker: true, symbolSvg: DIAMOND, markerText: { lines: [text], onFill: false } });
  }

  /** Draws what `node` asks for as lines leaving `from`; `texts` are written on the first line. */
  requirement(rule: Rule, node: RuleNode, from: string, texts: string[]): void {
    const junction = (label: string): string => {
      const id = this.diamond(rule, label);
      this.line(rule, from, id, texts);
      return id;
    };
    if (node.op === "all" || node.op === "any") {
      const children = node.children ?? [];
      if (children.length === 1) {
        this.requirement(rule, children[0], from, texts);
        return;
      }
      const at = junction(node.op === "all" ? "AND" : "OR");
      children.forEach((child) => this.requirement(rule, child, at, []));
      return;
    }
    if (node.op === "not") {
      const at = junction("NOT");
      if (node.child) this.requirement(rule, node.child, at, []);
      return;
    }
    if (node.op === "condition") {
      const label = wrapWords(describeNode(node, this.options, rule.source_type), BOX_LINE_CHARS);
      const at = this.part(rule, { label, dashed: true, width: BOX_WIDTH, height: 28 + label.split("\n").length * 20 });
      this.line(rule, from, at, texts);
      return;
    }
    const targets: TypeTarget[] = node.targets ?? [];
    const about = linkText(node, this.options);
    if (targets.length === 1) {
      this.line(rule, from, this.box(targets[0].artefact_type, targets[0].subtype), [...texts, about, sentenceCase(conditionsText(targets[0], this.options))]);
      return;
    }
    const at = this.diamond(rule, "OR");
    this.line(rule, from, at, [...texts, about]);
    targets.forEach((target) => this.line(rule, at, this.box(target.artefact_type, target.subtype), [sentenceCase(conditionsText(target, this.options))]));
  }
}

type Point = { x: number; y: number };
const newGraph = () => new dagre.graphlib.Graph({ multigraph: true });
type Graph = ReturnType<typeof newGraph>;

/** One layout of the boxes and lines, with the boxes given to the layout in the order `nodes` has them. */
function layOut(nodes: GraphCanvasNode[], edges: GraphCanvasEdge[]): Graph {
  const graph = newGraph();
  graph.setGraph({ rankdir: "RL", nodesep: 32, ranksep: 56, edgesep: 24, marginx: 0, marginy: 0 });
  graph.setDefaultEdgeLabel(() => ({}));
  for (const node of nodes) graph.setNode(node.id, { width: node.width ?? BOX_WIDTH, height: node.height ?? JUNCTION.height });
  for (const edge of edges) {
    if (edge.source === edge.target) continue;
    const lines = edge.label?.split("\n") ?? [];
    graph.setEdge(edge.source, edge.target, {
      width: Math.max(0, ...lines.map((line) => line.length)) * CHAR_WIDTH + (lines.length > 0 ? 16 : 0),
      height: lines.length * TEXT_LINE, labelpos: "c",
    }, edge.id);
  }
  dagre.layout(graph);
  return graph;
}

/** The path the layout gives a line; a line with text runs level through the room kept for the text. */
function pathOf(graph: Graph, edge: GraphCanvasEdge): Point[] {
  const laid = graph.edge(edge.source, edge.target, edge.id);
  const points: Point[] = laid.points.map(({ x, y }: Point) => ({ x, y }));
  if (!edge.label) return points;
  const at = points.findIndex((p) => Math.abs(p.x - laid.x) < 1 && Math.abs(p.y - laid.y) < 1);
  if (at <= 0 || at === points.length - 1) return points;
  return [...points.slice(0, at), { x: laid.x + laid.width / 2, y: laid.y }, { x: laid.x - laid.width / 2, y: laid.y }, ...points.slice(at + 1)];
}

/** Which side of the line through `a` and `b` the point `p` is on. */
const side = (a: Point, b: Point, p: Point) => Math.sign((b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x));

/** How many times the paths cross one another; paths that only meet at an end do not cross. */
function crossings(paths: Point[][]): number {
  const segments = paths.flatMap((path, line) => path.slice(1).map((to, i) => ({ line, from: path[i], to })));
  let count = 0;
  segments.forEach((a, i) => {
    for (const b of segments.slice(i + 1)) {
      if (a.line !== b.line && side(a.from, a.to, b.from) * side(a.from, a.to, b.to) < 0 && side(b.from, b.to, a.from) * side(b.from, b.to, a.to) < 0) count += 1;
    }
  });
  return count;
}

/**
 * Places the boxes and gives each line its path; a line from a box to itself keeps the canvas's own loop. The layout breaks
 * ties by the order it is given, so it is run on each order of the boxes and lines, both forward and reversed, and the first
 * with the fewest crossings is used.
 */
function place(nodes: GraphCanvasNode[], edges: GraphCanvasEdge[]): Pick<RulesGraph, "nodes" | "edges"> {
  const joining = edges.filter((edge) => edge.source !== edge.target);
  let best: { graph: Graph; count: number } | null = null;
  const orders: Array<[GraphCanvasNode[], GraphCanvasEdge[]]> = [
    [nodes, edges], [nodes, [...edges].reverse()], [[...nodes].reverse(), edges], [[...nodes].reverse(), [...edges].reverse()],
  ];
  for (const [boxes, lines] of orders) {
    const graph = layOut(boxes, lines);
    const count = crossings(joining.map((edge) => pathOf(graph, edge)));
    if (!best || count < best.count) best = { graph, count };
    if (count === 0) break;
  }
  const { graph } = best!;
  return {
    nodes: nodes.map((node) => {
      const at = graph.node(node.id);
      return { ...node, x: at.x - at.width / 2, y: at.y - at.height / 2 };
    }),
    edges: edges.map((edge) => {
      if (edge.source === edge.target) return edge;
      const path = pathOf(graph, edge);
      const { x, y } = graph.edge(edge.source, edge.target, edge.id);
      return { ...edge, sourceAt: path[0], targetAt: path[path.length - 1], points: path.slice(1, -1), ...(edge.label ? { labelAt: { x, y } } : {}) };
    }),
  };
}

/**
 * @param rules The rules to draw, in order (the order breaks ties in the layout).
 * @param options What their parts are named from.
 */
export function rulesGraph(rules: readonly Rule[], options: EditorOptions): RulesGraph {
  const builder = new Builder(options);
  for (const rule of rules) {
    const { subtype, rest } = splitCondition(rule);
    const source = builder.box(rule.source_type, subtype);
    builder.requirement(rule, rule.requires, source, rest ? [`If ${describeNode(rest, options, rule.source_type)}`] : []);
  }
  return { ...place([...builder.nodes.values()], builder.edges), ruleOf: builder.ruleOf };
}
