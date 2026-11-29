/**
 * Module: modules/traceability/RuleFormModal
 *
 * The dialog that creates or edits a traceability rule, for a project or a governance profile: its name, level, the
 * records it judges, an optional condition on them and the links they must have.
 *
 * Responsibilities:
 * - Offer the ready-made presets as a quick start on a new rule: a preset builds a requirement tree through the server,
 *   which the full editor then changes.
 * - Hold the two trees (`RuleTreeEditor`) and send the rule, keeping the dialog open with the server's reason when it is
 *   refused.
 *
 * Design decisions: create and edit share this one form. "No linking required" is offered as the presets define it, and
 * explains that it needs no rule rather than saving one that requires nothing.
 *
 * Dependencies: `RuleTreeEditor`, `LinkChoiceFields`, `ruleTree`.
 */
import { useState } from "react";

import { FieldCaption } from "../../components/FieldHelp";
import { FormActions } from "../../components/FormActions";
import { CheckboxField, TextAreaField, TextField } from "../../components/FormFields";
import { FormDivider, FormGrid, FormGridFull } from "../../components/FormGrid";
import { InlineMessage } from "../../components/InlineMessage";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { toErrorMessage } from "../../context/ToastContext";
import { labelOptions } from "../../utils/labelOptions";
import { RULE_HELP } from "./help";
import { LinkProjectsField } from "./LinkChoiceFields";
import { collapseRoot, newGroup, openRoot, treeProblem } from "./ruleTree";
import { RuleTreeEditor } from "./RuleTreeEditor";
import {
  LINK_DIRECTION_LABEL,
  RULE_LEVEL_LABEL,
  type LinkProject,
  type PresetValues,
  type Rule,
  type RuleLevel,
  type RuleNode,
  type RuleOptions,
  type RuleValues,
} from "./ruleTypes";

const BUILD_MANUALLY = "";

/** A preset's tree with every link requirement reading the chosen direction. */
function withDirection(node: RuleNode, direction: "outgoing" | "incoming"): RuleNode {
  if (node.op === "link") return { ...node, direction };
  return { ...node, children: node.children?.map((child) => withDirection(child, direction)) };
}

/** The fields a preset needs, with the button that builds its requirement. */
function PresetFields({
  options, onApply,
}: { options: RuleOptions; onApply: (key: string, values: PresetValues, direction: "outgoing" | "incoming") => Promise<void> }) {
  const [key, setKey] = useState(BUILD_MANUALLY);
  const [target, setTarget] = useState("");
  const [alternative, setAlternative] = useState("");
  const [projects, setProjects] = useState<LinkProject[]>([]);
  const [direction, setDirection] = useState<"outgoing" | "incoming">("outgoing");
  const preset = options.presets.find((p) => p.key === key);
  const targets = options.types.flatMap((type) => [
    { value: `${type.artefact_type}|`, label: type.label },
    ...type.subtypes.map((subtype) => ({ value: `${type.artefact_type}|${subtype}`, label: `${type.label}: ${subtype}` })),
  ]);
  const split = (value: string) => {
    const [type, ...rest] = value.split("|");
    return { type: type || null, subtype: rest.join("|") || null };
  };
  const ready = !!preset?.needs_target && target !== "" && (!preset.needs_alternative || alternative !== "");

  /** Actions link to the record they verify, so a requirement for one reads links into the judged record. */
  function chooseTarget(value: string) {
    setTarget(value);
    setDirection(split(value).type === "requirement_action" ? "incoming" : "outgoing");
  }

  async function apply() {
    const first = split(target);
    const second = split(alternative);
    await onApply(key, {
      target_type: first.type, target_subtype: first.subtype,
      alternative_type: preset?.needs_alternative ? second.type : null,
      alternative_subtype: preset?.needs_alternative ? second.subtype : null,
      link_type_ids: [], minimum: 1, projects,
    }, direction);
  }

  return (
    <FormGridFull>
      <div className="stack">
        <FormGrid minColumn="14rem">
          <LabeledSelect
            label="Start from" help={RULE_HELP.preset} value={key} placeholder="Build manually" onChange={setKey}
            options={options.presets.map((p) => ({ value: p.key, label: p.name }))}
          />
          {preset?.needs_target && (
            <LabeledSelect required label="Linked record type" helpNotNeeded value={target} onChange={chooseTarget} options={targets} />
          )}
          {preset?.needs_alternative && (
            <LabeledSelect required label="Alternative record type" helpNotNeeded value={alternative} onChange={setAlternative} options={targets} />
          )}
          {preset?.needs_target && (
            <LabeledSelect
              label="Link direction" help={RULE_HELP.direction} value={direction} placeholder={null}
              options={labelOptions({ outgoing: LINK_DIRECTION_LABEL.outgoing, incoming: LINK_DIRECTION_LABEL.incoming })}
              onChange={(value) => setDirection(value as "outgoing" | "incoming")}
            />
          )}
          {preset?.needs_target && <LinkProjectsField name="Preset" value={projects} onChange={setProjects} />}
        </FormGrid>
        {preset && !preset.needs_target && <InlineMessage tone="warning">No rule is needed: a record type with no rule requires no link.</InlineMessage>}
        {preset?.needs_target && (
          <button type="button" className="btn" style={{ alignSelf: "flex-start" }} disabled={!ready} onClick={() => void apply()}>
            Use this preset
          </button>
        )}
      </div>
    </FormGridFull>
  );
}

