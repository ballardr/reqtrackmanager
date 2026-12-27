/**
 * Module: modules/traceability/ruleTree
 *
 * The rule tree as the editor holds it, and what is asked of it in the browser: new parts, the number of parts and
 * levels (the server limits both), what is still missing before it can be saved, and a plain-language description.
 *
 * Design decisions:
 * - The editor's root is always a group, so there is always a place to add to. A group with one part is saved as that
 *   part (`collapseRoot`), and a stored single part is opened inside a group (`openRoot`).
 * - The server validates every rule; the checks here only stop a form that cannot succeed.
 *
 * Dependencies: `ruleTypes`.
 */
import {
  APPROVAL_CONDITION_LABEL,
  LINK_DIRECTION_LABEL,
  LINK_PROJECT_LABEL,
  OPERATOR_LABEL,
  OWNER_SCOPE_LABEL,
  VALUELESS_OPERATORS,
  type ApprovalCondition,
  type EditorOptions,
  type FieldOption,
  type OwnerScope,
  type RuleChoice,
  type RuleNode,
  type TargetCondition,
  type TypeOption,
  type TypeTarget,
} from "./ruleTypes";

/** A link requirement with nothing chosen yet. */
export function newLink(): RuleNode {
  return { op: "link", link_types: { mode: "any" }, direction: "outgoing", targets: [], min: 1 };
}

/** A condition with nothing chosen yet. */
export function newCondition(): RuleNode {
  return { op: "condition", field: "", operator: "equals", value: "" };
}

export function newGroup(op: "all" | "any", children: RuleNode[] = []): RuleNode {
  return { op, children };
}

/** A stored tree as the editor opens it: always rooted at a group. */
export function openRoot(node: RuleNode | null | undefined): RuleNode {
  if (!node) return newGroup("all");
  return node.op === "all" || node.op === "any" ? node : newGroup("all", [node]);
}

/** The editor's tree as it is saved: `null` when empty, and a group of one part as that part. */
export function collapseRoot(root: RuleNode): RuleNode | null {
  const children = root.children ?? [];
  if (children.length === 0) return null;
  return children.length === 1 ? children[0] : root;
}

/** Every part of the tree, itself included. */
export function countParts(node: RuleNode): number {
  return 1 + (node.children ?? []).reduce((sum, child) => sum + countParts(child), 0) + (node.child ? countParts(node.child) : 0);
}

/**
 * The record types an editor offers: those available to the owner, and any a stored definition already names, so editing
 * it never silently drops a choice.
 */
export function offeredTypes(options: EditorOptions, chosen: Array<string | null | undefined>): TypeOption[] {
  return options.types.filter((type) => type.available || chosen.includes(type.artefact_type));
}

/** The text of a record type, with its sub-type and conditions: "approved organisation Requirement (Stakeholder Requirement)". */
export function targetText(target: TypeTarget, options: EditorOptions): string {
  const label = options.types.find((t) => t.artefact_type === target.artefact_type)?.label ?? target.artefact_type;
  const named = target.subtype ? `${label} (${target.subtype})` : label;
  const approval = target.approval && target.approval !== "any" ? APPROVAL_CONDITION_LABEL[target.approval].toLowerCase() : "";
  const owner = target.owner_scope && target.owner_scope !== "any" ? OWNER_SCOPE_LABEL[target.owner_scope].toLowerCase() : "";
  return [approval, owner, named, conditionsText(target, options)].filter(Boolean).join(" ");
}

/** The registered conditions of a target in words: "that covers persona Clinician or Nurse and has taken place"; empty for none. */
export function conditionsText(target: TypeTarget, options: EditorOptions): string {
  const parts = (target.conditions ?? []).map((condition) => {
    const phrase = options.target_conditions?.find((option) => option.key === condition.key)?.phrase ?? condition.key;
    return [phrase, (condition.references ?? []).map((reference) => reference.label ?? "a deleted record").join(" or ")].filter(Boolean).join(" ");
  });
  return parts.length > 0 ? `that ${parts.join(" and ")}` : "";
}

/** What identifies a condition's content, whatever order its references are in. */
const contentOf = (condition: TargetCondition | undefined) =>
  (condition ? JSON.stringify((condition.references ?? []).map((r) => `${r.type}:${r.id}`).sort()) : "");

/**
 * The condition `key` that every target of `artefactType` holds: `undefined` when none holds it, `null` when they differ (a
 * rule stored with a different condition per sub-type).
 */
export function sharedTargetCondition(targets: TypeTarget[], artefactType: string, key: string): TargetCondition | null | undefined {
  const held = targets.filter((t) => t.artefact_type === artefactType).map((t) => (t.conditions ?? []).find((c) => c.key === key));
  return new Set(held.map(contentOf)).size > 1 ? null : held[0];
}

/** The targets with condition `key` set on every one of `artefactType`; `null` removes it. */
export function withTargetCondition(
  targets: TypeTarget[], artefactType: string, key: string, condition: TargetCondition | null,
): TypeTarget[] {
  return targets.map((target) => {
    if (target.artefact_type !== artefactType) return target;
    const { conditions, ...rest } = target;
    const held = conditions ?? [];
    const next = held.some((c) => c.key === key)
      ? held.flatMap((c) => (c.key === key ? (condition ? [condition] : []) : [c]))
      : [...held, ...(condition ? [condition] : [])];
    return next.length > 0 ? { ...rest, conditions: next } : rest;
  });
}

