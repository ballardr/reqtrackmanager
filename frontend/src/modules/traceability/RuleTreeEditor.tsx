/**
 * Module: modules/traceability/RuleTreeEditor
 *
 * The editor of a rule tree: groups ("All of" / "Any of") nested up to the server's depth, holding either conditions on
 * a record's properties (`kind="scope"`, which also allows a condition to be negated) or link requirements
 * (`kind="requires"`). A matrix's first column uses the scope form, so a matrix is limited exactly as a rule is.
 *
 * Responsibilities:
 * - Draw and change the tree without mutating it; the parent holds the value.
 * - Stop adding parts at the limits (`maxParts`, `maxDepth`), saying why.
 *
 * Design decisions:
 * - Negation is a "Negate" checkbox on a condition rather than a third kind of group, since the server's `not` has one
 *   child and a negated group is written as negated conditions.
 * - A link requirement may carry a name, shown on a record's status in place of the generated description.
 *
 * Dependencies: `LinkChoiceFields`, `ruleTree`, shared form fields.
 */
import { Plus, Trash2 } from "lucide-react";

import { FieldCaption } from "../../components/FieldHelp";
import { CheckboxField, TextField } from "../../components/FormFields";
import { FormGrid } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { MultiSelectDropdown } from "../../components/MultiSelectDropdown";
import { labelOptions } from "../../utils/labelOptions";
import { RULE_HELP } from "./help";
import { LinkProjectsField, LinkTypesField, TargetConditionFields, TargetsField } from "./LinkChoiceFields";
import { RegisteredConditionFields } from "./RegisteredConditionFields";
import { conditionChoices, countParts, newCondition, newGroup, newLink } from "./ruleTree";
import {
  LINK_DIRECTION_LABEL,
  OPERATOR_LABEL,
  VALUELESS_OPERATORS,
  type ConditionOperator,
  type EditorOptions,
  type RuleNode,
} from "./ruleTypes";

export interface TreeEditorProps {
  /** Names the tree for assistive technology ("Applies when", "Requires"). */
  name: string;
  kind: "scope" | "requires";
  /** The root group. */
  value: RuleNode;
  onChange: (value: RuleNode) => void;
  options: EditorOptions;
  /** The record type whose records the conditions test. */
  sourceType: string;
  maxParts?: number;
  maxDepth?: number;
}

const GROUP_LABEL = { all: "All of", any: "Any of" } as const;

const whole = (text: string): number | undefined => (/^\d+$/.test(text.trim()) ? Number(text.trim()) : undefined);

