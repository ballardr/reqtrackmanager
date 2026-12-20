/**
 * Module: modules/traceability/RuleFormModal
 *
 * The dialog that creates or edits a traceability rule, for a project or a governance profile: its name, level, the
 * records it judges, an optional condition on them and the links they must have.
 *
 * Responsibilities:
 * - Hold the two trees (`RuleTreeEditor`) and send the rule, keeping the dialog open with the server's reason when it is
 *   refused.
 *
 * Design decisions: create and edit share this one form; a new rule may open already filled in from a template.
 *
 * Dependencies: `RuleTreeEditor`, `ruleTree`.
 */
import { useState } from "react";

import { FormActions } from "../../components/FormActions";
import { CheckboxField, TextAreaField, TextField } from "../../components/FormFields";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { HeadedSection } from "../../components/HeadedSection";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { MultiSelectDropdown } from "../../components/MultiSelectDropdown";
import { FieldCaption } from "../../components/FieldHelp";
import { toErrorMessage } from "../../context/ToastContext";
import { labelOptions } from "../../utils/labelOptions";
import { RULE_HELP } from "./help";
import { collapseRoot, newGroup, offeredTypes, openRoot, treeProblem } from "./ruleTree";
import { RuleTreeEditor } from "./RuleTreeEditor";
import {
  ENFORCEMENT_POINT_LABEL,
  ENFORCEMENT_POINTS,
  RULE_LEVEL_LABEL,
  type EnforcementPoint,
  type Rule,
  type RuleLevel,
  type RuleNode,
  type RuleOptions,
  type RuleValues,
} from "./ruleTypes";

/**
 * @param options What the rule may name (the project's, or the organisation's for a profile).
 * @param initial The rule being edited; omit to create.
 * @param draft The values a new rule starts with, as a template builds them.
 * @param onSave Saves the rule; a rejection keeps the dialog open with its message.
 * @param onClose Closes the dialog.
 */
