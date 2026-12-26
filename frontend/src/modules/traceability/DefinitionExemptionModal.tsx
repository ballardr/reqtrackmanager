/**
 * Module: modules/traceability/DefinitionExemptionModal
 *
 * The dialog that adds or edits one exemption from the organisation's control of project policy: the project, whether it
 * is allowed or not, whether nested projects are covered, the kinds, whether a refused project inherits, and the reason.
 *
 * Responsibilities: hand the exemption to the caller, which saves it with the rest of the control.
 *
 * Design decisions: a person changes only the kinds of the half they manage. An existing exemption that also covers
 * other kinds keeps them, and its project, effect, flags and reason, which they share, are then fixed. A project holds
 * at most one exemption of each effect, so a second one is refused here with the way to change the first.
 *
 * Dependencies: `Modal`, `FormActions`, `useOrgProjectChoices`.
 */
import { useState } from "react";

import { CheckboxField, TextAreaField } from "../../components/FormFields";
import { FieldCaption } from "../../components/FieldHelp";
import { FormActions } from "../../components/FormActions";
import { InlineMessage } from "../../components/InlineMessage";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import type { DefinitionExemption, DefinitionSetting } from "./definitionApi";
import { DEFINITION_EFFECT_LABEL } from "./definitionApi";
import { GOVERNANCE_HELP } from "./help";
import { projectChoiceLabel, useOrgProjectChoices } from "./useOrgProjectChoices";

const EFFECT_OPTIONS = [
  { value: "allows", label: DEFINITION_EFFECT_LABEL.allows },
  { value: "disallows", label: DEFINITION_EFFECT_LABEL.disallows },
] as const;

/**
 * @param orgId The organisation.
 * @param settings The kinds, with which of them the person may change.
 * @param exemptions The exemptions already in the draft.
 * @param initial The exemption being edited, or `undefined` to add one.
 * @param onSave Called with the exemption.
 * @param onClose Closes the dialog.
 */
export function DefinitionExemptionModal({
  orgId, settings, exemptions, initial, onSave, onClose,
}: {
  orgId: string; settings: DefinitionSetting[]; exemptions: DefinitionExemption[]; initial?: DefinitionExemption;
  onSave: (exemption: DefinitionExemption) => void; onClose: () => void;
}) {
  const { projects, failed } = useOrgProjectChoices(orgId);
  const [projectId, setProjectId] = useState(initial?.project_id ?? "");
  const [effect, setEffect] = useState<"allows" | "disallows">(initial && !initial.allows ? "disallows" : "allows");
  const [includeChildren, setIncludeChildren] = useState(initial?.include_children ?? false);
  const [inherit, setInherit] = useState(initial?.inherit ?? false);
  const [kinds, setKinds] = useState<string[]>(initial?.kinds ?? []);
  const [reason, setReason] = useState(initial?.reason ?? "");

  const allows = effect === "allows";
  const changeable = new Set(settings.filter((s) => s.can_change).map((s) => s.kind));
  const shared = initial?.kinds.some((kind) => !changeable.has(kind)) ?? false;
  const others = exemptions.filter((e) => e !== initial && e.project_id === projectId);
  const problem = others.some((e) => e.allows === allows)
    ? "This project already has an exemption with this effect. Edit that one."
    : others.some((e) => e.kinds.some((kind) => kinds.includes(kind)))
      ? "The project's other exemption covers one of these kinds."
      : null;
  const options = (projects ?? []).map((p) => ({ value: p.id, label: projectChoiceLabel(p) }));

  function save() {
    const project = projects?.find((p) => p.id === projectId);
    onSave({
      project_id: projectId, project_name: project?.name ?? initial?.project_name ?? "",
      project_code: project?.code ?? initial?.project_code ?? "", allows,
      include_children: includeChildren, inherit: !allows && inherit,
      kinds: settings.map((s) => s.kind).filter((kind) => kinds.includes(kind)), reason: reason.trim(),
    });
  }

  return (
    <Modal title={initial ? "Edit exemption" : "Add exemption"} onClose={onClose}>
      <div className="stack">
        <FormActions
          onCancel={onClose} onSave={save} saveLabel={initial ? "Keep exemption" : "Add exemption"}
          saveDisabled={projectId === "" || kinds.length === 0 || reason.trim() === "" || problem !== null}
        />
        {failed && <InlineMessage>The organisation's projects could not be loaded.</InlineMessage>}
        <LabeledSelect
          required label="Project" help={GOVERNANCE_HELP.definitionExemptionProject} value={projectId} options={options}
          onChange={setProjectId} disabled={shared}
        />
        <LabeledSelect
          label="Defining their own" help={GOVERNANCE_HELP.definitionExemptionEffect} value={effect} placeholder={null}
          options={[...EFFECT_OPTIONS]} onChange={(value) => setEffect(value === "disallows" ? "disallows" : "allows")}
          disabled={shared}
        />
        <fieldset className="stack" style={{ border: "none", margin: 0, padding: 0, gap: "var(--space-1)" }}>
          <legend style={{ padding: 0 }}><FieldCaption label="Kinds" help={GOVERNANCE_HELP.definitionExemptionKinds} required /></legend>
          {settings.map((setting) => (
            <CheckboxField
              key={setting.kind} helpNotNeeded label={`${setting.label.charAt(0).toUpperCase()}${setting.label.slice(1)}`}
              checked={kinds.includes(setting.kind)} disabled={!setting.can_change}
              onChange={(on) => setKinds((current) => (on ? [...current, setting.kind] : current.filter((k) => k !== setting.kind)))}
            />
          ))}
        </fieldset>
        <CheckboxField
          label="Includes nested projects" help={GOVERNANCE_HELP.definitionExemptionChildren} checked={includeChildren}
          onChange={setIncludeChildren} disabled={shared}
        />
        {!allows && (kinds.length === 0 || settings.some((s) => kinds.includes(s.kind) && s.inheritable)) && (
          <CheckboxField
            label="Takes a parent project's" help={GOVERNANCE_HELP.definitionInherit} checked={inherit}
            onChange={setInherit} disabled={shared}
          />
        )}
        <TextAreaField
          required label="Reason" help={GOVERNANCE_HELP.profileExemptionReason} plainText="Audit text shown in the exemption list"
          value={reason} onChange={setReason} inputProps={{ maxLength: 500, readOnly: shared }}
        />
        <InlineMessage>{problem}</InlineMessage>
      </div>
    </Modal>
  );
}