/**
 * The value every target of a link requirement holds for one condition, `"any"` when none is set, or `null` when the
 * targets differ (a rule stored with a different condition per record type).
 */
export function sharedCondition<K extends "owner_scope" | "approval">(
  targets: TypeTarget[], key: K,
): (K extends "owner_scope" ? OwnerScope : ApprovalCondition) | null {
  const values = new Set(targets.map((target) => target[key] ?? "any"));
  return values.size > 1 ? null : ((values.values().next().value ?? "any") as K extends "owner_scope" ? OwnerScope : ApprovalCondition);
}

/** The targets with one condition set on every one of them; `"any"` removes it. */
export function withCondition(targets: TypeTarget[], key: "owner_scope" | "approval", value: OwnerScope | ApprovalCondition): TypeTarget[] {
  return targets.map(({ [key]: _removed, ...rest }) => (value === "any" ? rest : { ...rest, [key]: value }));
}

/** The first thing missing from a tree, or `null` when it can be sent. */
export function treeProblem(node: RuleNode): string | null {
  switch (node.op) {
    case "all":
    case "any":
      if ((node.children ?? []).length === 0) return "A group needs at least one part.";
      for (const child of node.children ?? []) {
        const found = treeProblem(child);
        if (found) return found;
      }
      return null;
    case "not":
      return node.child ? treeProblem(node.child) : "A negated part needs a condition.";
    case "condition": {
      if (!node.field) return "Choose a property for each condition.";
      if (VALUELESS_OPERATORS.includes(node.operator ?? "equals")) return null;
      const empty = node.value === undefined || node.value === null || node.value === "" || (Array.isArray(node.value) && node.value.length === 0);
      return empty ? "Enter a value for each condition." : null;
    }
    case "link":
      if ((node.targets ?? []).length === 0) return "Choose a record type for each link requirement.";
      if (node.link_types?.mode === "types" && (node.link_types.ids ?? []).length === 0) return "Choose at least one link type.";
      if (node.max !== undefined && node.max !== null && node.max < (node.min ?? 1)) return "The maximum cannot be below the minimum.";
      return null;
  }
}

/**
 * The values a condition on `field` may name for records of `sourceType`: the source type's sub-types for the sub-type
 * property, the choices of that record type for a property whose values depend on it (a status), otherwise the
 * property's own closed set. Empty when any value may be typed.
 */
export function conditionChoices(options: EditorOptions, field: FieldOption | undefined, sourceType: string): RuleChoice[] {
  if (field?.key === "subtype") {
    return (options.types.find((t) => t.artefact_type === sourceType)?.subtypes ?? []).map((value) => ({ value, label: value }));
  }
  return field?.options_by_type[sourceType] ?? field?.options ?? [];
}

/** A part in words, for a list: "A link from the record to Requirement (Stakeholder Requirement)". */
export function describeNode(node: RuleNode | null, options: EditorOptions, sourceType = ""): string {
  if (!node) return "";
  switch (node.op) {
    case "all":
    case "any": {
      const joiner = node.op === "all" ? " and " : " or ";
      return (node.children ?? []).map((child) => {
        const text = describeNode(child, options, sourceType);
        return child.op === "all" || child.op === "any" ? `(${text})` : text;
      }).join(joiner);
    }
    case "not":
      return `not ${describeNode(node.child ?? null, options, sourceType)}`;
    case "condition": {
      const found = options.fields.find((f) => f.key === node.field);
      const field = found?.label ?? node.field ?? "";
      const operator = OPERATOR_LABEL[node.operator ?? "equals"];
      const choices = conditionChoices(options, found, sourceType);
      const named = (value: unknown) => choices.find((c) => c.value === value)?.label ?? String(value);
      const value = Array.isArray(node.value) ? node.value.map(named).join(", ") : node.value == null ? "" : named(node.value);
      return `${field} ${operator}${VALUELESS_OPERATORS.includes(node.operator ?? "equals") ? "" : ` ${value}`}`;
    }
    case "link": {
      const targets = (node.targets ?? []).map((t) => targetText(t, options)).join(" or ");
      const kind = node.link_types?.mode === "untyped" ? "untyped link" : node.link_types?.mode === "types"
        ? (node.link_types.ids ?? []).map((id) => options.link_types.find((l) => l.id === id)?.forward_name ?? "removed link type").join(" or ") + " link"
        : "link";
      const count = node.max !== undefined && node.max !== null ? `${node.min ?? 1} to ${node.max}` : `at least ${node.min ?? 1}`;
      const where = node.projects && node.projects.length > 0
        ? ` in: ${node.projects.map((p) => LINK_PROJECT_LABEL[p].toLowerCase()).join(", ")}` : "";
      return `${count} ${kind} ${LINK_DIRECTION_LABEL[node.direction ?? "outgoing"].toLowerCase()} with ${targets}${where}`;
    }
  }
}
