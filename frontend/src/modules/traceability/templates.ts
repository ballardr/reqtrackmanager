/**
 * Module: modules/traceability/templates
 *
 * The built-in rule and matrix templates: complete, named starting points that open in the full editor.
 *
 * Responsibilities:
 * - Offer each template whose record types are available to the owner (`ruleTemplates`, `matrixTemplates`).
 * - Say which requirement types and link types a template needs (`slots`), preselected from the owner's own by the
 *   default names, and build the editor's values from the choices (`build`).
 *
 * Design decisions:
 * - A template is a function of the editor's options, so it names only what the owner may name, and the server judges
 *   the saved result as it does any other. Nothing records which template a rule or matrix came from.
 * - A requirement type is preselected by its default name, else the one type containing its keyword; otherwise the
 *   person chooses, since a wrong guess would judge the wrong records. With no requirement types, any requirement is
 *   preselected.
 * - A link type is preselected by its default name; when the owner has none of that name, any link counts.
 * - An action links to the record it verifies, so a rule requiring actions reads links into the judged record.
 * - The approval template is a Required rule enforced when a record is approved only (`APPROVAL_POINTS`), so a draft may
 *   link to drafts and the links are judged at the approval; the set a baseline approves together counts as approved.
 * - A name that speaks of requirements as a record type takes the type's label from the options, which carries a project's
 *   own word for it. The names of requirement types are vocabulary entries and are matched as written.
 *
 * Dependencies: `ruleTypes`, `i18n/terminology`.
 */
import { pluralize } from "../../i18n/terminology";
import type {
  EditorOptions,
  EnforcementPoint,
  LinkDirection,
  LinkTypesChoice,
  MatrixDefinition,
  MatrixOptions,
  MatrixValues,
  RuleNode,
  RuleOptions,
  RuleValues,
  TypeOption,
  TypeTarget,
} from "./ruleTypes";

const REQUIREMENT = "requirement";
const ACTION = "requirement_action";
const DECISION = "decision";
const PAIN_POINT = "pain_point";
const STRATEGY = "strategy";

const ANY_LINK = "any";
const NAME_LIMIT = 200;

/** The points at which a person's approval and a deadline approval judge a rule. */
const APPROVAL_POINTS: EnforcementPoint[] = ["manual_approval", "automated_approval"];

/** One choice a template asks for; `initial` is empty when the person must choose. */
export interface TemplateSlot {
  key: string;
  label: string;
  help: string;
  choices: { value: string; label: string }[];
  initial: string;
}

/** A template as offered to one owner. `build` takes every slot's value, by key. */
export interface Template<T> {
  key: string;
  name: string;
  description: string;
  slots: TemplateSlot[];
  build: (values: Record<string, string>) => T;
}

/** A record type with an optional sub-type, as one select value. */
const encode = (artefactType: string, subtype?: string | null) => `${artefactType}|${subtype ?? ""}`;

function decode(value: string): TypeTarget {
  const [artefactType, ...rest] = value.split("|");
  return { artefact_type: artefactType, subtype: rest.join("|") || null };
}

const availableType = (options: EditorOptions, artefactType: string) =>
  options.types.find((type) => type.artefact_type === artefactType && type.available);

/** The name a chosen record type goes by: its sub-type, else the type's own label. */
function chosenName(options: EditorOptions, value: string): string {
  const { artefact_type: artefactType, subtype } = decode(value);
  return subtype || (options.types.find((type) => type.artefact_type === artefactType)?.label ?? artefactType);
}

/** One of the three default requirement types a template speaks of, to be matched against the owner's own. */
function requirementSlot(key: "business" | "stakeholder" | "project", requirement: TypeOption, slotKey: string = key): TemplateSlot {
  const word = key[0].toUpperCase() + key.slice(1);
  const defaultName = `${word} Requirement`;
  const exact = requirement.subtypes.find((name) => name.toLowerCase() === defaultName.toLowerCase());
  const containing = requirement.subtypes.filter((name) => name.toLowerCase().includes(key));
  const match = exact ?? (containing.length === 1 ? containing[0] : undefined);
  const anyRequirement = encode(REQUIREMENT);
  return {
    key: slotKey,
    label: `${word} requirement type`,
    help: `The requirement type that stands for the ${defaultName} in this template. Any type counts every one, whatever its type.`,
    choices: [
      ...requirement.subtypes.map((name) => ({ value: encode(REQUIREMENT, name), label: name })),
      { value: anyRequirement, label: "Any type" },
    ],
    initial: match ? encode(REQUIREMENT, match) : requirement.subtypes.length === 0 ? anyRequirement : "",
  };
}

/** Any of the owner's record types, each with its sub-types. */
function recordSlot(key: string, label: string, help: string, types: TypeOption[]): TemplateSlot {
  return {
    key,
    label,
    help,
    choices: types.flatMap((type) => [
      { value: encode(type.artefact_type), label: type.label },
      ...type.subtypes.map((subtype) => ({ value: encode(type.artefact_type, subtype), label: `${type.label}: ${subtype}` })),
    ]),
    initial: "",
  };
}

