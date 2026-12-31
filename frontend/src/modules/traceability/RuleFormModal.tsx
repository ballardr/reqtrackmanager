/**
 * Module: modules/traceability/RuleFormModal
 *
 * The dialog that creates or edits a traceability rule, for a project or a governance profile, asked in the order the rule
 * is thought of: which records it judges, what each of them must have, what happens to one that does not and its name,
 * with a sentence that states the rule as it stands.
 *
 * Responsibilities:
 * - Hold the two trees (`RuleTreeEditor`) and send the rule, keeping the dialog open with the server's reason when it is
 *   refused.
 * - Offer, where the caller gives `onPreview`, the rule's effect on today's records before it is saved.
 *
 * Design decisions: create and edit share this one form; a new rule may open already filled in from a template; a rule with
 * no name yet is given one from its record type and requirement until a name is typed; the choices that only a Blocking rule
 * acts on are shown only for that level and keep their values otherwise; the preview answers for the values as they stand, so
 * the figures change with the form and an earlier answer is dropped once a value changes.
 *
 * Dependencies: `RuleTreeEditor`, `ruleTree`, `ruleText`, `RuleCountsSummary`.
 */
import { useState } from "react";

import { Spinner } from "../../components/Spinner";
import { FormActions } from "../../components/FormActions";
import { CheckboxField, TextAreaField, TextField } from "../../components/FormFields";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { HeadedSection } from "../../components/HeadedSection";
import { LabeledSelect } from "../../components/LabeledSelect";
import { RadioGroupField } from "../../components/RadioGroupField";
import { Modal } from "../../components/Modal";
import { MultiSelectDropdown } from "../../components/MultiSelectDropdown";
import { FieldCaption } from "../../components/FieldHelp";
import { toErrorMessage } from "../../context/ToastContext";
import { RULE_HELP } from "./help";
import { collapseRoot, describeNode, newGroup, offeredTypes, openRoot, treeProblem } from "./ruleTree";
import { ruleRecords, ruleSentence } from "./ruleText";
import { RuleCountsSummary } from "./RuleCountsSummary";
import { RuleTreeEditor } from "./RuleTreeEditor";
import {
  ENFORCEMENT_POINT_LABEL,
  ENFORCEMENT_POINTS,
  RULE_LEVEL_LABEL,
  type EnforcementPoint,
  type Rule,
  type RuleCounts,
  type RuleLevel,
  type RuleNode,
  type RuleOptions,
  type RuleValues,
} from "./ruleTypes";

const LEVELS: readonly RuleLevel[] = ["informational", "warning", "required"];

const LEVEL_EFFECT: Record<RuleLevel, string> = {
  informational: "Records that do not meet it are reported. The modules and types it names are recommended.",
  warning: "Records that do not meet it are highlighted. The modules and types it names are recommended.",
  required: "A baseline or approval can be refused, where the baseline policy checks traceability. The modules and types it needs are kept available.",
};

/**
 * @param options What the rule may name (the project's, or the organisation's for a profile).
 * @param initial The rule being edited; omit to create.
 * @param draft The values a new rule starts with, as a template builds them.
 * @param onPreview Counts what the rule would find today without saving it; omit where no preview is offered.
 * @param onSave Saves the rule; a rejection keeps the dialog open with its message.
 * @param onClose Closes the dialog.
 */
