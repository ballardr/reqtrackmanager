/**
 * Module: modules/traceability/RegisteredConditionFields
 *
 * The conditions a module registers on the record at the other end of a link (an Engagement that covers a persona, is
 * facilitated by a group, has taken place), as fields of a rule's link requirement.
 *
 * Responsibilities:
 * - Show each condition registered for a chosen record type: a list of records to tick, a list of people and groups, or a
 *   checkbox for a condition that names nothing. Choosing nothing removes the condition.
 * - Keep a stored reference the options do not offer listed, so editing never drops it silently.
 *
 * Design decisions:
 * - Each record type has its own headed group, so its fields carry short captions.
 * - The fields come from the options alone, so a condition a module adds needs no change here.
 * - A condition applies to every chosen sub-type of its record type. A rule stored with a different one per sub-type shows
 *   "Differs by sub-type" until a value is chosen.
 * - The references keep their names beside their ids, so the rule's sentence names them before it is saved.
 *
 * Dependencies: `MultiSelectDropdown`, `PrincipalListField`, `CheckboxField`, `ruleTree`.
 */
import type { Principal, PrincipalType } from "../../api/types";
import { FieldCaption } from "../../components/FieldHelp";
import { CheckboxField } from "../../components/FormFields";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { HeadedSection } from "../../components/HeadedSection";
import { MultiSelectDropdown } from "../../components/MultiSelectDropdown";
import { PrincipalListField } from "../../components/PrincipalListField";
import { RULE_HELP } from "./help";
import { sharedTargetCondition, withTargetCondition } from "./ruleTree";
import {
  PRINCIPAL_REFERENCE_TYPES, type ConditionReference, type EditorOptions, type TargetConditionOption, type TypeTarget,
} from "./ruleTypes";
import { useOrgMembers } from "./useOrgMembers";

const DIFFERS = "Differs by sub-type";
const DELETED = "Deleted record";
const referenceKey = (reference: ConditionReference) => `${reference.type}:${reference.id}`;

interface ConditionFieldProps {
  /** The accessible name of the field, unique on the form. */
  name: string;
  /** The visible caption. */
  label: string;
  option: TargetConditionOption;
  /** The references chosen; empty when the condition is not set. */
  references: ConditionReference[];
  /** The sub-types of the record type hold different values. */
  differs: boolean;
  onChange: (references: ConditionReference[]) => void;
}

/** The records a condition may name, as a list to tick. */
function RecordsField({ name, label, option, references, differs, onChange }: ConditionFieldProps) {
  const offered = option.choices ?? [];
  const chosen = new Set(references.map(referenceKey));
  const known = new Set(offered.map(referenceKey));
  const rows = [...offered, ...references.filter((reference) => !known.has(referenceKey(reference)))];
  return (
    <div className="stack" style={{ gap: "var(--space-1)" }}>
      <FieldCaption label={label} help={option.help} />
      <MultiSelectDropdown
        triggerLabel={name} emptyLabel={differs ? DIFFERS : "Any"} filterable summaryMaxLength={60}
        options={rows.map((reference) => {
          const key = referenceKey(reference);
          const text = reference.label ?? DELETED;
          return {
            value: key, label: text, checked: chosen.has(key), optionLabel: text,
            onToggle: () => onChange(chosen.has(key) ? references.filter((r) => referenceKey(r) !== key) : [...references, reference]),
          };
        })}
      />
    </div>
  );
}

/** The people and groups a condition may name. */
function PeopleField({
  name, label, option, references, differs, onChange, options,
}: ConditionFieldProps & { options: EditorOptions }) {
  const orgUsers = useOrgMembers(options.organization_id);
  const kinds = option.reference_types.filter((type): type is PrincipalType => PRINCIPAL_REFERENCE_TYPES.includes(type));
  const values: Principal[] = references.map((reference) => ({
    type: reference.type as PrincipalType, id: reference.id, label: reference.label ?? DELETED, member_count: null,
    exists: reference.exists !== false,
  }));
  return (
    <PrincipalListField
      label={label} ariaLabel={name} help={option.help} values={values} orgUsers={orgUsers} organizationId={options.organization_id}
      projectId={options.project_id ?? undefined} kinds={options.project_id ? kinds : kinds.filter((kind) => kind !== "project_group")}
      emptyText={differs ? DIFFERS : "Anyone"}
      onResolvedChange={(principals) => onChange(principals.map(({ type, id, label: text, exists }) => ({ type, id, label: text, exists })))}
    />
  );
}

/**
 * @param name The accessible name prefix, unique on the form.
 * @param options What the rule may name; a condition is shown for each chosen record type it is registered for.
 * @param value The chosen targets.
 * @param onChange Called with the targets after a condition is set, changed or removed.
 */
export function RegisteredConditionFields({
  name, options, value, onChange,
}: { name: string; options: EditorOptions; value: TypeTarget[]; onChange: (value: TypeTarget[]) => void }) {
  const chosenTypes = [...new Set(value.map((target) => target.artefact_type))];
  return chosenTypes.map((type) => {
    const typeLabel = options.types.find((t) => t.artefact_type === type)?.label ?? type;
    const registered = (options.target_conditions ?? []).filter((option) => option.artefact_types.includes(type));
    if (registered.length === 0) return null;
    const fields = registered.map((option) => {
      const held = sharedTargetCondition(value, type, option.key);
      const set = (on: boolean, references?: ConditionReference[]) => onChange(
        withTargetCondition(value, type, option.key, on ? { key: option.key, ...(references ? { references } : {}) } : null),
      );
      const { key, label } = option;
      const fieldName = `${name}: ${typeLabel}: ${label.charAt(0).toLowerCase()}${label.slice(1)}`;
      if (option.reference_types.length === 0) {
        return (
          <CheckboxField
            key={key} label={label} ariaLabel={fieldName} help={option.help} checked={Boolean(held)}
            hint={held === null ? DIFFERS : undefined} onChange={(on) => set(on)}
          />
        );
      }
      const props: ConditionFieldProps = {
        name: fieldName, label, option, references: held?.references ?? [], differs: held === null,
        onChange: (references) => set(references.length > 0, references),
      };
      return option.choices ? <RecordsField key={key} {...props} /> : <PeopleField key={key} {...props} options={options} />;
    });
    return (
      <FormGridFull key={type}>
        <HeadedSection level={4} title={`Conditions on the linked ${typeLabel}`} context={`of ${name}`} help={RULE_HELP.linkedConditions}>
          <FormGrid minColumn="14rem" legend={false}>{fields}</FormGrid>
        </HeadedSection>
      </FormGridFull>
    );
  });
}