function linkSlot(options: EditorOptions, defaultName: string): TemplateSlot {
  const match = options.link_types.find((linkType) => linkType.forward_name.toLowerCase() === defaultName.toLowerCase());
  return {
    key: "link",
    label: "Links counted",
    help: [
      `Which links count. The template means "${defaultName}".`,
      "Any link: every link, typed or not.",
      "A link type: only links of that relationship.",
    ].join("\n"),
    choices: [
      { value: ANY_LINK, label: "Any link" },
      ...options.link_types.map((linkType) => ({ value: linkType.id, label: `${linkType.forward_name} / ${linkType.reverse_name}` })),
    ],
    initial: match?.id ?? ANY_LINK,
  };
}

const linkChoice = (value: string | undefined): LinkTypesChoice =>
  !value || value === ANY_LINK ? { mode: "any" } : { mode: "types", ids: [value] };

function linkNode(target: string, direction: "outgoing" | "incoming", link?: string): RuleNode {
  return { op: "link", link_types: linkChoice(link), direction, targets: [decode(target)], min: 1 };
}

/** The direction a link to `target` is normally authored in. */
const usualDirection = (target: string): "outgoing" | "incoming" => (decode(target).artefact_type === ACTION ? "incoming" : "outgoing");

function ruleValues(name: string, source: string, requires: RuleNode): RuleValues {
  const { artefact_type: sourceType, subtype } = decode(source);
  return {
    name: name.slice(0, NAME_LIMIT), description: "", level: "informational", enabled: true, source_type: sourceType,
    source_subtype: subtype ?? null, applies_when: null, requires,
  };
}

/** The rule templates the owner can use. */
export function ruleTemplates(options: RuleOptions): Template<RuleValues>[] {
  const found: Template<RuleValues>[] = [];
  const requirement = availableType(options, REQUIREMENT);
  const decision = availableType(options, DECISION);
  const painPoint = availableType(options, PAIN_POINT);
  const sources = options.types.filter((type) => type.available && type.can_be_source);
  const targets = options.types.filter((type) => type.available);

  if (requirement?.can_be_source && availableType(options, ACTION)) {
    const name = `${requirement.label} has a verifying action`;
    found.push({
      key: "verifying_action",
      name,
      description: "At least one action is linked to every record judged.",
      slots: [],
      build: () => ruleValues(name, encode(REQUIREMENT), linkNode(encode(ACTION), "incoming")),
    });
  }

  const derivation = (key: string, name: string, childType: "stakeholder" | "project", parentType: "business" | "stakeholder") => {
    if (!requirement?.can_be_source) return;
    found.push({
      key,
      name,
      description: "Each record of the first type is linked to the one it derives from.",
      slots: [
        requirementSlot(childType, requirement, "child"),
        requirementSlot(parentType, requirement, "parent"),
        linkSlot(options, "Derives from"),
      ],
      build: ({ child, parent, link }) =>
        ruleValues(`${chosenName(options, child)} derives from ${chosenName(options, parent)}`, child, linkNode(parent, "outgoing", link)),
    });
  };
  derivation("project_derives", "Project requirement derives from a Stakeholder requirement", "project", "stakeholder");
  derivation("stakeholder_derives", "Stakeholder requirement derives from a Business requirement", "stakeholder", "business");

  if (decision?.can_be_source && painPoint) {
    const name = "Decision addresses a Pain Point";
    found.push({
      key: "decision_addresses",
      name,
      description: "Every decision is linked to the pain point it addresses.",
      slots: [linkSlot(options, "Addresses")],
      build: ({ link }) => ruleValues(name, encode(DECISION), linkNode(encode(PAIN_POINT), "outgoing", link)),
    });
  }

  if (sources.length > 0) {
    found.push({
      key: "approved_links",
      name: "Approved records link only to approved records",
      description: "Once a record is approved, none of its links reaches a record that is not approved. Drafts may link to drafts.",
      slots: [
        recordSlot("source", "Record type", "The records the rule judges.", sources),
        recordSlot("target", "Linked record type", "The record type whose approval is checked.", targets),
        linkSlot(options, "Depends on"),
      ],
      build: ({ source, target, link }) => ({
        ...ruleValues(`${chosenName(options, source)} links only to approved ${chosenName(options, target)}`, source, {
          ...linkNode(target, usualDirection(target), link),
          targets: [{ ...decode(target), approval: "not_approved" }], min: 0, max: 0, label: "Links to records that are not approved",
        }),
        level: "required",
        enforce_at: APPROVAL_POINTS,
      }),
    });
  }

  if (sources.length > 0 && availableType(options, STRATEGY)) {
    found.push({
      key: "organisation_strategy_only",
      name: "Uses organisation Strategy only",
      description: "A record may link to the organisation's Strategies and never to a Strategy a project owns.",
      slots: [recordSlot("source", "Record type", "The records the rule judges.", sources), linkSlot(options, "Supports")],
      build: ({ source, link }) => ({
        ...ruleValues(`${chosenName(options, source)} uses organisation Strategy only`, source, {
          ...linkNode(encode(STRATEGY), "outgoing", link),
          targets: [{ artefact_type: STRATEGY, owner_scope: "project" }], min: 0, max: 0, label: "Links to a project Strategy",
        }),
        level: "required",
      }),
    });
  }

  if (sources.length > 0) {
    const source = recordSlot("source", "Record type", "The records the rule judges.", sources);
    const target = recordSlot("target", "Linked record type", "The record type each judged record must link to.", targets);
    const alternative = recordSlot("alternative", "Alternative record type", "A second record type a link to which is also enough.", targets);
    found.push({
      key: "one_type",
      name: "Generic: link to one record type",
      description: "Each record of one type has a link to a record of another.",
      slots: [source, target],
      build: (values) =>
        ruleValues(
          `${chosenName(options, values.source)} links to ${chosenName(options, values.target)}`,
          values.source, linkNode(values.target, usualDirection(values.target)),
        ),
    });
    found.push({
      key: "either_type",
      name: "Generic: link to either of two record types",
      description: "Each record of one type has a link to a record of either of two others.",
      slots: [source, target, alternative],
      build: (values) =>
        ruleValues(
          `${chosenName(options, values.source)} links to ${chosenName(options, values.target)} or ${chosenName(options, values.alternative)}`,
          values.source,
          {
            op: "any",
            children: [values.target, values.alternative].map((value) => linkNode(value, usualDirection(value))),
          },
        ),
    });
  }
  return found;
}