/** The fields of one condition: the property, how it is compared and the value. */
function ConditionFields({
  name, node, onChange, options, sourceType,
}: { name: string; node: RuleNode; onChange: (node: RuleNode) => void; options: EditorOptions; sourceType: string }) {
  const negated = node.op === "not";
  const condition = negated ? node.child ?? newCondition() : node;
  const set = (next: RuleNode) => onChange(negated ? { op: "not", child: next } : next);
  const fields = options.fields.filter((f) => f.artefact_types.length === 0 || f.artefact_types.includes(sourceType));
  const field = fields.find((f) => f.key === condition.field);
  const operator = condition.operator ?? "equals";
  const choices = conditionChoices(options, field, sourceType);
  // A stored value outside the closed set (typed before the set was offered) stays chosen, so editing never blanks it.
  const withStored = (stored: string[]) => [
    ...choices, ...stored.filter((value) => value !== "" && !choices.some((c) => c.value === value)).map((value) => ({ value, label: value })),
  ];
  const chosenValues = Array.isArray(condition.value) ? condition.value.map(String) : [];
  const number = field?.value_kind === "number";
  const parsed = (text: string) => (number ? whole(text) ?? "" : text);

  return (
    <FormGrid minColumn="12rem">
      <LabeledSelect
        required label="Property" ariaLabel={`${name}: property`} help={RULE_HELP.conditionField} value={condition.field ?? ""}
        options={fields.map((f) => ({ value: f.key, label: f.label }))}
        onChange={(key) => set({ op: "condition", field: key, operator: "equals", value: "" })}
      />
      <LabeledSelect
        label="Comparison" ariaLabel={`${name}: comparison`} helpNotNeeded value={operator} placeholder={null}
        options={(field?.operators ?? ["equals"]).map((o) => ({ value: o, label: OPERATOR_LABEL[o] }))}
        onChange={(next) => set({
          ...condition, operator: next as ConditionOperator,
          value: VALUELESS_OPERATORS.includes(next as ConditionOperator) ? null : next === "in" ? [] : "",
        })}
      />
      {!VALUELESS_OPERATORS.includes(operator) && (
        operator === "in" && choices.length > 0 ? (
          <div className="stack" style={{ gap: "var(--space-1)" }}>
            <FieldCaption label="Values" help={RULE_HELP.conditionValues} required />
            <MultiSelectDropdown
              triggerLabel={`${name}: values`} emptyLabel="Choose values" filterable summaryMaxLength={60}
              options={withStored(chosenValues).map(({ value, label }) => ({
                value, label, checked: chosenValues.includes(value), optionLabel: label,
                onToggle: () => set({ ...condition, value: chosenValues.includes(value) ? chosenValues.filter((v) => v !== value) : [...chosenValues, value] }),
              }))}
            />
          </div>
        ) : operator === "in" ? (
          <TextField
            required label="Values" ariaLabel={`${name}: values`} help={RULE_HELP.conditionValues}
            value={Array.isArray(condition.value) ? condition.value.join(",") : ""}
            onChange={(text) => set({
              ...condition,
              value: text === "" ? [] : text.split(",").map((part) => (number ? whole(part) ?? part : part.trimStart())),
            })}
          />
        ) : choices.length > 0 ? (
          <LabeledSelect
            required label="Value" ariaLabel={`${name}: value`} helpNotNeeded value={String(condition.value ?? "")}
            options={withStored([String(condition.value ?? "")]).map(({ value, label }) => ({ value, label }))}
            onChange={(value) => set({ ...condition, value })}
          />
        ) : (
          <TextField
            required label="Value" ariaLabel={`${name}: value`} helpNotNeeded value={String(condition.value ?? "")}
            inputProps={number ? { inputMode: "numeric" } : { maxLength: 200 }}
            onChange={(text) => set({ ...condition, value: parsed(text) })}
          />
        )
      )}
      <CheckboxField
        label="Negate" ariaLabel={`${name}: negate`} help={RULE_HELP.negate} checked={negated}
        onChange={(next) => onChange(next ? { op: "not", child: condition } : condition)}
      />
    </FormGrid>
  );
}

/** The fields of one link requirement. */
function LinkFields({
  name, node, onChange, options,
}: { name: string; node: RuleNode; onChange: (node: RuleNode) => void; options: EditorOptions }) {
  return (
    <FormGrid minColumn="12rem">
      <TargetsField name={`${name}: record types`} options={options} value={node.targets ?? []} onChange={(targets) => onChange({ ...node, targets })} />
      <TargetConditionFields name={name} value={node.targets ?? []} onChange={(targets) => onChange({ ...node, targets })} />
      <LabeledSelect
        label="Direction" ariaLabel={`${name}: direction`} help={RULE_HELP.direction} value={node.direction ?? "outgoing"} placeholder={null}
        options={labelOptions({ outgoing: LINK_DIRECTION_LABEL.outgoing, incoming: LINK_DIRECTION_LABEL.incoming })}
        onChange={(direction) => onChange({ ...node, direction: direction as "outgoing" | "incoming" })}
      />
      <LinkTypesField name={name} options={options} value={node.link_types} onChange={(link_types) => onChange({ ...node, link_types })} />
      <TextField
        required label="At least" ariaLabel={`${name}: at least`} help={RULE_HELP.minimum} value={String(node.min ?? 1)}
        inputProps={{ inputMode: "numeric" }} onChange={(text) => onChange({ ...node, min: whole(text) ?? 0 })}
      />
      <TextField
        label="At most" ariaLabel={`${name}: at most`} help={RULE_HELP.maximum} value={node.max === undefined || node.max === null ? "" : String(node.max)}
        inputProps={{ inputMode: "numeric" }} onChange={(text) => onChange({ ...node, max: whole(text) ?? null })}
      />
      <LinkProjectsField name={name} value={node.projects ?? []} onChange={(projects) => onChange({ ...node, projects: projects.length > 0 ? projects : undefined })} />
      <TextField
        label="Label" ariaLabel={`${name}: label`} help={RULE_HELP.leafLabel} value={node.label ?? ""} inputProps={{ maxLength: 120 }}
        onChange={(label) => onChange({ ...node, label: label || undefined })}
      />
      <RegisteredConditionFields
        name={name} options={options} value={node.targets ?? []} onChange={(targets) => onChange({ ...node, targets })}
      />
    </FormGrid>
  );
}