export function RuleFormModal({
  options, initial, draft, onSave, onClose,
}: {
  options: RuleOptions;
  initial?: Rule;
  draft?: RuleValues;
  onSave: (values: RuleValues) => Promise<void>;
  onClose: () => void;
}) {
  const start = initial ?? draft;
  const [name, setName] = useState(start?.name ?? "");
  const [description, setDescription] = useState(start?.description ?? "");
  const [level, setLevel] = useState<RuleLevel>(start?.level ?? "informational");
  const [enabled, setEnabled] = useState(start?.enabled ?? true);
  const [sourceType, setSourceType] = useState(start?.source_type ?? "");
  const [sourceSubtype, setSourceSubtype] = useState(start?.source_subtype ?? "");
  const [appliesWhen, setAppliesWhen] = useState<RuleNode>(() => openRoot(start?.applies_when));
  const [requires, setRequires] = useState<RuleNode>(() => (start ? openRoot(start.requires) : newGroup("all")));
  const [enforceAt, setEnforceAt] = useState<EnforcementPoint[]>(start?.enforce_at ?? []);
  const [refuseLink, setRefuseLink] = useState(start?.refuse_link ?? true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const source = options.types.find((t) => t.artefact_type === sourceType);
  const scope = collapseRoot(appliesWhen);
  const wanted = collapseRoot(requires);
  const problem = (scope ? treeProblem(scope) : null) ?? (wanted ? treeProblem(wanted) : "Add at least one link requirement.");
  const ready = name.trim() !== "" && sourceType !== "" && !problem && !busy;

  async function save() {
    if (!wanted) return;
    setBusy(true);
    setError(null);
    try {
      await onSave({
        name: name.trim(), description: description.trim(), level, enabled, source_type: sourceType,
        source_subtype: sourceSubtype || null, applies_when: scope, requires: wanted,
        enforce_at: enforceAt.length > 0 ? enforceAt : null, refuse_link: refuseLink,
      });
      onClose();
    } catch (err) {
      setError(toErrorMessage(err, "The rule could not be saved."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={initial ? "Edit rule" : "New rule"} onClose={onClose} size="lg">
      <div className="stack">
        <HeadedSection title="Details">
          <FormGrid minColumn="18rem">
            <FormGridFull>
              <TextField required helpNotNeeded label="Name" value={name} onChange={setName} inputProps={{ maxLength: 200 }} />
            </FormGridFull>
            <FormGridFull>
              <TextAreaField
                helpNotNeeded plainText="Configuration text shown in lists" label="Description" value={description}
                onChange={setDescription} inputProps={{ maxLength: 500 }}
              />
            </FormGridFull>
            <LabeledSelect
              required label="Level" help={RULE_HELP.level} value={level} placeholder={null} options={labelOptions(RULE_LEVEL_LABEL)}
              onChange={(value) => setLevel(value as RuleLevel)}
            />
            <div className="stack" style={{ gap: "var(--space-1)" }}>
              <FieldCaption label="Enforced at" help={RULE_HELP.enforceAt} />
              <MultiSelectDropdown
                triggerLabel="Enforced at" emptyLabel="Every point the policy enables"
                options={ENFORCEMENT_POINTS.map((point) => {
                  const checked = enforceAt.includes(point);
                  return {
                    value: point, label: ENFORCEMENT_POINT_LABEL[point], checked, optionLabel: ENFORCEMENT_POINT_LABEL[point],
                    onToggle: () => setEnforceAt(ENFORCEMENT_POINTS.filter((p) => (p === point ? !checked : enforceAt.includes(p)))),
                  };
                })}
              />
            </div>
            <CheckboxField heading="State" label="Switched on" help={RULE_HELP.enabled} checked={enabled} onChange={setEnabled} />
            <CheckboxField
              heading="When a link is made" label="Refuse a link that exceeds a maximum" help={RULE_HELP.refuseLink}
              checked={refuseLink} onChange={setRefuseLink}
            />
          </FormGrid>
        </HeadedSection>
        <HeadedSection title="Applies to">
          <FormGrid minColumn="18rem" legend={false}>
            <LabeledSelect
              required label="Record type" help={RULE_HELP.sourceType} value={sourceType}
              options={offeredTypes(options, [start?.source_type]).filter((t) => t.can_be_source).map((t) => ({ value: t.artefact_type, label: t.label }))}
              onChange={(value) => { setSourceType(value); setSourceSubtype(""); }}
            />
            {source && source.subtypes.length > 0 && (
              <LabeledSelect
                label="Sub-type" help={RULE_HELP.sourceSubtype} value={sourceSubtype} placeholder="Any sub-type" onChange={setSourceSubtype}
                options={source.subtypes.map((subtype) => ({ value: subtype, label: subtype }))}
              />
            )}
          </FormGrid>
        </HeadedSection>
        <HeadedSection title="Requires" help={RULE_HELP.requires} required>
          <RuleTreeEditor
            name="Requires" kind="requires" value={requires} onChange={setRequires} options={options} sourceType={sourceType}
            maxParts={options.max_nodes} maxDepth={options.max_depth}
          />
        </HeadedSection>
        <HeadedSection title="Applies when" help={RULE_HELP.appliesWhen}>
          <RuleTreeEditor
            name="Applies when" kind="scope" value={appliesWhen} onChange={setAppliesWhen} options={options} sourceType={sourceType}
            maxParts={options.max_nodes} maxDepth={options.max_depth}
          />
        </HeadedSection>
        {problem && <p className="text-muted" style={{ margin: 0 }}>{problem}</p>}
        <FormActions
          error={error} onCancel={onClose} onSave={() => void save()} saveDisabled={!ready} cancelDisabled={busy}
          saveLabel={initial ? "Save" : "Create"}
        />
      </div>
    </Modal>
  );
}