/** One further column of a templated matrix. */
function level(target: string, direction: LinkDirection, link?: string): MatrixDefinition["levels"][number] {
  return { targets: [decode(target)], link_types: linkChoice(link), direction, label: "" };
}

function matrixValues(name: string, first: string, levels: MatrixDefinition["levels"]): MatrixValues {
  const { artefact_type: artefactType, subtype } = decode(first);
  return {
    name: name.slice(0, NAME_LIMIT), description: "",
    definition: { rows: { artefact_type: artefactType, subtype: subtype ?? null, applies_when: null }, levels },
  };
}

/** The matrix templates the owner can use. */
export function matrixTemplates(options: MatrixOptions): Template<MatrixValues>[] {
  const found: Template<MatrixValues>[] = [];
  const requirement = availableType(options, REQUIREMENT);
  const decision = availableType(options, DECISION);
  const painPoint = availableType(options, PAIN_POINT);
  const sources = options.types.filter((type) => type.available && type.can_be_source);
  const targets = options.types.filter((type) => type.available);

  if (requirement?.can_be_source && availableType(options, ACTION)) {
    const name = `${pluralize(requirement.label)} to verifying actions`;
    found.push({
      key: "verifying_actions",
      name,
      description: "Each record of the first column with the actions linked to it.",
      slots: [],
      build: () => matrixValues(name, encode(REQUIREMENT), [level(encode(ACTION), "incoming")]),
    });
  }

  if (requirement?.can_be_source) {
    const business = requirementSlot("business", requirement);
    const stakeholder = requirementSlot("stakeholder", requirement);
    const project = requirementSlot("project", requirement);
    const link = linkSlot(options, "Derives from");
    const joined = (values: Record<string, string>, keys: string[]) => keys.map((key) => chosenName(options, values[key])).join(" to ");
    if (options.max_levels >= 2) {
      found.push({
        key: "business_chain",
        name: "Business to Stakeholder to Project requirements",
        description: "The three requirement types, each column derived from the one before it.",
        slots: [business, stakeholder, project, link],
        build: (values) =>
          matrixValues(joined(values, ["business", "stakeholder", "project"]), values.business, [
            level(values.stakeholder, "incoming", values.link),
            level(values.project, "incoming", values.link),
          ]),
      });
    }
    found.push({
      key: "stakeholder_to_project",
      name: "Stakeholder requirements to Project requirements",
      description: "Each of the stakeholder type with those of the project type derived from it.",
      slots: [stakeholder, project, link],
      build: (values) =>
        matrixValues(joined(values, ["stakeholder", "project"]), values.stakeholder, [level(values.project, "incoming", values.link)]),
    });
  }

  if (painPoint?.can_be_source && decision) {
    const name = "Pain Points to Decisions";
    found.push({
      key: "pain_points_to_decisions",
      name,
      description: "Each pain point with the decisions that address it.",
      slots: [linkSlot(options, "Addresses")],
      build: ({ link }) => matrixValues(name, encode(PAIN_POINT), [level(encode(DECISION), "incoming", link)]),
    });
  }

  if (sources.length > 0) {
    found.push({
      key: "generic",
      name: "Generic: one record type to another",
      description: "Each record of one type with the linked records of another.",
      slots: [
        recordSlot("source", "First column", "The records of the first column.", sources),
        recordSlot("target", "Second column", "The records reached from the first column.", targets),
      ],
      build: (values) =>
        matrixValues(`${chosenName(options, values.source)} to ${chosenName(options, values.target)}`, values.source, [
          level(values.target, "either"),
        ]),
    });
  }
  return found;
}