function Group({
  name, node, onChange, onRemove, depth, parts, props,
}: {
  name: string;
  node: RuleNode;
  onChange: (node: RuleNode) => void;
  onRemove?: () => void;
  depth: number;
  parts: number;
  props: TreeEditorProps;
}) {
  const { kind, options, sourceType, maxParts = 25, maxDepth = 4 } = props;
  const children = node.children ?? [];
  const full = parts >= maxParts;
  const deepest = depth >= maxDepth - 1;
  const setChild = (index: number, next: RuleNode) => onChange({ ...node, children: children.map((c, i) => (i === index ? next : c)) });
  const removeChild = (index: number) => onChange({ ...node, children: children.filter((_, i) => i !== index) });
  const add = (child: RuleNode) => onChange({ ...node, children: [...children, child] });
  const partName = kind === "scope" ? "condition" : "link requirement";

  return (
    <fieldset className="stack" style={{ border: "1px solid var(--color-border)", borderRadius: "var(--radius)", padding: "var(--space-3)", margin: 0, minWidth: 0 }}>
      <legend className="sr-only">{name}</legend>
      <div className="row" style={{ alignItems: "flex-end", justifyContent: "space-between" }}>
        <LabeledSelect
          autoWidth label="Match" ariaLabel={`${name}: match`} help={RULE_HELP.match} value={node.op} placeholder={null}
          options={labelOptions(GROUP_LABEL)} onChange={(op) => onChange({ ...node, op: op as "all" | "any" })}
        />
        {onRemove && (
          <button type="button" className="btn btn-sm row" onClick={onRemove}>
            <Trash2 size={14} aria-hidden="true" /> Remove group
          </button>
        )}
      </div>
      {children.map((child, index) => {
        const childName = `${name} ${index + 1}`;
        if (child.op === "all" || child.op === "any") {
          return (
            <Group
              key={index} name={childName} node={child} depth={depth + 1} parts={parts} props={props}
              onChange={(next) => setChild(index, next)} onRemove={() => removeChild(index)}
            />
          );
        }
        return (
          <div key={index} className="stack" style={{ gap: "var(--space-2)" }}>
            {kind === "scope"
              ? <ConditionFields name={childName} node={child} options={options} sourceType={sourceType} onChange={(next) => setChild(index, next)} />
              : <LinkFields name={childName} node={child} options={options} onChange={(next) => setChild(index, next)} />}
            <button type="button" className="btn btn-sm row" style={{ alignSelf: "flex-start" }} aria-label={`Remove ${childName}`} onClick={() => removeChild(index)}>
              <Trash2 size={14} aria-hidden="true" /> Remove
            </button>
          </div>
        );
      })}
      <div className="row">
        <button
          type="button" className="btn btn-sm row" disabled={full} aria-label={`${name}: add ${partName}`}
          onClick={() => add(kind === "scope" ? newCondition() : newLink())}
        >
          <Plus size={14} aria-hidden="true" /> Add {partName}
        </button>
        {!deepest && (
          <button
            type="button" className="btn btn-sm row" disabled={full} aria-label={`${name}: add group`}
            onClick={() => add(newGroup(node.op === "all" ? "any" : "all"))}
          >
            <Plus size={14} aria-hidden="true" /> Add group
          </button>
        )}
      </div>
      {full && <p className="text-muted" style={{ margin: 0 }}>A rule holds at most {maxParts} parts.</p>}
    </fieldset>
  );
}

export function RuleTreeEditor(props: TreeEditorProps) {
  return <Group name={props.name} node={props.value} onChange={props.onChange} depth={0} parts={countParts(props.value)} props={props} />;
}