/**
 * @param options What the rule may name (the project's, or the organisation's for a profile).
 * @param initial The rule being edited; omit to create.
 * @param onPreset Builds a preset's requirement tree.
 * @param onSave Saves the rule; a rejection keeps the dialog open with its message.
 * @param onClose Closes the dialog.
 */
export function RuleFormModal({
  options, initial, onPreset, onSave, onClose,
}: {
  options: RuleOptions;
  initial?: Rule;
  onPreset: (key: string, values: PresetValues) => Promise<{ requires: RuleNode | null }>;
  onSave: (values: RuleValues) => Promise<void>;
  onClose: () => void;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [level, setLevel] = useState<RuleLevel>(initial?.level ?? "informational");
  const [enabled, setEnabled] = useState(initial?.enabled ?? true);
  const [sourceType, setSourceType] = useState(initial?.source_type ?? "");
  const [sourceSubtype, setSourceSubtype] = useState(initial?.source_subtype ?? "");
  const [appliesWhen, setAppliesWhen] = useState<RuleNode>(() => openRoot(initial?.applies_when));
  const [requires, setRequires] = useState<RuleNode>(() => (initial ? openRoot(initial.requires) : newGroup("all")));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const source = options.types.find((t) => t.artefact_type === sourceType);
  const scope = collapseRoot(appliesWhen);
  const wanted = collapseRoot(requires);
  const problem = (scope ? treeProblem(scope) : null) ?? (wanted ? treeProblem(wanted) : "Add at least one link requirement.");
  const ready = name.trim() !== "" && sourceType !== "" && !problem && !busy;

  async function applyPreset(key: string, values: PresetValues, direction: "outgoing" | "incoming") {
    setError(null);
    try {
      const built = await onPreset(key, values);
      setRequires(openRoot(built.requires && withDirection(built.requires, direction)));
    } catch (err) {
      setError(toErrorMessage(err, "The preset could not be applied."));
    }
  }

  async function save() {
    if (!wanted) return;
    setBusy(true);
    setError(null);
    try {
      await onSave({
        name: name.trim(), description: description.trim(), level, enabled, source_type: sourceType,
        source_subtype: sourceSubtype || null, applies_when: scope, requires: wanted,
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
          <CheckboxField heading="State" label="Switched on" help={RULE_HELP.enabled} checked={enabled} onChange={setEnabled} />
          <LabeledSelect
            required label="Record type" help={RULE_HELP.sourceType} value={sourceType}
            options={options.types.filter((t) => t.can_be_source).map((t) => ({ value: t.artefact_type, label: t.label }))}
            onChange={(value) => { setSourceType(value); setSourceSubtype(""); }}
          />
          {source && source.subtypes.length > 0 && (
            <LabeledSelect
              label="Sub-type" help={RULE_HELP.sourceSubtype} value={sourceSubtype} placeholder="Any sub-type" onChange={setSourceSubtype}
              options={source.subtypes.map((subtype) => ({ value: subtype, label: subtype }))}
            />
          )}
          <FormDivider />
          {!initial && <PresetFields options={options} onApply={applyPreset} />}
          <FormGridFull>
            <div className="stack" style={{ gap: "var(--space-1)" }}>
              <FieldCaption label="Requires" help={RULE_HELP.requires} required />
              <RuleTreeEditor
                name="Requires" kind="requires" value={requires} onChange={setRequires} options={options} sourceType={sourceType}
                maxParts={options.max_nodes} maxDepth={options.max_depth}
              />
            </div>
          </FormGridFull>
          <FormGridFull>
            <div className="stack" style={{ gap: "var(--space-1)" }}>
              <FieldCaption label="Applies when" help={RULE_HELP.appliesWhen} />
              <RuleTreeEditor
                name="Applies when" kind="scope" value={appliesWhen} onChange={setAppliesWhen} options={options} sourceType={sourceType}
                maxParts={options.max_nodes} maxDepth={options.max_depth}
              />
            </div>
          </FormGridFull>
          {problem && (
            <FormGridFull>
              <p className="text-muted" style={{ margin: 0 }}>{problem}</p>
            </FormGridFull>
          )}
        </FormGrid>
        <FormActions
          error={error} onCancel={onClose} onSave={() => void save()} saveDisabled={!ready} cancelDisabled={busy}
          saveLabel={initial ? "Save" : "Create"}
        />
      </div>
    </Modal>
  );
}