export function RuleFormModal({
  options, initial, draft, onPreview, onSave, onClose,
}: {
  options: RuleOptions;
  initial?: Rule;
  draft?: RuleValues;
  onPreview?: (values: RuleValues) => Promise<RuleCounts>;
  onSave: (values: RuleValues) => Promise<void>;
  onClose: () => void;
}) {
  const start = initial ?? draft;
  const [typedName, setName] = useState(start?.name ?? "");
  const [nameTyped, setNameTyped] = useState(Boolean(start?.name));
  const [description, setDescription] = useState(start?.description ?? "");
  const [level, setLevel] = useState<RuleLevel>(start?.level ?? "informational");
  const [enabled, setEnabled] = useState(start?.enabled ?? true);
  const [sourceType, setSourceType] = useState(start?.source_type ?? "");
  const [sourceSubtype, setSourceSubtype] = useState(start?.source_subtype ?? "");
  const [appliesWhen, setAppliesWhen] = useState<RuleNode>(() => openRoot(start?.applies_when));
  const [requires, setRequires] = useState<RuleNode>(() => (start ? openRoot(start.requires) : newGroup("all")));
  const [enforceAt, setEnforceAt] = useState<EnforcementPoint[]>(start?.enforce_at ?? []);
  const [refuseLink, setRefuseLink] = useState(start?.refuse_link ?? true);
  const [refuseMove, setRefuseMove] = useState(start?.refuse_move ?? false);
  const [moveStates, setMoveStates] = useState<string[]>(start?.refuse_move_states ?? []);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<{ key: string; counts: RuleCounts | null; failure: string | null; reading: boolean } | null>(null);

  const source = options.types.find((t) => t.artefact_type === sourceType);
  const statuses = source?.move_states ?? [];
  const refusesMoves = refuseMove && statuses.length > 0;
  const chosenStatuses = statuses.filter((s) => moveStates.includes(s.value));
  const scope = collapseRoot(appliesWhen);
  const wanted = collapseRoot(requires);
  const problem = (scope ? treeProblem(scope) : null) ?? (wanted ? treeProblem(wanted) : "Add at least one link requirement.");
  const records = source ? ruleRecords({ source_type: sourceType, source_subtype: sourceSubtype || null }, options) : "";
  const requirement = wanted && !treeProblem(wanted) ? describeNode(wanted, options, sourceType) : "";
  const name = nameTyped || !records || !requirement ? typedName : `${records}: ${requirement}`.slice(0, 200);
  const ready = name.trim() !== "" && sourceType !== "" && !problem && !busy;

  const values = (): RuleValues | null => (wanted ? {
    name: name.trim(), description: description.trim(), level, enabled, source_type: sourceType,
    source_subtype: sourceSubtype || null, applies_when: scope, requires: wanted,
    enforce_at: enforceAt.length > 0 ? enforceAt : null, refuse_link: refuseLink,
    refuse_move: refusesMoves, refuse_move_states: refusesMoves && chosenStatuses.length > 0 ? chosenStatuses.map((s) => s.value) : null,
  } : null);

  const stated = values();
  const summary = records && requirement && !problem && stated ? ruleSentence({ refuse_move: false, refuse_move_states: null, ...stated }, options) : null;

  const shownPreview = preview && preview.key === JSON.stringify(values()) ? preview : null;

  /** Counts the rule as it stands; the name is not part of the count, so a unique one avoids clashing with the rule's own. */
  async function showPreview() {
    const current = values();
    if (!current || !onPreview) return;
    const key = JSON.stringify(current);
    setPreview({ key, counts: null, failure: null, reading: true });
    try {
      const counts = await onPreview({ ...current, name: `Preview ${crypto.randomUUID()}`, enabled: true });
      setPreview({ key, counts, failure: null, reading: false });
    } catch (err) {
      setPreview({ key, counts: null, failure: toErrorMessage(err, "The rule could not be previewed."), reading: false });
    }
  }

  async function save() {
    const current = values();
    if (!current) return;
    setBusy(true);
    setError(null);
    try {
      await onSave(current);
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
        <HeadedSection title="1. Which records">
          <FormGrid minColumn="18rem" legend={false}>
            <LabeledSelect
              required label="Record type" help={RULE_HELP.sourceType} value={sourceType}
              options={offeredTypes(options, [start?.source_type]).filter((t) => t.can_be_source).map((t) => ({ value: t.artefact_type, label: t.label }))}
              onChange={(value) => { setSourceType(value); setSourceSubtype(""); setMoveStates([]); }}
            />
            {source && source.subtypes.length > 0 && (
              <LabeledSelect
                label="Sub-type" help={RULE_HELP.sourceSubtype} value={sourceSubtype} placeholder="Any sub-type" onChange={setSourceSubtype}
                options={source.subtypes.map((subtype) => ({ value: subtype, label: subtype }))}
              />
            )}
          </FormGrid>
          <HeadedSection title="Only some of them" level={4} help={RULE_HELP.appliesWhen}>
            <RuleTreeEditor
              name="Applies when" kind="scope" value={appliesWhen} onChange={setAppliesWhen} options={options} sourceType={sourceType}
              maxParts={options.max_nodes} maxDepth={options.max_depth}
            />
          </HeadedSection>
        </HeadedSection>
        <HeadedSection title="2. What each one must have" help={RULE_HELP.requires} required>
          <RuleTreeEditor
            name="Requires" kind="requires" value={requires} onChange={setRequires} options={options} sourceType={sourceType}
            maxParts={options.max_nodes} maxDepth={options.max_depth}
          />
        </HeadedSection>
        <HeadedSection title="3. If one does not">
          <RadioGroupField
            label="Level" helpNotNeeded value={level} onChange={setLevel}
            options={LEVELS.map((l) => ({ value: l, label: RULE_LEVEL_LABEL[l], description: LEVEL_EFFECT[l] }))}
          />
          {level === "required" && (
            <FormGrid minColumn="18rem" legend={false}>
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
              <CheckboxField
                heading="When a link is made" label="Refuse a link that exceeds a maximum" help={RULE_HELP.refuseLink}
                checked={refuseLink} onChange={setRefuseLink}
              />
              {statuses.length > 0 && (
                <CheckboxField
                  heading="When a status changes" label="Refuse a forward change of status" help={RULE_HELP.refuseMove}
                  checked={refuseMove} onChange={setRefuseMove}
                />
              )}
              {refusesMoves && (
                <div className="stack" style={{ gap: "var(--space-1)" }}>
                  <FieldCaption label="Statuses checked" help={RULE_HELP.moveStates} />
                  <MultiSelectDropdown
                    triggerLabel="Statuses checked" emptyLabel="Every forward change"
                    options={statuses.map(({ value, label }) => {
                      const checked = moveStates.includes(value);
                      return {
                        value, label, checked, optionLabel: label,
                        onToggle: () => setMoveStates(checked ? moveStates.filter((s) => s !== value) : [...moveStates, value]),
                      };
                    })}
                  />
                </div>
              )}
            </FormGrid>
          )}
        </HeadedSection>
        <HeadedSection title="4. Name">
          <FormGrid minColumn="18rem" legend={false}>
            <FormGridFull>
              <TextField
                required helpNotNeeded label="Name" value={name} inputProps={{ maxLength: 200 }}
                onChange={(next) => { setName(next); setNameTyped(true); }}
              />
            </FormGridFull>
            <FormGridFull>
              <TextAreaField
                helpNotNeeded plainText="Configuration text shown in lists" label="Description" value={description}
                onChange={setDescription} inputProps={{ maxLength: 500 }}
              />
            </FormGridFull>
            <CheckboxField heading="State" label="Switched on" help={RULE_HELP.enabled} checked={enabled} onChange={setEnabled} />
          </FormGrid>
        </HeadedSection>
        {summary && <p role="status" style={{ margin: 0, overflowWrap: "anywhere" }}>{summary}</p>}
        {onPreview && (
          <HeadedSection
            title="Effect on today's records" help={RULE_HELP.preview}
            actions={(
              <button type="button" className="btn btn-sm" disabled={!ready || shownPreview?.reading} onClick={() => void showPreview()}>
                Preview results
              </button>
            )}
          >
            {shownPreview?.reading && <Spinner label="Counting the records…" />}
            {shownPreview?.failure && <p role="alert" style={{ margin: 0 }}>{shownPreview.failure}</p>}
            {shownPreview?.counts && <RuleCountsSummary counts={shownPreview.counts} />}
          </HeadedSection>
        )}
        {problem && <p className="text-muted" style={{ margin: 0 }}>{problem}</p>}
        <FormActions
          error={error} onCancel={onClose} onSave={() => void save()} saveDisabled={!ready} cancelDisabled={busy}
          saveLabel={initial ? "Save" : "Create"}
        />
      </div>
    </Modal>
  );
}
