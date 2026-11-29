/**
 * Module: modules/traceability/hierarchyTree
 *
 * Turns the server's derived hierarchy (kinds of record and the required links between them) into the tree the screen
 * draws: each parent kind with the kinds that must link to it beneath.
 *
 * Design decisions: rules may form a cycle or give one kind several parents, so a kind is repeated under each parent and
 * a branch stops where a kind already stands above it, saying so. Kinds no root reaches (a pure cycle) are added as
 * further roots, so no required link is left out.
 */
import type { Hierarchy, HierarchyEdge, HierarchyNode } from "./ruleTypes";

export interface HierarchyTreeNode {
  /** Unique per place in the tree: the path of kinds from its root. */
  id: string;
  node: HierarchyNode;
  /** The required link to the parent shown above, absent for a root. */
  edges: HierarchyEdge[];
  /** The kind already stands higher in this branch, so its children are not repeated. */
  repeated: boolean;
  children: HierarchyTreeNode[];
}

export const kindKey = (node: HierarchyNode): string => `${node.artefact_type}|${node.subtype ?? ""}`;

export const kindText = (node: HierarchyNode): string => (node.subtype ? `${node.label}: ${node.subtype}` : node.label);

/** @returns The roots of the tree. */
export function hierarchyTree(hierarchy: Hierarchy): HierarchyTreeNode[] {
  const reached = new Set<string>();

  function build(node: HierarchyNode, edges: HierarchyEdge[], path: string[]): HierarchyTreeNode {
    const key = kindKey(node);
    const repeated = path.includes(key);
    reached.add(key);
    const below = new Map<string, HierarchyEdge[]>();
    for (const edge of repeated ? [] : hierarchy.edges.filter((e) => kindKey(e.parent) === key)) {
      below.set(kindKey(edge.child), [...(below.get(kindKey(edge.child)) ?? []), edge]);
    }
    return {
      id: [...path, key].join(">"), node, edges, repeated,
      children: [...below.values()].map((found) => build(found[0].child, found, [...path, key])),
    };
  }

  const roots = hierarchy.roots.map((root) => build(root, [], []));
  for (const node of hierarchy.nodes) {
    if (!reached.has(kindKey(node))) roots.push(build(node, [], []));
  }
  return roots;
}
