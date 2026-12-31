/**
 * Module: modules/traceability/LinkChoiceFields
 *
 * The choices a rule's link requirement and a matrix's column share: which record types are at the other end,
 * which links count, and in which projects the other record may be. A rule's requirement also limits the record at the
 * other end by owner and by approval.
 *
 * Responsibilities:
 * - `TargetsField`: record types, each optionally narrowed to a sub-type, counted together.
 * - `TargetConditionFields`: who owns the linked record and whether it has passed its approval, set on every chosen type.
 * - `LinkTypesField`: any link, untyped links only, or chosen link types.
 * - `LinkProjectsField`: this project, a parent project or a child project; none chosen is no limit.
 *
 * Dependencies: `MultiSelectDropdown`, `LabeledSelect`, `FieldCaption`.
 */
import { FieldCaption } from "../../components/FieldHelp";
import { LabeledSelect } from "../../components/LabeledSelect";
import { MultiSelectDropdown } from "../../components/MultiSelectDropdown";
import { labelOptions } from "../../utils/labelOptions";
import { RULE_HELP } from "./help";
import { offeredTypes, sharedCondition, withCondition } from "./ruleTree";
import {
  APPROVAL_CONDITION_LABEL,
  LINK_PROJECT_LABEL,
  LINK_PROJECTS,
  LINK_TYPE_MODE_LABEL,
  OWNER_SCOPE_LABEL,
  type ApprovalCondition,
  type EditorOptions,
  type LinkProject,
  type LinkTypeMode,
  type LinkTypesChoice,
  type OwnerScope,
  type TypeTarget,
} from "./ruleTypes";

const targetKey = (target: TypeTarget) => `${target.artefact_type}|${target.subtype ?? ""}`;

/**
 * @param name The accessible name of the picker, unique on the form.
 * @param value The chosen targets.
 */
export function TargetsField({
  name, options, value, onChange,
}: { name: string; options: EditorOptions; value: TypeTarget[]; onChange: (value: TypeTarget[]) => void }) {
  const chosen = new Set(value.map(targetKey));
  // A record type added later takes the owner and approval the others share, so one choice covers the requirement.
  const owner = sharedCondition(value, "owner_scope");
  const approval = sharedCondition(value, "approval");
  const inherited: Partial<TypeTarget> = {
    ...(owner && owner !== "any" ? { owner_scope: owner } : {}), ...(approval && approval !== "any" ? { approval } : {}),
  };
  // A further sub-type of a chosen record type takes the registered conditions its record type already has.
  const registered = (target: TypeTarget): Partial<TypeTarget> => {
    const conditions = value.find((t) => t.artefact_type === target.artefact_type)?.conditions;
    return conditions && conditions.length > 0 ? { conditions } : {};
  };
  const choices = offeredTypes(options, value.map((target) => target.artefact_type)).flatMap((type) => [
    { target: { artefact_type: type.artefact_type } as TypeTarget, label: type.label, indent: false },
    ...type.subtypes.map((subtype) => ({
      target: { artefact_type: type.artefact_type, subtype } as TypeTarget, label: `${type.label}: ${subtype}`, indent: true,
    })),
  ]);
  return (
    <div className="stack" style={{ gap: "var(--space-1)" }}>
      <FieldCaption label="Record types" help={RULE_HELP.targets} required />
      <MultiSelectDropdown
        triggerLabel={name} emptyLabel="Choose record types" filterable summaryMaxLength={60}
        options={choices.map(({ target, label, indent }) => {
          const key = targetKey(target);
          return {
            value: key, label, indent, checked: chosen.has(key), optionLabel: label,
            onToggle: () => onChange(chosen.has(key) ? value.filter((t) => targetKey(t) !== key) : [...value, { ...target, ...inherited, ...registered(target) }]),
          };
        })}
      />
    </div>
  );
}

/**
 * The owner and approval of the record at the other end, applied to every chosen record type. A rule stored with a
 * different value per record type shows "Differs by record type" until a value is chosen.
 *
 * @param name The accessible name prefix, unique on the form.
 * @param value The chosen targets.
 */
export function TargetConditionFields({
  name, value, onChange,
}: { name: string; value: TypeTarget[]; onChange: (value: TypeTarget[]) => void }) {
  const owner = sharedCondition(value, "owner_scope");
  const approval = sharedCondition(value, "approval");
  return (
    <>
      <LabeledSelect
        label="Owner of linked record" ariaLabel={`${name}: owner of linked record`} help={RULE_HELP.linkedOwner}
        value={owner ?? ""} placeholder={owner === null ? "Differs by record type" : null}
        options={labelOptions(OWNER_SCOPE_LABEL)} onChange={(next) => onChange(withCondition(value, "owner_scope", next as OwnerScope))}
      />
      <LabeledSelect
        label="Approval of linked record" ariaLabel={`${name}: approval of linked record`} help={RULE_HELP.linkedApproval}
        value={approval ?? ""} placeholder={approval === null ? "Differs by record type" : null}
        options={labelOptions(APPROVAL_CONDITION_LABEL)} onChange={(next) => onChange(withCondition(value, "approval", next as ApprovalCondition))}
      />
    </>
  );
}

/**
 * @param name The accessible name prefix, unique on the form.
 * @param value The choice (any link when absent).
 */
export function LinkTypesField({
  name, options, value, onChange,
}: { name: string; options: EditorOptions; value: LinkTypesChoice | undefined; onChange: (value: LinkTypesChoice) => void }) {
  const mode = value?.mode ?? "any";
  const ids = value?.ids ?? [];
  return (
    <>
      <LabeledSelect
        label="Links counted" ariaLabel={`${name}: links counted`} help={RULE_HELP.linkTypes} value={mode} placeholder={null}
        options={labelOptions(LINK_TYPE_MODE_LABEL)}
        onChange={(next) => onChange({ mode: next as LinkTypeMode, ids: next === "types" ? ids : null })}
      />
      {mode === "types" && (
        <div className="stack" style={{ gap: "var(--space-1)" }}>
          <FieldCaption label="Link types" help={RULE_HELP.chosenLinkTypes} required />
          <MultiSelectDropdown
            triggerLabel={`${name}: link types`} emptyLabel="Choose link types" filterable summaryMaxLength={60}
            options={options.link_types.map((linkType) => {
              const label = `${linkType.forward_name} / ${linkType.reverse_name}`;
              const checked = ids.includes(linkType.id);
              return {
                value: linkType.id, label, checked, optionLabel: label,
                onToggle: () => onChange({ mode, ids: checked ? ids.filter((id) => id !== linkType.id) : [...ids, linkType.id] }),
              };
            })}
          />
        </div>
      )}
    </>
  );
}

export function LinkProjectsField({
  name, value, onChange,
}: { name: string; value: LinkProject[]; onChange: (value: LinkProject[]) => void }) {
  return (
    <div className="stack" style={{ gap: "var(--space-1)" }}>
      <FieldCaption label="Linked record is in" help={RULE_HELP.linkProjects} />
      <MultiSelectDropdown
        triggerLabel={`${name}: linked record is in`} emptyLabel="Any project"
        options={LINK_PROJECTS.map((project) => {
          const checked = value.includes(project);
          return {
            value: project, label: LINK_PROJECT_LABEL[project], checked, optionLabel: LINK_PROJECT_LABEL[project],
            onToggle: () => onChange(LINK_PROJECTS.filter((p) => (p === project ? !checked : value.includes(p)))),
          };
        })}
      />
    </div>
  );
}
